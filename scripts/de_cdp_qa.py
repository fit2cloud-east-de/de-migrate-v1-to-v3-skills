#!/usr/bin/env python3
"""迁移后 CDP/浏览器自检（补机器门禁盖不住的「丢三落四」）。

覆盖用户硬性要求：
  1) 图表正常、图例/提示、排序与 v1 一致、同环比、样式基本一致
  2) 不少图、背景一致、不少字、不错位
  3) 可编辑/换数（refreshTime、编辑器可开）
  4) 排版/标题不缺失错位
  5) 实验室卫生：非 MIG 草稿可扫描/清理（默认只扫不删）

用法（config / out 均指向 skill 外的工作区，勿把密钥写进 skill）：
  python scripts/de_cdp_qa.py --config <工作区>/env/config.json \\
      --board-id <id> --zip <v1.zip> --out <工作区>/runs/<run>/qa

  python scripts/de_cdp_qa.py --config <工作区>/env/config.json \\
      --summary <工作区>/runs/<run>/batch_summary.json --out <工作区>/runs/<run>/qa \\
      --scan-drafts

  # 仅实验室：真正删除非 keep 名单的 MIG/试用草稿（禁止对客户正式环境使用）
  python scripts/de_cdp_qa.py --config <工作区>/env/config.lab.json --cleanup-drafts \\
      --keep-id <id1>,<id2> --i-am-lab
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from de_apikey import call  # noqa: E402
from de_app_pipeline import D, INNER_MAP, load_config, parse_maybe, v3_ak, v3_ui  # noqa: E402
from de_verify_migrate import verify_board  # noqa: E402

try:
    from de_session import v3_login_token  # noqa: E402
except Exception:  # pragma: no cover
    v3_login_token = None  # type: ignore


CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def _chrome_bin() -> str | None:
    for p in CHROME_CANDIDATES:
        if Path(p).exists():
            return p
    return None


def _load_v1(zip_path: Path | None) -> dict:
    if not zip_path or not Path(zip_path).exists():
        return {}
    with zipfile.ZipFile(zip_path) as zf:
        det = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
    panel = parse_maybe(det.get("panelData"), [])
    dyn = parse_maybe(det.get("dynamicData"), {})
    style = parse_maybe(det.get("panelStyle"), {})
    return {"panelData": panel if isinstance(panel, list) else [], "dynamicData": dyn if isinstance(dyn, dict) else {}, "panelStyle": style if isinstance(style, dict) else {}, "name": det.get("name")}


def _pm(x: Any) -> Any:
    if isinstance(x, str):
        try:
            return json.loads(x)
        except Exception:
            return x
    return x


def _axis_sort_map(ch: dict) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for axn in ("xaxis", "yaxis", "xaxisExt", "yaxisExt", "xAxis", "yAxis", "xAxisExt", "yAxisExt"):
        ax = _pm(ch.get(axn) or [])
        if not isinstance(ax, list) or not ax:
            continue
        key = axn.lower().replace("axis", "Axis").replace("xaxis", "xAxis").replace("yaxis", "yAxis")
        # normalize
        if axn.lower().startswith("x"):
            key = "xAxis" + ("Ext" if "ext" in axn.lower() else "")
        else:
            key = "yAxis" + ("Ext" if "ext" in axn.lower() else "")
        rows = []
        for a in ax:
            if not isinstance(a, dict):
                continue
            on = str(a.get("originName") or a.get("name") or "")
            rows.append((on, str(a.get("sort") or "none")))
        out[key] = rows
    return out


def api_parity_checks(cfg: dict, board_id: str, zip_path: Path | None) -> list[dict]:
    """相对 v1 的结构对账（机器可稳定跑，不依赖浏览器）。"""
    base, ak, sk = v3_ak(cfg)
    bid = int(board_id) if str(board_id).isdigit() else board_id
    s, r = call(base, ak, sk, "/de2api/dataVisualization/findById", {"id": bid, "busiFlag": "dataV"}, timeout=60)
    d = r.get("data") or {}
    comps = parse_maybe(d.get("componentData"), [])
    views = d.get("canvasViewInfo") or {}
    v1 = _load_v1(zip_path)
    checks: list[dict] = []

    def add(cid: str, ok: bool, msg: str = "") -> None:
        checks.append({"id": cid, "pass": bool(ok), "msg": msg, "layer": "api-parity"})

    if not d:
        add("P00", False, f"findById 空: {r.get('msg')}")
        return checks

    v1_comps = v1.get("panelData") or []
    dyn = v1.get("dynamicData") or {}

    # P01 组件数量：UserView / Picture / Rect 不得明显少于 v1
    def v1_kind(c: dict) -> str:
        k = c.get("component") or c.get("type")
        if k in ("user-view", "view"):
            return "UserView"
        if k in ("v-text", "de-rich-text", "rich-text"):
            return "Rich"
        if k in ("Picture", "picture-add"):
            return "Picture"
        if k in ("rect-shape", "RectShape"):
            return "RectShape"
        if k in ("de-show-date", "DeTimeClock"):
            return "DeTimeClock"
        return str(k or "other")

    def v3_kind(c: dict) -> str:
        if c.get("component") == "UserView" and c.get("innerType") == "rich-text":
            return "Rich"
        if c.get("component") == "UserView":
            return "UserView"
        if c.get("component") == "Picture":
            return "Picture"
        if c.get("component") == "RectShape":
            return "RectShape"
        if c.get("component") == "DeTimeClock":
            return "DeTimeClock"
        return str(c.get("component") or "other")

    from collections import Counter

    c1, c3 = Counter(v1_kind(c) for c in v1_comps), Counter(v3_kind(c) for c in comps)
    miss = []
    for k in ("UserView", "Rich", "Picture", "RectShape", "DeTimeClock"):
        if c3.get(k, 0) < c1.get(k, 0):
            miss.append(f"{k}:v1={c1.get(k, 0)} v3={c3.get(k, 0)}")
    add("P01", not miss, "; ".join(miss) or f"v1={dict(c1)} v3={dict(c3)}")

    # P02 几何对账：同类型最近邻 left/top/w/h 偏差
    geom_bad = []
    used = set()
    for vc in v1_comps:
        vk = v1_kind(vc)
        if vk == "other":
            continue
        vst = D(vc.get("style"))
        try:
            vl, vt = float(vst.get("left") or 0), float(vst.get("top") or 0)
            vw, vh = float(vst.get("width") or 0), float(vst.get("height") or 0)
        except (TypeError, ValueError):
            continue
        best, best_d = None, 1e18
        for i, c in enumerate(comps):
            if i in used or v3_kind(c) != vk:
                continue
            st = D(c.get("style"))
            try:
                dlt = abs(float(st.get("left") or 0) - vl) + abs(float(st.get("top") or 0) - vt)
            except (TypeError, ValueError):
                continue
            if dlt < best_d:
                best, best_d = (i, c, st), dlt
        if not best or best_d > 40:
            geom_bad.append(f"missing~({vl:.0f},{vt:.0f})/{vk}")
            continue
        i, c, st = best
        used.add(i)
        try:
            if abs(float(st.get("width") or 0) - vw) > max(8, vw * 0.08) or abs(float(st.get("height") or 0) - vh) > max(8, vh * 0.08):
                geom_bad.append(f"{vk}@({vl:.0f},{vt:.0f}) sizeΔ")
        except (TypeError, ValueError):
            pass
    add("P02", len(geom_bad) == 0, "; ".join(geom_bad[:10]) or "ok")

    # P03 排序对账
    sort_bad = []
    for vid, ch in dyn.items():
        ch = _pm(ch)
        if not isinstance(ch, dict):
            continue
        title = str(ch.get("title") or "")
        # find v3 view by title+type
        vt = ch.get("type")
        expect_type = INNER_MAP.get(vt, vt)
        hit = None
        for vv in views.values():
            if not isinstance(vv, dict):
                continue
            if vv.get("type") == expect_type and str(vv.get("title") or "") == title:
                hit = vv
                break
        if not hit:
            # title fuzzy
            for vv in views.values():
                if isinstance(vv, dict) and vv.get("type") == expect_type and title and title in str(vv.get("title") or ""):
                    hit = vv
                    break
        if not hit:
            continue
        v1_sorts = _axis_sort_map(ch)
        for ax in ("xAxis", "yAxis"):
            v1_rows = v1_sorts.get(ax) or []
            v3_rows = [
                (str(a.get("originName") or a.get("name") or ""), str(a.get("sort") or "none"))
                for a in (hit.get(ax) or [])
                if isinstance(a, dict)
            ]
            # 排序必须与 v1 逐字段一致（禁止把 year none 默认为 asc）
            for i, (on, so) in enumerate(v1_rows):
                exp = so or "none"
                if i >= len(v3_rows):
                    sort_bad.append(f"{title}:{ax} missing field {on}")
                    continue
                if v3_rows[i][1] != exp:
                    sort_bad.append(f"{title}:{ax}[{on}] v1={exp} v3={v3_rows[i][1]}")
    add("P03", not sort_bad, "; ".join(sort_bad[:10]) or "ok")

    # P07 百分比标签：v1 label.formatter 含 % 或轴 formatterCfg.suffix=% → v3 须有 suffix=% 的 labelFormatter/字段格式
    pct_bad = []
    for vid, ch in dyn.items():
        ch = _pm(ch)
        if not isinstance(ch, dict):
            continue
        title = str(ch.get("title") or "")
        ca1 = _pm(ch.get("customAttr")) if not isinstance(ch.get("customAttr"), dict) else ch.get("customAttr")
        if not isinstance(ca1, dict):
            ca1 = {}
        lab1 = ca1.get("label") if isinstance(ca1.get("label"), dict) else {}
        fmt1 = str(lab1.get("formatter") or "")
        cs1 = _pm(ch.get("customStyle")) if not isinstance(ch.get("customStyle"), dict) else ch.get("customStyle")
        yfmt1 = {}
        if isinstance(cs1, dict) and isinstance(cs1.get("yAxis"), dict):
            yfmt1 = cs1["yAxis"].get("axisLabelFormatter") or {}
        axis_pct = False
        for ax in ("yAxis", "yAxisExt"):
            for a in ch.get(ax) or []:
                if isinstance(a, dict):
                    fc = a.get("formatterCfg") if isinstance(a.get("formatterCfg"), dict) else {}
                    if fc.get("suffix") == "%" or (isinstance(yfmt1, dict) and yfmt1.get("suffix") == "%"):
                        axis_pct = True
        need_pct = ("%" in fmt1) or axis_pct or (isinstance(yfmt1, dict) and yfmt1.get("suffix") == "%")
        if not need_pct:
            continue
        hit = None
        expect_type = INNER_MAP.get(ch.get("type"), ch.get("type"))
        for vv in views.values():
            if isinstance(vv, dict) and vv.get("type") == expect_type and str(vv.get("title") or "") == title:
                hit = vv
                break
        if not hit:
            continue
        ca3 = hit.get("customAttr") if isinstance(hit.get("customAttr"), dict) else {}
        lab3 = ca3.get("label") if isinstance(ca3.get("label"), dict) else {}
        lf = lab3.get("labelFormatter") if isinstance(lab3.get("labelFormatter"), dict) else {}
        qf = lab3.get("quotaLabelFormatter") if isinstance(lab3.get("quotaLabelFormatter"), dict) else {}
        y_ok = False
        for a in (hit.get("yAxis") or []):
            if isinstance(a, dict):
                fc = a.get("formatterCfg") if isinstance(a.get("formatterCfg"), dict) else {}
                if fc.get("suffix") == "%":
                    y_ok = True
        cs3 = hit.get("customStyle") if isinstance(hit.get("customStyle"), dict) else {}
        yax = cs3.get("yAxis") if isinstance(cs3.get("yAxis"), dict) else {}
        af = yax.get("axisLabelFormatter") if isinstance(yax.get("axisLabelFormatter"), dict) else {}
        ok = (
            lf.get("suffix") == "%"
            or qf.get("suffix") == "%"
            or y_ok
            or af.get("suffix") == "%"
            or ("%" in str(lab3.get("formatter") or ""))
        )
        if not ok:
            pct_bad.append(title)
    add("P07", not pct_bad, ("缺%标签: " + "; ".join(pct_bad[:8])) if pct_bad else "ok")

    # P04 compareCalc 类型对账（非 none 必须保留）
    cmp_bad = []
    for vid, ch in dyn.items():
        ch = _pm(ch)
        if not isinstance(ch, dict):
            continue
        title = str(ch.get("title") or "")
        vt = INNER_MAP.get(ch.get("type"), ch.get("type"))
        hit = next(
            (
                vv
                for vv in views.values()
                if isinstance(vv, dict) and vv.get("type") == vt and str(vv.get("title") or "") == title
            ),
            None,
        )
        if not hit:
            continue
        for axn, axv3n in (("yaxis", "yAxis"), ("yaxisExt", "yAxisExt")):
            v1ax = _pm(ch.get(axn) or [])
            v3ax = hit.get(axv3n) or []
            if not isinstance(v1ax, list):
                continue
            for i, a in enumerate(v1ax):
                if not isinstance(a, dict):
                    continue
                ct = ((a.get("compareCalc") or {}) if isinstance(a.get("compareCalc"), dict) else {}).get("type") or "none"
                if ct == "none":
                    continue
                if i >= len(v3ax) or not isinstance(v3ax[i], dict):
                    cmp_bad.append(f"{title}:lost compare {ct}")
                    continue
                ct3 = ((v3ax[i].get("compareCalc") or {}) if isinstance(v3ax[i].get("compareCalc"), dict) else {}).get("type")
                if ct3 != ct:
                    cmp_bad.append(f"{title}:{ct}→{ct3}")
    add("P04", not cmp_bad, "; ".join(cmp_bad[:10]) or "ok")

    # P05 视图标题可见配置 + 指标卡 title
    title_bad = []
    for vv in views.values():
        if not isinstance(vv, dict):
            continue
        typ = vv.get("type")
        text = ((vv.get("customStyle") or {}).get("text") or {}) if isinstance(vv.get("customStyle"), dict) else {}
        if typ == "indicator":
            if not (vv.get("title") or text.get("title")):
                title_bad.append("indicator empty title")
        elif typ not in ("rich-text",):
            if text.get("show") and not (text.get("title") or vv.get("title")):
                title_bad.append(f"{typ}:show title empty")
    add("P05", not title_bad, "; ".join(title_bad[:8]) or "ok")

    # P06 绑定视图 getData + refreshTime（可编辑换数）
    edit_bad = []
    for vid, vv in views.items():
        if not isinstance(vv, dict) or not vv.get("tableId") or vv.get("type") == "rich-text":
            continue
        try:
            rt = int(float(vv.get("refreshTime")))
        except (TypeError, ValueError):
            rt = 0
        if not (1 <= rt <= 3600):
            edit_bad.append(f"{vv.get('title')}:refreshTime={vv.get('refreshTime')!r}")
        payload = dict(vv)
        payload["id"] = int(vid) if str(vid).isdigit() else vid
        payload["chartExtRequest"] = {"user": 1}
        for k in ("xAxisExt", "yAxisExt", "extStack", "extBubble", "drillFields", "viewFields"):
            payload.setdefault(k, [])
        s2, r2 = call(base, ak, sk, "/de2api/chartData/getData", payload, timeout=60)
        if r2.get("code") != 0:
            edit_bad.append(f"{vv.get('title')}:getData={r2.get('code')}")
    add("P06", not edit_bad, "; ".join(edit_bad[:10]) or "ok")

    return checks


def scan_datav_tree(cfg: dict) -> list[dict]:
    base, ak, sk = v3_ak(cfg)
    s, r = call(base, ak, sk, "/de2api/dataVisualization/tree", {"busiFlag": "dataV"}, timeout=60)
    nodes = r.get("data") or []
    flat: list[dict] = []

    def walk(arr, pid=None):
        if not isinstance(arr, list):
            return
        for n in arr:
            if not isinstance(n, dict):
                continue
            flat.append(
                {
                    "id": n.get("id"),
                    "name": n.get("name"),
                    "nodeType": n.get("nodeType"),
                    "pid": n.get("pid", pid),
                }
            )
            ch = n.get("children") or n.get("child") or []
            walk(ch, n.get("id"))

    walk(nodes)
    return flat


def cleanup_drafts(cfg: dict, keep_ids: set[str], *, apply: bool) -> dict:
    flat = scan_datav_tree(cfg)
    victims = []
    for n in flat:
        if n.get("nodeType") == "folder":
            continue
        nid = str(n.get("id") or "")
        name = str(n.get("name") or "")
        if nid in keep_ids:
            continue
        # 草稿/试用/重复 MIG
        if name.startswith("MIG-") or "试用" in name or "trial" in name.lower() or "draft" in name.lower():
            victims.append(n)
    deleted = []
    if apply and victims:
        base, ak, sk = v3_ak(cfg)
        for n in victims:
            s, r = call(
                base,
                ak,
                sk,
                "/de2api/dataVisualization/deleteLogic",
                {"id": n.get("id"), "busiFlag": "dataV"},
                timeout=60,
            )
            deleted.append({"id": n.get("id"), "name": n.get("name"), "code": r.get("code"), "msg": r.get("msg")})
    return {"candidates": victims, "deleted": deleted, "applied": apply}


def _open_driver(headless: bool = True):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    o = Options()
    bin_path = _chrome_bin()
    if bin_path:
        o.binary_location = bin_path
    if headless:
        o.add_argument("--headless=new")
    o.add_argument("--disable-gpu")
    o.add_argument("--window-size=1600,1000")
    o.add_argument("--no-sandbox")
    o.add_argument("--disable-dev-shm-usage")
    o.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    return webdriver.Chrome(options=o)


def _inject_token(driver, cfg: dict) -> None:
    if v3_login_token is None:
        raise RuntimeError("de_session.v3_login_token 不可用")
    info = v3_login_token(cfg)
    ui = v3_ui(cfg)
    driver.get(ui.rstrip("/") + "/")
    time.sleep(0.8)
    # 与 de_session.open_browser 一致：web-storage-cache 包装 + de_v3_ 前缀 + exp/time
    script = """
    const a = arguments[0];
    const keys = Object.keys(localStorage);
    const sample = keys.find(k => /user\\.token$/.test(k))
                || keys.find(k => /user\\.language$/.test(k));
    const prefix = sample ? sample.replace(/user\\.(token|language)$/, '') : (a.prefix || 'de_v3_');
    const now = Date.now();
    const exp = a.exp ? (a.exp > 1e12 ? a.exp : a.exp * 1000) : now + 90 * 1000;
    const wrap = (val) => JSON.stringify({ c: now, e: now + 12 * 3600 * 1000, v: JSON.stringify(val) });
    localStorage.setItem(prefix + 'user.token', wrap(a.token));
    localStorage.setItem(prefix + 'user.exp', wrap(exp));
    localStorage.setItem(prefix + 'user.time', wrap(now));
    if (a.uid !== null && a.uid !== undefined) {
      localStorage.setItem(prefix + 'user.uid', wrap(String(a.uid)));
    }
    return prefix + 'user.token';
    """
    driver.execute_script(
        script,
        {"token": info["token"], "uid": info.get("uid"), "exp": info.get("exp"), "prefix": "de_v3_"},
    )


def cdp_preview_checks(cfg: dict, board_id: str, out_dir: Path, *, headless: bool = True) -> list[dict]:
    checks: list[dict] = []

    def add(cid: str, ok: bool, msg: str = "") -> None:
        checks.append({"id": cid, "pass": bool(ok), "msg": msg, "layer": "cdp"})

    ui = v3_ui(cfg)
    preview = f"{ui}/#/preview?dvId={board_id}&dvType=dataV"
    editor = f"{ui}/#/dvCanvas?dvId={board_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    driver = None
    try:
        driver = _open_driver(headless=headless)
        _inject_token(driver, cfg)
        # 注入后再进首页一次，让路由吃到 token
        driver.get(ui.rstrip("/") + "/")
        time.sleep(1.2)
        driver.get(preview)
        # wait content（hash 路由 + 图表懒加载）
        text = ""
        for _ in range(40):
            time.sleep(0.5)
            text = driver.execute_script("return document.body ? document.body.innerText : ''") or ""
            url_now = driver.current_url or ""
            if "/login" in url_now:
                _inject_token(driver, cfg)
                driver.get(preview)
                continue
            if len(text) > 80 and ("无权" not in text) and ("登录" not in text[:30]):
                break
        shot = out_dir / f"preview_{board_id}.png"
        driver.save_screenshot(str(shot))

        # C01 预览有内容、无权限错误
        add(
            "C01",
            len(text) > 80 and "无权" not in text and "不存在" not in text and "/login" not in (driver.current_url or ""),
            f"chars={len(text)} url={(driver.current_url or '')[-60:]} file={shot.name}",
        )

        # C02 图表渲染节点（canvas/svg）
        counts = driver.execute_script(
            """
            return {
              canvas: document.querySelectorAll('canvas').length,
              svg: document.querySelectorAll('svg').length,
              err: Array.from(document.querySelectorAll('*')).filter(e =>
                    /获取数据异常|加载失败/.test(e.innerText||'') && (e.innerText||'').length < 40
                   ).map(e => (e.innerText||'').trim()).slice(0,8)
            }
            """
        )
        add(
            "C02",
            (counts.get("canvas", 0) + counts.get("svg", 0)) >= 1 and not counts.get("err"),
            f"canvas={counts.get('canvas')} svg={counts.get('svg')} err={counts.get('err')}",
        )

        # C03 控制台严重错误
        severe = []
        try:
            for e in driver.get_log("browser"):
                if e.get("level") in ("SEVERE", "ERROR"):
                    msg = str(e.get("message") or "")
                    if any(
                        x in msg
                        for x in (
                            "favicon",
                            "DevTools",
                            "sourcemap",
                            "Permissions policy",
                            "unload is not allowed",
                        )
                    ):
                        continue
                    severe.append(msg[:160])
        except Exception:
            pass
        add("C03", len(severe) == 0, "; ".join(severe[:5]) or "ok")

        # C04 打开编辑器不立刻弹「请输入正确数值」
        driver.get(editor)
        time.sleep(3.0)
        body = driver.execute_script("return document.body ? document.body.innerText : ''") or ""
        add(
            "C04",
            "请输入正确数值" not in body and "无权" not in body and "/login" not in (driver.current_url or ""),
            "editor toast/body check",
        )
        driver.save_screenshot(str(out_dir / f"editor_{board_id}.png"))

        # C05 预览页关键标题/指标关键字（从 findById 抽）
        base, ak, sk = v3_ak(cfg)
        s, r = call(
            base,
            ak,
            sk,
            "/de2api/dataVisualization/findById",
            {"id": int(board_id) if str(board_id).isdigit() else board_id, "busiFlag": "dataV"},
            timeout=60,
        )
        d = r.get("data") or {}
        views = d.get("canvasViewInfo") or {}
        missing_titles = []
        driver.get(preview)
        text2 = ""
        for _ in range(30):
            time.sleep(0.5)
            text2 = driver.execute_script("return document.body ? document.body.innerText : ''") or ""
            if len(text2) > 80:
                break
        for vv in views.values():
            if not isinstance(vv, dict):
                continue
            title = str(vv.get("title") or "").strip()
            if not title or title in ("富文本", "用户视图") or vv.get("type") in ("rich-text",):
                continue
            text_cfg = ((vv.get("customStyle") or {}).get("text") or {}) if isinstance(vv.get("customStyle"), dict) else {}
            # 指标卡 title.show=false 时 DOM 只显示字段名（如「同比增长率」）
            if vv.get("type") == "indicator" and text_cfg.get("show") is False:
                continue
            if "copy(" in title:
                continue
            key = title[:6]
            if key and key not in text2 and title not in text2:
                missing_titles.append(title[:20])
        add("C05", len(missing_titles) == 0, "; ".join(missing_titles[:8]) or "titles visible")

    except Exception as e:
        add("C00", False, f"cdp exception: {e}")
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return checks


def qa_board(cfg: dict, board_id: str, zip_path: Path | None, out_dir: Path, *, headless: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    machine = verify_board(cfg, board_id, zip_path)
    parity = api_parity_checks(cfg, board_id, zip_path)
    cdp = cdp_preview_checks(cfg, board_id, out_dir, headless=headless)
    all_checks = list(machine.get("checks") or []) + parity + cdp
    # 门禁：机器 M 门 + P01-P06 + C01/C02/C04/C05
    gate = set(machine.get("fail_ids") or [])
    for c in parity + cdp:
        if c["id"] in {"P01", "P02", "P03", "P04", "P06", "P07", "C01", "C02", "C04", "C05"} and not c["pass"]:
            gate.add(c["id"])
    report = {
        "board_id": board_id,
        "name": machine.get("name"),
        "preview": machine.get("preview"),
        "ok": len(gate) == 0,
        "fail_ids": sorted(gate),
        "checks": all_checks,
    }
    (out_dir / f"qa_{board_id}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="DataEase 迁移 CDP/对账自检")
    ap.add_argument("--config", required=True)
    ap.add_argument("--board-id")
    ap.add_argument("--zip")
    ap.add_argument("--summary")
    ap.add_argument("--out", default=str(HERE.parent / "runs" / "qa"))
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--scan-drafts", action="store_true")
    ap.add_argument("--cleanup-drafts", action="store_true")
    ap.add_argument("--keep-id", default="", help="逗号分隔保留 board id")
    ap.add_argument("--i-am-lab", action="store_true", help="确认当前是实验室配置才允许删除")
    args = ap.parse_args()
    cfg = load_config(Path(args.config))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    reports = []
    if args.summary:
        summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
        for b in summary.get("boards") or []:
            if not b.get("board_id"):
                continue
            zp = Path(b["zip"]) if b.get("zip") else None
            reports.append(qa_board(cfg, str(b["board_id"]), zp, out, headless=not args.headed))
    elif args.board_id:
        reports.append(
            qa_board(cfg, args.board_id, Path(args.zip) if args.zip else None, out, headless=not args.headed)
        )

    hygiene = None
    if args.scan_drafts or args.cleanup_drafts:
        keep = {x.strip() for x in args.keep_id.split(",") if x.strip()}
        if args.cleanup_drafts and not args.i_am_lab:
            raise SystemExit("拒绝清理：必须同时传 --i-am-lab（禁止把正式环境当测试场）")
        # 再挡一道：config 路径/备注含 lab 才删
        cfg_path = str(Path(args.config)).lower()
        if args.cleanup_drafts and ("lab" not in cfg_path and "试点" not in cfg_path):
            raise SystemExit(f"拒绝清理：config 路径不像实验室：{args.config}")
        hygiene = cleanup_drafts(cfg, keep, apply=bool(args.cleanup_drafts))
        (out / "hygiene.json").write_text(json.dumps(hygiene, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "ok": all(r.get("ok") for r in reports) if reports else True,
        "boards": reports,
        "hygiene": hygiene,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    (out / "qa_summary.json").write_text(text, encoding="utf-8")
    sys.exit(0 if payload["ok"] else 1)


if __name__ == "__main__":
    main()
