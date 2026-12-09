"""每日 05:00（UTC+8）运行：为所有注册用户记录当日 TTH（total_hits）快照。

调度方式：
- Windows 任务计划程序：触发器每日 05:00，
  程序 E:\\osutChart\\osu-chart-dj\\.venv\\Scripts\\python.exe，
  参数 manage.py record_tth，起始于 E:\\osutChart\\osu-chart-dj
- Linux cron：0 5 * * * cd /path/to/osu-chart-dj && .venv/bin/python manage.py record_tth
"""

from django.core.management.base import BaseCommand

from ...gacha import activity_date, record_tth
from ...models import OsuUser
from ...osu_api import OsuApiError, get_user_total_hits


class Command(BaseCommand):
    help = "记录所有注册用户当日的 TTH（total_hits）快照"

    def handle(self, *args, **options):
        day = activity_date()
        done = skipped = failed = 0
        for user in OsuUser.objects.all():
            if user.tth_records.filter(recorded_on=day).exists():
                skipped += 1
                continue
            try:
                hits = get_user_total_hits(user.id)
            except OsuApiError as exc:
                failed += 1
                self.stderr.write(f"{user.username}: {exc}")
                continue
            if hits is None:
                failed += 1
                self.stderr.write(f"{user.username}: 查不到 TTH 数据")
                continue
            record_tth(user, hits, day)
            done += 1
        self.stdout.write(f"{day}: 记录 {done} 人，跳过 {skipped} 人，失败 {failed} 人")
