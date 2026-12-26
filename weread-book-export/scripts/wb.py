"""微信读书 Android 本地缓存电子书：探测、拉取、解密、导出（公共库）。

只读设备缓存；所有产物写到本机工作目录。
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ADB = os.environ.get("ADB", "adb")
SERIAL = os.environ.get("WEREAD_SERIAL", "127.0.0.1:5555")
WORK = Path(os.environ.get("WEREAD_BOOK_WORK", str(Path.home() / ".weread-book")))
PKG = "com.tencent.weread"
DEV_TMP = "/sdcard/_weread_book_tmp"

# 从 vid 派生 Zip 密码的映射表（见 references/cache-and-crypto.md）
REMAP = [0x2D, 0x50, 0x56, 0xD7, 0x72, 0x53, 0xBF, 0x22, 0xFB, 0x20]


# ---------------- adb ----------------

def _adb_bin() -> str:
    if os.path.isabs(ADB) and Path(ADB).exists():
        return ADB
    found = shutil.which(ADB)
    if found:
        return found
    for p in (
        r"C:\Develop\AndroidSDK\platform-tools\adb.exe",
        os.path.expanduser("~/Android/Sdk/platform-tools/adb"),
        "/usr/local/bin/adb",
    ):
        if Path(p).exists():
            return p
    raise RuntimeError("找不到 adb，请设置环境变量 ADB 指向 adb 可执行文件")


def adb(*args: str, timeout: int = 90, check: bool = True) -> str:
    cmd = [_adb_bin(), "-s", SERIAL, *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"adb 失败: {' '.join(args)}\n{p.stdout}\n{p.stderr}")
    return p.stdout


def connect() -> None:
    bin_ = _adb_bin()
    if ":" in SERIAL:  # 模拟器/网络设备，先连一下
        subprocess.run([bin_, "connect", SERIAL], capture_output=True, text=True, timeout=20)
    out = subprocess.run([bin_, "-s", SERIAL, "get-state"], capture_output=True, text=True, timeout=20)
    if out.stdout.strip() != "device":
        raise RuntimeError(
            f"设备 {SERIAL} 不可用：{out.stdout.strip()} {out.stderr.strip()}\n"
            "先启动模拟器或执行 adb connect <ip>:<port>，或设 WEREAD_SERIAL 指定设备。"
        )


def sh(cmd: str, timeout: int = 60, check: bool = True) -> str:
    return adb("shell", cmd, timeout=timeout, check=check)


def su(inner: str, timeout: int = 60, check: bool = True) -> str:
    # 外层单引号包住，内层单引号转义
    escaped = inner.replace("'", "'\\''")
    return sh(f"su -c '{escaped}'", timeout=timeout, check=check)


def pull(remote: str, local: Path) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    adb("pull", remote, str(local), timeout=180)


# ---------------- 设备侧探测 ----------------

def find_vid() -> str:
    """databases/ 下的纯数字目录就是用户 vid。"""
    out = su(f"ls /data/data/{PKG}/databases/ 2>/dev/null", check=False)
    cands = []
    for d in out.split():
        if d.isdigit() and su(f"test -d /data/data/{PKG}/databases/{d}/books && echo ok", check=False).strip() == "ok":
            cands.append(d)
    if not cands:
        raise RuntimeError("没找到 books 目录：设备可能未 root、未登录微信读书，或还没下载过任何书")
    if len(cands) > 1:
        print(f"[warn] 发现多个 vid 目录 {cands}，使用 {cands[0]}（可用 --vid 指定）", file=sys.stderr)
    return cands[0]


def pull_reader_db(work: Path = WORK) -> Path:
    """把 WRReader 数据库（含 wal）拉到本机，用于查询书架与离线书籍。"""
    dbdir = work / "db"
    dbdir.mkdir(parents=True, exist_ok=True)
    sh(f"mkdir -p {DEV_TMP}")
    for name in ("WRReader", "WRReader-wal", "WRReader-shm"):
        dst = dbdir / name
        if dst.exists():
            dst.unlink()
        su(f"cp /data/data/{PKG}/databases/{find_vid()}/{name} /sdcard/_weread_book_tmp/{name} 2>/dev/null", check=False)
        if sh(f"test -f /sdcard/_weread_book_tmp/{name} && echo ok", check=False).strip() == "ok":
            pull(f"/sdcard/_weread_book_tmp/{name}", dst)
    db = dbdir / "WRReader"
    if not db.exists():
        raise RuntimeError("拉取 WRReader 数据库失败")
    return db


def list_offline(work: Path = WORK, vid: str | None = None) -> list[dict]:
    """列出本地已下载/已缓存的电子书（OfflineBook + Book 元信息）。"""
    if vid is None:
        connect()
    # 若调用方已 connect 并给了 vid，也可直接用；此处统一拉取
    if vid:
        dbdir = work / "db"
        dbdir.mkdir(parents=True, exist_ok=True)
        sh(f"mkdir -p {DEV_TMP}")
        for name in ("WRReader", "WRReader-wal", "WRReader-shm"):
            su(f"cp /data/data/{PKG}/databases/{vid}/{name} /sdcard/_weread_book_tmp/{name} 2>/dev/null", check=False)
            if sh(f"test -f /sdcard/_weread_book_tmp/{name} && echo ok", check=False).strip() == "ok":
                pull(f"/sdcard/_weread_book_tmp/{name}", dbdir / name)
        db = dbdir / "WRReader"
    else:
        db = pull_reader_db(work)
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        SELECT o.bookId AS bookId,
               COALESCE(b.title, '') AS title,
               COALESCE(b.author, '') AS author,
               o.downloadedChapterCount AS downloaded,
               o.wholeChapterCount AS total,
               o.downloadPercent AS percent,
               o.status AS status,
               o.type AS type
        FROM OfflineBook o
        LEFT JOIN (
            SELECT bookId, MIN(title) AS title, MIN(author) AS author
            FROM Book GROUP BY bookId
        ) b ON b.bookId = o.bookId
        ORDER BY title
        """
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def book_meta(book_id: str, work: Path = WORK) -> dict:
    """从已拉取的 WRReader 查书名/作者。"""
    db = work / "db" / "WRReader"
    if not db.exists():
        return {"bookId": book_id, "title": "", "author": ""}
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    r = con.execute(
        "SELECT title, author FROM Book WHERE bookId=? ORDER BY id LIMIT 1", (book_id,)
    ).fetchone()
    con.close()
    return {"bookId": book_id, "title": r["title"] if r else "", "author": r["author"] if r else ""}


def pull_book_dir(vid: str, book_id: str, work: Path = WORK) -> Path:
    """把设备上 books/<bookId>/ 打包拉回本机并解包。"""
    cache = work / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    local = cache / book_id
    if local.exists():
        shutil.rmtree(local)
    sh(f"mkdir -p {DEV_TMP}")
    su(
        f"cd /data/data/{PKG}/databases/{vid}/books && tar cf /sdcard/_weread_book_tmp/book.tar {book_id}"
    )
    tar = cache / f"{book_id}.tar"
    pull(f"/sdcard/_weread_book_tmp/book.tar", tar)
    with tarfile.open(tar) as tf:
        tf.extractall(cache)
    tar.unlink(missing_ok=True)
    if not local.is_dir():
        raise RuntimeError(f"解包后没有找到目录 {local}")
    return local


# ---------------- 解密 .res ----------------

def derive_key_iv(vid: str) -> tuple[bytes, bytes]:
    r = [REMAP[int(c)] for c in str(vid)]
    k36 = bytes(r[i % len(r)] for i in range(36))
    return k36[:16], k36[16:32]


def aes_cbc_decrypt(blk: bytes, key: bytes, iv: bytes) -> bytes:
    openssl = shutil.which("openssl")
    if not openssl:
        raise RuntimeError("需要本机有 openssl 命令行（用于 AES-128-CBC 解出 Zip 密码）")
    p = subprocess.run(
        [openssl, "enc", "-aes-128-cbc", "-d", "-K", key.hex(), "-iv", iv.hex(), "-nopad"],
        input=blk, capture_output=True,
    )
    if p.returncode != 0:
        raise RuntimeError("openssl 解密失败: " + p.stderr.decode("utf-8", "replace"))
    return p.stdout


def decrypt_res(path: Path, key: bytes, iv: bytes) -> tuple[str, zipfile.ZipFile]:
    raw = path.read_bytes()
    if raw[:4] != bytes.fromhex("a344fe40"):
        raise ValueError(f"{path.name}: 不是 .res 魔数 a344fe40")
    chapter_len = struct.unpack(">I", raw[4:8])[0]
    off = 8 + 4 * chapter_len
    field = struct.unpack(">I", raw[off:off + 4])[0]
    enc = raw[off + 4:off + 20]
    zip_len = struct.unpack(">Q", raw[off + 20:off + 28])[0]
    pwd = "".join(chr(c) for c in aes_cbc_decrypt(enc, key, iv) if 32 <= c <= 126)
    zdata = raw[off + 28:off + 28 + zip_len]
    z = zipfile.ZipFile(io.BytesIO(zdata))
    z.setpassword(pwd.encode())
    return pwd, z


def extract_book(book_dir: Path, vid: str, out_dir: Path) -> dict:
    """解密目录下所有 .res，解包到 out_dir，返回章节映射 {idx: {...}}。"""
    key, iv = derive_key_iv(vid)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    chapters: dict[int, dict] = {}
    res_files = sorted(p for p in book_dir.iterdir() if p.suffix == ".res" and not p.is_symlink())
    if not res_files:
        raise RuntimeError(f"{book_dir} 里没有可用的 .res 文件（确认书已下载）")
    for p in res_files:
        pwd, z = decrypt_res(p, key, iv)
        names = z.namelist()
        for n in names:
            dst = out_dir / n
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(n))
        if "info.txt" not in names:
            continue
        info = json.loads(z.read("info.txt").decode("utf-8"))
        for ch in info.get("chapters", []):
            chapters[int(ch["chapterIdx"])] = {
                "idx": int(ch["chapterIdx"]),
                "uid": ch.get("chapterUid"),
                "title": ch.get("title") or "",
                "level": ch.get("level", 1),
                "wordCount": ch.get("wordCount"),
                "files": ch.get("files") or [],
            }
    return chapters


# ---------------- XHTML 工具 / 封面 ----------------

HEAD_RE = re.compile(r"<h([1-4])[^>]*>(.*?)</h\1>", re.S)
FOOTNOTE_RE = re.compile(r'<img\s+alt="([^"]*)"\s+class="qqreader-footnote"\s+src="[^"]*"\s*/>', re.S)


def strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    import html
    return html.unescape(s).replace("\u00a0", " ").strip()


def fix_chapter_title(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(第[一二三四五六七八九十百]+[章篇节])\s*(?=\S)", r"\1 ", t)


def detect_title(xhtml_text: str) -> tuple[str, int]:
    """返回 (展示标题, 需跳过的主标题个数)。篇首章会同时有 h1 篇名 + h2 章名。"""
    heads = [(int(m.group(1)), fix_chapter_title(strip_tags(m.group(2))))
             for m in HEAD_RE.finditer(xhtml_text)]
    if not heads:
        return "", 0
    if len(heads) >= 2 and heads[0][0] == 1 and heads[1][0] == 2:
        return heads[0][1] + " · " + heads[1][1], 2
    return heads[0][1], 1


def find_cover(book_dir: Path, extracted: Path, work: Path, book_id: str) -> Path | None:
    """优先下载 cover.xhtml 里的远程封面，失败则在缓存目录找图片文件。"""
    cover_dir = work / "covers"
    cover_dir.mkdir(parents=True, exist_ok=True)
    cover_xhtml = extracted / "Text" / "cover.xhtml"
    if cover_xhtml.exists():
        t = cover_xhtml.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'<img[^>]+src="(https?://[^"]+)"', t)
        if m:
            try:
                req = urllib.request.Request(m.group(1), headers={"User-Agent": "Mozilla/5.0"})
                data = urllib.request.urlopen(req, timeout=20).read()
                if data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n":
                    ext = ".png" if data[:4] == b"\x89PNG" else ".jpg"
                    p = cover_dir / f"{book_id}{ext}"
                    p.write_bytes(data)
                    return p
            except Exception as e:  # noqa: BLE001
                print(f"[warn] 下载封面失败: {e}", file=sys.stderr)
    # 兜底：目录顶层没有扩展名的大图片文件（微信读书常把封面按哈希存）
    best = None
    for p in book_dir.iterdir():
        if not p.is_file() or p.suffix == ".res" or p.suffix in (".st", ".tar", ".seg"):
            continue
        if p.stat().st_size < 10_000:
            continue
        head = p.read_bytes()[:8]
        if head[:2] == b"\xff\xd8":
            ext = ".jpg"
        elif head[:4] == b"\x89PNG":
            ext = ".png"
        else:
            continue
        if best is None or p.stat().st_size > best[0]:
            best = (p.stat().st_size, p, ext)
    if best:
        dst = cover_dir / f"{book_id}{best[2]}"
        shutil.copy(best[1], dst)
        return dst
    return None


# ---------------- EPUB 构建 ----------------

def convert_xhtml_for_epub(text: str, cid: int, title: str) -> tuple[str, int]:
    """脚注 img -> EPUB aside 脚注；清掉 XHTML1.1 外部 DTD；补 epub 命名空间。"""
    import html as _html
    notes = []

    def repl(m):
        alt = _html.unescape(m.group(1)).strip()
        k = len(notes) + 1
        nid, rid = f"fn{cid}_{k}", f"ref{cid}_{k}"
        notes.append((nid, rid, alt))
        return f'<sup><a epub:type="noteref" href="#{nid}" id="{rid}">[{k}]</a></sup>'

    text = FOOTNOTE_RE.sub(repl, text)
    if notes:
        asides = "\n".join(
            f'<aside epub:type="footnote" id="{nid}"><p>{_html.escape(alt)} '
            f'<a href="#{rid}">↩</a></p></aside>'
            for nid, rid, alt in notes
        )
        text = text.replace("</body>", "\n" + asides + "\n</body>", 1)
    text = re.sub(r"<!DOCTYPE html PUBLIC[^>]*>", "<!DOCTYPE html>", text, count=1)
    if "xmlns:epub=" not in text:
        text = text.replace(
            '<html xmlns="http://www.w3.org/1999/xhtml">',
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">',
            1,
        )
    return text, len(notes)


def _esc(s: str) -> str:
    import html as _html
    return _html.escape(s, quote=False)


def _safe_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", s).strip() or "book"


def build_epub(meta: dict, chapters: dict, extracted: Path, cover_path: Path | None, out_path: Path) -> int:
    tmp = out_path.with_suffix(".epub.build")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "META-INF").mkdir(parents=True)
    for sub in ("Text", "Styles", "Images"):
        (tmp / "OEBPS" / sub).mkdir(parents=True)

    (tmp / "mimetype").write_text("application/epub+zip", encoding="ascii")
    (tmp / "META-INF" / "container.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        ' <rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles>\n</container>\n',
        encoding="utf-8",
    )

    css = extracted / "Styles" / "stylesheets.css"
    if css.exists():
        shutil.copy(css, tmp / "OEBPS" / "Styles" / "stylesheets.css")
    manifest = ['<item id="css" href="Styles/stylesheets.css" media-type="text/css"/>'] if css.exists() else []
    cover_href = None
    if cover_path and cover_path.exists():
        ext = cover_path.suffix.lower() or ".jpg"
        cover_name = "cover" + ext
        shutil.copy(cover_path, tmp / "OEBPS" / "Images" / cover_name)
        mt = "image/png" if ext == ".png" else "image/jpeg"
        manifest.append(f'<item id="cover-img" href="Images/{cover_name}" media-type="{mt}" properties="cover-image"/>')
        cover_href = f"../Images/{cover_name}"

    img_dir = extracted / "Images"
    if img_dir.is_dir():
        for im in sorted(img_dir.iterdir()):
            if not im.is_file():
                continue
            shutil.copy(im, tmp / "OEBPS" / "Images" / im.name)
            mt = "image/png" if im.suffix.lower() == ".png" else "image/jpeg"
            manifest.append(f'<item id="img-{im.stem}" href="Images/{im.name}" media-type="{mt}"/>')

    manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')

    spine = []
    toc_entries = []
    for idx in sorted(chapters, key=int):
        ch = chapters[idx]
        if not ch["files"]:
            continue
        fname = Path(ch["files"][0]).name
        src = extracted / "Text" / fname
        if not src.exists():
            print(f"[warn] 缺章节文件 {fname}（章节 {idx}），跳过", file=sys.stderr)
            continue
        text = src.read_text(encoding="utf-8")
        title, _ = detect_title(text)
        title = title or ch["title"]
        xid = f"c{idx}"
        if fname == "cover.xhtml":
            title = "封面"
            if cover_href:
                mm = re.search(r'<img[^>]+src="[^"]+"', text)
                if mm:
                    text = text.replace(mm.group(0), f'<img alt="封面" src="{cover_href}"/>')
        elif fname == "copyright.xhtml":
            title = "版权信息"
        text, _ = convert_xhtml_for_epub(text, idx, title)
        (tmp / "OEBPS" / "Text" / fname).write_text(text, encoding="utf-8")
        manifest.append(f'<item id="{xid}" href="Text/{fname}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="{xid}"/>')
        toc_entries.append((fname, title.strip()))

    lis = "\n".join(f'    <li><a href="Text/{fn}">{_esc(t)}</a></li>' for fn, t in toc_entries)
    (tmp / "OEBPS" / "nav.xhtml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">\n'
        '<head><meta charset="utf-8"/><title>目录</title></head>\n<body>\n'
        '  <nav epub:type="toc" id="toc"><h1>目录</h1>\n   <ol>\n' + lis + '\n   </ol>\n  </nav>\n'
        '</body>\n</html>\n', encoding="utf-8",
    )
    pts = []
    for i, (fn, t) in enumerate(toc_entries, 1):
        pts.append(f'<navPoint id="np{i}" playOrder="{i}"><navLabel><text>{_esc(t)}</text></navLabel>'
                   f'<content src="Text/{fn}"/></navPoint>')
    (tmp / "OEBPS" / "toc.ncx").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        f'<head><meta name="dtb:uid" content="weread:{_esc(str(meta["bookId"]))}"/></head>\n'
        f'<docTitle><text>{_esc(meta["title"])}</text></docTitle>\n<navMap>\n' + "\n".join(pts) + '\n</navMap>\n</ncx>\n',
        encoding="utf-8",
    )

    modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    extra = ""
    if meta.get("publisher"):
        extra += f'  <dc:publisher>{_esc(meta["publisher"])}</dc:publisher>\n'
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
        ' <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'  <dc:identifier id="bookid">weread:{_esc(str(meta["bookId"]))}</dc:identifier>\n'
        f'  <dc:title>{_esc(meta["title"])}</dc:title>\n'
        f'  <dc:creator>{_esc(meta.get("author") or "")}</dc:creator>\n'
        + extra +
        '  <dc:language>zh-CN</dc:language>\n'
        f'  <meta property="dcterms:modified">{modified}</meta>\n'
        ' </metadata>\n <manifest>\n  ' + "\n  ".join(manifest) + '\n </manifest>\n'
        ' <spine toc="ncx">\n  ' + "\n  ".join(spine) + '\n </spine>\n</package>\n'
    )
    (tmp / "OEBPS" / "content.opf").write_text(opf, encoding="utf-8")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    with zipfile.ZipFile(out_path, "w") as zf:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        zf.writestr(zi, "application/epub+zip")
        for p in sorted(tmp.rglob("*")):
            if p.is_dir():
                continue
            rel = p.relative_to(tmp).as_posix()
            if rel == "mimetype":
                continue
            zf.write(p, rel, compress_type=zipfile.ZIP_DEFLATED)
    shutil.rmtree(tmp, ignore_errors=True)
    return len(toc_entries)


# ---------------- Markdown 转换 ----------------

from html.parser import HTMLParser


class _MD(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.buf: list[str] = []
        self.in_head = False
        self.heading: int | None = None
        self.skip_headings = 0
        self.heading_count = 0
        self.in_p = 0
        self.cur_cid = 0
        self.notes: list[tuple[str, str]] = []
        self.note_idx = 0

    def _flush(self) -> str:
        s = "".join(self.buf).strip()
        self.buf = []
        return s

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "head":
            self.in_head = True
            return
        if self.in_head:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.heading = int(tag[1])
            self.buf = []
        elif tag == "p":
            self._flush()
            self.in_p += 1
            self.buf = []
        elif tag == "br":
            self.buf.append(" ")
        elif tag == "img" and a.get("class") == "qqreader-footnote":
            alt = a.get("alt", "")
            self.note_idx += 1
            nid = f"fn{self.cur_cid}_{self.note_idx}"
            self.notes.append((nid, alt))
            self.buf.append(f"[^{nid}]")

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
            return
        if self.in_head:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            txt = self._flush()
            self.heading_count += 1
            lvl = self.heading
            self.heading = None
            if self.heading_count <= self.skip_headings or not txt:
                return
            level = int(tag[1]) if int(tag[1]) >= 3 else 2
            self.out.append("\n" + "#" * level + " " + fix_chapter_title(txt) + "\n")
        elif tag == "p":
            txt = self._flush()
            self.in_p = max(0, self.in_p - 1)
            if txt:
                self.out.append("\n" + txt + "\n")

    def handle_data(self, data):
        if not self.in_head and (self.heading is not None or self.in_p):
            self.buf.append(data)


def xhtml_to_md(text: str, cid: int, skip_headings: int) -> str:
    c = _MD()
    c.cur_cid = cid
    c.skip_headings = skip_headings
    c.feed(text)
    c.close()
    body = re.sub(r"\n{3,}", "\n\n", "".join(c.out).strip())
    if c.notes:
        body += "\n\n" + "\n".join(f"[^{nid}]: {alt}" for nid, alt in c.notes) + "\n"
    return body


def build_md(meta: dict, chapters: dict, extracted: Path, out_path: Path) -> tuple[int, int]:
    lines = [f"# {meta['title']}", ""]
    if meta.get("author"):
        lines += [f"> 作者：{meta['author']}", ""]
    n_ch = 0
    chars = 0
    for idx in sorted(chapters, key=int):
        ch = chapters[idx]
        if not ch["files"]:
            continue
        fname = Path(ch["files"][0]).name
        src = extracted / "Text" / fname
        if not src.exists() or fname in ("cover.xhtml", "copyright.xhtml"):
            continue
        text = src.read_text(encoding="utf-8")
        title, skip = detect_title(text)
        title = title or ch["title"]
        body = xhtml_to_md(text, idx, skip)
        lines += [f"## {title}", ""]
        if body:
            lines += [body, ""]
        n_ch += 1
        chars += len(re.sub(r"\s+", "", body))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return n_ch, chars
