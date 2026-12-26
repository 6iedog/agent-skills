"""列出微信读书本地已下载/已缓存的电子书。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wb  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="列出微信读书本地缓存的电子书")
    ap.add_argument("--vid", help="用户 ID（databases 下的数字目录）；默认自动探测")
    ap.add_argument("--work", type=Path, default=wb.WORK, help="本机工作目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args()

    wb.connect()
    vid = a.vid or wb.find_vid()
    rows = wb.list_offline(a.work, vid=vid)
    if not rows:
        print("本地没有已缓存的电子书（OfflineBook 为空）。先在 App 里打开并下载一本书。")
        return 0
    if a.json:
        import json
        print(json.dumps({"vid": vid, "books": rows}, ensure_ascii=False, indent=1))
        return 0
    print(f"vid = {vid}，本地已缓存电子书 {len(rows)} 本：\n")
    print(f"{'bookId':<14} {'已下载/总章':<12} {'状态':<6} 书名 / 作者")
    print("-" * 78)
    for r in rows:
        prog = f"{r['downloaded'] or 0}/{r['total'] or 0}"
        status = "完成" if r.get("status") == 2 else str(r.get("status"))
        title = r.get("title") or "(未知书名)"
        author = r.get("author") or ""
        print(f"{r['bookId']:<14} {prog:<12} {status:<6} {title}" + (f" / {author}" if author else ""))
    print("\n用 export.py --book <bookId 或书名关键词> --out <目录> 导出 EPUB + Markdown。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
