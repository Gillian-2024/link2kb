"""媒体下载、转写（mlx-whisper）、OCR（RapidOCR）。全部本机运行，结果缓存在条目目录。

条目目录文件：
  item.json        平台适配器产出的统一字段
  source.json      平台原始数据（留证，不参与下游）
  img_NN.<ext>     图片；video.mp4 视频
  transcript.txt   语音转写；无人声写 NO_SPEECH
  ocr.json         {images: {文件名: [行]}, subtitles: [画面字幕行]}
"""
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import config

HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.xiaohongshu.com/"}
NO_SPEECH = "（未识别到人声，视频可能为纯配乐）"
# whisper 在无人声音频上常见的幻觉句
HALLUCINATION_MARKS = ("字幕志愿者", "字幕由", "请不吝点赞", "订阅我的频道", "明镜与点点")
OCR_MIN_SCORE = 0.6


def item_dirs():
    return sorted(p.parent for p in config.RAW.glob("*/*/*/item.json"))


def load(d):
    return json.loads((d / "item.json").read_text())


# ---------- 下载 ----------
def _get(url, path, referer=None):
    if path.exists() or not url:
        return
    url = url if url.startswith("http") else "https:" + url
    tmp = path.with_suffix(path.suffix + ".part")  # 下完再改名，中断不留坏文件
    with httpx.stream("GET", url, headers={**HEADERS, **({"Referer": referer} if referer else {})},
                      timeout=600, follow_redirects=True) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.rename(path)


def download_images(d, item):
    for i, url in enumerate(item["images"]):
        ext = "webp" if item["platform"] == "xiaohongshu" else "jpg"
        _get(url, d / f"img_{i:02d}.{ext}")


def download_videos(workers=4):
    todo = [d for d in item_dirs() if load(d)["video_url"] and not (d / "video.mp4").exists()]

    def one(d):
        try:
            _get(load(d)["video_url"], d / "video.mp4")
            print(f"[video] {d.name}", flush=True)
        except Exception as e:
            print(f"[video-fail] {d.name} {e!r}", flush=True)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, todo))


# ---------- 转写 ----------
def _is_hallucination(text):
    lines = [l for l in text.splitlines() if l.strip()]
    return not lines or all(any(m in l for m in HALLUCINATION_MARKS) for l in lines)


def transcribe_all():
    todo = [d for d in item_dirs() if (d / "video.mp4").exists() and not (d / "transcript.txt").exists()]
    if not todo:
        return
    import mlx_whisper
    for d in todo:
        wav = d / "audio.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(d / "video.mp4"),
                        "-ac", "1", "-ar", "16000", str(wav)], check=True)
        res = mlx_whisper.transcribe(str(wav), path_or_hf_repo=config.WHISPER_MODEL, language="zh",
                                     initial_prompt="以下是普通话的句子，使用简体中文。")
        wav.unlink()
        text = "\n".join(s["text"].strip() for s in res["segments"])
        (d / "transcript.txt").write_text(NO_SPEECH if _is_hallucination(text) else text)
        print(f"[asr] {d.name}", flush=True)


# ---------- OCR ----------
def _ocr_lines(engine, img):
    r = engine(img)
    if not r or not r.txts:
        return []
    return [t.strip() for t, s in zip(r.txts, r.scores) if s >= OCR_MIN_SCORE and t.strip()]


def _is_subtitle(line):
    """画面里的时间码、水印、零碎英文不算字幕：至少 4 字且含 2 个以上汉字。"""
    return len(line) >= 4 and sum("一" <= c <= "鿿" for c in line) >= 2


def _video_subtitles(engine, video, interval=2):
    """每 interval 秒取一帧、只看下方 45%（字幕区），同一句跨帧只记首次出现。"""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf",
                        f"fps=1/{interval},crop=iw:ih*0.45:0:ih*0.55,scale=720:-2", f"{tmp}/f_%05d.jpg"], check=True)
        out, last = [], set()
        for f in sorted(Path(tmp).glob("f_*.jpg")):
            cur = [l for l in _ocr_lines(engine, str(f)) if _is_subtitle(l)]
            out += [l for l in cur if l not in last]
            last = set(cur)
    return out


def ocr_all():
    todo = [d for d in item_dirs() if not (d / "ocr.json").exists()]
    if not todo:
        return
    from PIL import Image
    from rapidocr import RapidOCR
    engine = RapidOCR()
    for d in todo:
        res = {"images": {}, "subtitles": []}
        for img in sorted(d.glob("img_*")):
            tmp = d / "_ocr.png"  # RapidOCR 不直接读 webp
            with Image.open(img) as im:
                im.convert("RGB").save(tmp)
            res["images"][img.name] = _ocr_lines(engine, str(tmp))
            tmp.unlink()
        if (d / "video.mp4").exists():
            res["subtitles"] = _video_subtitles(engine, d / "video.mp4")
        (d / "ocr.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(f"[ocr] {d.name} 图片 {sum(map(len, res['images'].values()))} 行，字幕 {len(res['subtitles'])} 行", flush=True)
