"""玩家卡稀有度评分。

总分 = 0.6 × 知名度 + 0.4 × (实力 + 作图)
- 知名度 F = 10.46 × ln(关注者 + 1)
- 实力   S = 40.3 × ln(113) / ln(全球排名 + 1)，无排名记 0
- 作图   M = 8.4 × ln(作图订阅 + 1) + 6.2 × ln(Ranked 谱面数 + 1)

稀有度按卡池内总分百分位划分（仅统计已拉取完整资料的玩家卡）：
SSR 前 0.67%，SR 至 2.67%，R 至 23%，其余 N。
"""

import math

from .models import Card

SSR_PCT = 0.67
SR_PCT = 2.67
R_PCT = 23.0


def fame_score(followers: int) -> float:
    return 10.46 * math.log(followers + 1)


def skill_score(global_rank) -> float:
    if not global_rank:
        return 0.0
    return 40.3 * math.log(113) / math.log(global_rank + 1)


def mapping_score(mapping_followers: int, ranked_mapsets: int) -> float:
    return 8.4 * math.log(mapping_followers + 1) + 6.2 * math.log(ranked_mapsets + 1)


def total_score(followers, global_rank, mapping_followers, ranked_mapsets) -> float:
    return 0.6 * fame_score(followers) + 0.4 * (
        skill_score(global_rank) + mapping_score(mapping_followers, ranked_mapsets)
    )


def player_description(global_rank, followers, mapping_followers, ranked_mapsets) -> str:
    def fmt(n):
        if n >= 10000:
            return f"{n / 10000:.1f}万"
        return str(n)

    rank = f"#{global_rank}" if global_rank else "无排名"
    return (
        f"{rank} · 关注 {fmt(followers)} · "
        f"作图订阅 {fmt(mapping_followers)} · 谱面 {ranked_mapsets}"
    )


def rescore_player_cards() -> dict:
    """重算所有玩家卡的分数与稀有度，返回各稀有度数量。"""
    cards = list(
        Card.objects.filter(osu_id__isnull=False, stats_fetched=True).order_by("id")
    )
    for card in cards:
        card.score = total_score(
            card.followers, card.global_rank, card.mapping_followers, card.ranked_mapsets
        )
        card.description = player_description(
            card.global_rank, card.followers, card.mapping_followers, card.ranked_mapsets
        )
    cards.sort(key=lambda c: c.score, reverse=True)
    total = len(cards)
    counts = {1: 0, 2: 0, 3: 0, 4: 0}
    for i, card in enumerate(cards):
        pct = (i + 1) / total * 100 if total else 100
        if pct <= SSR_PCT:
            rarity = 4
        elif pct <= SR_PCT:
            rarity = 3
        elif pct <= R_PCT:
            rarity = 2
        else:
            rarity = 1
        card.rarity = rarity
        counts[rarity] += 1
    Card.objects.bulk_update(cards, ["score", "rarity", "description"], batch_size=500)
    return counts
