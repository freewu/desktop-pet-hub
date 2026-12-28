# AGENTS.md

本文件记录项目约定，供协作者与自动化代理遵循。

## 项目概览

- 用 Python 采集 8 个 Codex 桌面宠物站点的名称、精灵图地址、详情页地址与分类，输出到 `docs/data/pets.json`。
- `docs/` 是无构建、无第三方依赖的纯静态展示页（`index.html`、`styles.css`、`i18n.js`、`app.js`、`data/pets.json`）。
- 采集脚本：`scripts/scrape_pets.py`。
- 抓取详情与数据格式见 `README.md`。

## 使用 just 管理项目

所有常用操作都通过 `just` 执行（不要直接记一长串临时命令）：

```bash
just --list              # 查看可用命令
just scrape              # 抓取全部来源，更新 docs/data/pets.json
just scrape-source petdex  # 只抓取指定来源（逗号分隔）
just serve               # 本地预览展示页，默认 http://localhost:8000/
just check               # Python/JS 语法检查 + 数据完整性校验
just push "feat: xxx"    # git add -A && git commit && git push
```

新增或修改常用操作时，同步更新 `justfile` 和 `README.md`。

## 开发完成后的 Git 规则（必须遵守）

**每次开发完成都必须 `git commit` 并 `push` 到远程 `origin`，不得留下未提交的修改。**

统一使用：

```bash
just push "type: 简短说明"
```

要求：

1. 提交前先运行 `just check`；涉及采集逻辑时再运行对应来源的抓取验证。
2. `just push` 会执行 `git add -A`、`git commit -m "<message>"`、`git push`，推送前确认没有把 `.cache/`、密钥或临时文件加入暂存区。
3. 提交信息使用 `<type>: <summary>` 格式，例如 `feat: add justfile and AGENTS.md`、`fix: correct petdex pagination`、`docs: update README`。
4. 如果 push 失败（网络或认证问题），修复后重试；不要把“稍后推送”留作完成状态。
5. 不要改写已经推送到远程的提交历史（除非用户明确要求）。

## 代码约定

- `docs/` 保持纯静态、零依赖，不引入构建步骤；数据通过 `fetch("./data/pets.json")` 读取，因此必须经由 HTTP 服务访问。
- 宠物条目只保留 `source`、`name`、`sprite`、`preview`、`url`、`categories` 字段，不采集描述、安装命令等冗余字段；相对上次输出新增的条目额外标记 `"isNew": true`，输出顶层记录 `newCount`（展示页用于「新增宠物数」与只看新增筛选）。
- 分类只保留大分类：采集时把 `Category: Anime / Pokemon` 归并为 `Category: Anime`，不保留 `/` 后的子分类；`Kind` / `Vibe` / `Tag` 保持原样。
- `codex-pets.net` 按其默认 safe 过滤采集（不含 `nsfw` 标签）；详情页为 hash 路由 `/#/pets/<id>`。
- `codexpets.net` 抓取 Next.js gallery 的 RSC flight 数据（逐页 `?page=N`）；`codex-pets.org` 解析 JS bundle 里的 catalog 数组；`codexpets.app` 查询 Firebase Firestore 公开 REST API；`codingpets.com` 查询站点公开的 Convex HTTP API（`pets:list`）。数据合并时保留已有来源，不必重复抓取其它来源。
- 采集脚本必须保留请求重试与整源重试；修改解析逻辑后需重新生成 `docs/data/pets.json`。
- GitHub Actions 每周三（UTC 00:00）定时运行 `scripts/scrape_pets.py`，校验后自动提交并推送 `docs/data/pets.json`；工作流文件 `.github/workflows/weekly-scrape.yml` 也可手动触发。
- 展示页默认语言为英文（`en`），默认主题为深色（`dark`）；新增界面文案时必须同时补齐 `docs/i18n.js` 中 5 种语言（en / zh-Hans / zh-Hant / ja / es），并同时适配深浅两套 CSS 变量。
- 修改展示页后建议用无头浏览器或实际浏览器检查：搜索、来源切换、分类筛选、弹窗、复制、语言与主题切换、移动端横向滚动。
