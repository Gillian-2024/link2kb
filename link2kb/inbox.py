"""只读核对本地小红书链接清单与 link2kb 原件、成稿。无需浏览器或网络。"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from . import config

MAX_BYTES = 5_000_000
ID = r"[0-9a-f]{24}"
PATH = re.compile(rf"/(?:explore|discovery/item|search_result|user/profile/{ID})/({ID})/?", re.I)
HOSTS = {"xiaohongshu.com", "www.xiaohongshu.com", "m.xiaohongshu.com"}
# (有原件, 有成稿)
STATES = {
    (False, False): "待导入",
    (True, False): "待整理",
    (False, True): "缺原文",
    (True, True): "原文与成稿齐全",
}


class InboxError(ValueError):
    """可以安全输出的清单错误。"""


def note_id(url):
    """仅匹配完整链接，不展开短链，也不回显分享参数。"""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or parts.netloc.lower() not in HOSTS:
        return None
    match = PATH.fullmatch(parts.path)
    return match[1].lower() if match else None


def entries(path):
    """一行或一个 feed 条目作为一个候选。不同 ID 的多链接条目留给人工核对。"""
    if path.is_symlink() or not path.is_file():
        raise InboxError("需要普通文件")
    suffix = path.suffix.lower()
    if suffix not in {".txt", ".xml", ".rss", ".atom"}:
        raise InboxError("不支持的格式")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise InboxError("超过 5 MB")
    text = data.decode("utf-8-sig")
    if suffix == ".txt":
        return [[line] for line in text.splitlines() if line.strip()]
    if re.search(r"<!DOCTYPE|<!ENTITY|\x00", text, re.I):
        raise InboxError("不支持的 XML")
    return [
        [node.get("href") or node.text or "" for node in item
         if node.tag.split("}")[-1] in {"link", "guid", "id"}]
        for item in ET.fromstring(text).iter() if item.tag.split("}")[-1] in {"item", "entry"}
    ]


def local_ids(home):
    raw, drafts = set(), set()
    for path in (home / "data/raw/xiaohongshu").glob("*/*/item.json"):
        if re.fullmatch(ID, path.parent.name, re.I) and path.is_file() and path.stat().st_size:
            raw.add(path.parent.name.lower())
    for path in (home / "kb/xiaohongshu").glob("*/*.md"):
        match = re.fullmatch(rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|unknown)-({ID})", path.stem, re.I)
        if match and path.is_file() and path.stat().st_size:
            drafts.add(match[1].lower())
    return raw, drafts


def scan(paths, home):
    seen, errors = set(), []
    duplicates = 0
    for source, path in enumerate(paths, 1):
        try:
            items = entries(path)
            if not items:
                raise InboxError("空清单")
        except (ValueError, OSError, ET.ParseError) as exc:
            # 解析错误可能包含本地路径、原文或链接参数。
            errors.append({"source": source, "error": str(exc) if isinstance(exc, InboxError) else type(exc).__name__})
            continue
        for row, entry in enumerate(items, 1):
            ids = {nid for link in entry if (nid := note_id(link))}
            if len(ids) != 1:
                errors.append({"source": source, "entry": row, "error": "多个笔记 ID" if ids else "缺完整链接"})
                continue
            nid = ids.pop()
            if nid in seen:
                duplicates += 1
            seen.add(nid)
    raw, drafts = local_ids(home)
    groups = {state: [] for state in STATES.values()}
    for nid in sorted(seen):
        state = STATES[nid in raw, nid in drafts]
        groups[state].append(nid)
    return {"去重后": len(seen), "重复": duplicates, "需核对": errors, "状态": groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="UTF-8 的 TXT 或 RSS/Atom 导出")
    args = parser.parse_args()
    try:
        result = scan(args.files, config.HOME)
    except OSError:
        sys.exit("无法读取本地归档，请检查目录权限。")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["需核对"]))


if __name__ == "__main__":
    sys.exit(main())
