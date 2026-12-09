from django.conf import settings
from django.db.models import Avg, Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from .auth import (
    authorization_url,
    exchange_identity,
    login_identity,
    new_state,
    oauth_configured,
)
from .models import RARITY_NAMES, CardPack, Mappool, OsuUser


def _require_login(request):
    return request.osu_user is not None


def mappools(request):
    pools = Mappool.objects.annotate(
        beatmap_count=Count("beatmaps", distinct=True),
        favorite_count=Count("favorites", distinct=True),
    ).select_related("submitted_by")
    q = request.GET.get("q", "").strip()
    if q:
        pools = pools.filter(name__icontains=q)
    owner = request.GET.get("owner", "").strip()
    if owner:
        pools = pools.filter(submitted_by__username__icontains=owner)
    fav = request.GET.get("fav") == "1" and request.osu_user is not None
    if fav:
        pools = pools.filter(favorite_connections__user=request.osu_user)
    min_sr = request.GET.get("min_sr", "").strip()
    max_sr = request.GET.get("max_sr", "").strip()
    min_fav = request.GET.get("min_fav", "").strip()
    try:
        if min_sr:
            pools = pools.filter(avg_star_rating__gte=float(min_sr))
        if max_sr:
            pools = pools.filter(avg_star_rating__lte=float(max_sr))
    except ValueError:
        min_sr = max_sr = ""
    try:
        if min_fav:
            pools = pools.filter(favorite_count__gte=int(min_fav))
    except ValueError:
        min_fav = ""
    order = request.GET.get("order", "updated")
    if order == "sr":
        pools = pools.order_by("-avg_star_rating")
    elif order == "favorites":
        pools = pools.order_by("-favorite_count")
    else:
        order = "updated"
        pools = pools.order_by("-updated_at")
    return render(
        request,
        "mappools.html",
        {
            "pools": pools,
            "q": q,
            "order": order,
            "owner": owner,
            "min_sr": min_sr,
            "max_sr": max_sr,
            "min_fav": min_fav,
            "fav": fav,
        },
    )


def mappool_detail(request, pool_id: int):
    pool = get_object_or_404(
        Mappool.objects.select_related("submitted_by"), id=pool_id
    )
    beatmaps = pool.sorted_beatmaps()
    user = request.osu_user
    is_favorited = (
        user is not None and pool.favorite_connections.filter(user=user).exists()
    )
    is_recommended = (
        user is not None and pool.recommend_connections.filter(user=user).exists()
    )
    recommenders = list(
        pool.recommend_connections.select_related("user")
        .order_by("timestamp")
        .values_list("user__username", flat=True)
    )
    reviews = pool.reviews.select_related("user").order_by("slot", "-updated_at")
    reviews_by_slot: dict[str, list] = {}
    for r in reviews:
        reviews_by_slot.setdefault(r.slot, []).append(
            {
                "user": r.user.username,
                "score": r.score,
                "reason": r.reason,
                "time": r.updated_at.strftime("%Y-%m-%d %H:%M"),
                "mine": user is not None and r.user_id == user.id,
            }
        )
    overall = pool.reviews.aggregate(avg=Avg("score"), count=Count("id"))
    versions = pool.versions.order_by("-created_at", "-id")[:5]
    return render(
        request,
        "mappool.html",
        {
            "pool": pool,
            "beatmaps": beatmaps,
            "is_favorited": is_favorited,
            "favorite_count": pool.favorite_connections.count(),
            "is_recommended": is_recommended,
            "recommenders": recommenders,
            "reviews_by_slot": reviews_by_slot,
            "overall_avg": overall["avg"],
            "overall_count": overall["count"],
            "versions": versions,
            "is_owner": user is not None
            and (pool.submitted_by_id == user.id or user.is_admin),
        },
    )


def mappool_form(request, pool_id: int | None = None):
    user = request.osu_user
    if user is None:
        return redirect("login")
    pool = None
    existing = None
    if pool_id is not None:
        pool = get_object_or_404(Mappool, id=pool_id)
        if pool.submitted_by_id != user.id and not user.is_admin:
            raise Http404()
        existing = {
            "id": pool.id,
            "name": pool.name,
            "description": pool.description,
            "beatmaps": [
                {
                    "id": b.beatmap_id,
                    "slot": b.slot,
                    "mods": b.mods,
                }
                for b in pool.sorted_beatmaps()
            ],
        }
    return render(
        request,
        "mappool_form.html",
        {
            "pool": pool,
            "existing": existing,
        },
    )


@require_GET
def login_page(request):
    return render(
        request,
        "login.html",
        {
            "configured": oauth_configured(),
            "error": request.GET.get("error", ""),
        },
    )


@require_GET
def osu_auth(request):
    if not oauth_configured():
        return redirect("/login/?error=unconfigured")
    state = new_state()
    request.session["osu_oauth_state"] = state
    return redirect(authorization_url(state))


@require_GET
def osu_callback(request):
    if "error" in request.GET:
        return redirect("/login/?error=declined")
    state = request.GET.get("state", "")
    expected = request.session.pop("osu_oauth_state", None)
    code = request.GET.get("code", "")
    if not state or state != expected or not code:
        return redirect("/login/?error=failed")
    try:
        identity = exchange_identity(code)
    except Exception:
        return redirect("/login/?error=failed")
    login_identity(request, identity)
    return redirect("/")


@require_GET
def logout(request):
    request.session.flush()
    return redirect("/")


@require_GET
def dev_login(request):
    if not settings.DEV_LOGIN or not settings.DEBUG:
        return redirect("login")
    user, _ = OsuUser.objects.update_or_create(
        id=1, defaults={"username": "DevPlayer", "avatar_url": ""}
    )
    request.session["osu_user_id"] = user.id
    return redirect("/")


# ---- 抽卡 / 商城 / 任务 / 收藏 ----


def gacha_page(request):
    from .gacha import CUSTOM_CARD_PRICE, SR_PITY, ensure_default_gacha_data

    user = request.osu_user
    if user is None:
        return redirect("login")
    ensure_default_gacha_data()
    # 在售卡包（含概率说明）
    sale_packs = []
    for pack in CardPack.objects.all():
        total = sum(pack.weights.values()) or 1
        odds = " · ".join(
            f"{RARITY_NAMES.get(int(r), r)} {round(w / total * 100, 2)}%"
            for r, w in sorted(pack.weights.items(), key=lambda kv: int(kv[0]))
        )
        sale_packs.append({"obj": pack, "odds": odds})
    # 背包里已有的卡包（改版前购入的仍可打开）
    owned = []
    counts = {}
    for user_pack in user.packs.select_related("pack"):
        counts[user_pack.pack_id] = counts.get(user_pack.pack_id, 0) + 1
    seen = set()
    for user_pack in user.packs.select_related("pack").order_by("created_at"):
        if user_pack.pack_id in seen:
            continue
        seen.add(user_pack.pack_id)
        owned.append({"obj": user_pack.pack, "count": counts[user_pack.pack_id]})
    return render(
        request,
        "gacha.html",
        {
            "sale_packs": sale_packs,
            "owned_packs": owned,
            "pity_remaining": SR_PITY - user.pulls_since_sr,
            "custom_price": CUSTOM_CARD_PRICE,
        },
    )


def shop_page(request):
    # 商城已合并进抽卡页
    return redirect("gacha")


def tasks_page(request):
    from .gacha import task_status

    user = request.osu_user
    if user is None:
        return redirect("login")
    return render(request, "tasks.html", {"tasks": task_status(user)})


def collection_page(request):
    user = request.osu_user
    if user is None:
        return redirect("login")
    cards = user.cards.select_related("card").order_by("-obtained_at")
    return render(request, "collection.html", {"cards": cards})


# ---- 管理控制台 ----


def admin_console(request):
    from .models import Card, Chart

    user = request.osu_user
    if user is None:
        return redirect("login")
    if not user.is_admin:
        raise Http404()
    cards = Card.objects.order_by("rarity", "id")
    charts = Chart.objects.prefetch_related("chart_pools").order_by("-start_date")
    pools = Mappool.objects.order_by("-updated_at")
    player_cards = Card.objects.filter(osu_id__isnull=False)
    player_stats = {
        "total": player_cards.count(),
        "fetched": player_cards.filter(stats_fetched=True).count(),
        "by_rarity": {
            r: player_cards.filter(rarity=r).count() for r, _ in RARITY_NAMES.items()
        },
    }
    return render(
        request,
        "console.html",
        {
            "cards": cards,
            "rarities": RARITY_NAMES.items(),
            "charts": charts,
            "pools": pools,
            "player_stats": player_stats,
        },
    )


# ---- Chart（半月图池挑战）----


def charts_page(request):
    from .models import Chart

    charts = (
        Chart.objects.annotate(entry_count=Count("entries", distinct=True))
        .prefetch_related("chart_pools")
        .order_by("-start_date")
    )
    return render(request, "charts.html", {"charts": charts})


def chart_detail(request, chart_id: int):
    from .models import Chart

    chart = get_object_or_404(Chart, id=chart_id)
    pools = [
        cp.mappool
        for cp in chart.chart_pools.select_related("mappool").order_by("order")
    ]
    entries = chart.entries.select_related("user").order_by("-score", "created_at")
    user = request.osu_user
    my_entry = None
    if user is not None:
        my_entry = entries.filter(user=user).first()
    return render(
        request,
        "chart_detail.html",
        {
            "chart": chart,
            "pools": pools,
            "entries": entries,
            "my_entry": my_entry,
        },
    )


# ---- 社交：玩家 / 用户主页 ----


def users_page(request):
    q = request.GET.get("q", "").strip()
    users = OsuUser.objects.annotate(card_count=Count("cards")).order_by("username")
    if q:
        users = users.filter(username__icontains=q)
    return render(request, "users.html", {"users": users, "q": q})


def user_profile(request, user_id: int):
    profile = get_object_or_404(OsuUser, id=user_id)
    cards = profile.cards.select_related("card").order_by("-obtained_at")
    return render(
        request,
        "profile.html",
        {
            "profile": profile,
            "cards": cards,
            "is_self": request.osu_user is not None
            and request.osu_user.id == profile.id,
        },
    )


# ---- 交易 ----


def trades_page(request):
    user = request.osu_user
    if user is None:
        return redirect("login")
    from .models import TradeOffer

    incoming = (
        TradeOffer.objects.filter(to_user=user)
        .select_related("from_user")
        .prefetch_related("trade_cards__user_card__card")
        .order_by("-created_at")
    )
    outgoing = (
        TradeOffer.objects.filter(from_user=user)
        .select_related("to_user")
        .prefetch_related("trade_cards__user_card__card")
        .order_by("-created_at")
    )
    return render(
        request,
        "trades.html",
        {"incoming": incoming, "outgoing": outgoing},
    )


def trade_new(request, user_id: int):
    user = request.osu_user
    if user is None:
        return redirect("login")
    target = get_object_or_404(OsuUser, id=user_id)
    if target.id == user.id:
        raise Http404()
    my_cards = user.cards.select_related("card").order_by("card__rarity", "card__name")
    their_cards = target.cards.select_related("card").order_by(
        "card__rarity", "card__name"
    )
    return render(
        request,
        "trade_new.html",
        {"target": target, "my_cards": my_cards, "their_cards": their_cards},
    )
