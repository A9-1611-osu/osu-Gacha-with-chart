"""Chart（半月图池挑战）：参与、结算排名奖励。

Chart 由若干图池组成，持续约半个月。参与者提交连续 qua result link
（后续由 mplink 解析自动填分），结算时按分数排名发放货币奖励：
参与即得 1 抽；前 50% / 20% / 5% 额外得 2 / 2 / 3 抽（高档位累计低档）。
"""

from django.db import transaction

from .gacha import change_coins
from .models import (
    CHART_JOIN_REWARD,
    CHART_RANK_REWARDS,
    Chart,
    ChartEntry,
    OsuUser,
)


def enter_chart(user, chart: Chart, result_link: str) -> ChartEntry:
    """提交成绩参与 Chart：立即发参与奖励。同一 Chart 每人一条成绩。"""
    if chart.settled:
        raise ValueError("该 Chart 已结算。")
    if not result_link.startswith(("http://", "https://")):
        raise ValueError("请提交有效的成绩链接。")
    with transaction.atomic():
        locked = OsuUser.objects.select_for_update().get(id=user.id)
        if ChartEntry.objects.filter(chart=chart, user=locked).exists():
            raise ValueError("你已经提交过成绩了。")
        entry = ChartEntry.objects.create(
            chart=chart, user=locked, result_link=result_link
        )
        change_coins(locked, CHART_JOIN_REWARD, f"参与 Chart：{chart.name}")
        return entry


def settle_chart(chart: Chart) -> int:
    """结算 Chart：按分数排名发奖并标记已结算。返回发奖人数。"""
    with transaction.atomic():
        locked_chart = Chart.objects.select_for_update().get(id=chart.id)
        if locked_chart.settled:
            raise ValueError("该 Chart 已结算。")
        entries = list(
            locked_chart.entries.select_related("user").order_by(
                "-score", "created_at"
            )
        )
        if not entries:
            raise ValueError("没有参与记录，无需结算。")
        if any(e.score is None for e in entries):
            raise ValueError("还有成绩没有分数（待 mplink 解析或管理员填写），无法排名。")
        n = len(entries)
        for i, entry in enumerate(entries):
            rank_pct = (i + 1) / n
            bonus = sum(
                amount for threshold, amount in CHART_RANK_REWARDS if rank_pct <= threshold
            )
            if bonus:
                change_coins(
                    entry.user, bonus, f"Chart 排名奖励：{locked_chart.name} 第 {i + 1} 名"
                )
        locked_chart.settled = True
        locked_chart.save(update_fields=["settled"])
        return n
