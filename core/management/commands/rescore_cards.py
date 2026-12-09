"""重算所有玩家卡的稀有度分数与稀有度档位（纯本地计算，不发请求）。"""

from django.core.management.base import BaseCommand

from ...players import rescore_player_cards


class Command(BaseCommand):
    help = "重算玩家卡分数与稀有度"

    def handle(self, *args, **options):
        counts = rescore_player_cards()
        total = sum(counts.values())
        self.stdout.write(
            self.style.SUCCESS(
                f"共 {total} 张玩家卡：SSR {counts[4]}，SR {counts[3]}，"
                f"R {counts[2]}，N {counts[1]}"
            )
        )
