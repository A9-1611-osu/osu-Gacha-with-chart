import json
import re

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models import (
    VALID_MODS,
    Mappool,
    MappoolBeatmap,
    MappoolFavorite,
    MappoolRecommend,
    MappoolVersion,
    PoolReview,
)
from .osu_api import OsuApiError, get_beatmaps, get_star_rating

_BEATMAP_URL_RE = re.compile(
    r"^https://osu\.ppy\.sh/(?:beatmaps|b)/([1-9]\d*)/?$"
)
_BEATMAPSET_URL_RE = re.compile(
    r"^https://osu\.ppy\.sh/beatmapsets/[1-9]\d*/?#(?:osu|taiko|fruits|mania)/([1-9]\d*)/?$"
)


def parse_beatmap_id(value) -> int | None:
    """从纯数字 ID 或 osu! 官方谱面链接中解析 beatmap id。"""
    text = str(value or "").strip()
    if len(text) > 250:
        return None
    match = None
    if re.fullmatch(r"[1-9]\d*", text):
        match = int(text)
    else:
        m = _BEATMAP_URL_RE.match(text) or _BEATMAPSET_URL_RE.match(text)
        if m:
            match = int(m.group(1))
    return match if match and match > 0 else None


def _error(message: str, status: int = 400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _json_body(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


@require_POST
def save_mappool(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")

    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    beatmaps = data.get("beatmaps")
    if not name or len(name) > 128:
        return _error("请输入 1-128 字的图池名称。")
    if len(description) > 1024:
        return _error("简介最长 1024 字。")
    if not isinstance(beatmaps, list) or not beatmaps or len(beatmaps) > 200:
        return _error("图池需要 1-200 张谱面。")

    rows = []
    for i, raw in enumerate(beatmaps, 1):
        slot = str(raw.get("slot", "")).strip().upper()
        if not str(raw.get("id") or "").strip() and not slot:
            continue  # 跳过空白行
        bid = parse_beatmap_id(raw.get("id"))
        mods = [str(m).upper() for m in raw.get("mods") or []]
        if bid is None:
            return _error(f"第 {i} 行的谱面 ID 或链接无效。")
        if not slot or len(slot) > 12:
            return _error(f"第 {i} 行的槽位无效（1-12 字符）。")
        invalid = [m for m in mods if m not in VALID_MODS]
        if invalid:
            return _error(f"第 {i} 行包含不支持的 mod：{', '.join(invalid)}。")
        rows.append({"id": bid, "slot": slot, "mods": mods})

    if not rows:
        return _error("图池需要至少 1 张谱面。")

    pool_id = data.get("id")
    pool = None
    if pool_id is not None:
        pool = Mappool.objects.filter(id=pool_id).first()
        if pool is None:
            return _error("图池不存在。", 404)
        if pool.submitted_by_id != user.id and not user.is_admin:
            return _error("只有图池创建者可以编辑。", 403)

    try:
        fetched = get_beatmaps([row["id"] for row in rows])
    except OsuApiError as exc:
        return _error(str(exc), exc.status)

    missing = [row["id"] for row in rows if row["id"] not in fetched]
    if missing:
        return _error(f"以下谱面无法获取（可能已被删除）：{', '.join(map(str, missing))}")

    # 与 otdb 一致：初版只支持 osu!std
    non_std = [
        row["id"] for row in rows if fetched[row["id"]].get("mode") != "osu"
    ]
    if non_std:
        return _error(
            f"初版只支持 osu!std 图池，以下谱面是其他模式：{', '.join(map(str, non_std))}"
        )

    # 按 (bid, mods) 去重后调 attributes 接口算 SR
    sr_cache: dict[tuple[int, tuple[str, ...]], float | None] = {}
    try:
        for row in rows:
            key = (row["id"], tuple(sorted(row["mods"])))
            if key not in sr_cache:
                sr_cache[key] = get_star_rating(row["id"], row["mods"])
    except OsuApiError as exc:
        return _error(str(exc), exc.status)

    with transaction.atomic():
        if pool is None:
            pool = Mappool.objects.create(
                name=name, description=description, submitted_by=user
            )
        else:
            pool.name = name
            pool.description = description
            pool.save(update_fields=["name", "description", "updated_at"])
            pool.beatmaps.all().delete()

        total_sr = 0.0
        for position, row in enumerate(rows):
            b = fetched[row["id"]]
            bms = b.get("beatmapset") or {}
            sr = sr_cache[(row["id"], tuple(sorted(row["mods"])))]
            if sr is None:
                sr = b.get("difficulty_rating") or 0
            total_sr += sr
            MappoolBeatmap.objects.create(
                mappool=pool,
                slot=row["slot"],
                beatmap_id=b["id"],
                set_id=b.get("beatmapset_id") or 0,
                artist=bms.get("artist") or "",
                title=bms.get("title") or "",
                creator=bms.get("creator") or "",
                difficulty=b.get("version") or "",
                ar=b.get("ar") or 0,
                od=b.get("accuracy") or 0,
                cs=b.get("cs") or 0,
                hp=b.get("drain") or 0,
                bpm=b.get("bpm") or 0,
                length=b.get("total_length") or 0,
                mods=row["mods"],
                star_rating=sr,
            )
        pool.avg_star_rating = total_sr / len(rows)
        pool.save(update_fields=["avg_star_rating", "updated_at"])
        MappoolVersion.snapshot(pool)

    return JsonResponse({"ok": True, "id": pool.id})


@require_POST
def delete_mappool(request, pool_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    pool = Mappool.objects.filter(id=pool_id).first()
    if pool is None:
        return _error("图池不存在。", 404)
    if pool.submitted_by_id != user.id and not user.is_admin:
        return _error("只有图池创建者可以删除。", 403)
    pool.delete()
    return JsonResponse({"ok": True})


@require_POST
def toggle_recommend(request, pool_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    pool = Mappool.objects.filter(id=pool_id).first()
    if pool is None:
        return _error("图池不存在。", 404)
    existing = MappoolRecommend.objects.filter(mappool=pool, user=user)
    if existing.exists():
        existing.delete()
        recommended = False
    else:
        MappoolRecommend.objects.create(mappool=pool, user=user)
        recommended = True
    users = list(
        pool.recommend_connections.select_related("user")
        .order_by("timestamp")
        .values_list("user__username", flat=True)
    )
    return JsonResponse(
        {"ok": True, "recommended": recommended, "count": len(users), "users": users}
    )


@require_POST
def submit_review(request, pool_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    pool = Mappool.objects.filter(id=pool_id).first()
    if pool is None:
        return _error("图池不存在。", 404)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    slot = str(data.get("slot", "")).strip().upper()
    reason = str(data.get("reason", "")).strip()
    try:
        score = int(data.get("score"))
    except (TypeError, ValueError):
        score = 0
    if not slot or not pool.beatmaps.filter(slot=slot).exists():
        return _error("槽位不存在。")
    if not 1 <= score <= 5:
        return _error("评分需要是 1-5 之间的整数。")
    if not reason or len(reason) > 100:
        return _error("请填写 1-100 字的评分理由。")
    beatmap = pool.beatmaps.get(slot=slot)
    review, _ = PoolReview.objects.update_or_create(
        mappool=pool,
        slot=slot,
        user=user,
        defaults={"score": score, "reason": reason, "beatmap_id": beatmap.beatmap_id},
    )
    return JsonResponse(
        {
            "ok": True,
            "review": {
                "user": user.username,
                "score": review.score,
                "reason": review.reason,
                "time": review.updated_at.strftime("%Y-%m-%d %H:%M"),
            },
        }
    )


@require_POST
def update_note(request, pool_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    pool = Mappool.objects.filter(id=pool_id).first()
    if pool is None:
        return _error("图池不存在。", 404)
    if pool.submitted_by_id != user.id and not user.is_admin:
        return _error("只有图池创建者可以编辑备注。", 403)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    slot = str(data.get("slot", "")).strip().upper()
    note = str(data.get("note", "")).strip()
    if len(note) > 20:
        return _error("备注最长 20 字符。")
    updated = pool.beatmaps.filter(slot=slot).update(note=note)
    if not updated:
        return _error("槽位不存在。")
    return JsonResponse({"ok": True, "note": note})


def beatmap_lookup(request):
    """编辑器内的谱面预览：返回封面所需的基本信息。要求登录。"""
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    bid = parse_beatmap_id(request.GET.get("id", ""))
    if bid is None:
        return _error("谱面 ID 或链接无效。")
    try:
        fetched = get_beatmaps([bid])
    except OsuApiError as exc:
        return _error(str(exc), exc.status)
    b = fetched.get(bid)
    if b is None:
        return _error("谱面不存在或已被删除。", 404)
    bms = b.get("beatmapset") or {}
    return JsonResponse(
        {
            "ok": True,
            "id": b["id"],
            "set_id": b.get("beatmapset_id") or 0,
            "title": bms.get("title") or "",
            "artist": bms.get("artist") or "",
            "difficulty": b.get("version") or "",
            "stars": b.get("difficulty_rating") or 0,
        }
    )


@require_POST
def toggle_favorite(request, pool_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    pool = Mappool.objects.filter(id=pool_id).first()
    if pool is None:
        return _error("图池不存在。", 404)
    existing = MappoolFavorite.objects.filter(mappool=pool, user=user)
    if existing.exists():
        existing.delete()
        favorited = False
    else:
        MappoolFavorite.objects.create(mappool=pool, user=user)
        favorited = True
    return JsonResponse(
        {
            "ok": True,
            "favorited": favorited,
            "count": pool.favorite_connections.count(),
        }
    )
