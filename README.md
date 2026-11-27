# daily-record

MkDocs Material 静态站点 → GitHub Pages：https://mokiru.github.io/daily-record/

## 文档写在哪

```
docs/
├── index.md                 # 首页
├── about.md                 # 关于页
├── algo/                    # 算法文章都写这里（目前唯一栏目）
│   ├── index.md             #   栏目目录页
│   ├── probability.md       #   概率论基础
│   ├── hyperloglog.md       #   HyperLogLog
│   ├── bayes.md  lda.md  itemcf.md  yolov8.md
├── assets/img/              # 文章配图，按子目录分类（如 ItemCF/）
├── javascripts/mathjax.js   # MathJax 配置（改宏在这里）
└── stylesheets/custom.css   # 极客终端风皮肤（改配色/字体在这里）
```

新建一篇文章两步：

1. 在 `docs/algo/` 下建 `xxx.md`，第一行写 `# 标题`
2. 在 `mkdocs.yml` 的 `nav:` 里登记（决定侧栏位置和分组），不登记也能访问但不会出现在导航里

写作速查：

- 公式：行内 `$P(x)$`，块级 `$$ ... $$` 独占一行；自定义宏在 mathjax.js 的 `macros` 里加
- 图片：`![alt](../assets/img/xxx/1.png)`（相对文章所在目录）
- 提示块：`!!! note "标题"` / `!!! warning` / `!!! example`（可折叠加 `???`）
- 注意事项：行内公式定界符 `$` 内侧**不要留空格**（`$ x$` 不会渲染）

## 本地启动

```powershell
# 依赖：Python 3.11 + mkdocs-material（装过一次即可）
python -m pip install --user -i https://pypi.tuna.tsinghua.edu.cn/simple mkdocs-material

# 在本仓库根目录启动，改文件自动热重载
python -m mkdocs serve -a 127.0.0.1:8000
# 浏览器打开 http://127.0.0.1:8000/daily-record/
```

若提示找不到 `python`/`mkdocs`，用绝对路径：`C:\Mokiru\Env\Python3.11.0\python.exe -m mkdocs serve`

## 部署

push 到 `main` 后 GitHub Actions 自动构建发布（`.github/workflows/deploy.yml`），无需手动操作。

```powershell
git add -A; git commit -m "docs: xxx"
# 裸连 github.com 不通时走本地代理
git -c http.proxy=http://127.0.0.1:7890 -c https.proxy=http://127.0.0.1:7890 push
```

## 主题定制入口

| 想改什么 | 改哪里 |
|---|---|
| 栏目/导航结构、站点名 | `mkdocs.yml` 的 `nav:` / `site_name:` |
| 颜色、字体、网格背景、标题前缀 | `docs/stylesheets/custom.css` |
| 功能开关（代码行号、搜索建议等） | `mkdocs.yml` 的 `theme.features` |
