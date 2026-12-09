"""爬取 osu! 排名页，把玩家写入卡池（仅基础信息，详情由 crawl_profiles 补全）。

范围：全球排名前若干页（API 封顶 200 页 ≈ 前 1 万名）
+ 指定地区（默认 CN,HK,TW,MO）中 Global Ranking ≤ --max-rank 的玩家。

注意：osu! API 的排名接口最多返回 200 页（约 1 万名），
「前 5 万」全局排名实际只能覆盖前 1 万；地区补充不受影响。
"""

import time

from django.core.management.base import BaseCommand

from ...models import Card
from ...osu_api import OsuApiError, _get

PAGE_SIZE = 50
API_MAX_PAGES = 200


def fetch_page(page, country=None, retries=3):
    params = {"page": page}
    if country:
        params["country"] = country
    for attempt in range(retries):
        try:
            return _get("/rankings/osu/performance", params=params)
        except OsuApiError as exc:
            if exc.status == 429 and attempt < retries - 1:
                time.sleep(60)
                continue
            raise


class Command(BaseCommand):
    help = "爬取排名页，将玩家写入卡池（基础信息）"

    def add_arguments(self, parser):
        parser.add_argument("--global-pages", type=int, default=API_MAX_PAGES)
        parser.add_argument("--country-pages", type=int, default=API_MAX_PAGES)
        parser.add_argument("--countries", default="CN,HK,TW,MO")
        parser.add_argument("--max-rank", type=int, default=200000)
        parser.add_argument("--delay", type=float, default=0.3)

    def handle(self, *args, **options):
        delay = options["delay"]
        created = updated = 0

        def upsert_row(row):
            nonlocal created, updated
            user = row.get("user") or {}
            uid = user.get("id")
            if not uid:
                return
            card, was_created = Card.objects.get_or_create(
                osu_id=uid,
                defaults={
                    "name": user.get("username", "")[:64],
                    "avatar_url": user.get("avatar_url", ""),
                    "global_rank": row.get("global_rank"),
                    "is_custom": False,
                    "rarity": 1,
                },
            )
            if was_created:
                created += 1
            else:
                card.name = user.get("username", card.name)[:64]
                card.avatar_url = user.get("avatar_url") or card.avatar_url
                card.global_rank = row.get("global_rank")
                card.save(update_fields=["name", "avatar_url", "global_rank"])
                updated += 1

        global_pages = min(options["global_pages"], API_MAX_PAGES)
        for page in range(1, global_pages + 1):
            data = fetch_page(page)
            rows = data.get("ranking") or []
            if not rows:
                break
            for row in rows:
                upsert_row(row)
            self.stdout.write(f"全球 第 {page} 页：累计新增 {created} 更新 {updated}")
            time.sleep(delay)

        max_rank = options["max_rank"]
        country_pages = min(options["country_pages"], API_MAX_PAGES)
        for country in [c.strip() for c in options["countries"].split(",") if c.strip()]:
            for page in range(1, country_pages + 1):
                data = fetch_page(page, country=country)
                rows = data.get("ranking") or []
                if not rows:
                    break
                kept = [r for r in rows if (r.get("global_rank") or 10**9) <= max_rank]
                for row in kept:
                    upsert_row(row)
                self.stdout.write(
                    f"{country} 第 {page} 页：{len(kept)}/{len(rows)} 在前 {max_rank} 内，"
                    f"累计新增 {created} 更新 {updated}"
                )
                time.sleep(delay)
                if rows[-1].get("global_rank", 0) > max_rank:
                    break  # 本页最后一名已超出上限，后续页无需再爬

        self.stdout.write(self.style.SUCCESS(f"完成：新增 {created}，更新 {updated}"))
