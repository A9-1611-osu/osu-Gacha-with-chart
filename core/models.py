from django.db import models

# otdb 的可选 mod 列表（VALID_MODS），按需求去掉 RX/AP/SO，EZ 排在 FM 后
VALID_MODS = ["HD", "HR", "DT", "FM", "EZ", "HT", "NC", "FL"]
# 会影响星数、需要调 osu! attributes 接口重算的 mod
SR_MODS = {"EZ", "HR", "DT", "HT", "NC"}

SLOT_ORDER = ["NM", "HD", "HR", "DT", "FM", "EZ", "HT", "*", "TB"]


def slot_sort_key(slot: str):
    prefix = slot[:2].upper()
    try:
        group = SLOT_ORDER.index(prefix)
    except ValueError:
        group = SLOT_ORDER.index("*")
    digits = "".join(c for c in slot if c.isdigit())
    return (group, int(digits) if digits else 0, slot)


class OsuUser(models.Model):
    id = models.PositiveIntegerField(primary_key=True)  # osu! 用户 id
    username = models.CharField(max_length=64)
    avatar_url = models.CharField(max_length=512, default="")
    is_admin = models.BooleanField(default=False)
    coins = models.PositiveIntegerField(default=0)  # 抽卡货币
    pulls_since_sr = models.PositiveIntegerField(default=0)  # SR 保底计数
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.username


class TthRecord(models.Model):
    """每日 05:00（UTC+8）记录的用户 total_hits，用于计算日/周活跃增长。"""

    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="tth_records")
    recorded_on = models.DateField()  # 活动日：05:00 前算前一天
    total_hits = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "recorded_on"], name="tth_record_unique"
            )
        ]


class Mappool(models.Model):
    name = models.CharField(max_length=128)
    description = models.CharField(max_length=1024, default="", blank=True)
    submitted_by = models.ForeignKey(
        OsuUser, models.SET_NULL, null=True, related_name="submitted_mappools"
    )
    favorites = models.ManyToManyField(
        OsuUser, through="MappoolFavorite", related_name="mappool_favorites"
    )
    avg_star_rating = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def sorted_beatmaps(self):
        return sorted(self.beatmaps.all(), key=lambda b: slot_sort_key(b.slot))

    def __str__(self):
        return self.name


class MappoolBeatmap(models.Model):
    mappool = models.ForeignKey(Mappool, models.CASCADE, related_name="beatmaps")
    slot = models.CharField(max_length=12)
    beatmap_id = models.PositiveIntegerField()
    set_id = models.PositiveIntegerField(default=0)
    artist = models.CharField(max_length=256, default="")
    title = models.CharField(max_length=256, default="")
    creator = models.CharField(max_length=64, default="")
    difficulty = models.CharField(max_length=256, default="")
    ar = models.FloatField(default=0)
    od = models.FloatField(default=0)
    cs = models.FloatField(default=0)
    hp = models.FloatField(default=0)
    bpm = models.FloatField(default=0)
    length = models.PositiveIntegerField(default=0)
    mods = models.JSONField(default=list, blank=True)
    star_rating = models.FloatField(default=0)  # 按 mods 调整后的星数
    note = models.CharField(max_length=20, default="", blank=True)  # 上传者备注

    def __str__(self):
        return f"{self.slot}: {self.artist} - {self.title}"


class MappoolFavorite(models.Model):
    mappool = models.ForeignKey(
        Mappool, models.CASCADE, related_name="favorite_connections"
    )
    user = models.ForeignKey(
        OsuUser, models.CASCADE, related_name="mappool_favorite_connections"
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["mappool", "user"], name="mappool_favorite_unique"
            )
        ]


class MappoolRecommend(models.Model):
    """推荐：与收藏独立，推荐人名单公开展示。"""

    mappool = models.ForeignKey(
        Mappool, models.CASCADE, related_name="recommend_connections"
    )
    user = models.ForeignKey(
        OsuUser, models.CASCADE, related_name="mappool_recommend_connections"
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["mappool", "user"], name="mappool_recommend_unique"
            )
        ]


class PoolReview(models.Model):
    """图池评价（PoolTesting）：按 (图池, 槽位) 定位，每个用户每槽位一条。"""

    mappool = models.ForeignKey(Mappool, models.CASCADE, related_name="reviews")
    slot = models.CharField(max_length=12)
    beatmap_id = models.PositiveIntegerField(default=0)  # 评分时的谱面，仅作参考
    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="pool_reviews")
    score = models.PositiveSmallIntegerField()  # 1-5
    reason = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["mappool", "slot", "user"], name="pool_review_unique"
            )
        ]


class MappoolVersion(models.Model):
    """图池历史修改记录：每次保存存一份快照，只保留最近 5 个版本。"""

    mappool = models.ForeignKey(Mappool, models.CASCADE, related_name="versions")
    name = models.CharField(max_length=128)
    entries = models.JSONField(default=list)  # [{slot, beatmap_id, title, ...}]
    created_at = models.DateTimeField(auto_now_add=True)

    KEEP = 5

    @staticmethod
    def snapshot(pool: Mappool):
        entries = [
            {
                "slot": b.slot,
                "beatmap_id": b.beatmap_id,
                "title": b.title,
                "artist": b.artist,
                "difficulty": b.difficulty,
                "mods": b.mods,
                "star_rating": b.star_rating,
            }
            for b in pool.sorted_beatmaps()
        ]
        MappoolVersion.objects.create(mappool=pool, name=pool.name, entries=entries)
        old = pool.versions.order_by("-created_at", "-id").values_list(
            "id", flat=True
        )[MappoolVersion.KEEP :]
        if old:
            MappoolVersion.objects.filter(id__in=list(old)).delete()


# ---- 抽卡系统 ----

RARITIES = [(1, "N"), (2, "R"), (3, "SR"), (4, "SSR"), (5, "UR")]  # UR 仅定制卡
RARITY_NAMES = dict(RARITIES)


class Card(models.Model):
    name = models.CharField(max_length=64)
    description = models.CharField(max_length=200, default="", blank=True)
    rarity = models.PositiveSmallIntegerField(choices=RARITIES)
    # 定制卡不进卡池，只属于创建者
    is_custom = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        OsuUser, models.SET_NULL, null=True, blank=True, related_name="custom_cards"
    )

    def __str__(self):
        return f"[{RARITY_NAMES.get(self.rarity)}] {self.name}"


class CardPack(models.Model):
    """卡包类型：weights 为 {稀有度: 权重}，价格单位是货币。"""

    name = models.CharField(max_length=64)
    description = models.CharField(max_length=200, default="", blank=True)
    price = models.PositiveIntegerField()
    weights = models.JSONField(default=dict)  # {"1": 70, "2": 25, ...}

    def __str__(self):
        return self.name


class UserPack(models.Model):
    """已购买、未打开的卡包。"""

    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="packs")
    pack = models.ForeignKey(CardPack, models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)


class UserCard(models.Model):
    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="cards")
    card = models.ForeignKey(Card, models.CASCADE, related_name="owners")
    source = models.CharField(max_length=16, default="pack")  # pack / custom
    obtained_at = models.DateTimeField(auto_now_add=True)


class TaskRecord(models.Model):
    """任务领取记录；每日任务按日期区分。"""

    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="task_records")
    task_key = models.CharField(max_length=32)
    claimed_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "task_key", "claimed_on"], name="task_record_unique"
            )
        ]


class CoinTransaction(models.Model):
    user = models.ForeignKey(OsuUser, models.CASCADE, related_name="coin_transactions")
    amount = models.IntegerField()  # 正为收入，负为支出
    reason = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)


# ---- 交易 ----

TRADE_STATUS = [
    ("pending", "待处理"),
    ("accepted", "已接受"),
    ("declined", "已拒绝"),
    ("cancelled", "已取消"),
]


class TradeOffer(models.Model):
    """交易请求：发起方付出 offer_*，换取对方 request_*。"""

    from_user = models.ForeignKey(OsuUser, models.CASCADE, related_name="trades_sent")
    to_user = models.ForeignKey(OsuUser, models.CASCADE, related_name="trades_received")
    offer_coins = models.PositiveIntegerField(default=0)
    request_coins = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=16, choices=TRADE_STATUS, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def side_cards(self, side: str):
        return self.trade_cards.filter(side=side).select_related("user_card__card")


class TradeCard(models.Model):
    """交易中涉及的卡；side = offer（发起方出）/ request（对方出）。"""

    trade = models.ForeignKey(TradeOffer, models.CASCADE, related_name="trade_cards")
    user_card = models.ForeignKey(UserCard, models.CASCADE, related_name="in_trades")
    side = models.CharField(max_length=8)  # offer / request
