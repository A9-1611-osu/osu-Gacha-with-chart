"""抽卡系统核心逻辑：稀有度、默认数据、抽卡（含保底）、货币与任务。

卡面数据目前是占位的默认数据，后续会换成 osu! 玩家数据。

卡池规则（2026-12 重新设计）：
- 普通卡包 10 币 = 1 抽；十连保底一张 R 及以上
- SR 概率约 1/50，且 50 抽内保底（出 SR/SSR 重置计数）
- SSR 概率约 1/150，无保底
- UR 仅定制卡，不进卡池；定制价 = 150 抽对应货币（1500 币）
"""

import random
from datetime import datetime, timedelta

from django.db import transaction

from .models import (
    Card,
    CardPack,
    CoinTransaction,
    PoolReview,
    TaskRecord,
    TthRecord,
    UserCard,
    UserPack,
)

RARITY_COLORS = {
    1: "#9a9ba6",
    2: "#4285f4",
    3: "#b243f2",
    4: "#f2b243",
    5: "#ff4757",
}

CUSTOM_CARD_PRICE = 1500  # 150 抽对应货币
SR_PITY = 50  # SR 保底抽数

DEFAULT_PACKS = [
    {
        "name": "普通卡包",
        "description": "标准卡包，10 币一抽。十连保底 R。",
        "price": 10,
        "weights": {"1": 77.0, "2": 20.33, "3": 2.0, "4": 0.67},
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


# ---- 抽卡 ----


def _available_weights(pack: CardPack) -> dict[int, float]:
    """卡包权重中过滤掉卡池里没有卡的稀有度。"""
    return {
        int(r): w
        for r, w in pack.weights.items()
        if Card.objects.filter(rarity=int(r), is_custom=False).exists()
    }


def _pick_rarity(weights: dict[int, float], min_rarity: int = 1) -> int | None:
    pool = {r: w for r, w in weights.items() if r >= min_rarity}
    if not pool:
        return None
    return random.choices(list(pool.keys()), weights=list(pool.values()))[0]


def _random_card(rarity: int) -> Card | None:
    cards = list(Card.objects.filter(rarity=rarity, is_custom=False))
    return random.choice(cards) if cards else None


def _draw_one(user, weights: dict[int, float]) -> Card | None:
    """单抽：50 抽 SR 保底（抽到 SR/SSR 即重置计数）。"""
    if not weights:
        return None
    if user.pulls_since_sr + 1 >= SR_PITY and 3 in weights:
        rarity = 3
    else:
        rarity = _pick_rarity(weights)
        if rarity is None:
            return None
    user.pulls_since_sr = 0 if rarity >= 3 else user.pulls_since_sr + 1
    return _random_card(rarity)


def _draw_many(user, pack: CardPack, count: int) -> list[Card]:
    """连抽 count 次（调用方需在事务内并持有 user 行锁）：
    逐抽走 SR 保底；十连时若无 R 及以上，最后一抽强制升为 R+。"""
    weights = _available_weights(pack)
    cards = []
    for _ in range(count):
        card = _draw_one(user, weights)
        if card is None:
            raise ValueError("卡池为空，无法抽卡。")
        cards.append(card)
    if count == 10 and all(c.rarity == 1 for c in cards):
        rarity = _pick_rarity(weights, min_rarity=2)
        replacement = _random_card(rarity) if rarity else None
        if replacement is not None:
            cards[-1] = replacement  # 保底替换不影响 SR 计数
    for card in cards:
        UserCard.objects.create(user=user, card=card, source="pack")
    user.save(update_fields=["pulls_since_sr"])
    return cards


def open_packs(user, pack: CardPack, count: int) -> list[Card]:
    """从背包消耗 count 个卡包并连开。"""
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        packs = list(
            UserPack.objects.select_for_update().filter(user=locked, pack=pack)[:count]
        )
        if len(packs) < count:
            raise ValueError("卡包数量不足。")
        cards = _draw_many(locked, pack, count)
        UserPack.objects.filter(id__in=[p.id for p in packs]).delete()
        return cards


def buy_and_open(user, pack: CardPack, count: int) -> list[Card]:
    """购买卡包并立即打开（不经过背包）。"""
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        change_coins(locked, -pack.price * count, f"购买并打开：{pack.name}×{count}")
        return _draw_many(locked, pack, count)


def change_coins(user, amount: int, reason: str):
    """增减货币并记录流水（需在事务内调用）。"""
    if amount < 0 and user.coins < -amount:
        raise ValueError("货币不足。")
    user.coins += amount
    user.save(update_fields=["coins"])
    CoinTransaction.objects.create(user=user, amount=amount, reason=reason)


# ---- TTH 活跃追踪 ----
# 活动日按 UTC+8 凌晨 5 点划分；周为周一 05:00 起算。

TTH_DAILY_TARGET = 20000
TTH_DAILY_REWARD = 10  # 1 抽
TTH_DAILY_WEEKLY_LIMIT = 2  # 每日任务每周最多领取次数
TTH_WEEKLY_TARGET = 300000
TTH_WEEKLY_REWARD = 40  # 4 抽


def activity_date(now: datetime | None = None):
    now = now or datetime.now()
    return (now - timedelta(hours=5)).date()


def week_start(day):
    return day - timedelta(days=day.weekday())


def daily_growth(user, day=None) -> int:
    """当日 TTH 增长：今日 05:00 快照减去此前最近一次快照。"""
    day = day or activity_date()
    today = user.tth_records.filter(recorded_on=day).first()
    if today is None:
        return 0
    base = (
        user.tth_records.filter(recorded_on__lt=day)
        .order_by("-recorded_on")
        .first()
    )
    return max(0, today.total_hits - (base.total_hits if base else today.total_hits))


def weekly_growth(user, day=None) -> int:
    """本周 TTH 增长：最新快照减去周一 05:00（或之前最近一次）快照。"""
    ws = week_start(day or activity_date())
    latest = user.tth_records.order_by("-recorded_on").first()
    if latest is None or latest.recorded_on < ws:
        return 0
    base = (
        user.tth_records.filter(recorded_on__lte=ws).order_by("-recorded_on").first()
        or user.tth_records.order_by("recorded_on").first()
    )
    return max(0, latest.total_hits - base.total_hits)


def record_tth(user, total_hits: int, day=None) -> bool:
    """写入用户某活动日的 TTH 快照；已存在则跳过。返回是否新建。"""
    day = day or activity_date()
    _, created = TthRecord.objects.get_or_create(
        user=user, recorded_on=day, defaults={"total_hits": total_hits}
    )
    return created


# ---- 任务 ----
# kind: daily（每日，按活动日）/ weekly（每周，按周一分界线）/ once（一次性）
# check 仅 once 任务使用，为 user -> bool。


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
        "key": "daily_tth",
        "name": "每日活跃",
        "description": f"当日 TTH 增长 ≥ {TTH_DAILY_TARGET:,}。每周最多领取 {TTH_DAILY_WEEKLY_LIMIT} 次，每日 05:00 刷新。",
        "reward": TTH_DAILY_REWARD,
        "kind": "daily",
        "check": None,
    },
    {
        "key": "weekly_tth",
        "name": "每周活跃",
        "description": f"本周 TTH 总增长 ≥ {TTH_WEEKLY_TARGET:,}。每周一 05:00 刷新。",
        "reward": TTH_WEEKLY_REWARD,
        "kind": "weekly",
        "check": None,
    },
    {
        "key": "first_pool",
        "name": "上传图池",
        "description": "上传你的第一个图池。",
        "reward": 10,
        "kind": "once",
        "check": _has_pool,
    },
    {
        "key": "first_review",
        "name": "发表评价",
        "description": "对任意图池的谱面发表一条评价。",
        "reward": 30,
        "kind": "once",
        "check": _has_review,
    },
    {
        "key": "first_favorite",
        "name": "收藏图池",
        "description": "收藏任意一个图池。",
        "reward": 5,
        "kind": "once",
        "check": _has_favorite,
    },
    {
        "key": "first_recommend",
        "name": "推荐图池",
        "description": "推荐任意一个图池。",
        "reward": 5,
        "kind": "once",
        "check": _has_recommend,
    },
]

def _weekly_daily_claims(user, ws) -> int:
    return TaskRecord.objects.filter(
        user=user, task_key="daily_tth", claimed_on__gte=ws
    ).count()


def task_status(user):
    """返回每个任务的状态：claimed / available / progress 等展示信息。"""
    today = activity_date()
    ws = week_start(today)
    once_done = set(
        TaskRecord.objects.filter(user=user, claimed_on=datetime.min.date())
        .values_list("task_key", flat=True)
    )
    claimed_keys = set(
        TaskRecord.objects.filter(
            user=user, claimed_on__in=[today, ws]
        ).values_list("task_key", flat=True)
    )
    d_growth = daily_growth(user, today)
    w_growth = weekly_growth(user, today)
    daily_claims = _weekly_daily_claims(user, ws)

    result = []
    for task in TASKS:
        item = {k: v for k, v in task.items() if k != "check"}
        item["progress"] = None
        if task["kind"] == "daily":
            item["claimed"] = task["key"] in claimed_keys
            item["progress"] = f"{d_growth:,} / {TTH_DAILY_TARGET:,}"
            item["progress_pct"] = min(100, round(d_growth / TTH_DAILY_TARGET * 100))
            item["limit"] = f"本周已领 {daily_claims}/{TTH_DAILY_WEEKLY_LIMIT} 次"
            item["available"] = (
                not item["claimed"]
                and d_growth >= TTH_DAILY_TARGET
                and daily_claims < TTH_DAILY_WEEKLY_LIMIT
            )
        elif task["kind"] == "weekly":
            item["claimed"] = task["key"] in claimed_keys
            item["progress"] = f"{w_growth:,} / {TTH_WEEKLY_TARGET:,}"
            item["progress_pct"] = min(100, round(w_growth / TTH_WEEKLY_TARGET * 100))
            item["available"] = not item["claimed"] and w_growth >= TTH_WEEKLY_TARGET
        else:
            item["claimed"] = task["key"] in once_done
            item["available"] = not item["claimed"] and (
                task["check"] is None or task["check"](user)
            )
        result.append(item)
    return result


def claim_task(user, key: str):
    """领取任务奖励；返回 (reward, error)。"""
    task = next((t for t in TASKS if t["key"] == key), None)
    if task is None:
        return None, "任务不存在。"
    today = activity_date()
    ws = week_start(today)
    if task["kind"] == "daily":
        claimed_on = today
    elif task["kind"] == "weekly":
        claimed_on = ws
    else:
        claimed_on = datetime.min.date()
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        if TaskRecord.objects.filter(
            user=locked, task_key=key, claimed_on=claimed_on
        ).exists():
            return None, "这个任务已经领取过了。"
        if task["kind"] == "daily":
            if _weekly_daily_claims(locked, ws) >= TTH_DAILY_WEEKLY_LIMIT:
                return None, "本周领取次数已用完。"
            if daily_growth(locked, today) < TTH_DAILY_TARGET:
                return None, "今日 TTH 增长还不够。"
        elif task["kind"] == "weekly":
            if weekly_growth(locked, today) < TTH_WEEKLY_TARGET:
                return None, "本周 TTH 增长还不够。"
        elif task["check"] is not None and not task["check"](locked):
            return None, "还没有完成这个任务。"
        TaskRecord.objects.create(user=locked, task_key=key, claimed_on=claimed_on)
        change_coins(locked, task["reward"], f"任务：{task['name']}")
        return task["reward"], None
