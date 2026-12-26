"""把微信读书本地缓存的电子书解密并导出为 EPUB + Markdown。

用法：
    python export.py --book <bookId> --out "D:/Books/<书名>"
    python export.py --book <书名关键词> --out "D:/Books/<书名>"
    python export.py --source <本机已拉取的 books/<bookId> 目录> --vid <vid> --title <书名> --out <目录>
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wb  # noqa: E402


def resolve_book(target: str, rows: list[dict]) -> dict:
    by_id = [r for r in rows if r["bookId"] == target]
    if by_id:
        return by_id[0]
    hits = [r for r in rows if target.lower() in (r.get("title") or "").lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SystemExit(f"没有匹配「{target}」的本地缓存书。先跑 list.py 看有哪些已缓存的书，或在 App 里下载该书。")
    lines = [f"「{target}」匹配到多本，请用 bookId 指定："]
    for r in hits:
        lines.append(f"  {r['bookId']}  {r['title']} / {r.get('author', '')}")
    raise SystemExit("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description="解密微信读书本地缓存电子书并导出 EPUB/Markdown")
    ap.add_argument("--book", help="bookId 或书名关键词（设备模式必填）")
    ap.add_argument("--out", required=True, type=Path, help="输出目录")
    ap.add_argument("--vid", help="用户 ID（databases 下的数字目录），默认自动探测")
    ap.add_argument("--source", type=Path, help="离线模式：本机已拉取的 books/<bookId> 目录")
    ap.add_argument("--title", help="离线模式下指定书名")
    ap.add_argument("--author", help="离线模式下指定作者")
    ap.add_argument("--work", type=Path, default=wb.WORK, help="本机工作目录（缓存/解密中间物）")
    ap.add_argument("--formats", default="epub,md", help="导出格式，逗号分隔：epub,md，默认两者")
    a = ap.parse_args()

    formats = {x.strip().lower() for x in a.formats.split(",") if x.strip()}
    if not formats <= {"epub", "md"}:
        raise SystemExit("--formats 只支持 epub,md")

    if a.source:
        book_dir = a.source.resolve()
        if not a.vid:
            raise SystemExit("离线模式（--source）必须同时给 --vid（databases 下的数字目录）")
        vid = a.vid
        book_id = book_dir.name
        meta = {"bookId": book_id, "title": a.title or book_id, "author": a.author or ""}
    else:
        if not a.book:
            raise SystemExit("请给 --book <bookId 或书名关键词>（或离线模式用 --source）")
        wb.connect()
        vid = a.vid or wb.find_vid()
        rows = wb.list_offline(a.work, vid=vid)
        chosen = resolve_book(a.book, rows)
        book_id = chosen["bookId"]
        meta = {
            "bookId": book_id,
            "title": chosen.get("title") or a.title or book_id,
            "author": chosen.get("author") or a.author or "",
        }
        print(f"书本：{meta['title']} / {meta['author']}  (bookId={book_id}, vid={vid})")
        print("拉取书籍缓存…")
        book_dir = wb.pull_book_dir(vid, book_id, a.work)
        if not meta["title"] or meta["title"] == book_id:
            m2 = wb.book_meta(book_id, a.work)
            meta["title"] = m2.get("title") or meta["title"]
            meta["author"] = m2.get("author") or meta["author"]

    print(f"解密 .res 包：{book_dir}")
    extracted = a.work / "extracted" / book_id
    chapters = wb.extract_book(book_dir, vid, extracted)
    print(f"  -> {len(chapters)} 章")

    cover = wb.find_cover(book_dir, extracted, a.work, book_id)
    print(f"  封面：{cover.name if cover else '未找到（EPUB 将没有封面图）'}")

    a.out.mkdir(parents=True, exist_ok=True)
    stem = wb._safe_name(meta["title"])

    if "epub" in formats:
        epub = a.out / f"{stem}.epub"
        n = wb.build_epub(meta, chapters, extracted, cover, epub)
        print(f"EPUB: {epub}  ({epub.stat().st_size} bytes, {n} 章)")

    if "md" in formats:
        md = a.out / f"{stem}.md"
        n, chars = wb.build_md(meta, chapters, extracted, md)
        print(f"MD:   {md}  ({md.stat().st_size} bytes, {n} 章, {chars} 字)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
