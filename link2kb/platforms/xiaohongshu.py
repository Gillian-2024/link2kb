"""小红书：Playwright 拟人化浏览，从页面内嵌的 window.__INITIAL_STATE__ 取数据。

- 单线程、随机停顿、滚动浏览；登录态持久化在 PROFILE，失效时弹系统通知等扫码
- 不调私有签名接口、不注入 Cookie；只读已登录浏览器本来就看得到的公开内容
- 支持链接：xhslink.com 短链、/explore/<id>、/discovery/item/<id>、/user/profile/<uid>/<id>、/user/profile/<uid>
"""
import asyncio
import json
import random
import re
import subprocess

import httpx

from .. import config
from . import Item, Platform

NOTE_ID = r"[0-9a-f]{24}"


async def pause(lo, hi):
    await asyncio.sleep(random.uniform(lo, hi))


class Xiaohongshu(Platform):
    name = "xiaohongshu"
    url_patterns = [r"xhslink\.(com|cn)/", r"xiaohongshu\.com/", r"rednote\.com/"]

    def __init__(self):
        self._pw = self._ctx = self._page = None

    # ---------- 链接解析 ----------
    @staticmethod
    def expand(url):
        if re.search(r"xhslink\.(com|cn)/", url):
            r = httpx.get(url, follow_redirects=False, timeout=15,
                          headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"})
            url = r.headers.get("location", url)
        return url

    def kind(self, url):
        url = self.expand(url)
        if re.search(rf"/(explore|discovery/item)/{NOTE_ID}", url) or re.search(rf"/user/profile/{NOTE_ID}/{NOTE_ID}", url):
            return "item"
        if re.search(rf"/user/profile/{NOTE_ID}", url):
            return "author"
        raise ValueError(f"认不出是笔记还是主页：{url}")

    # ---------- 浏览器 ----------
    async def _browser(self):
        if self._page:
            return self._page
        from playwright.async_api import async_playwright
        self._pw = await async_playwright().start()
        self._ctx = await self._pw.chromium.launch_persistent_context(
            config.PROFILE, headless=False, viewport={"width": 1366, "height": 860}, locale="zh-CN")
        self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
        await self._ensure_login()
        return self._page

    async def close(self):
        if self._ctx:
            await self._ctx.close()
            await self._pw.stop()
        self._pw = self._ctx = self._page = None

    async def _ensure_login(self):
        page = self._page
        await page.goto("https://www.xiaohongshu.com/explore")
        await pause(3, 5)
        for i in range(180):  # 最多等 6 分钟扫码
            if i == 3:
                print("[login-needed] 登录失效，等待扫码", flush=True)
                subprocess.run(["osascript", "-e", 'display notification "登录失效，请在弹出的浏览器里扫码" '
                                                   'with title "link2kb" sound name "Glass"'])
            cookies = await page.context.cookies()
            if any(c["name"] == "web_session" for c in cookies) and not await page.locator(".login-container").count():
                return
            await asyncio.sleep(2)
        raise RuntimeError("扫码超时")

    async def _scroll(self, times):
        for _ in range(times):
            await self._page.mouse.wheel(0, random.randint(400, 900))
            await pause(0.8, 2.5)

    # ---------- 主页 ----------
    async def list_author(self, url):
        url = self.expand(url)
        uid = re.search(rf"/user/profile/({NOTE_ID})", url).group(1)
        page = await self._browser()
        found = {}

        async def on_resp(resp):
            if "/api/sns/web/v1/user_posted" in resp.url:
                try:
                    for n in (await resp.json()).get("data", {}).get("notes", []):
                        found[n["note_id"]] = n.get("xsec_token", "")
                except Exception:
                    pass

        page.on("response", on_resp)
        await page.goto(f"https://www.xiaohongshu.com/user/profile/{uid}")
        await pause(4, 7)
        init = await page.evaluate("""() => { const n = window.__INITIAL_STATE__?.user?.notes;
            const raw = n?._rawValue ?? n?._value ?? n; return JSON.stringify(raw?.[0] ?? []); }""")
        for n in json.loads(init or "[]"):
            nc = n.get("noteCard") or {}
            nid = n.get("id") or nc.get("noteId")
            if nid:
                found.setdefault(nid, n.get("xsecToken") or nc.get("xsecToken", ""))
        stale = 0
        while stale < 4:  # 连续 4 轮滚动没有新笔记，视为到底
            before = len(found)
            await self._scroll(random.randint(2, 4))
            await pause(2, 4)
            stale = stale + 1 if len(found) == before else 0
        page.remove_listener("response", on_resp)
        return uid, [f"https://www.xiaohongshu.com/explore/{nid}?xsec_token={tok}&xsec_source=pc_user"
                     for nid, tok in found.items()]

    # ---------- 单条 ----------
    async def fetch_item(self, url):
        url = self.expand(url)
        nid = re.search(rf"({NOTE_ID})(?:\?|$|/)", url.split("/user/profile/")[-1] if "/user/profile/" in url else url)
        nid = nid.group(1) if nid else re.findall(NOTE_ID, url)[-1]
        token = re.search(r"xsec_token=([^&]+)", url)
        page = await self._browser()
        target = f"https://www.xiaohongshu.com/explore/{nid}"
        if token:
            target += f"?xsec_token={token.group(1)}&xsec_source=pc_user"
        await page.goto(target)
        await pause(3, 6)
        await self._scroll(random.randint(1, 3))
        raw = await page.evaluate("""(nid) => { const m = window.__INITIAL_STATE__?.note?.noteDetailMap;
            const v = m?._rawValue ?? m?._value ?? m; return JSON.stringify(v?.[nid]?.note ?? null); }""", nid)
        note = json.loads(raw or "null")
        if not note or not note.get("noteId"):
            return None
        return to_item(note), note


def pick_video_url(note):
    """stream 的键是编码名（EF4/EF5，旧版 h264/h265），优先 mp4、体积最小。"""
    stream = (((note.get("video") or {}).get("media") or {}).get("stream") or {})
    cands = [x for xs in stream.values() for x in (xs or []) if x.get("masterUrl")]
    cands.sort(key=lambda x: (x.get("format") != "mp4", x.get("size") or 0))
    return cands[0]["masterUrl"] if cands else ""


def to_item(note):
    inter = note.get("interactInfo") or {}
    user = note.get("user") or {}
    num = lambda v: int(v) if str(v).isdigit() else v
    ts = note.get("time")
    return Item(
        id=note["noteId"], platform="xiaohongshu",
        type="video" if note.get("type") == "video" else "image",
        title=note.get("title") or "", desc=note.get("desc") or "",
        url=f"https://www.xiaohongshu.com/explore/{note['noteId']}",
        author={"id": user.get("userId", ""), "name": user.get("nickname", "")},
        published_at=ts // 1000 if ts else None,
        tags=[t["name"] for t in note.get("tagList") or [] if t.get("name")],
        stats={"likes": num(inter.get("likedCount")), "collects": num(inter.get("collectedCount")),
               "comments": num(inter.get("commentCount"))},
        images=[i.get("urlDefault") or i.get("url") for i in note.get("imageList") or []],
        video_url=pick_video_url(note) if note.get("type") == "video" else "",
    )
