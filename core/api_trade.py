"""交易相关 JSON API：发起、接受、拒绝、取消。"""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .api_gacha import _error, _json_body
from .gacha import change_coins
from .models import OsuUser, TradeCard, TradeOffer, UserCard


def _coins(value) -> int | None:
    try:
        coins = int(value)
    except (TypeError, ValueError):
        return None
    if coins < 0 or coins > 1_000_000:
        return None
    return coins


def _card_ids(value) -> list[int] | None:
    if not isinstance(value, list):
        return None
    ids = []
    for v in value:
        try:
            ids.append(int(v))
        except (TypeError, ValueError):
            return None
    return list(dict.fromkeys(ids))  # 去重保序


@require_POST
def create_trade(request):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    target = OsuUser.objects.filter(id=data.get("to_user_id")).first()
    if target is None or target.id == user.id:
        return _error("交易对象不存在。")
    offer_coins = _coins(data.get("offer_coins", 0))
    request_coins = _coins(data.get("request_coins", 0))
    offer_ids = _card_ids(data.get("offer_card_ids", []))
    request_ids = _card_ids(data.get("request_card_ids", []))
    if None in (offer_coins, request_coins, offer_ids, request_ids):
        return _error("请求格式无效。")
    if not (offer_coins or request_coins or offer_ids or request_ids):
        return _error("交易内容为空。")
    if offer_coins > user.coins:
        return _error("你的货币不足。")
    offer_cards = list(UserCard.objects.filter(id__in=offer_ids, user=user))
    if len(offer_cards) != len(offer_ids):
        return _error("只能付出自己拥有的卡。")
    request_cards = list(UserCard.objects.filter(id__in=request_ids, user=target))
    if len(request_cards) != len(request_ids):
        return _error("只能索要对方拥有的卡。")
    with transaction.atomic():
        trade = TradeOffer.objects.create(
            from_user=user,
            to_user=target,
            offer_coins=offer_coins,
            request_coins=request_coins,
        )
        TradeCard.objects.bulk_create(
            [TradeCard(trade=trade, user_card=uc, side="offer") for uc in offer_cards]
            + [
                TradeCard(trade=trade, user_card=uc, side="request")
                for uc in request_cards
            ]
        )
    return JsonResponse({"ok": True, "detail": f"交易请求已发送给 {target.username}。"})


def _pending_trade(request, trade_id: int):
    user = request.osu_user
    if user is None:
        return None, _error("请先登录。", 401)
    trade = TradeOffer.objects.filter(id=trade_id, status="pending").first()
    if trade is None:
        return None, _error("交易不存在或已处理。", 404)
    return trade, None


@require_POST
def accept_trade(request, trade_id: int):
    trade, err = _pending_trade(request, trade_id)
    if err:
        return err
    user = request.osu_user
    if trade.to_user_id != user.id:
        return _error("只有接收方可以接受交易。", 403)
    with transaction.atomic():
        trade = TradeOffer.objects.select_for_update().get(id=trade.id)
        if trade.status != "pending":
            return _error("交易已被处理。")
        offer_cards = list(
            UserCard.objects.select_for_update().filter(
                id__in=trade.trade_cards.filter(side="offer").values("user_card_id")
            )
        )
        request_cards = list(
            UserCard.objects.select_for_update().filter(
                id__in=trade.trade_cards.filter(side="request").values("user_card_id")
            )
        )
        if any(uc.user_id != trade.from_user_id for uc in offer_cards):
            return _error("对方已不再拥有其中一张卡，交易失效。")
        if any(uc.user_id != trade.to_user_id for uc in request_cards):
            return _error("你已不再拥有其中一张卡，交易失效。")
        from_user = OsuUser.objects.select_for_update().get(id=trade.from_user_id)
        to_user = OsuUser.objects.select_for_update().get(id=trade.to_user_id)
        if trade.offer_coins > from_user.coins:
            return _error("对方货币不足，交易失效。")
        if trade.request_coins > to_user.coins:
            return _error("你的货币不足，交易失效。")
        for uc in offer_cards:
            uc.user = to_user
            uc.save(update_fields=["user"])
        for uc in request_cards:
            uc.user = from_user
            uc.save(update_fields=["user"])
        if trade.offer_coins:
            change_coins(from_user, -trade.offer_coins, f"交易 #{trade.id} 付出")
            change_coins(to_user, trade.offer_coins, f"交易 #{trade.id} 收入")
        if trade.request_coins:
            change_coins(to_user, -trade.request_coins, f"交易 #{trade.id} 付出")
            change_coins(from_user, trade.request_coins, f"交易 #{trade.id} 收入")
        trade.status = "accepted"
        trade.save(update_fields=["status", "updated_at"])
        # 涉及已转手卡片的其他待处理交易自动取消
        moved_ids = [uc.id for uc in offer_cards + request_cards]
        if moved_ids:
            stale = TradeOffer.objects.filter(
                status="pending", trade_cards__user_card_id__in=moved_ids
            ).exclude(id=trade.id)
            stale.update(status="cancelled")
    return JsonResponse({"ok": True, "detail": "交易完成。"})


@require_POST
def decline_trade(request, trade_id: int):
    trade, err = _pending_trade(request, trade_id)
    if err:
        return err
    if trade.to_user_id != request.osu_user.id:
        return _error("只有接收方可以拒绝交易。", 403)
    trade.status = "declined"
    trade.save(update_fields=["status", "updated_at"])
    return JsonResponse({"ok": True, "detail": "已拒绝。"})


@require_POST
def cancel_trade(request, trade_id: int):
    trade, err = _pending_trade(request, trade_id)
    if err:
        return err
    if trade.from_user_id != request.osu_user.id:
        return _error("只有发起方可以取消交易。", 403)
    trade.status = "cancelled"
    trade.save(update_fields=["status", "updated_at"])
    return JsonResponse({"ok": True, "detail": "已取消。"})
