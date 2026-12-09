"""抽卡/商城/任务相关 JSON API。"""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .gacha import CUSTOM_CARD_PRICE, change_coins, claim_task, open_pack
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
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    pack = CardPack.objects.filter(id=data.get("pack_id")).first()
    if pack is None:
        return _error("卡包不存在。", 404)
    with transaction.atomic():
        locked = OsuUser.objects.select_for_update().get(id=user.id)
        try:
            change_coins(locked, -pack.price, f"购买卡包：{pack.name}")
        except ValueError:
            return _error("货币不足，去任务页赚一点吧。")
        UserPack.objects.create(user=locked, pack=pack)
        coins = locked.coins
    return JsonResponse({"ok": True, "coins": coins, "pack": pack.name})


@require_POST
def open_user_pack(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    user_pack = UserPack.objects.filter(id=data.get("user_pack_id"), user=user).first()
    if user_pack is None:
        return _error("卡包不存在。", 404)
    try:
        card = open_pack(user_pack)
    except ValueError as exc:
        return _error(str(exc))
    return JsonResponse(
        {
            "ok": True,
            "card": {
                "name": card.name,
                "description": card.description,
                "rarity": card.rarity,
            },
            "remaining": UserPack.objects.filter(user=user).count(),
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
            rarity=4,
            is_custom=True,
            created_by=locked,
        )
        UserCard.objects.create(user=locked, card=card, source="custom")
        coins = locked.coins
    return JsonResponse({"ok": True, "coins": coins, "card": card.name})
