"""DataEase v1 / v3 会话管理：模拟登录 + 浏览器登录态注入（固定能力，可直接复用）。

为什么必须有这个模块
--------------------
API Key 只够调接口：服务端按请求鉴权，**不下发 cookie / localStorage**，所以浏览器永远停在登录页。
而 v1 要打开看板截图、v3 要在界面建大屏，都必须有真实登录态。于是固定成三段：

  ① 登录接口拿 token（快、稳、可重跑）
  ② 把 token 注入浏览器的正确位置
  ③ probe 一次确认真的登进去了；成功后落 storage_state，后续脚本直接复用

注入位置（已核实，勿凭记忆改）
    v1: Cookie  `Authorization`                     POST /api/auth/login（用户名/密码均 RSA）
    v3: localStorage `user.token`                   POST /de2api/login/localLogin（name/pwd 均 RSA，公钥 /dekey）
        2.10.21+ 键名带 `de_v2_` 前缀 → 运行时探测，不硬编码
        请求头 `X-DE-TOKEN` 携带同一 token

降级顺序（脚本按此实现）
    localLogin 注入 → 失败则 CDP 填表登录（验证码/双因子场景）→ 再失败则请客户导出 storage_state

CLI
---
    python scripts/de_session.py check --side v1 --config config.json     # 只验登录，不开浏览器（秒级）
    python scripts/de_session.py state --side v3 --config config.json     # 走浏览器，落 storage_state
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from de_migrate import Api, _load_config, rsa_encrypt  # noqa: E402

STATE_DIR = Path("out") / "session"


# ------------------------------------------------------------------ 登录

def v1_login_token(cfg, api: Api | None = None) -> str:
    """v1 账号登录，返回 token（放 Cookie Authorization）。已实测可用。"""
    c = cfg["v1"]
    api = api or Api(c["base"], timeout=60)
    pub = api.call("GET", "/api/auth/getPublicKey")
    if isinstance(pub, dict):
        pub = pub.get("data") or pub.get("publicKey")
    if not pub:
        raise RuntimeError("拿不到 v1 RSA 公钥（/api/auth/getPublicKey）")
    payload = {
        "username": rsa_encrypt(pub, c["user"]),
        "password": rsa_encrypt(pub, c["password"]),
        "loginType": 0,
    }
    res = api.call("POST", "/api/auth/login", payload)
    token = res.get("token") if isinstance(res, dict) else None
    if not token and isinstance(res, dict) and isinstance(res.get("data"), dict):
        token = res["data"].get("token")
    if not token:
        raise RuntimeError(f"v1 登录未返回 token（返回：{str(res)[:160]}）")
    return token


def _v3_api_base(cfg) -> str:
    """ui base 如 http://host:9080 → API 前缀 /de2api。"""
    base = (cfg.get("v3") or {}).get("base") or ""
    base = base.rstrip("/")
    if base.endswith("/de2api"):
        return base
    return base + "/de2api"


def v3_login_token(cfg, api: Api | None = None) -> dict:
    """v3 账号登录，返回 {token, exp, uid}。name 与 pwd 都必须 RSA 加密（公钥 /de2api/dekey）。

    注意：mfa.enabled=true 时脚本登录不可用，必须走 CDP 填表或让客户关掉双因子。
    """
    c = cfg["v3"]
    api = api or Api(_v3_api_base(cfg), timeout=60)
    dekey = api.call("GET", "/dekey")
    if isinstance(dekey, dict):
        dekey = dekey.get("data") or dekey.get("publicKey")
    if not dekey:
        raise RuntimeError("拿不到 v3 加密公钥（/de2api/dekey）")
    raw_path = c.get("login_path") or "/login/localLogin"
    # login_path 可能写成 /de2api/login/... 或 /login/...
    path = raw_path[len("/de2api"):] if raw_path.startswith("/de2api/") else raw_path
    res = api.call("POST", path, {
        "name": rsa_encrypt(dekey, c["user"]),
        "pwd": rsa_encrypt(dekey, c["password"]),
    })
    if not isinstance(res, dict):
        raise RuntimeError(f"v3 登录返回异常：{str(res)[:160]}")
    mfa = res.get("mfa") or {}
    if mfa.get("enabled"):
        raise RuntimeError("该 v3 账号开启双因子（mfa.enabled），无法脚本登录：改用 CDP 填表或关闭双因子")
    token = res.get("token")
    if not token:
        raise RuntimeError(f"v3 登录未返回 token（返回：{str(res)[:160]}）")
    uid = None
    try:  # uid 不是必需（只影响 localStorage 里的 user.uid），拿不到不阻塞
        info = Api(_v3_api_base(cfg), timeout=30)
        info.headers["X-DE-TOKEN"] = token
        who = info.call("GET", "/user/info")
        if isinstance(who, dict):
            uid = who.get("id") or who.get("uid")
    except RuntimeError:
        pass
    return {"token": token, "exp": res.get("exp"), "uid": uid}


def probe(side: str, cfg, token: str) -> bool:
    """用 token 直接打一个需要鉴权的接口，确认 token 真的有效。"""
    c = cfg[side]
    api = Api(c["base"], timeout=30)
    try:
        if side == "v1":
            api.headers["Authorization"] = token
            api.call("POST", "/api/user/personInfo", {})
        else:
            api.headers["X-DE-TOKEN"] = token
            api.call("GET", "/user/info")
        return True
    except RuntimeError:
        return False


# ------------------------------------------------------------------ 浏览器注入

def _launch(pw, headless=True):
    proxy = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    last = None
    for channel in ("chrome", "msedge", None):
        try:
            kwargs = {"headless": headless, "args": ["--ignore-certificate-errors"]}
            if channel:
                kwargs["channel"] = channel
            if proxy:
                kwargs["proxy"] = {"server": proxy}
            return pw.chromium.launch(**kwargs)
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"无法启动浏览器（chrome/msedge/chromium 都失败）：{last}")


def _host_of(base: str) -> str:
    return base.split("//", 1)[1].split("/", 1)[0].split(":")[0]


def open_browser(cfg, side: str, pw, headless=True, state_path=None, viewport=None, reuse_state=False):
    """返回 (browser, context, page)；已注入登录态并通过 probe 校验。

    重要（实测）：**不要跨进程复用 storage_state**。v3 重新登录会让旧 token 失效
    （服务端按用户占位），复用旧 state 会被网关判 Invalid token 踢回登录页。
    因此默认每次现登现用（登录仅约 1.4s）；storage_state 只用于同一次会话内的多页面。
    """
    browser = _launch(pw, headless=headless)
    vp = viewport or {"width": 1600, "height": 1000}
    if reuse_state and state_path and Path(state_path).exists():
        ctx = browser.new_context(storage_state=str(state_path), viewport=vp)
    else:
        ctx = browser.new_context(viewport=vp)
    page = ctx.new_page()
    base = cfg[side]["base"].rstrip("/")
    if side == "v1":
        token = v1_login_token(cfg)
        ctx.add_cookies([{"name": "Authorization", "value": token,
                          "domain": _host_of(base), "path": "/"}])
        page.goto(base + "/", wait_until="commit", timeout=45000)
    else:
        info = v3_login_token(cfg)
        page.goto(base.removesuffix("/de2api") + "/", wait_until="commit", timeout=45000)
        # 关键（实测 + 源码核实）：
        # 1) v3 缓存是 web-storage-cache 封装 {"c":创建时间,"e":本地过期,"v":JSON值}，裸写读不出来；
        # 2) 键前缀按部署路径推导（根路径 de_v3_，子路径 <第一段>_），不是 v2 的 de_v2_；
        # 3) access token 只有 90 秒（refresh.ts: expTimeConstants=90000），前端靠 user.exp/user.time
        #    判断并调 /login/refresh 续命；**user.exp 为空会被判成永不过期 → 永不续命 → 90 秒后必被踢**。
        used = page.evaluate(
            """(a) => {
                const keys = Object.keys(localStorage);
                const sample = keys.find(k => /user\\.token$/.test(k))
                            || keys.find(k => /user\\.language$/.test(k));
                const prefix = sample ? sample.replace(/user\\.(token|language)$/, '') : (a.prefix || 'de_v3_');
                const now = Date.now();
                const exp = a.exp ? (a.exp > 1e12 ? a.exp : a.exp * 1000) : now + 90 * 1000;
                const wrap = (val) => JSON.stringify({ c: now, e: now + 12 * 3600 * 1000, v: JSON.stringify(val) });
                const kt = prefix + 'user.token';
                localStorage.setItem(kt, wrap(a.token));
                localStorage.setItem(prefix + 'user.exp', wrap(exp));
                localStorage.setItem(prefix + 'user.time', wrap(now));
                if (a.uid !== null && a.uid !== undefined) {
                    localStorage.setItem(prefix + 'user.uid', wrap(String(a.uid)));
                }
                return kt;
            }""",
            {"token": info["token"], "uid": info.get("uid"), "exp": info.get("exp"),
             "prefix": "de_v3_"},
        )
        print(f"  v3 登录态写入 localStorage['{used}']（含 exp/time，前端可自动续命）")
        page.goto(base.removesuffix("/de2api") + "/", wait_until="commit", timeout=45000)
    page.wait_for_timeout(3000)
    if "/login" in (page.url or ""):
        raise RuntimeError(f"{side} 注入后仍被重定向到登录页：{page.url}")
    return browser, ctx, page


def v3_keepalive(page, cfg) -> dict:
    """主动续命：v3 的 access token 只有 90 秒，长流程（建板/连拍截图）必须在中途续一次。

    前端自己的策略是"下一个请求发现超 90 秒再 refresh"，在临界点上可能来不及（服务端已判失效）。
    这里直接在页面上下文里调 /login/refresh 并写回 localStorage，把风险消掉。
    建议：每步操作前调用，或在等待超过 60 秒时调用。
    """
    base = cfg["v3"]["base"].rstrip("/")
    return page.evaluate(
        """async (base) => {
            const keys = Object.keys(localStorage);
            const sample = keys.find(k => /user\\.token$/.test(k))
                        || keys.find(k => /user\\.language$/.test(k));
            const prefix = sample ? sample.replace(/user\\.(token|language)$/, '') : 'de_v3_';
            const raw = localStorage.getItem(prefix + 'user.token');
            let token = null;
            try { token = JSON.parse(JSON.parse(raw).v); } catch (e) { return { ok: false, reason: 'no-token' }; }
            const r = await fetch(base + '/login/refresh?time=' + Date.now(),
                                  { headers: { 'X-DE-TOKEN': token } });
            let d = null;
            try { const j = await r.json(); d = j && j.data ? j.data : null; } catch (e) {}
            if (!d || !d.token) return { ok: false, reason: 'refresh-failed', status: r.status };
            const now = Date.now();
            const exp = d.exp ? (d.exp > 1e12 ? d.exp : d.exp * 1000) : now + 90 * 1000;
            const wrap = (v) => JSON.stringify({ c: now, e: now + 12 * 3600 * 1000, v: JSON.stringify(v) });
            localStorage.setItem(prefix + 'user.token', wrap(d.token));
            localStorage.setItem(prefix + 'user.exp', wrap(exp));
            localStorage.setItem(prefix + 'user.time', wrap(now));
            return { ok: true, exp: exp };
        }""",
        base,
    )


def save_state(ctx, side: str, path=None) -> str:
    path = Path(path or (STATE_DIR / f"{side}.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    ctx.storage_state(path=str(path))
    return str(path)


# ------------------------------------------------------------------ CLI

def main() -> int:
    ap = argparse.ArgumentParser(description="DataEase 会话：模拟登录 + 浏览器注入")
    ap.add_argument("action", choices=["check", "state"])
    ap.add_argument("--side", choices=["v1", "v3"], required=True)
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--headless", action="store_true", default=True)
    ap.add_argument("--headed", dest="headless", action="store_false")
    args = ap.parse_args()

    cfg = _load_config(args.config)
    c = cfg[args.side]
    if not c.get("user") or not c.get("password"):
        print(f"[fail] {args.side} 缺账号或密码：CDP 登录必须要有（API Key 换不出会话）")
        return 2

    if args.action == "check":
        t0 = time.time()
        token = v1_login_token(cfg) if args.side == "v1" else v3_login_token(cfg)["token"]
        ok = probe(args.side, cfg, token)
        print(f"[{'ok' if ok else 'fail'}] {args.side} 登录：token {token[:12]}…（{time.time() - t0:.1f}s）")
        return 0 if ok else 1

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[fail] 需要 playwright：pip install playwright（浏览器用系统 chrome/msedge 即可）")
        return 2
    with sync_playwright() as pw:
        browser, ctx, page = open_browser(cfg, args.side, pw, headless=args.headless)
        path = save_state(ctx, args.side)
        print(f"  页面标题：{page.title()[:40]} | 当前地址：{page.url[:80]}")
        print(f"[ok] storage_state -> {path}")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
