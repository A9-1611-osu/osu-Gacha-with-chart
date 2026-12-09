# osu!Chart

作者：**Archer9**

osu! 图池自定义上传与公开展示网站，附带抽卡/商城/交易等玩法。功能设计主要参考 [o!TDB (otdb)](https://github.com/Sheppsu/otdb) 与 [OCLR](https://github.com/OCLR-dev/OCLR-website) 两个仓库的图池实现。

## 技术栈

- Python 3.12+ / Django 5.2
- 数据库：本地默认 SQLite 零安装；生产用 PostgreSQL（`.env` 里 `DB_ENGINE=postgresql` 切换，交易/货币的 `select_for_update` 行级锁在 PostgreSQL 下才真正生效）
- osu! API v2：OAuth 登录（identify）+ client credentials 拉取谱面；带 mods 的星数走 `POST /beatmaps/{id}/attributes`

## 本地运行

Windows cmd：

```bat
py -3 -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env                          :: 然后编辑 .env 填入 osu! OAuth 凭据
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py runserver
```

PowerShell 把 `.venv\Scripts\...` 换成 `.\.venv\Scripts\...` 即可。

1. 在 https://osu.ppy.sh/home/account/edit 创建 OAuth Application，回调地址填 `http://localhost:8000/auth/osu/callback/`
2. 把 Client ID / Client Secret 填入 `.env`
3. 打开 http://localhost:8000

没有凭据时可在 `.env` 加 `DEV_LOGIN=1`（DEBUG=1 时生效），访问 `/dev-login/` 以虚拟用户登录调试；拉取谱面仍需真实凭据。

## 功能

### 图池

- **登录**：osu! OAuth，只保存 osu ID / 用户名 / 头像
- **上传图池**：逐行添加（谱面 ID + 自由槽位 ≤12 字符 + mods 多选 HD/HR/DT/FM/EZ/HT/NC/FL），或双列快速粘贴（可从 Google Sheets 复制）；填 bid 后即时显示谱面封面；槽位前缀自动勾选对应 mod（TB→FM）
- **星数**：含 EZ/HR/DT/HT/NC 的槽位由 osu! attributes 接口按 mods 重算；列表页显示图池平均星数
- **展示**：otdb 风格卡片——槽位配色（NM 蓝/HD 黄/HR 红/DT 紫/FM 青/TB 棕/EZ 绿）、SR 难度渐变色、封面 + 槽位角标，悬停展开按 mods 调整后的 CS/HP/OD/AR 属性条与 BPM/时长
- **评价（PoolTesting）**：对图池每张图按 1-5 星 + 100 字理由评价；图池页显示综合评分
- **收藏与推荐**：推荐人名单公开；上传者可给每张图加 ≤20 字备注
- **历史版本**：图池每次保存留一份快照，保留最近 5 个版本
- **筛选**：名称 / 上传者 / 平均星数上下限 / 收藏数下限 / 只看已收藏，输入即自动筛选
- **权限**：所有人可浏览；仅创建者（或管理员）可编辑/删除
- 初版仅支持 osu!std 谱面（与 otdb 一致）

### 抽卡系统

- **卡池**：N / R / SR / SSR 四个稀有度；UR 仅定制卡，不进卡池。卡面为 osu! 玩家（见「玩家卡池」）
- **普通卡包**：10 币 = 1 包 = 5 张卡；单抽概率 N 77% / R 20.33% / SR 2%（约 50 抽一次）/ SSR 0.67%（约 150 抽一次）；**每包保底一张 R 及以上**；**SR 50 抽保底**（出 SR/SSR 重置计数）；SSR 无保底
- **重复折算**：抽到已拥有的角色时不重复入库，按稀有度折算 20% 价值的**卡币**（N 2 / R 8 / SR 32 / SSR 120），流水记录在 `CardCoinTransaction`（卡币用途后续开放）
- **货币**：任务页领取（每日/每周 TTH 活跃任务 + 一次性新手任务），货币流水记录在 `CoinTransaction`
- **商城**：已合并进抽卡页，货币购买卡包后**自动打开**；1500 币（150 抽对应货币）定制专属 UR 卡，不进入公共卡池
- 页面：/gacha/ 抽卡（商城已合并，购买即开包）、/tasks/ 任务（含日/周 TTH 进度条）、/collection/ 我的卡片

### 玩家卡池

卡面数据为 osu! 玩家，范围：全球排名前 1 万（osu! API 排名接口上限 200 页）+ CN / HK / TW / MO 四地区中 Global Ranking 前 20 万的玩家，去重后入库。稀有度分数：

- 知名度 `F = 10.46 × ln(关注者 + 1)`
- 实力 `S = 40.3 × ln(113) / ln(全球排名 + 1)`（无排名记 0）
- 作图 `M = 8.4 × ln(作图订阅 + 1) + 6.2 × ln(Ranked 谱面数 + 1)`
- **总分 = 0.6 × F + 0.4 × (S + M)**，按卡池内百分位划分：SSR 前 0.67%，SR 至 2.67%，R 至 23%，其余 N

管理命令（依次执行）：

```
python manage.py crawl_players    # 排名页入库（基础信息）
python manage.py crawl_profiles   # 逐人补全关注者/作图等完整资料
python manage.py rescore_cards    # 本地重算分数与稀有度
```

卡面正式绘制稿尚未接入，目前卡面显示玩家头像 + 分数信息。

### TTH 活跃追踪

任务系统的日/周活跃任务以 osu! TTH（total_hits，总击打数）增长为判定依据：

- 每日 05:00（UTC+8）由定时任务为所有注册用户记录一次 TTH 快照（`manage.py record_tth`，需用 Windows 任务计划程序或 cron 调度，详见命令 docstring）
- 用户首次登录时自动记录一次基线快照
- 每日任务：当日增长 ≥ 20,000 可领 10 币（1 抽），每周最多领取 2 次；每周任务：本周（周一 05:00 起）总增长 ≥ 300,000 可领 40 币（4 抽）

### 任务一览

| 任务 | 条件 | 奖励 | 刷新 |
| --- | --- | --- | --- |
| 每日活跃 | 当日 TTH +20,000 | 10 币 | 每日 05:00（每周限领 2 次） |
| 每周活跃 | 本周 TTH +300,000 | 40 币 | 每周一 05:00 |
| 上传图池 | 本周上传一个图池 | 10 币 | 每周一 05:00 |
| 完整评价图池 | 评价某图池的所有谱面 | 10 币 | 每周一 05:00（每周限领 3 次） |

### Chart（半月图池挑战）

- Chart 由若干图池组成，持续约半个月，由管理员在控制台创建与结算
- 参与方式：在 Chart 详情页提交连续 qua 成绩链接，立即获得 10 币（1 抽），每个 Chart 每人一次
- 结算时按分数排名发奖（高档位累计低档）：前 50% +20 币、前 20% +20 币、前 5% +30 币
- 成绩分数（score）暂由管理员填写，后续由 mplink 解析自动填入

### 社交与交易

- **玩家列表 /users/**：所有用户与持卡数，可搜索
- **用户主页 /users/\<id\>/**：公开展示该用户的卡片收藏
- **交易 /trades/**：货币与卡片任意组合互换；接收方接受时原子结算（校验卡片归属与双方余额），涉及的卡被转手后其余待处理交易自动取消

### 管理控制台 /console/

仅 `is_admin` 用户可见：发放已有卡到指定账户、创建新卡（导入公共卡池或直接发到账户）、发放货币。

## 部署（生产）

1. 服务器上安装 Python 3.12+ 与 PostgreSQL，克隆仓库后建 venv 并 `pip install -r requirements.txt`
2. `.env` 生产配置：

   ```dotenv
   DEBUG=0
   DJANGO_SECRET_KEY=<随机长字符串>
   ALLOWED_HOSTS=chart.example.com
   APP_URL=https://chart.example.com
   OSU_CLIENT_ID=...
   OSU_CLIENT_SECRET=...
   DB_ENGINE=postgresql
   DB_NAME=osuchart
   DB_USER=osuchart
   DB_PASSWORD=...
   ```

   `DEBUG=0` 时未设置随机 `DJANGO_SECRET_KEY` 会直接拒绝启动；cookie 自动切为仅 HTTPS 传输，并信任 `APP_URL` 的 CSRF 来源与反代 `X-Forwarded-Proto` 头。
3. osu! 开发者后台把 OAuth 回调改为 `https://你的域名/auth/osu/callback/`
4. 初始化：`manage.py migrate` + `manage.py collectstatic`（收集到 `STATIC_ROOT`，默认 `data/staticfiles/`）
5. WSGI：Linux 用 `gunicorn chart.wsgi:application -b 127.0.0.1:8000`（Windows 用 `waitress-serve --listen=127.0.0.1:8000 chart.wsgi:application`），前置 nginx 反代 HTTPS 并直接托管 `STATIC_ROOT`
6. 配置 TTH 快照定时任务：每日 05:00（UTC+8）运行 `manage.py record_tth`（cron：`0 5 * * *`，或 Windows 任务计划程序，详见 `core/management/commands/record_tth.py` docstring）
7. 上线后用 `manage.py shell` 把自己的账号设为管理员：`OsuUser.objects.filter(username="你的ID").update(is_admin=True)`

## 切换到 PostgreSQL

1. 安装并启动 PostgreSQL（Windows 可用 EDB 安装包或便携版；服务器上用系统包管理器）。
2. 建库建用户（在 `psql` 里执行）：

   ```sql
   CREATE USER osuchart WITH PASSWORD '换成强密码';
   CREATE DATABASE osuchart OWNER osuchart;
   ```

3. `.env` 里设置 `DB_ENGINE=postgresql` 及 `DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT`。
4. 迁移表结构：`.venv\Scripts\python.exe manage.py migrate`

已有 SQLite 数据需要搬过去时（先导出再导入，顺序不能反）：

```bat
:: 1. 仍用 SQLite 导出全部业务数据
.venv\Scripts\python.exe manage.py dumpdata -e contenttypes -e sessions --indent 2 -o backup.json
:: 2. .env 改成 DB_ENGINE=postgresql 并确认 migrate 已执行
:: 3. 导入
.venv\Scripts\python.exe manage.py loaddata backup.json
```

确认无误后再删除或备份 `data/db.sqlite3`。

## 目录

- `chart/` Django 项目配置
- `core/` 模型、视图、API、osu! 客户端、OAuth
- `templates/` 页面模板；`static/core/` 样式与交互脚本

## 致谢

- [o!TDB (otdb)](https://github.com/Sheppsu/otdb)：图池数据结构、槽位/mods 设计、按 mods 调整星数与属性的思路
- [OCLR](https://github.com/OCLR-dev/OCLR-website)：图池展示与赛事网站整体参考
- [ani.linxy.dev](https://ani.linxy.dev/)：抽卡 + 卡包货币系统设计参考

## 设计稿

初版设计草稿见 [design/初版设计稿.md](design/初版设计稿.md)：卡牌稀有度评价维度（rank / otr / 作图 / mutual）、货币产出（活跃与赛事奖励）、pooler/pooltester 奖励、赛事 elo 要求等原始构想。

## 后续规划

- 卡面数据：管理员手动导入 + 爬取前 10 万 global ranking 玩家，按 ranking/follow/谱面订阅数公式计算稀有度；卡面绘制另找人员负责。卡面分为默认卡和定制卡，默认卡通过卡包抽取，定制卡需要 4个月Chart参与（8期）或认证的大型赛事夺冠级别的成就等值货币换取，最高稀有度，可用banner展示到个人profile。
- mplink（多人对战链接）数据解析
- 货币与任务系统设计：每次Chart周期任务获取量约2次十连普通包（20抽）。每周两次每日TTH任务，每周总TTH任务。 每月有上限的图池上传任务，每月无上限的图池测试任务。参与Chart，提交图池被选为Chart，主办比赛，参与比赛组织（选图，裁判，直播等），参加比赛都会获得卡币奖励。基本上为了照顾学生党，每周 每日刷新的TTH任务有上限（整体获取量不多），但也设置每周总TTH任务对应酬勤玩家（额外奖励），每日1抽，每周2次，每周总TTH（40w）达标后额外4抽。除此之外，上传图池和评价图池也获得奖励（每两周定额8抽）。上传图池获得1抽奖励，评价图池获得3抽无折价奖励（一个池一抽），超额后变为3%，额度两周刷新一次。这些数值可能在后续会重新设计。参与Chart获得少量货币（1抽），Chart排名达到前50% 20% 5%得到额外货币奖励。（2 2 3）。
- 对网站系统有贡献得到额外货币奖励，包括但不限于卡面设计与实现，banner设计与实现，BUG维护等，奖励量依据贡献量决定，最低2抽。
