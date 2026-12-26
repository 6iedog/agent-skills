---
name: weread-book-export
description: 从微信读书 Android 客户端的本地缓存里解密并导出「电子书」（已下载/已缓存的出版书）为 EPUB + Markdown。当用户要「把微信读书里缓存的那本书导出」「把书架里的某本书导成 epub / md」「解密 .res 文件/本地书籍缓存」时使用。不绑定任何具体书——书用 bookId 或书名关键词指定，同一套脚本适用于任意已缓存的 EPUB 型电子书。本技能只读本机设备缓存、不联网抓书、不下载音频，也不处理有声书/播客的 AI 文稿（那是 weread-podcast-transcript 的职责）。
agent_created: true
---

# 微信读书电子书导出

## 一句话

微信读书把下载到本地的电子书拆成多个**加密 ZIP（`.res`）**放在应用私有目录 `books/<bookId>/` 里。
本技能负责「探测缓存 → 拉取 → 用 vid 派生密码解密 `.res` → 还原成 EPUB 与 Markdown」。

**书是输入，不是本技能的属性。**

## 何时用 / 不用

| 用 | 不用 |
|---|---|
| 导出用户本地**已缓存/已下载**的电子书为 EPUB、Markdown | 导出播客/有声书的 AI 文稿（用 `weread-podcast-transcript`） |
| 解密 `books/<bookId>/*.res` 包，还原原始 XHTML/图片/CSS | 书还没下载到本地（先在 App 里打开/下载，本技能不抓未缓存内容） |
| 把微信读书电子书转成可全文搜索的 md 或可换设备的 epub | 只要看几段/摘要（不必跑导出流程） |
| 列出设备里哪些书已完全缓存 | 下载音频、修改/破解账号权限或绕过付费 |

## 铁律

1. **只读设备**。只从设备拉取缓存、只在本地写文件；不在设备上删改任何数据。
2. **只处理用户自己已缓存的书**。导出物仅限个人阅读/备份，不主动上传、分享或公开发布。
3. **别按散文件数判断缺章**。`books/<bookId>/` 顶层可能只散落几章文件，但所有章节都在 `*-*.res` 包里；**必须解包全部 `.res`**（`WRReader.OfflineBook` 的 `28/28` 才可信）。
4. **正文不在 SQLite**。`WRBook` 里只有标题、字数、排版索引（`lines/pages/style` blob）；正文只在 `.res` 解出的 XHTML 里。`.st`、`.ts.a`、`seg/` 是排版缓存，不是正文。
5. **离线模式必须给 `--vid`**。密码由 `databases/` 下的数字目录名（用户 `vid`）派生，不同账号不同。

## 前置条件

- 微信读书 Android 客户端已登录，且目标书**已下载到本地**（App 书架显示可离线读 / OfflineBook 有记录）
- adb 可连（模拟器 `adb connect 127.0.0.1:5555`，或设 `WEREAD_SERIAL=<serial>`）；可用 `ADB` 环境变量指定 adb 路径
- 设备**已 root**（缓存位于 `/data/data/com.tencent.weread/...`，需要 `su`）
- 本机有 Python 3 与 `openssl` 命令行（用于解出 ZIP 密码）

## 脚本清单

| 脚本 | 作用 |
|---|---|
| `scripts/wb.py` | 公共库：adb、探测 vid、拉 WRReader/书籍目录、`.res` 解密、EPUB/MD 构建。不单独运行 |
| `scripts/list.py` | 列出本地已缓存电子书（bookId / 章节进度 / 状态 / 书名 / 作者）；`--json` 可机读 |
| `scripts/export.py` | 按 bookId 或书名导出 EPUB + Markdown |

工作目录默认 `~/.weread-book`（可用 `WEREAD_BOOK_WORK` 或 `--work` 改）：`db/`、`cache/`、`extracted/`、`covers/` 都是中间物，可整个删除。

## 流程

### 0 · 看设备上缓存了哪些书

```bash
cd <skill>/scripts
python list.py
# 或 python list.py --json
```

输出示例：

```
vid = 294015443，本地已缓存电子书 2 本：
bookId         已下载/总章   状态   书名 / 作者
CB_BDf...      1813/1813    完成   大圣传
23723810       28/28        完成   如何阅读一本书 / 莫提默·艾德勒 查尔斯·范多伦
```

记下 `bookId`（或直接用书名关键词）。`status=完成` 表示整本缓存完整。

### 1 · 导出

```bash
python export.py --book 23723810 --out "D:/Books/如何阅读一本书"
# 也支持书名关键词（唯一匹配时）：
python export.py --book 如何阅读 --out "D:/Books/如何阅读一本书"
```

流程：`connect → find_vid → list_offline 定位 → tar 拉取 books/<id> → 解密全部 .res → 下载封面 → 生成 EPUB + MD`。
输出：

```
<输出目录>/
├── 如何阅读一本书.epub    # 保留原书 XHTML/CSS/图片、目录、脚注
└── 如何阅读一本书.md      # 纯文本可检索
```

参数：`--formats epub` 或 `--formats md` 只导出一种；`--vid` 指定用户；`--work` 改工作目录。

**离线模式**（缓存已经拉到本机，或不想连设备时）：

```bash
python export.py --source <已解包的 books/<bookId> 目录> --vid 294015443 \
  --title "如何阅读一本书" --author "莫提默·艾德勒 查尔斯·范多伦" --out <目录>
```

### 2 · 校验产物（不要跳过）

```python
import zipfile, xml.etree.ElementTree as ET
z = zipfile.ZipFile("如何阅读一本书.epub")
assert z.namelist()[0] == "mimetype" and z.read("mimetype") == b"application/epub+zip"
assert z.testzip() is None
for n in z.namelist():
    if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
        ET.fromstring(z.read(n))   # 全部必须是合法 XML
```

再确认：EPUB manifest 的章数 = 索引 `chapters` 数；MD 标题数与正文字数合理；正文里没有残留 `qqreader-footnote` 原图或远程 `https://res.weread...` 封面引用。

## 产物形态

- **EPUB**：mimetype 不压缩且为首项；`META-INF/container.xml`、`OEBPS/content.opf`（EPUB3，含 `dcterms:modified`）、`toc.ncx` + `nav.xhtml` 双目录；每章一个 XHTML，沿用原书 `Text/Section*.xhtml` 与 `Styles/stylesheets.css`、`Images/*`。
- **脚注**：原书把脚注写成 `<img class="qqreader-footnote" alt="脚注文字" src="../Images/note.png"/>`。EPUB 转为 `<aside epub:type="footnote">` 可点击脚注；MD 转为 `[^fn{章}_{序}]` + 文末定义。
- **封面**：`cover.xhtml` 引用的是远程 URL；`export.py` 先尝试下载，失败则在缓存目录里找哈希命名的 JPG/PNG 兜底。
- **篇首章**：如「第一篇 阅读的层次」那章同时含 `<h1>篇名</h1><h2>章名</h2>`，目录标题合并为「篇名 · 章名」；MD 跳过原来两个主标题。

## 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `没有匹配「X」的本地缓存书` | 先 `list.py` 看真实书名/ bookId；或在 App 里下载该书后再试 |
| `没找到 books 目录` / `su` 失败 | 设备没 root，或微信读书没登录/没下载过书 |
| 导出只有 7 章 / 很多 `缺章节文件` | 中了「只按顶层散文件」的坑：检查 `extract_book` 是否解了全部 `.res`；见 references |
| 打开 EPUB 没有封面 | 远程封面下载失败且缓存里无兜底图片；不影响正文，可删掉 cover 页或手动放封面 |
| `需要本机有 openssl` | 安装 openssl 并加入 PATH；AES 解密需要它 |
| MD / 内容像乱码或串书 | 解密失败/拿错书的 bookId；确认 `info.txt` 里的书号与目标一致 |
| 想改导出样式 | EPUB 样式在 `extracted/<bookId>/Styles/stylesheets.css`；MD 结构在 `wb.build_md` |

细节（缓存目录、`WRBook`/`WRReader` 表、`.res` 字节布局、vid→AES 算法、全部坑）见 `references/cache-and-crypto.md`。
有声书/播客的 AI 文稿不在本技能范围，用 `weread-podcast-transcript`。
