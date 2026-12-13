"""OpenViking 接入：把 kb/ 镜像进 VIKING_URI，并提供自然语言检索。

入库走 `ov add-resource`（同一 --to 再导入时 OpenViking 自己做差异更新）；
只收 *.md，图片等二进制不送去摘要。检索走 `ov find`，限定在 VIKING_URI 子树。
本机 OpenViking 服务只听 127.0.0.1，必须绕开系统代理。
"""
import json
import os
import shutil
import subprocess

from . import config

ENV = {**os.environ, "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}


def available():
    return shutil.which("ov") is not None


def sync():
    if not available():
        print("[viking] 未安装 ov CLI，跳过入库", flush=True)
        return False
    r = subprocess.run(["ov", "add-resource", str(config.KB), "--to", config.VIKING_URI, "--include", "*.md",
                        "--reason", "link2kb 知识库镜像", "--wait"], env=ENV, capture_output=True, text=True)
    ok = r.returncode == 0
    print(f"[viking] 入库 {'完成' if ok else '失败'} → {config.VIKING_URI}" + ("" if ok else f"：{(r.stderr or r.stdout)[-300:]}"),
          flush=True)
    return ok


def ask(query, n=8):
    r = subprocess.run(["ov", "find", query, "-u", config.VIKING_URI, "-n", str(n), "-o", "json"],
                       env=ENV, capture_output=True, text=True)
    body = r.stdout[r.stdout.find("{"):]
    res = json.loads(body).get("result", {}) if body else {}
    hits = []
    for h in res.get("resources") or []:
        uri = h["uri"]
        if uri.endswith((".abstract.md", ".overview.md")):
            continue  # 目录摘要不算命中笔记
        hits.append((h["score"], uri, (h.get("abstract") or "").replace("\n", " ")[:160]))
    return hits
