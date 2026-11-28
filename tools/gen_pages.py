# -*- coding: utf-8 -*-
"""扫描 docs/algo/*.md 的 front-matter，生成 首页/分类/标签/归档 四个列表页。

新增或修改文章后运行:  python tools/gen_pages.py
CI 部署前会自动运行（见 .github/workflows/deploy.yml）。
"""
import os
import re
import glob
from collections import defaultdict

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
POST_GLOB = os.path.join(DOCS, "algo", "*.md")

def parse(fp):
    s = open(fp, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", s, re.S)
    if not m:
        return None
    fm = m.group(1)
    def get(key, default=""):
        km = re.search(rf"^{key}:\s*(.+)$", fm, re.M)
        return km.group(1).strip() if km else default
    date = get("date")
    if not date:
        return None
    title_m = re.search(r"^# (.+)$", s, re.M)
    tags_m = re.search(r"^tags:\s*\[(.*?)\]", fm, re.M)
    tags = [t.strip() for t in tags_m.group(1).split(",")] if tags_m else []
    return {
        "title": title_m.group(1) if title_m else os.path.basename(fp),
        "url": "algo/" + os.path.basename(fp),
        "date": date,
        "category": get("category", "未分类"),
        "tags": tags,
    }

posts = sorted(
    [p for p in (parse(fp) for fp in glob.glob(POST_GLOB)) if p],
    key=lambda p: p["date"], reverse=True,
)

def line(p):
    tagstr = " ".join(f"`#{t}`" for t in p["tags"])
    return f"- **{p['date']}** · [{p['title']}]({p['url']}){(' · ' + tagstr) if tagstr else ''}"

def write(name, content):
    """幂等写入：内容无变化则跳过，避免 mkdocs serve 无谓重载"""
    fp = os.path.join(DOCS, name)
    new = content + "\n"
    if os.path.exists(fp) and open(fp, encoding="utf-8").read() == new:
        print("unchanged:", name)
        return
    open(fp, "w", encoding="utf-8").write(new)
    print("generated:", name)

# 首页：保留 HOME_MARK 之前的手写部分，仅替换其后的文章列表
HOME_MARK = "<!-- gen:posts -->"

home_fp = os.path.join(DOCS, "index.md")
cur = open(home_fp, encoding="utf-8").read() if os.path.exists(home_fp) else ""
body = "\n".join(line(p) for p in posts)
if HOME_MARK in cur:
    head = cur.split(HOME_MARK, 1)[0].rstrip("\n")
    write("index.md", head + "\n\n" + HOME_MARK + "\n\n" + body)
else:
    write("index.md",
          "---\nhide:\n  - toc\n---\n\n# 文章列表\n\n" + HOME_MARK + "\n\n" + body)

by_cat = defaultdict(list)
for p in posts:
    by_cat[p["category"]].append(p)
by_tag = defaultdict(list)
for p in posts:
    for t in p["tags"]:
        by_tag[t].append(p)
by_year = defaultdict(list)
for p in posts:
    by_year[p["date"][:4]].append(p)

# 分类页
out = ["# 按分类"]
for cat, ps in sorted(by_cat.items()):
    out.append(f"\n## {cat} ({len(ps)})\n")
    out += [line(p) for p in ps]
write("categories.md", "\n".join(out))

# 标签页
out = ["# 按标签"]
for tag, ps in sorted(by_tag.items(), key=lambda kv: (-len(kv[1]), kv[0])):
    out.append(f"\n## #{tag} ({len(ps)})\n")
    out += [line(p) for p in ps]
write("tags.md", "\n".join(out))

# 归档页：按年份时间线
out = ["# 归档"]
for year, ps in sorted(by_year.items(), reverse=True):
    out.append(f"\n## {year} ({len(ps)})\n")
    out += [line(p) for p in ps]
write("archive.md", "\n".join(out))

print(f"total posts: {len(posts)}")
