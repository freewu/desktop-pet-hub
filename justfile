# desktop-pet-hub 常用命令：just --list

# 显示可用命令
default:
    @just --list

# 抓取全部 8 个来源，更新 docs/data/pets.json
scrape:
    python scripts/scrape_pets.py

# 只抓取指定来源（逗号分隔）：just scrape-source petscodex,petdex
scrape-source sources:
    python scripts/scrape_pets.py --sources {{sources}}

# 本地预览展示页：just serve 8000
serve port="8000":
    python -m http.server {{port}} -d docs

# 语法与数据完整性检查
check:
    python -m py_compile scripts/scrape_pets.py
    node --check docs/i18n.js
    node --check docs/app.js
    python -c 'import json; d=json.load(open("docs/data/pets.json", encoding="utf-8")); assert d["totalCount"] == len(d["pets"]); assert d.get("newCount", 0) == sum(1 for p in d["pets"] if p.get("isNew")); assert all(p["name"] and p["sprite"] and p["url"] for p in d["pets"]); assert not any(c.startswith("Category:") and "/" in c for p in d["pets"] for c in p.get("categories", [])); print("OK:", len(d["pets"]), "pets /", len(d["sources"]), "sources")'

# 开发完成后提交并推送：just push "feat: xxx"
push message:
    git add -A
    git commit -m "{{message}}"
    git push
