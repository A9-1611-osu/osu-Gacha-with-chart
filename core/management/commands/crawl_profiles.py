"""补全卡池中玩家卡的完整资料（关注者、作图订阅、Ranked 谱面数、pp 等）。

每位玩家一次请求，限速由 --delay 控制（默认 0.15s ≈ 400 请求/分钟）。
查不到资料（已注销/受限）的玩家标记为已拉取，避免反复重试。
"""

import time

from django.core.management.base import BaseCommand

from ...models import Card
from ...osu_api import OsuApiError, _get


class Command(BaseCommand):
    help = "补全玩家卡的完整资料（stats_fetched=False 的）"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0, help="最多处理多少人，0 为全部")
        parser.add_argument("--delay", type=float, default=0.15)
        parser.add_argument("--shards", type=int, default=1, help="分片总数（并行跑多个进程用）")
        parser.add_argument("--shard", type=int, default=0, help="当前分片序号（0 起）")

    def handle(self, *args, **options):
        qs = Card.objects.filter(osu_id__isnull=False, stats_fetched=False).order_by(
            "global_rank", "osu_id"
        )
        if options["shards"] > 1:
            qs = qs.extra(
                where=["osu_id %% %s = %s"],
                params=[options["shards"], options["shard"] % options["shards"]],
            )
        if options["limit"]:
            qs = qs[: options["limit"]]
        delay = options["delay"]
        done = failed = 0
        for card in qs.iterator():
            for attempt in range(3):
                try:
                    data = _get(f"/users/{card.osu_id}/osu", params={"key": "id"})
                    break
                except OsuApiError as exc:
                    if exc.status == 429 and attempt < 2:
                        time.sleep(60)
                        continue
                    data = None
                    break
            if not data:
                # 已注销或受限：标记已拉取，保留基础信息
                card.stats_fetched = True
                card.save(update_fields=["stats_fetched"])
                failed += 1
                continue
            card.name = (data.get("username") or card.name)[:64]
            card.avatar_url = data.get("avatar_url") or card.avatar_url
            card.followers = data.get("follower_count") or 0
            card.mapping_followers = data.get("mapping_follower_count") or 0
            card.ranked_mapsets = data.get("ranked_beatmapset_count") or 0
            stats = data.get("statistics") or {}
            card.global_rank = stats.get("global_rank")
            card.pp = stats.get("pp")
            card.stats_fetched = True
            card.save(
                update_fields=[
                    "name",
                    "avatar_url",
                    "followers",
                    "mapping_followers",
                    "ranked_mapsets",
                    "global_rank",
                    "pp",
                    "stats_fetched",
                ]
            )
            done += 1
            if done % 500 == 0:
                self.stdout.write(f"已完成 {done}，失败 {failed}")
            time.sleep(delay)
        self.stdout.write(self.style.SUCCESS(f"完成：{done} 人，失败 {failed} 人"))
