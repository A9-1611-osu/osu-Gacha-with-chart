"""抽卡系统核心逻辑：稀有度、默认数据、抽卡（含保底）、货币与任务。

卡面数据目前是占位的默认数据，后续会换成 osu! 玩家数据。

卡池规则（2026-12 重新设计）：
- 普通卡包 10 币 = 1 包 = 5 张卡；每包保底一张 R 及以上
- SR 概率约 1/50，且 50 抽内保底（出 SR/SSR 重置计数）
- SSR 概率约 1/150，无保底
- 重复角色按稀有度折算 20% 价值的卡币（N 2 / R 8 / SR 32 / SSR 120）
- UR 仅定制卡，不进卡池；定制价 = 150 抽对应货币（1500 币）
"""

import random
from datetime import datetime, timedelta

from django.db import transaction

from .models import (
    Card,
    CardCoinTransaction,
    CardPack,
    CoinTransaction,
    Mappool,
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
PACK_SIZE = 5  # 每包卡数
CARD_VALUES = {1: 10, 2: 40, 3: 160, 4: 600}  # 各稀有度卡面价值
DUST_RATE = 0.2  # 重复卡折算比例

DEFAULT_PACKS = [
    {
        "name": "普通卡包",
        "description": "标准卡包，10 币一包 5 张，每包保底 R。重复角色折算 20% 价值卡币。",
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


def change_card_coins(user, amount: int, reason: str):
    """增减卡币并记录流水（需在事务内并持有 user 行锁）。"""
    if amount < 0 and user.card_coins < -amount:
        raise ValueError("卡币不足。")
    user.card_coins += amount
    user.save(update_fields=["card_coins"])
    CardCoinTransaction.objects.create(user=user, amount=amount, reason=reason)


def dust_value(card: Card) -> int:
    return int(CARD_VALUES.get(card.rarity, 0) * DUST_RATE)


def _draw_many(user, pack: CardPack, packs: int) -> list[dict]:
    """连开 packs 包（每包 PACK_SIZE 张，调用方需在事务内并持有 user 行锁）：
    逐抽走 SR 保底；每包若无 R 及以上，最后一张强制升为 R+。
    重复角色不重复入库，按稀有度折算 DUST_RATE 价值的卡币。
    返回 [{"card": card, "converted": bool, "gain": int}, ...]。"""
    weights = _available_weights(pack)
    owned = set(user.cards.values_list("card_id", flat=True))
    results = []
    for _ in range(packs):
        cards = []
        for _ in range(PACK_SIZE):
            card = _draw_one(user, weights)
            if card is None:
                raise ValueError("卡池为空，无法抽卡。")
            cards.append(card)
        if all(c.rarity == 1 for c in cards):
            rarity = _pick_rarity(weights, min_rarity=2)
            replacement = _random_card(rarity) if rarity else None
            if replacement is not None:
                cards[-1] = replacement  # 保底替换不影响 SR 计数
        for card in cards:
            if card.id in owned:
                gain = dust_value(card)
                if gain:
                    change_card_coins(
                        user, gain, f"重复角色折算：{card.name}"
                    )
                results.append({"card": card, "converted": True, "gain": gain})
            else:
                UserCard.objects.create(user=user, card=card, source="pack")
                owned.add(card.id)
                results.append({"card": card, "converted": False, "gain": 0})
    user.save(update_fields=["pulls_since_sr"])
    return results


def open_packs(user, pack: CardPack, count: int) -> list[dict]:
    """从背包消耗 count 个卡包并连开。"""
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        packs = list(
            UserPack.objects.select_for_update().filter(user=locked, pack=pack)[:count]
        )
        if len(packs) < count:
            raise ValueError("卡包数量不足。")
        results = _draw_many(locked, pack, count)
        UserPack.objects.filter(id__in=[p.id for p in packs]).delete()
        return results


def buy_and_open(user, pack: CardPack, count: int) -> list[dict]:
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
# kind: daily（每日，按活动日）/ weekly（每周，按周一分界线刷新）
# 每周任务可配 limit 多次领取；领取唯一性由 claim_task 在行锁内检查保证。

WEEK_REVIEW_LIMIT = 3  # 完整评价任务每周最多领取次数


def _week_start_dt(day=None) -> datetime:
    """本周分界线：周一 05:00（naive，与 USE_TZ=False 的模型时间一致）。"""
    ws = week_start(day or activity_date())
    return datetime.combine(ws, datetime.min.time()) + timedelta(hours=5)


def _pool_uploaded_this_week(user) -> bool:
    return user.submitted_mappools.filter(created_at__gte=_week_start_dt()).exists()


def _weekly_full_reviews(user) -> int:
    """本周完成「完整评价」的图池数：图池当前所有槽位都有该用户评价，
    且最后一个槽位的首次评价时间在本周内。"""
    from collections import defaultdict

    first_seen: dict[int, dict[str, datetime]] = defaultdict(dict)
    for r in (
        PoolReview.objects.filter(user=user)
        .order_by("created_at")
        .values("mappool_id", "slot", "created_at")
    ):
        first_seen[r["mappool_id"]].setdefault(r["slot"], r["created_at"])
    if not first_seen:
        return 0
    ws_dt = _week_start_dt()
    count = 0
    for pool_id, slots in first_seen.items():
        try:
            pool = Mappool.objects.get(id=pool_id)
        except Mappool.DoesNotExist:
            continue
        pool_slots = set(pool.beatmaps.values_list("slot", flat=True))
        if not pool_slots or not pool_slots.issubset(slots):
            continue
        completed_at = max(slots[s] for s in pool_slots)
        if completed_at >= ws_dt:
            count += 1
    return count


TASKS = [
    {
        "key": "daily_tth",
        "name": "每日活跃",
        "description": f"当日 TTH 增长 ≥ {TTH_DAILY_TARGET:,}。每周最多领取 {TTH_DAILY_WEEKLY_LIMIT} 次，每日 05:00 刷新。",
        "reward": TTH_DAILY_REWARD,
        "kind": "daily",
    },
    {
        "key": "weekly_tth",
        "name": "每周活跃",
        "description": f"本周 TTH 总增长 ≥ {TTH_WEEKLY_TARGET:,}。每周一 05:00 刷新。",
        "reward": TTH_WEEKLY_REWARD,
        "kind": "weekly",
    },
    {
        "key": "weekly_pool",
        "name": "上传图池",
        "description": "本周上传一个图池。每周一 05:00 刷新。",
        "reward": 10,
        "kind": "weekly",
    },
    {
        "key": "weekly_review",
        "name": "完整评价图池",
        "description": f"完整评价一个图池（评价其所有谱面）。每周最多领取 {WEEK_REVIEW_LIMIT} 次，每周一 05:00 刷新。",
        "reward": 10,
        "kind": "weekly",
    },
]

def _weekly_daily_claims(user, ws) -> int:
    return TaskRecord.objects.filter(
        user=user, task_key="daily_tth", claimed_on__gte=ws
    ).count()


def _weekly_claims(user, key: str, ws) -> int:
    return TaskRecord.objects.filter(user=user, task_key=key, claimed_on=ws).count()


def task_status(user):
    """返回每个任务的状态：claimed / available / progress 等展示信息。"""
    today = activity_date()
    ws = week_start(today)
    claimed_today = set(
        TaskRecord.objects.filter(user=user, claimed_on=today).values_list(
            "task_key", flat=True
        )
    )
    d_growth = daily_growth(user, today)
    w_growth = weekly_growth(user, today)
    daily_claims = _weekly_daily_claims(user, ws)
    weekly_claims = {
        key: _weekly_claims(user, key, ws)
        for key in ("weekly_tth", "weekly_pool", "weekly_review")
    }
    full_reviews = None  # 需要时再算（查询较重）

    result = []
    for task in TASKS:
        item = dict(task)
        item["progress"] = None
        if task["kind"] == "daily":
            item["claimed"] = task["key"] in claimed_today
            item["progress"] = f"{d_growth:,} / {TTH_DAILY_TARGET:,}"
            item["progress_pct"] = min(100, round(d_growth / TTH_DAILY_TARGET * 100))
            item["limit"] = f"本周已领 {daily_claims}/{TTH_DAILY_WEEKLY_LIMIT} 次"
            item["available"] = (
                not item["claimed"]
                and d_growth >= TTH_DAILY_TARGET
                and daily_claims < TTH_DAILY_WEEKLY_LIMIT
            )
        elif task["key"] == "weekly_tth":
            item["claimed"] = weekly_claims["weekly_tth"] >= 1
            item["progress"] = f"{w_growth:,} / {TTH_WEEKLY_TARGET:,}"
            item["progress_pct"] = min(100, round(w_growth / TTH_WEEKLY_TARGET * 100))
            item["available"] = not item["claimed"] and w_growth >= TTH_WEEKLY_TARGET
        elif task["key"] == "weekly_pool":
            item["claimed"] = weekly_claims["weekly_pool"] >= 1
            item["available"] = not item["claimed"] and _pool_uploaded_this_week(user)
        elif task["key"] == "weekly_review":
            if full_reviews is None:
                full_reviews = _weekly_full_reviews(user)
            claims = weekly_claims["weekly_review"]
            item["claimed"] = False
            item["limit"] = f"本周已领 {claims}/{WEEK_REVIEW_LIMIT} 次"
            item["progress"] = f"本周完成 {full_reviews} 个图池的完整评价"
            item["available"] = claims < WEEK_REVIEW_LIMIT and full_reviews > claims
        result.append(item)
    return result


def claim_task(user, key: str):
    """领取任务奖励；返回 (reward, error)。"""
    task = next((t for t in TASKS if t["key"] == key), None)
    if task is None:
        return None, "任务不存在。"
    today = activity_date()
    ws = week_start(today)
    claimed_on = today if task["kind"] == "daily" else ws
    with transaction.atomic():
        locked = type(user).objects.select_for_update().get(id=user.id)
        if task["kind"] == "daily":
            if TaskRecord.objects.filter(
                user=locked, task_key=key, claimed_on=today
            ).exists():
                return None, "这个任务已经领取过了。"
            if _weekly_daily_claims(locked, ws) >= TTH_DAILY_WEEKLY_LIMIT:
                return None, "本周领取次数已用完。"
            if daily_growth(locked, today) < TTH_DAILY_TARGET:
                return None, "今日 TTH 增长还不够。"
        elif key == "weekly_tth":
            if _weekly_claims(locked, key, ws) >= 1:
                return None, "这个任务已经领取过了。"
            if weekly_growth(locked, today) < TTH_WEEKLY_TARGET:
                return None, "本周 TTH 增长还不够。"
        elif key == "weekly_pool":
            if _weekly_claims(locked, key, ws) >= 1:
                return None, "这个任务已经领取过了。"
            if not _pool_uploaded_this_week(locked):
                return None, "本周还没有上传图池。"
        elif key == "weekly_review":
            claims = _weekly_claims(locked, key, ws)
            if claims >= WEEK_REVIEW_LIMIT:
                return None, "本周领取次数已用完。"
            if _weekly_full_reviews(locked) <= claims:
                return None, "本周还没有新的完整评价。"
        TaskRecord.objects.create(user=locked, task_key=key, claimed_on=claimed_on)
        change_coins(locked, task["reward"], f"任务：{task['name']}")
        return task["reward"], None
