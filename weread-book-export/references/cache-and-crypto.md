# 微信读书 Android 电子书缓存结构与解密

## 路径与组成

```
/data/data/com.tencent.weread/databases/<vid>/          # <vid> 是纯数字，如 294015443
├── WRBook          (SQLite)  # 每本书一张 chapter_<dbId> 表：标题/字数/config/lines/pages/style（排版索引，无正文）
├── WRReader        (SQLite)  # Book（书名/作者/简介）、ShelfItem、OfflineBook（离线下载状态）等
└── books/
    ├── <bookId>/             # 真正的本地书籍缓存
    └── CB_<hash>/            # 有些书（网文）bookId 形如 CB_...
```

能力边界：

- `WRBook` 的 `chapter_*` 表有 `lines/pages/pagesInChar/pagesInIndex/style` 二进制 blob，是排版/分页索引，**找不到正文**。
- `OfflineBook` 字段：`bookId, type, downloadedChapterCount, wholeChapterCount, downloadPercent, status, ...`；`status=2` 表示已完成。
- `books/<bookId>/` 顶层文件：
  - `*.res`：**加密 ZIP 包**，每包 1–5 章，内含 `info.txt`（JSON 章节元数据）、`Text/SectionNNNN.xhtml`、`Styles/stylesheets.css`、`Images/*`。**正文全在这里**。
  - `1`、`29`、`30`……（纯数字文件）：部分章节的另存二进制/加密内容（可能只覆盖部分章节）。不要把它仝当成全部。
  - `*.st`：排版/位置缓存（低熵二进制），非正文。
  - `*.ts.a.*`、`seg/*.seg`：分段/文本样式索引，非正文。
  - `*.tar`：常见为 0 字节占位，或未完成下载的包。
  - 无扩展名长哈希文件：图片（封面等，JPEG/PNG 魔数）。
- **要点**：`OfflineBook` 说 28/28，但 `books/23723810/` 顶层只散落 7 个章节文件；其余 21 章都在 `33-37.res` 等包里。判断完整性/导出必须解全部 `.res`。

## `.res` 文件格式

按大端整数读头部：

| 偏移 | 长度 | 内容 |
|---|---|---|
| 0 | 4 B | 魔数 `a3 44 fe 40` |
| 4 | 4 B | 章数 `chapterLen` |
| 8 | 4×chapterLen B | 各章 `chapterUid` |
| … | 4 B | 固定值 `0x10`（即后续密文长度） |
| … | 16 B | AES-128-CBC 加密后的 ZIP 密码 |
| … | 8 B | ZIP 数据体长度（`>Q`） |
| … | 剩余 | 传统 PKZIP ZipCrypto 加密的 ZIP 包 |

ZIP 里的条目：`info.txt`、`Text/*.xhtml`、`Styles/*.css`、`Images/*`。`info.txt` 形如：

```json
{"bookId":"23723810","chapters":[
  {"chapterUid":33,"chapterIdx":6,"title":"第二章 阅读的层次",
   "wordCount":2860,"level":2,"files":["Text/Section0005.xhtml"],"paid":1}
]}
```

（每个 `.res` 的 `info.txt` 只含该包对应的几章，合并全部包即得完整章节映射。）

## 密码派生算法

1. 把用户 `vid`（`databases/` 下的数字目录名）逐位按表映射：
   ```
   0→0x2d  1→0x50  2→0x56  3→0xd7  4→0x72
   5→0x53  6→0xbf  7→0x22  8→0xfb  9→0x20
   ```
2. 将映射后的字节循环填满 36 字节。
3. `key = 前 16 字节`，`iv = 第 16–32 字节`（公开逆向文章写 `key[16:32]`；另一个 Go 实现写 `key[7:23]`，本机样本两者得出的可打印密码一致）。
4. `AES-128-CBC`（无 padding 也可）解密 `.res` 头的 16 字节密文，取可打印 ASCII 字符拼起来即 ZIP 密码。
5. Python `zipfile.ZipFile(data).setpassword(pwd.encode())` 解压（标准库支持 ZipCrypto 解密）。

`wb.db` 里用 `openssl enc -aes-128-cbc -d -K <keyhex> -iv <ivhex> -nopad` 子进程完成 AES；不依赖第三方 Python 包。同一 `vid` 下所有书共用同一 ZIP 密码（例如本机样本为 `oV7HveUGV`）。

## EPUB 组装约定

- 结构：`mimetype`（首项、STORED 不压缩）→ `META-INF/container.xml` → `OEBPS/content.opf` → `nav.xhtml` + `toc.ncx` → `Text/*.xhtml` / `Styles` / `Images`。
- `content.opf` 用 EPUB3（version="3.0"，需 `dcterms:modified`），同时保留 NCX 兼容旧阅读器。
- 原 XHTML 的 `<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" ...>` 在 EPUB3 下改为 `<!DOCTYPE html>`；`html` 标签补 `xmlns:epub="http://www.idpf.org/2007/ops"` 供 `epub:type` 使用。
- **脚注**：`<img class="qqreader-footnote" alt="..." src="../Images/note.png"/>` 的 `alt` 就是脚注内容（本书 10 条）。转为 `<sup><a epub:type="noteref">[n]</a></sup>` + 文末 `<aside epub:type="footnote" id="fn...">`；Markdown 转 `[^fn{章}_{序}]`，在章末给定义。
- **封面**：`cover.xhtml` 的 `<img src="https://res.weread.qq.com/wrepub/...jpg">` 是远程地址。下载成功替换为本地 `Images/cover.jpg`；下载失败在 `books/<bookId>/` 里找哈希命名的 JPG/PNG 兜底（样本中等于远程封面）。CSS 还会引用 `../Images/bq.jpg`，要一并带上。
- **篇首章节**：`h1` 篇名 + `h2` 章名 同时出现时（第一篇/第二篇/第三篇/第四篇那 4 个文件），目录标题合并成「篇名 · 章名」，MD 跳过这两个主标题，子标题 h3→`###`、h4→`####`。
- `info.txt` 的顺序按 `chapterIdx` 排（1..N）；`chapterIdx` 与 `chapterUid` 不同（如 uid 29 是第 2 章版权页）。
- 有些章节只有 `cover.xhtml` / `copyright.xhtml`，MD 导出时跳过封面与版权页（共 28 章 → MD 26 篇正文）；EPUB 保留全部 28 个 spine 项。

## 踩过的坑

1. **只看顶层散文件会以为缺章**：28 章只有 7 个章节文件；必须解 `.res`。
2. **`.st` 看着像文本但并不是**：低熵、里面有可见 JSON/样式串（如 `shouji-div2`），是高熵压缩的排版数据；不要试图从 `.st` 提取正文。
3. **`WRBook` 没有正文**：SQLite 里查不到文字，别白费力气；真正内容在 `.res` 解出的 `Text/*.xhtml`。
4. **密码随 vid 变**：把 `--vid` 写死成别的账号的目录会解出乱码/空密码。离线模式必须显式给 `--vid`。
5. **`openssl` 不在 PATH**：需要 `openssl` 命令行；报错时先确认 `openssl version`。
6. **封面下载是网络请求**：离线/受限网络下用本地哈希文件兜底，不要因此失败整个导出。
7. **读取设备数据库要 root**：`sqlite3` 不必在设备上有；把 `WRReader`(+`-wal`/`-shm`) `cp` 到 `/sdcard/_weread_book_tmp/` 再 `adb pull` 到本机用 Python `sqlite3` 打开。
8. **MSYS 路径转换**（Windows Git Bash）：adb 直接由 Python `subprocess` 调用时不受影响；手工在 Git Bash 里调用要 `export MSYS_NO_PATHCONV=1`，`adb pull` 的本地目标用 `C:/...` 正斜杠。
