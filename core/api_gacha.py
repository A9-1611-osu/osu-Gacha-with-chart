"""抽卡/商城/任务相关 JSON API。"""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .gacha import CUSTOM_CARD_PRICE, buy_and_open, change_coins, claim_task, open_packs
from .models import Card, CardPack, OsuUser, UserCard, UserPack


def _error(message: str, status: int = 400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _json_body(request):
    import json

    try:
        return json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


@require_POST
def buy_pack(request):
    """购买卡包并立即打开，返回抽到的卡。"""
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    pack = CardPack.objects.filter(id=data.get("pack_id")).first()
    if pack is None:
        return _error("卡包不存在。", 404)
    count = data.get("count", 1)
    if count not in (1, 10):
        return _error("购买数量只能为 1 或 10。")
    try:
        cards = buy_and_open(user, pack, count)
    except ValueError as exc:
        return _error(str(exc))
    user.refresh_from_db(fields=["coins", "pulls_since_sr"])
    return JsonResponse(
        {
            "ok": True,
            "coins": user.coins,
            "cards": [
                {"name": c.name, "description": c.description, "rarity": c.rarity, "avatar_url": c.avatar_url}
                for c in cards
            ],
            "pulls_since_sr": user.pulls_since_sr,
        }
    )


@require_POST
def open_user_pack(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    pack = CardPack.objects.filter(id=data.get("pack_id")).first()
    if pack is None:
        return _error("卡包不存在。", 404)
    count = data.get("count", 1)
    if count not in (1, 10):
        return _error("开箱数量只能为 1 或 10。")
    try:
        cards = open_packs(user, pack, count)
    except ValueError as exc:
        return _error(str(exc))
    user.refresh_from_db(fields=["pulls_since_sr"])
    return JsonResponse(
        {
            "ok": True,
            "cards": [
                {"name": c.name, "description": c.description, "rarity": c.rarity, "avatar_url": c.avatar_url}
                for c in cards
            ],
            "remaining": UserPack.objects.filter(user=user, pack=pack).count(),
            "pulls_since_sr": user.pulls_since_sr,
        }
    )


@require_POST
def claim(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    reward, error = claim_task(user, str(data.get("task_key", "")))
    if error:
        return _error(error)
    user.refresh_from_db(fields=["coins"])
    return JsonResponse({"ok": True, "reward": reward, "coins": user.coins})


@require_POST
def custom_card(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    if not name or len(name) > 64:
        return _error("请输入 1-64 字的卡名。")
    if len(description) > 200:
        return _error("描述最长 200 字。")
    with transaction.atomic():
        locked = OsuUser.objects.select_for_update().get(id=user.id)
        try:
            change_coins(locked, -CUSTOM_CARD_PRICE, f"定制卡：{name}")
        except ValueError:
            return _error(f"货币不足，定制卡需要 {CUSTOM_CARD_PRICE} 货币。")
        card = Card.objects.create(
            name=name,
            description=description,
            rarity=5,
            is_custom=True,
            created_by=locked,
        )
        UserCard.objects.create(user=locked, card=card, source="custom")
        coins = locked.coins
    return JsonResponse({"ok": True, "coins": coins, "card": card.name})
