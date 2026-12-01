"""截图对账模块：v1 基线截图 / v3 迁移后截图（固定能力，可复用）。

为什么单独成模块
----------------
"迁移成功"的唯一验收口径是人眼可见的截图，接口返回 200 不算数（服务端 FAIL_ON_UNKNOWN_PROPERTIES=false）。
所以把"打开页面 → 等渲染稳定 → 截图 → 落 meta"固化成可重跑的动作，v1 与 v3 共用同一套逻辑。

路由（实测）
    v1 看板预览：<v1.base>/#/preview/<panelId>
    v3 数据大屏：<v3 站点根>/#/screen/index?dvId=<dvId>

CLI
---
    python scripts/de_capture.py baseline --config config.json            # v1 全部看板
    python scripts/de_capture.py verify   --config config.json            # v3 全部 MIG- 大屏
    python scripts/de_capture.py baseline --config config.json --only 某节目
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from de_migrate import _load_config, open_v1, open_v3  # noqa: E402

OUT = Path("out")


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")[:60] or "unnamed"


def _walk(nodes):
    for n in nodes or []:
        if isinstance(n, dict):
            yield n
            yield from _walk(n.get("children"))


def v1_boards(cfg):
    api = open_v1(cfg)
    tree = api.call("POST", "/panel/group/tree", {})
    return [n for n in _walk(tree if isinstance(tree, list) else [])
            if n.get("nodeType") != "folder" and n.get("id")]


def v3_boards(cfg, prefix="MIG-"):
    api = open_v3(cfg)
    tree = api.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
    nodes = tree if isinstance(tree, list) else (tree.get("data") or [])
    return [n for n in _walk(nodes)
            if n.get("nodeType") != "folder" and not n.get("orgRoot")
            and str(n.get("name", "")).startswith(prefix)]


def wait_stable(page, timeout_s=45):
    """等 SPA 渲染稳定：innerText 长度连续两次不变即认为稳定。"""
    last, stable, t0 = -1, 0, time.time()
    while time.time() - t0 < timeout_s:
        page.wait_for_timeout(1500)
        try:
            n = page.evaluate("document.body ? document.body.innerText.length : 0")
        except Exception:
            n = 0
        if n and n == last:
            stable += 1
            if stable >= 2:
                return n
        else:
            stable = 0
        last = n
    return last


def capture(cfg, side, only=None, prefix="MIG-", viewport=None):
    from playwright.sync_api import sync_playwright
    from de_session import open_browser, v3_keepalive

    boards = v1_boards(cfg) if side == "v1" else v3_boards(cfg, prefix)
    if only:
        boards = [b for b in boards if only in str(b.get("name"))]
    if not boards:
        print("没有匹配的看板")
        return 1

    outdir = OUT / ("baseline/v1" if side == "v1" else "verify/v3")
    outdir.mkdir(parents=True, exist_ok=True)
    site = cfg[side]["base"].rstrip("/")
    if side == "v3":
        site = site.removesuffix("/de2api")
    state = OUT / "session" / f"{side}.json"

    used = {}
    ok = 0
    with sync_playwright() as pw:
        # 不复用 state：v3 重新登录会使旧 token 失效（详见 de_session.open_browser 注释）
        browser, ctx, page = open_browser(cfg, side, pw, headless=True,
                                          viewport=viewport or {"width": 1600, "height": 1000})
        for b in boards:
            if side == "v3":
                # access token 仅 90 秒，连拍多块板时每块前主动续命
                keep = v3_keepalive(page, cfg)
                if not keep.get("ok"):
                    print(f"  [warn] 续命失败（{keep.get('reason')}），尝试重新注入…")
                    browser.close()
                    browser, ctx, page = open_browser(cfg, side, pw, headless=True, viewport=vp)
            name = str(b.get("name"))
            used[name] = used.get(name, 0) + 1
            fname = _safe(name) + (f"_{used[name]}" if used[name] > 1 else "")
            url = (f"{site}/#/preview/{b['id']}" if side == "v1"
                   else f"{site}/#/screen/index?dvId={b['id']}")
            t0 = time.time()
            try:
                page.goto(url, wait_until="commit", timeout=45000)
                length = wait_stable(page)
                if "/login" in (page.url or ""):
                    raise RuntimeError("被重定向到登录页，登录态失效")
                png = outdir / f"{fname}.png"
                page.screenshot(path=str(png))
                meta = {"name": name, "id": b.get("id"), "url": page.url,
                        "text_len": length, "seconds": round(time.time() - t0, 1),
                        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                (outdir / f"{fname}.meta.json").write_text(
                    json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                ok += 1
                print(f"[ok] {fname}  文本 {length} 字 / {meta['seconds']}s")
            except Exception as exc:  # noqa: BLE001
                print(f"[fail] {fname}: {str(exc)[:120]}")
        browser.close()
    print(f"\n截图完成 {ok}/{len(boards)} -> {outdir}")
    return 0 if ok == len(boards) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="v1 基线 / v3 迁移后截图")
    ap.add_argument("action", choices=["baseline", "verify"])
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--prefix", default="MIG-")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1000)
    args = ap.parse_args()
    cfg = _load_config(args.config)
    side = "v1" if args.action == "baseline" else "v3"
    return capture(cfg, side, only=args.only or None, prefix=args.prefix,
                   viewport={"width": args.width, "height": args.height})


if __name__ == "__main__":
    sys.exit(main())
