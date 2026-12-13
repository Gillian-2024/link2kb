"""LLM 纠错与整理：转写纠错、摘要、要点、主题。结果写 refined.json，版本号变化才重做。

纠错证据（借鉴 VidKnot 双源交叉校验）：语音识别 + 画面烧录字幕（OCR）两路独立来源，说法不同以字幕用字为准。
模型输出后做三道机器核验，不靠模型自觉：
  1. 每处改字的原词必须出现在原转写里，否则视为虚构改动丢弃；
  2. 改后词若出现在字幕/正文/标题/图片文字里，标「有佐证」，否则标「仅上下文」；
  3. 要点里的数字必须能在材料里找到，找不到的要点标「数字未溯源」（借鉴 red-blue-cp 的原文锚定）；
另外纠错前后去标点字数差超过 15% 视为改写过度，整段弃用，保留原转写。
"""
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import config
from .media import NO_SPEECH, item_dirs, load

VERSION = 2  # 改了提示词或核验规则就加 1，旧结果会被重做
TOPICS = "求职、职场、产品方法、大厂、述职汇报、AI、技术、徒步、户外装备、旅行、手帐、读书、美食、生活"

PROMPT = """你在整理一篇{platform}内容，供个人学习检索。只依据下面给出的材料，不补充外部信息，不评价观点。

【标题】{title}
【正文】{desc}
【标签】{tags}
【图片文字（OCR）】
{image_text}
【视频画面字幕（OCR，按出现顺序，可能缺句或带少量识别噪声）】
{subtitles}
【视频转写（语音识别结果，可能有同音字、断句错误）】
{transcript}

请输出一个 JSON 对象，不要任何其他文字：
{{
  "summary": "3 句以内概括这篇讲了什么",
  "key_points": ["3-6 条要点，每条一句，保留原文中的具体数字、品牌、地点、方法"],
  "topics": ["1-3 个主题词，优先从这些里选：{topics}；都不合适再新起两三个字的短词"],
  "transcript_fixed": "纠错后的完整转写；没有转写时为空字符串",
  "fixes": [{{"from": "原错词", "to": "改后"}}]
}}

纠错规则：
- 只改明显的同音字、错别字、专有名词（品牌、地名、术语）；
- 证据优先级：画面字幕 > 正文/标题/标签/图片文字 > 上下文推断；字幕和转写说法不同时以字幕用字为准，但不要把字幕里有、转写里没有的句子补进来；
- 把半角逗号改成中文标点，按语义分段；
- 不删句、不增句、不改写说法、不润色；「的/地/得」、语气词、口语用法一律不改；拿不准的保持原样，不列进 fixes；
- fixes 列出每一处改字，from 必须与原转写里的字一字不差，同一改动只列一次。"""

PLATFORM_CN = {"xiaohongshu": "小红书笔记"}


def call_llm(prompt):
    base, key = config.llm_gateway()
    body = {"model": config.LLM_MODEL, "max_tokens": 32000, "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(base + "/v1/messages", data=json.dumps(body).encode(), headers={
        "content-type": "application/json", "x-api-key": key, "authorization": f"Bearer {key}",
        "anthropic-version": "2023-06-01"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                resp = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529) and attempt < 3:
                time.sleep(30 * (attempt + 1))  # 限流/网关抖动：退避重试
                continue
            raise
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
        if attempt < 3:
            continue  # 输出截断或格式不对：重试
        raise RuntimeError(f"返回不是完整 JSON（stop_reason={resp.get('stop_reason')}）: {text[:120]}")


def _strip(s):
    return re.sub(r"[\s，。、！？,.!?；;：:“”\"'（）()]", "", s)


def verify(out, transcript, material, evidence):
    for k in ("summary", "key_points", "topics", "transcript_fixed", "fixes"):
        if k not in out:
            raise ValueError(f"缺字段 {k}")
    checks = {"dropped_fixes": [], "fixes_with_evidence": 0, "unanchored_points": [], "rewrite_rejected": ""}
    has_speech = transcript and NO_SPEECH not in transcript
    if not has_speech:
        out["transcript_fixed"], out["fixes"] = "", []
    else:
        a, b = len(_strip(transcript)), len(_strip(out["transcript_fixed"]))
        if a and abs(a - b) / a > 0.15:
            checks["rewrite_rejected"] = f"纠错前后字数差 {abs(a - b) / a:.0%}，超过 15%，保留原转写"
            out["transcript_fixed"], out["fixes"] = "", []
    kept = []
    for f in out["fixes"]:
        src, dst = str(f.get("from", "")), str(f.get("to", ""))
        if not src or src not in transcript:
            checks["dropped_fixes"].append(f)
            continue
        f["evidence"] = "有佐证" if dst and dst in evidence else "仅上下文"
        kept.append(f)
    out["fixes"] = kept
    checks["fixes_with_evidence"] = sum(f["evidence"] == "有佐证" for f in kept)
    nums = lambda t: set(re.findall(r"\d+(?:\.\d+)?", t))
    pool = nums(material)
    checks["unanchored_points"] = [k for k in out["key_points"] if nums(k) - pool]
    out["checks"], out["version"] = checks, VERSION
    return out


def refine_one(d):
    item = load(d)
    transcript = (d / "transcript.txt").read_text() if (d / "transcript.txt").exists() else ""
    ocr = json.loads((d / "ocr.json").read_text()) if (d / "ocr.json").exists() else {}
    image_text = "\n".join(l for v in (ocr.get("images") or {}).values() for l in v)
    subtitles = "\n".join(ocr.get("subtitles") or [])
    prompt = PROMPT.format(
        platform=PLATFORM_CN.get(item["platform"], item["platform"]), title=item["title"] or "(无)",
        desc=item["desc"] or "(无)", tags="、".join(item["tags"]) or "(无)", topics=TOPICS,
        image_text=image_text or "(无)", subtitles=subtitles or "(无)",
        transcript=transcript if transcript and NO_SPEECH not in transcript else "(无)")
    evidence = "\n".join([item["title"], item["desc"], image_text, subtitles])
    try:
        out = verify(call_llm(prompt), transcript, evidence + "\n" + transcript, evidence)
    except Exception as e:
        print(f"[refine-fail] {d.name} {e}", flush=True)
        return
    (d / "refined.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    c = out["checks"]
    print(f"[refine] {d.name} 改字 {len(out['fixes'])}（有佐证 {c['fixes_with_evidence']}，丢弃 {len(c['dropped_fixes'])}），"
          f"数字未溯源要点 {len(c['unanchored_points'])}", flush=True)


def stale(d):
    f = d / "refined.json"
    return not f.exists() or json.loads(f.read_text()).get("version", 1) < VERSION


def refine_all(workers=4, only=None):
    todo = [d for d in item_dirs() if stale(d) and (only is None or d in only)]
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(refine_one, todo))
