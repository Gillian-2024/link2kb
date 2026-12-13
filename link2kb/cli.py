"""link2kb：一个链接进，一篇可检索的知识出。

  link2kb add <链接或分享口令>...   抓取单条内容（或作者主页的全部内容）并跑完整条流水线
  link2kb subscribe <作者主页链接>   加订阅，并立即抓一遍
  link2kb update [--force]          例行任务：抓订阅作者的增量（距上次成功不足 3 天则跳过）
  link2kb ask "<问题>"              在 OpenViking 里自然语言检索
  link2kb rebuild                   只重跑下游（OCR、纠错、成稿、校验、入库），不抓取
  link2kb check                     只跑完整性校验
"""
import argparse
import asyncio
import json
import random
import re
import subprocess
import sys
import time

from . import config, media, viking
from .build import build_all, md_path
from .check import check_all
from .platforms import extract_url, resolve
from .refine import refine_all

UPDATE_EVERY_H = 68  # 每天定时触发，距上次成功满约 3 天才真正执行（留 4 小时余量）


def notify(msg):
    subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "link2kb"'], check=False)


def save(platform, item, source):
    d = config.RAW / platform / (item.author["id"] or "unknown") / item.id
    d.mkdir(parents=True, exist_ok=True)
    (d / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=2))
    media.download_images(d, item.to_dict())
    (d / "item.json").write_text(json.dumps(item.to_dict(), ensure_ascii=False, indent=2))  # 最后写，作为完成标记
    return d


async def fetch(urls):
    """抓取：单条直接抓，作者主页展开成全部内容；已抓过的跳过。返回新抓到的目录。"""
    new, platforms = [], {}
    try:
        for raw in urls:
            url = extract_url(raw)
            p = platforms.setdefault(resolve(url).name, resolve(url))
            targets = [url]
            if p.kind(url) == "author":
                author_id, targets = await p.list_author(url)
                print(f"[list] {author_id}: {len(targets)} 条", flush=True)
                _remember_listing(raw, url, p.name, author_id, targets)
            for i, t in enumerate(targets):
                if _already(p.name, t):
                    continue
                got = await p.fetch_item(t)
                if not got:
                    print(f"[skip] {t} 详情为空（可能需验证码或已删除）", flush=True)
                    continue
                item, source = got
                new.append(save(p.name, item, source))
                print(f"[ok] {item.id} {item.type} {item.title[:30]}", flush=True)
                if len(targets) > 1:  # 批量时拟人化节奏
                    await asyncio.sleep(random.uniform(8, 20))
                    if (i + 1) % 15 == 0:
                        await asyncio.sleep(random.uniform(90, 180))
    finally:
        for p in platforms.values():
            await p.close()
    return new


def _item_id(url):
    """链接里最后一个 24 位十六进制串是内容 id（小红书）；其他平台接入时在这里扩展。"""
    ids = re.findall(r"[0-9a-f]{24}", url)
    return ids[-1] if ids else ""


def _already(platform, url):
    i = _item_id(url)
    return bool(i) and any(config.RAW.glob(f"{platform}/*/{i}/item.json"))


def _subs():
    return json.loads(config.SUBS.read_text()) if config.SUBS.exists() else []


def _remember_listing(raw, url, platform, author_id, targets):
    """订阅作者：回填 author_id，并记下本次主页上的全部内容 id，供校验漏抓。"""
    subs = _subs()
    for s in subs:
        if s["url"] in (raw, url) or (s["platform"] == platform and s["author_id"] == author_id):
            s["author_id"] = author_id
            s["last_listed"] = [_item_id(t) for t in targets]
    config.SUBS.write_text(json.dumps(subs, ensure_ascii=False, indent=2))


def downstream(sync=True):
    media.download_videos()
    media.transcribe_all()
    media.ocr_all()
    refine_all()
    build_all()
    problems = check_all()
    synced = viking.sync() if sync else None
    return problems, synced


def cmd_add(args):
    new = asyncio.run(fetch(args.urls))
    problems, synced = downstream(sync=not args.no_sync)
    msg = f"新入库 {len(new)} 条；校验问题 {problems} 项" + ("；已同步 OpenViking" if synced else "")
    print(f"== {msg}")
    for d in new:
        print(f"   {md_path(media.load(d))[0]}")


def cmd_subscribe(args):
    url = extract_url(args.url)
    p = resolve(url)
    if p.kind(url) != "author":
        sys.exit("订阅需要作者主页链接")
    subs = [s for s in _subs() if s["url"] != url]
    subs.append({"platform": p.name, "author_id": "", "name": args.name or "", "url": url})  # author_id 首次抓取时回填
    config.SUBS.write_text(json.dumps(subs, ensure_ascii=False, indent=2))
    print(f"[subscribe] {p.name} {url}")
    args.urls, args.no_sync = [url], False
    cmd_add(args)


def cmd_update(args):
    config.LOGS.mkdir(parents=True, exist_ok=True)
    mark = config.LOGS / ".last-success"
    if not args.force and mark.exists() and time.time() - mark.stat().st_mtime < UPDATE_EVERY_H * 3600:
        print("[update] 距上次成功不足 3 天，跳过")
        return
    subs = _subs()
    try:
        new = asyncio.run(fetch([s["url"] for s in subs]))
    except Exception as e:
        notify(f"抓取失败：{e}"[:120])
        raise
    problems, synced = downstream()
    msg = f"订阅 {len(subs)} 个，新增 {len(new)} 条" + (f"；校验问题 {problems} 项，见 kb/CHECK.md" if problems else "") + \
          ("" if synced else "；OpenViking 同步失败")
    print(f"== {msg}")
    notify(msg)
    mark.touch()


def cmd_ask(args):
    hits = viking.ask(args.query, args.n)
    if not hits:
        print("没有命中。确认已入库：link2kb rebuild")
    for score, uri, abstract in hits:
        print(f"{score:.2f}  {uri}\n      {abstract}")


def main():
    ap = argparse.ArgumentParser(prog="link2kb", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="按链接抓取入库")
    a.add_argument("urls", nargs="+")
    a.add_argument("--no-sync", action="store_true", help="不同步 OpenViking")
    a.set_defaults(fn=cmd_add)
    s = sub.add_parser("subscribe", help="订阅作者主页")
    s.add_argument("url")
    s.add_argument("--name", help="订阅显示名")
    s.set_defaults(fn=cmd_subscribe)
    u = sub.add_parser("update", help="抓订阅增量（例行任务）")
    u.add_argument("--force", action="store_true")
    u.set_defaults(fn=cmd_update)
    q = sub.add_parser("ask", help="自然语言检索")
    q.add_argument("query")
    q.add_argument("-n", type=int, default=8)
    q.set_defaults(fn=cmd_ask)
    sub.add_parser("rebuild", help="只重跑下游").set_defaults(fn=lambda a: print(downstream()))
    sub.add_parser("check", help="完整性校验").set_defaults(fn=lambda a: check_all())
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
