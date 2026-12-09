# osu!Chart（Django 版）

osu! 图池自定义上传与公开展示网站。功能设计以 [o!TDB (otdb)](../otdb) 为主要参考：自由槽位、每槽位 mods、按 mods 调整的星数与属性、卡片式图池展示、收藏。

## 技术栈

- Python 3.12+ / Django 5.2，SQLite（本地零安装；部署时改 `DATABASES` 即可切 PostgreSQL）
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

- **登录**：osu! OAuth，只保存 osu ID / 用户名 / 头像
- **上传图池**：逐行添加（谱面 ID + 自由槽位 ≤12 字符 + mods 多选），或双列快速粘贴（可从 Google Sheets 复制）；槽位前缀自动勾选对应 mod（TB→FM）
- **星数**：含 EZ/HR/DT/HT/NC 的槽位由 osu! attributes 接口按 mods 重算；列表页显示图池平均星数
- **展示**：otdb 风格卡片——槽位配色（NM 蓝/HD 黄/HR 红/DT 紫/FM 青/TB 棕/EZ 绿）、SR 难度渐变色、封面 + 槽位角标，悬停展开按 mods 调整后的 CS/HP/OD/AR 属性条与 BPM/时长
- **收藏**：登录用户可收藏图池；列表支持搜索、按更新/收藏数/平均星数排序
- **权限**：所有人可浏览；仅创建者（或管理员）可编辑/删除
- 初版仅支持 osu!std 谱面（与 otdb 一致）

## 目录

- `chart/` Django 项目配置
- `core/` 模型、视图、API、osu! 客户端、OAuth
- `templates/` 页面模板；`static/core/` 样式与交互脚本

## 抽卡系统

- **抽卡**：卡池分 N/R/SR/SSR 四个稀有度（默认占位卡面，后续替换为 osu! 玩家卡）；卡包分基础（100 币）/高级（300 币）/豪华（1000 币）三档，开包时先按卡包权重定稀有度、再从该稀有度等概率抽一张，无保底
- **货币**：任务页领取（每日签到 50，上传图池/发表评价/收藏/推荐等一次性任务），货币流水记录在 `CoinTransaction`
- **商城**：货币购买卡包（购买后进背包，抽卡页打开）；5000 币定制专属卡（SSR 稀有度、不进公共卡池）
- 页面：/gacha/ 抽卡、/shop/ 商城、/tasks/ 任务、/collection/ 我的卡片；默认卡池与卡包在首次访问时自动初始化（`core/gacha.py` 的 `DEFAULT_CARDS` / `DEFAULT_PACKS`）

## 后续规划

- 卡面数据：管理员手动导入 + 爬取前 10 万 global ranking 玩家，按 ranking/follow/谱面订阅数公式计算稀有度；卡面绘制另找人员负责
- mplink（多人对战链接）数据解析
