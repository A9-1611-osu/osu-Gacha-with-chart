"""抽卡系统核心逻辑：稀有度、默认数据、抽卡、货币与任务。

卡面数据目前是占位的默认数据，后续会换成 osu! 玩家数据。
"""

import random
from datetime import date

from django.db import transaction

from .models import (
    Card,
    CardPack,
    CoinTransaction,
    PoolReview,
    TaskRecord,
    UserCard,
    UserPack,
)

RARITY_COLORS = {1: "#9a9ba6", 2: "#4285f4", 3: "#b243f2", 4: "#f2b243"}

CUSTOM_CARD_PRICE = 5000

DEFAULT_PACKS = [
    {
        "name": "基础卡包",
        "description": "最普通的卡包，聊胜于无。",
        "price": 100,
        "weights": {"1": 70, "2": 25, "3": 4.5, "4": 0.5},
    },
    {
        "name": "高级卡包",
        "description": "稀有卡出现率明显提升。",
        "price": 300,
        "weights": {"1": 40, "2": 40, "3": 17, "4": 3},
    },
    {
        "name": "豪华卡包",
        "description": "为追求 SSR 的你准备。",
        "price": 1000,
        "weights": {"1": 10, "2": 40, "3": 40, "4": 10},
    },
]

# 占位默认卡面，后续替换为 osu! 玩家卡
DEFAULT_CARDS = [
    ("新星·晨曦", "初出茅庐的打图人。", 1),
    ("新星·疾风", "初出茅庐的打图人。", 1),
    ("新星·流云", "初出茅庐的打图人。", 1),
    ("新星·微光", "初出茅庐的打图人。", 1),
    ("好手·连打", "逐渐找到节奏。", 2),
    ("好手·读谱", "逐渐找到节奏。", 2),
    ("好手·稳定", "逐渐找到节奏。", 2),
    ("好手·爆发", "逐渐找到节奏。", 2),
    ("达人·精准", "FC 信手拈来。", 3),
    ("达人·极限", "FC 信手拈来。", 3),
    ("达人·全场焦点", "FC 信手拈来。", 3),
    ("达人·不动如山", "FC 信手拈来。", 3),
    ("传说·榜上有名", "传说中的存在。", 4),
    ("传说·万众瞩目", "传说中的存在。", 4),
    ("传说·登峰造极", "传说中的存在。", 4),
    ("传说·四万分之一", "传说中的存在。", 4),
]


def ensure_default_gacha_data():
    """首次访问时初始化默认卡池与卡包（幂等）。"""
    if not Card.objects.filter(is_custom=False).exists():
        Card.objects.bulk_create(
            Card(name=name, description=desc, rarity=rarity)
            for name, desc, rarity in DEFAULT_CARDS
        )
    if not CardPack.objects.exists():
        for pack in DEFAULT_PACKS:
            CardPack.objects.get_or_create(
                name=pack["name"],
                defaults={
                    "description": pack["description"],
                    "price": pack["price"],
                    "weights": pack["weights"],
                },
            )


def draw_card(pack: CardPack) -> Card | None:
    """按卡包权重随机抽一张卡：先按权重定稀有度，再从该稀有度里等概率抽。"""
    weights = {int(k): v for k, v in pack.weights.items()}
    available = {
        rarity: weight
        for rarity, weight in weights.items()
        if Card.objects.filter(rarity=rarity, is_custom=False).exists()
    }
    if not available:
        return None
    rarity = random.choices(
        list(available.keys()), weights=list(available.values())
    )[0]
    cards = list(Card.objects.filter(rarity=rarity, is_custom=False))
    return random.choice(cards)


def change_coins(user, amount: int, reason: str):
    """增减货币并记录流水（需在事务内调用）。"""
    if amount < 0 and user.coins < -amount:
        raise ValueError("货币不足。")
    user.coins += amount
    user.save(update_fields=["coins"])
    CoinTransaction.objects.create(user=user, amount=amount, reason=reason)


def open_pack(user_pack: UserPack) -> Card:
    """打开一个卡包：抽一张卡放入收藏，消耗卡包。"""
    with transaction.atomic():
        locked = UserPack.objects.select_for_update().get(id=user_pack.id)
        card = draw_card(locked.pack)
        if card is None:
            raise ValueError("卡池为空，无法抽卡。")
        UserCard.objects.create(
            user=locked.user, card=card, source="pack"
        )
        locked.delete()
        return card


# ---- 任务 ----
# check 为 None 表示无需校验（如每日签到）；否则为 user -> bool。


def _has_pool(user):
    return user.submitted_mappools.exists()


def _has_review(user):
    return PoolReview.objects.filter(user=user).exists()


def _has_favorite(user):
    return user.mappool_favorite_connections.exists()


def _has_recommend(user):
    return user.mappool_recommend_connections.exists()


TASKS = [
    {
        "key": "daily",
        "name": "每日签到",
        "description": "每天可领一次。",
        "reward": 50,
        "daily": True,
        "check": None,
    },
    {
        "key": "first_pool",
        "name": "上传图池",
        "description": "上传你的第一个图池。",
        "reward": 200,
        "daily": False,
        "check": _has_pool,
    },
    {
        "key": "first_review",
        "name": "发表评价",
        "description": "对任意图池的谱面发表一条评价。",
        "reward": 100,
        "daily": False,
        "check": _has_review,
    },
    {
        "key": "first_favorite",
        "name": "收藏图池",
        "description": "收藏任意一个图池。",
        "reward": 50,
        "daily": False,
        "check": _has_favorite,
    },
    {
        "key": "first_recommend",
        "name": "推荐图池",
        "description": "推荐任意一个图池。",
        "reward": 80,
        "daily": False,
        "check": _has_recommend,
    },
]


def task_status(user):
    """返回每个任务的状态：claimed / available / unavailable。"""
    today = date.today()
    records = set(
        TaskRecord.objects.filter(
            user=user, claimed_on__in=[today, date.min]
        ).values_list("task_key", "claimed_on")
    )
    once_done = set(
        TaskRecord.objects.filter(user=user, claimed_on=date.min).values_list(
            "task_key", flat=True
        )
    )
    result = []
    for task in TASKS:
        if task["daily"]:
            claimed = (task["key"], today) in records
        else:
            claimed = task["key"] in once_done
        available = not claimed and (task["check"] is None or task["check"](user))
        result.append(
            {**{k: v for k, v in task.items() if k != "check"}, "claimed": claimed, "available": available}
        )
    return result


def claim_task(user, key: str):
    """领取任务奖励；返回 (reward, error)。"""
    task = next((t for t in TASKS if t["key"] == key), None)
    if task is None:
        return None, "任务不存在。"
    today = date.today()
    claimed_on = today if task["daily"] else date.min
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        if TaskRecord.objects.filter(
            user=locked, task_key=key, claimed_on=claimed_on
        ).exists():
            return None, "这个任务已经领取过了。"
        if task["check"] is not None and not task["check"](locked):
            return None, "还没有完成这个任务。"
        TaskRecord.objects.create(user=locked, task_key=key, claimed_on=claimed_on)
        change_coins(locked, task["reward"], f"任务：{task['name']}")
        return task["reward"], None
