# desktop-pet-hub

汇总 Codex 桌面宠物（desktop pet）图鉴：用 Python 采集 8 个宠物站点的名称、精灵图地址、详情页地址和分类，并提供一个纯静态的 `docs/` 展示页（搜索、按来源/分类筛选、跳转原页面、复制地址）。

## 相关项目

- [Desktop Pet（pet.bluefrog.vip）](https://pet.bluefrog.vip/)：配套桌面宠物应用，基于 Python + PySide6，支持 Windows / macOS / Linux 单文件运行。可直接读取 Codex Pet 8 列精灵图集，支持托盘切换宠物、从本图鉴复制页面链接一键导入，并提供本地 HTTP 接口让其它程序控制宠物说话与做动作。

## 数据来源

当前收录 **12,528** 只宠物（数据生成于 2026-12-25）：

| 来源 | 站点 | 数量 | 抓取方式 |
| --- | --- | ---: | --- |
| `petscodex` | [petscodex.com](https://petscodex.com/) | 1,361 | `POST /pet-list.php` 游标分页（带会话 token，403 时 `POST /catalog-access.php` 续期） |
| `codex-pets-net` | [codex-pets.net](https://codex-pets.net/) | 3,787 | `GET /api/pets?page=N&pageSize=60&sort=popular`（站点默认 safe 过滤，不含 nsfw 标签内容） |
| `codexpets-org` | [codexpets.org/gallery](https://codexpets.org/gallery) | 88 | 解析 Next.js chunk 内嵌的宠物数组（JS 字面量解析） |
| `petdex` | [petdex.dev](https://petdex.dev/) | 5,477 | `GET /api/pets/search?limit=60&sort=installed&includeMeta=0&cursor=N` |
| `codexpets-net` | [codexpets.net/gallery](https://codexpets.net/gallery) | 866 | 解析 Next.js gallery 页的 RSC flight 数据（`?page=N`，每页 24 条） |
| `codex-pets-org` | [codex-pets.org/pets/](https://codex-pets.org/pets/) | 832 | 解析首页引用的 JS bundle 内嵌 catalog 数组（JS 字面量解析，支持反引号字符串） |
| `codexpets-app` | [codexpets.app](https://www.codexpets.app/) | 85 | 查询 Firebase Firestore 公开 REST API（`pets` 集合中 `status == approved`） |
| `codingpets` | [codingpets.com](https://codingpets.com/) | 32 | 查询站点公开的 Convex HTTP API（`pets:list`） |

说明：

- 只收录展示所需字段：名称、精灵图地址、轻量预览图地址（站点提供时）、详情页地址、分类；不采集描述、安装命令等冗余信息。
- 分类只保留大分类：`Category: Anime / Pokemon` 在采集时归并为 `Category: Anime`，去掉 `/` 后的子分类；`Kind: creature`、`Vibe: wholesome`、`Tag: chibi` 保持原样。
- 图片全部直接引用原站地址，不在本仓库转存；若原站删除或防盗链，对应图片会失效。
- 预览图策略：
  - `petscodex`：`pet-image.php?...&variant=strip144`（302 到 GitHub 上的整张 spritesheet）；
  - `codex-pets-net`：`poster.webp`（192×208 单帧静态图，加载快）；精灵图地址指向完整 `spritesheet.webp`；
  - `codexpets.org`：多数站内 `preview.webp` 404，因此直接使用 `spritesheet.webp`；
  - `petdex`：`preview.webp`（1152×208，横向 6 帧）；
  - `codexpets-net` / `codex-pets-org` / `codexpets-app` / `codingpets`：站点未提供轻量海报图或海报图与整表同源，直接用 8 列整表 spritesheet 作为 `preview`（`codex-pets-org` 的 `assets.codex-pet.org` 在部分网络环境会返回 403，仍保留原始地址）。
- 精灵图帧布局：`petscodex` / `codexpets.org` / `codexpets-net` / `codex-pets-org` / `codexpets-app` / `codingpets` 为 8 列整表（1536×1872，部分为 1536×2288 共 11 行），前端会根据图片实际高度自动推算行数；`petdex` 预览为 6×1 帧；`codex-pets-net` 预览为单帧。
- 新来源分类规则：`codexpets-net` 使用站点标签作 `Tag`；`codex-pets-org` 使用站点大分类作 `Category`、物种作 `Kind`、其余作 `Tag`（过滤 `Codex Pet` / `Spritesheet` / `Codex Pets Net` 等来源标记标签，以及与物种重复的标签）；`codexpets-app` / `codingpets` 使用站点标签作 `Tag`。

## 使用 just 管理

项目常用操作统一通过 [just](https://just.systems/) 执行：

```bash
just --list                # 查看所有命令
just scrape                # 抓取全部来源，更新 docs/data/pets.json
just scrape-source petdex  # 只抓取指定来源（逗号分隔）
just serve                 # 本地预览展示页（默认 8000 端口）
just check                 # 语法检查 + 数据完整性校验
just push "feat: xxx"      # 提交全部改动并推送到远程 origin
```

开发约定见 `AGENTS.md`：每次开发完成后必须通过 `just push "<type>: <summary>"` 提交并推送到远程。

## 运行采集脚本

环境要求：Python 3.10+，`requests`（仅标准库之外的一个依赖）；使用 `just` 命令还需要安装 just。

```bash
pip install requests
python scripts/scrape_pets.py
```

默认会依次采集全部 8 个站点并写入 `docs/data/pets.json`；网络不稳定时会自动重试（单请求 + 整源重试）。完整运行约 5–7 分钟。

常用参数：

```bash
# 只抓部分来源
python scripts/scrape_pets.py --sources petscodex,petdex

# 指定输出路径 / 单请求超时秒数
python scripts/scrape_pets.py --output docs/data/pets.json --timeout 30
```

可选来源 id：`petscodex`、`codex-pets-net`、`codexpets-org`、`petdex`、`codexpets-net`、`codex-pets-org`、`codexpets-app`、`codingpets`。

只抓取部分来源时会与已有输出合并，保留未抓取来源的旧数据。

### 数据格式

`docs/data/pets.json`：

```json
{
  "generatedAt": "2026-12-23T05:53:24+00:00",
  "totalCount": 12496,
  "newCount": 3,
  "sources": [
    {
      "id": "petscodex",
      "name": "Pets Codex",
      "home": "https://petscodex.com/",
      "note": "Full Codex pet gallery with install commands.",
      "count": 1361,
      "status": "ok"
    }
  ],
  "pets": [
    {
      "source": "petscodex",
      "name": "Pikachu",
      "sprite": "https://petscodex.com/pet-image.php?pet=pikachu&image=spritesheet.webp&v=...",
      "preview": "https://petscodex.com/pet-image.php?pet=pikachu&image=spritesheet.webp&v=...&variant=strip144",
      "url": "https://petscodex.com/pets/pikachu",
      "categories": ["Category: Anime"]
    },
    {
      "source": "codingpets",
      "name": "New Pet",
      "sprite": "https://codingpets.com/...",
      "preview": "https://codingpets.com/...",
      "url": "https://codingpets.com/pets/new-pet",
      "categories": ["Tag: chibi"],
      "isNew": true
    }
  ]
}
```

`status` 取值：`ok`（成功）、`empty`（站点可达但无数据）、`unreachable`（网络/服务不可达）、`error`（其它错误）；失败时 `sources[].error` 会记录原因。

新增宠物标记：每次抓取会与 `docs/data/pets.json` 上一次的输出按 `source + url` 比对，仅本次新出现的宠物条目会写入 `"isNew": true`，顶层 `newCount` 为其数量（增量抓取时未抓取的来源保留原有标记）。

### 定时更新

`.github/workflows/weekly-scrape.yml` 每周三 00:00 UTC（北京时间 08:00）自动运行采集脚本，通过数据校验后由 GitHub Actions 提交并推送 `docs/data/pets.json`（提交信息带本次新增数量），也可以在该工作流页面手动触发（workflow_dispatch）。

## 预览展示页

`docs/` 是纯静态页面（无构建、无第三方依赖），但需要作为 HTTP 服务访问（页面用 `fetch("./data/pets.json")` 读取数据，直接双击 `file://` 打开会被浏览器拦截）：

```bash
python -m http.server 8000 -d docs
# 打开 http://localhost:8000/
```

功能：

- 支持 5 种语言：English（默认）、简体中文、繁體中文、日本語、Español；支持深色（默认）/ 浅色主题；选择会保存在浏览器本地；
- 搜索名称 / 分类 / URL（多词空格分隔，AND 匹配，名称命中优先排序）；
- 来源 tab 切换，分类下拉框（按 Category / Kind / Vibe 分组，分组名随语言本地化；Tag 过多时不进下拉，可在卡片/详情里点 chip 筛选）；
- 分类 chip、来源、搜索词、只看新增均可组合，状态同步到 URL：`?q=`、`?source=`、`?cat=`、`?new=1`，刷新或分享链接可恢复；
- 卡片悬停播放首行动画（8 列整表来源：`petscodex` / `codexpets.org` / `codexpets-net` / `codex-pets-org` / `codexpets-app` / `codingpets`；`petdex` 为 6 帧预览；`codex-pets-net` 为静态 poster）；
- 每页 48 只，滚动到底自动加载或点击「加载更多」；
- 顶部统计在更新日期旁显示「新增宠物数: N」，分类下拉框旁有「只看新增」复选框（默认不勾选，也可点击该统计或使用 `?new=1`），新增卡片带「新增」角标；
- 卡片「打开页面」跳转原详情页，「复制地址」复制详情页 URL；
- 点击缩略图打开详情弹窗：大图预览、分类、页面地址 / 精灵图地址复制、打开原页面 / 查看原图。

`docs/` 目录也可直接部署到 GitHub Pages 等静态托管（作为站点根目录或子路径均可，数据请求为相对路径）。

## 项目结构

```
desktop-pet-hub/
├─ scripts/
│  └─ scrape_pets.py     # 8 站点的采集与合并脚本
├─ docs/
│  ├─ index.html         # 展示页
│  ├─ styles.css         # 深色（默认）/ 浅色主题、精灵图动画、响应式
│  ├─ i18n.js            # 5 种语言文案（en / zh-Hans / zh-Hant / ja / es）
│  ├─ app.js             # 加载/筛选/分页/弹窗/复制/URL 状态/语言与主题切换
│  └─ data/
│     └─ pets.json       # 采集结果（约 4.6 MB）
├─ .github/workflows/
│  └─ weekly-scrape.yml  # 每周三定时抓取、校验并提交数据
├─ justfile              # just 任务定义（scrape / serve / check / push）
├─ AGENTS.md             # 协作约定（含开发完成必须 commit + push）
├─ .gitignore
├─ LICENSE
└─ README.md
```
