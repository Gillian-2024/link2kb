"""完整性校验：逐条核对字段、图片、视频、转写、OCR、整理、成稿，以及订阅作者主页的漏抓。输出 kb/CHECK.md。"""
import json
import subprocess
from datetime import datetime

from . import config
from .build import md_path
from .media import NO_SPEECH, item_dirs, load

MIN_CHARS_PER_SEC = 0.5  # 正常口播约 3-5 字/秒；低于 0.5 且非无人声，视为转写残缺


def duration(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def issues_of(d):
    item, out = load(d), []
    if not (item["title"] or item["desc"]):
        out.append("标题和正文都为空")
    if item["published_at"] is None:
        out.append("缺发布时间")
    imgs = sorted(d.glob("img_*"))
    if len(imgs) != len(item["images"]):
        out.append(f"图片数不符：应 {len(item['images'])}，实 {len(imgs)}")
    out += [f"{p.name} 小于 1KB" for p in imgs if p.stat().st_size < 1024]
    if item["type"] == "video":
        v = d / "video.mp4"
        dur = duration(v) if v.exists() else None
        if dur is None:
            out.append("视频缺失或损坏")
        t = d / "transcript.txt"
        if not t.exists():
            out.append("缺转写")
        elif dur and NO_SPEECH not in t.read_text() and len(t.read_text()) / dur < MIN_CHARS_PER_SEC:
            out.append(f"转写过短：{len(t.read_text())} 字 / {dur:.0f} 秒")
    if not (d / "ocr.json").exists():
        out.append("缺 OCR")
    if not (d / "refined.json").exists():
        out.append("缺 AI 整理")
    if not md_path(item)[0].exists():
        out.append("未生成成稿")
    return item, out


def check_all():
    rows = []
    subs = json.loads(config.SUBS.read_text()) if config.SUBS.exists() else []
    for s in subs:  # 订阅作者：上次主页列表里有、却没抓到的
        listed = set(s.get("last_listed") or [])
        got = {d.name for d in (config.RAW / s["platform"] / s["author_id"]).glob("*") if (d / "item.json").exists()}
        rows += [(s["name"], i, "", "主页列表有但未抓到") for i in sorted(listed - got)]
    dirs = item_dirs()
    bad = 0
    for d in dirs:
        item, iss = issues_of(d)
        rows += [(item["author"]["name"], item["id"], item["title"], i) for i in iss]
        bad += bool(iss)
    lines = [f"# 完整性校验（{datetime.now():%Y-%m-%d %H:%M}）", "",
             f"共 {len(dirs)} 条，有问题 {bad} 条，订阅漏抓 {sum(r[3] == '主页列表有但未抓到' for r in rows)} 条。", ""]
    if rows:
        lines += ["| 作者 | item_id | 标题 | 问题 |", "|---|---|---|---|"]
        lines += [f"| {a} | {i} | {t[:20]} | {p} |" for a, i, t, p in rows]
    else:
        lines.append("全部通过。")
    config.KB.mkdir(parents=True, exist_ok=True)
    (config.KB / "CHECK.md").write_text("\n".join(lines) + "\n")
    print(f"[check] {len(dirs)} 条，问题 {len(rows)} 项", flush=True)
    return len(rows)
