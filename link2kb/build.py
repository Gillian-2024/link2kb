"""raw → kb Markdown。md 是派生物，每次全量重建；同时生成按作者目录 README.md 与跨平台主题索引 TOPICS.md。

每篇结构：frontmatter → 摘要 → 要点 → 正文 → 图片文字 → 视频转写（纠错版 + 改字清单 + 折叠原文）→ 图片。
frontmatter 放检索与溯源需要的字段，OpenViking 入库后按这些字段过滤。
"""
import json
import re
import shutil
from datetime import datetime

from . import config
from .media import NO_SPEECH, item_dirs, load

PLATFORM_CN = {"xiaohongshu": "小红书"}


def slug(s):
    return re.sub(r"[^\w一-鿿-]+", "-", s).strip("-")[:40] or "unknown"


def md_path(item):
    date = datetime.fromtimestamp(item["published_at"]).strftime("%Y-%m-%d") if item["published_at"] else "unknown"
    return config.KB / item["platform"] / slug(item["author"]["name"] or item["author"]["id"]) / f"{date}-{item['id']}.md", date


def render(d):
    item = load(d)
    ref = json.loads((d / "refined.json").read_text()) if (d / "refined.json").exists() else {}
    ocr = json.loads((d / "ocr.json").read_text()) if (d / "ocr.json").exists() else {}
    transcript = (d / "transcript.txt").read_text() if (d / "transcript.txt").exists() else ""
    out, date = md_path(item)
    rel = lambda p: "../../../" + str(p.relative_to(config.HOME))
    j = lambda v: json.dumps(v, ensure_ascii=False)
    checks = ref.get("checks") or {}
    fm = {
        "title": item["title"], "platform": item["platform"], "author": item["author"]["name"],
        "author_id": item["author"]["id"], "item_id": item["id"], "type": item["type"], "date": date,
        "url": item["url"], "tags": item["tags"], "topics": ref.get("topics") or [],
        **{k: item["stats"].get(k) for k in ("likes", "collects", "comments")},
        "fetched": datetime.fromtimestamp((d / "item.json").stat().st_mtime).strftime("%Y-%m-%d"),
    }
    lines = ["---", *[f"{k}: {j(v)}" for k, v in fm.items()], "---", "", f"# {item['title'] or '(无标题)'}", "",
             f"> {PLATFORM_CN.get(item['platform'], item['platform'])} · {item['author']['name']} · {date} · [原文]({item['url']})", ""]
    if ref:
        lines += ["## 摘要", "", ref["summary"], "", "## 要点", ""]
        unanchored = set(checks.get("unanchored_points") or [])
        lines += [f"- {k}" + ("（⚠ 数字未在原文找到）" if k in unanchored else "") for k in ref["key_points"]] + [""]
    lines += ["## 正文", "", item["desc"] or "(无正文)", ""]
    image_text = [(name, ls) for name, ls in (ocr.get("images") or {}).items() if ls]
    if image_text:
        lines += ["## 图片文字（OCR）", ""]
        for name, ls in image_text:
            lines += [f"**{name}**", "", *ls, ""]
    if transcript:
        if NO_SPEECH in transcript:
            lines += ["## 视频转写", "", NO_SPEECH, ""]
        elif ref.get("transcript_fixed"):
            ev = sum(f.get("evidence") == "有佐证" for f in ref["fixes"])
            fixes = "；".join(f"{f['from']}→{f['to']}" + ("" if f.get("evidence") == "有佐证" else "?")
                             for f in ref["fixes"]) or "无"
            lines += ["## 视频转写（语音识别 + 画面字幕校对 + AI 纠错）", "", ref["transcript_fixed"], "",
                      f"> 改字 {len(ref['fixes'])} 处，其中 {ev} 处在字幕/正文里有佐证；带 ? 的仅凭上下文：{fixes}", "",
                      "<details><summary>原始语音识别</summary>", "", transcript, "", "</details>", ""]
        else:
            why = checks.get("rewrite_rejected") or "未经 AI 纠错"
            lines += [f"## 视频转写（语音识别，{why}）", "", transcript, ""]
    imgs = sorted(d.glob("img_*"))
    if imgs:
        lines += ["## 图片", ""] + [f"![]({rel(p)})" for p in imgs] + [""]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    return out


def meta(md):
    head = md.read_text().split("---")[1]
    m = {}
    for line in head.strip().splitlines():
        k, _, v = line.partition(": ")
        try:
            m[k] = json.loads(v)
        except json.JSONDecodeError:
            m[k] = v
    return m


def write_indexes():
    notes = sorted(config.KB.glob("*/*/*.md"), reverse=True)
    lines = ["# link2kb 知识库", "", "由 link2kb 自动生成，勿手改。另见 [主题索引](TOPICS.md)、[完整性校验](CHECK.md)。", ""]
    groups = {}
    for md in notes:
        groups.setdefault((md.parts[-3], md.parts[-2]), []).append(md)
    for (platform, author), mds in sorted(groups.items()):
        lines += [f"## {PLATFORM_CN.get(platform, platform)} · {author}（{len(mds)} 篇）", ""]
        for md in mds:
            m = meta(md)
            kind = {"video": "视频", "image": "图文"}.get(m.get("type"), "文章")
            lines.append(f"- {m['date']}｜{kind}｜[{m['title'] or '(无标题)'}]({md.relative_to(config.KB)})")
        lines.append("")
    (config.KB / "README.md").write_text("\n".join(lines))

    topics = {}
    for md in notes:
        for t in meta(md).get("topics") or ["未整理"]:
            topics.setdefault(t, []).append(md)
    other = [md for t in [k for k, v in topics.items() if len(v) < 2] for md in topics.pop(t)]
    if other:
        topics["其他"] = list(dict.fromkeys(other))
    lines = ["# 主题索引", "", "主题由 AI 归类，一篇可属多个主题；只有 1 篇的主题并入「其他」。", ""]
    for t, mds in sorted(topics.items(), key=lambda x: (x[0] == "其他", -len(x[1]))):
        lines += [f"## {t}（{len(mds)} 篇）", ""]
        for md in mds:
            m = meta(md)
            lines.append(f"- {m['date']}｜{m['author']}｜[{m['title'] or '(无标题)'}]({md.relative_to(config.KB)})")
        lines.append("")
    (config.KB / "TOPICS.md").write_text("\n".join(lines))


def build_all():
    wanted = {render(d) for d in item_dirs()}
    for md in config.KB.glob("*/*/*.md"):  # 原始数据删了，成稿也跟着删
        if md not in wanted:
            md.unlink()
    for p in config.KB.iterdir():
        if p.is_dir() and not any(p.rglob("*.md")):
            shutil.rmtree(p)
    write_indexes()
    print(f"[build] {len(wanted)} 篇", flush=True)
