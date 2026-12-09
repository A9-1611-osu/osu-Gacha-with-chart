"""管理控制台 JSON API：发卡、导入卡池、发放货币。仅限 is_admin 用户。"""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .api_gacha import _error, _json_body
from .gacha import change_coins
from .models import Card, OsuUser, UserCard


def _admin(request):
    user = request.osu_user
    if user is None:
        return None, _error("请先登录。", 401)
    if not user.is_admin:
        return None, _error("没有权限。", 403)
    return user, None


def _find_user(username: str):
    return OsuUser.objects.filter(username__iexact=username).first()


@require_POST
def grant_card(request):
    """把一张已有卡发放给指定用户。"""
    _, err = _admin(request)
    if err:
        return err
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    target = _find_user(str(data.get("username", "")).strip())
    if target is None:
        return _error("用户不存在（对方需要先登录过本站）。")
    card = Card.objects.filter(id=data.get("card_id")).first()
    if card is None:
        return _error("卡不存在。")
    UserCard.objects.create(user=target, card=card, source="admin")
    return JsonResponse({"ok": True, "detail": f"已把「{card.name}」发给 {target.username}。"})


@require_POST
def create_card(request):
    """新建一张卡；可进公共卡池，或直接发到指定账户（不进卡池）。"""
    admin, err = _admin(request)
    if err:
        return err
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    try:
        rarity = int(data.get("rarity"))
    except (TypeError, ValueError):
        rarity = 0
    if not name or len(name) > 64:
        return _error("请输入 1-64 字的卡名。")
    if len(description) > 200:
        return _error("描述最长 200 字。")
    if rarity not in (1, 2, 3, 4):
        return _error("稀有度无效。")
    to_pool = bool(data.get("to_pool"))
    target = None
    if not to_pool:
        target = _find_user(str(data.get("username", "")).strip())
        if target is None:
            return _error("用户不存在（对方需要先登录过本站）。")
    card = Card.objects.create(
        name=name,
        description=description,
        rarity=rarity,
        is_custom=not to_pool,
        created_by=None if to_pool else admin,
    )
    if to_pool:
        return JsonResponse({"ok": True, "detail": f"「{card.name}」已导入卡池。"})
    UserCard.objects.create(user=target, card=card, source="admin")
    return JsonResponse(
        {"ok": True, "detail": f"「{card.name}」已创建并发放给 {target.username}。"}
    )


@require_POST
def give_coins(request):
    """给指定用户发放货币。"""
    _, err = _admin(request)
    if err:
        return err
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    target = _find_user(str(data.get("username", "")).strip())
    if target is None:
        return _error("用户不存在（对方需要先登录过本站）。")
    try:
        amount = int(data.get("amount"))
    except (TypeError, ValueError):
        return _error("数量无效。")
    if amount <= 0 or amount > 1_000_000:
        return _error("数量需为 1-1000000。")
    with transaction.atomic():
        locked = OsuUser.objects.select_for_update().get(id=target.id)
        change_coins(locked, amount, "管理员发放")
    return JsonResponse(
        {"ok": True, "detail": f"已给 {locked.username} 发放 🪙 {amount}。"}
    )


@require_POST
def create_chart(request):
    """创建 Chart：名称 + 起止日期 + 图池 ID 列表。"""
    _, err = _admin(request)
    if err:
        return err
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    from datetime import datetime

    from .models import Chart, ChartPool, Mappool

    name = str(data.get("name", "")).strip()
    if not name or len(name) > 128:
        return _error("请输入 1-128 字的名称。")
    try:
        start = datetime.strptime(str(data.get("start_date", "")), "%Y-%m-%d").date()
        end = datetime.strptime(str(data.get("end_date", "")), "%Y-%m-%d").date()
    except ValueError:
        return _error("日期格式应为 YYYY-MM-DD。")
    if end < start:
        return _error("结束日期不能早于开始日期。")
    pool_ids = data.get("pool_ids", [])
    if not isinstance(pool_ids, list):
        return _error("图池列表格式无效。")
    pools = list(Mappool.objects.filter(id__in=pool_ids))
    if len(pools) != len(set(pool_ids)):
        return _error("部分图池不存在。")
    if not pools:
        return _error("至少选择一个图池。")
    with transaction.atomic():
        chart = Chart.objects.create(name=name, start_date=start, end_date=end)
        ChartPool.objects.bulk_create(
            ChartPool(chart=chart, mappool=pool, order=i)
            for i, pool in enumerate(pools)
        )
    return JsonResponse({"ok": True, "detail": f"Chart「{name}」已创建。", "id": chart.id})


@require_POST
def settle(request, chart_id: int):
    """结算 Chart：按分数排名发奖。还有成绩无分数时拒绝。"""
    _, err = _admin(request)
    if err:
        return err
    from .charts import settle_chart
    from .models import Chart

    chart = Chart.objects.filter(id=chart_id).first()
    if chart is None:
        return _error("Chart 不存在。", 404)
    try:
        n = settle_chart(chart)
    except ValueError as exc:
        return _error(str(exc))
    return JsonResponse({"ok": True, "detail": f"已结算，{n} 人获得排名奖励。"})
