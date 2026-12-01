#!/usr/bin/env python3
"""迁移后标准化机器检查（对照 references/21-post-migrate-checks.md）。

用法：
  python scripts/de_verify_migrate.py --config config.json --board-id <id> [--zip <v1.zip>]
  python scripts/de_verify_migrate.py --config config.json --summary runs/.../batch_summary.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from de_apikey import call  # noqa: E402
from de_app_pipeline import (  # noqa: E402
    ANTV_TYPES,
    INNER_MAP,
    D,
    load_config,
    parse_maybe,
    v3_ak,
    v3_ui,
)


def _looks_need_font(c: dict, v1_comps: list) -> bool:
    """de-rich-text 原 HTML 可能已自带字号；仅对原 v-text（有 style.fontSize）强制检查。"""
    st = D(c.get("style"))
    for vc in v1_comps:
        if vc.get("component") != "v-text":
            continue
        lx, ty = _approx(vc)
        if abs(lx - float(st.get("left") or 0)) <= 2 and abs(ty - float(st.get("top") or 0)) <= 2:
            return D(vc.get("style")).get("fontSize") is not None
    return D(c.get("style")).get("fontSize") is not None


def _load_v1_zip(zip_path: Path | None) -> dict:
    if not zip_path or not zip_path.exists():
        return {}
    with zipfile.ZipFile(zip_path) as zf:
        det = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
    return {
        "panelStyle": json.loads(det.get("panelStyle") or "{}"),
        "panelData": json.loads(det.get("panelData") or "[]"),
    }


def _approx(c: dict) -> tuple[float, float]:
    st = D(c.get("style"))
    return (round(float(st.get("left") or 0), 0), round(float(st.get("top") or 0), 0))


def verify_board(cfg: dict, board_id: str, zip_path: Path | None = None) -> dict:
    base, ak, sk = v3_ak(cfg)
    bid = int(board_id) if str(board_id).isdigit() else board_id
    s, r = call(
        base, ak, sk,
        "/de2api/dataVisualization/findById",
        {"id": bid, "busiFlag": "dataV"},
        timeout=60,
    )
    d = r.get("data") or {}
    if not d:
        return {
            "board_id": board_id,
            "ok": False,
            "checks": [{"id": "M00", "pass": False, "msg": f"findById 空: {r.get('msg')}"}],
        }

    cs = parse_maybe(d.get("canvasStyleData"), {})
    if not isinstance(cs, dict):
        cs = {}
    comps = parse_maybe(d.get("componentData"), [])
    if not isinstance(comps, list):
        comps = []
    views = d.get("canvasViewInfo") or {}
    v1 = _load_v1_zip(zip_path)
    panel = (v1.get("panelStyle") or {}).get("panel") or {}
    v1_comps = v1.get("panelData") or []

    checks: list[dict] = []

    def add(cid: str, ok: bool, msg: str = "") -> None:
        checks.append({"id": cid, "pass": bool(ok), "msg": msg})

    # M01 / M02 / M03
    expect_color = panel.get("color") or "#ffffff"
    add(
        "M01",
        cs.get("backgroundColorSelect") is True
        and str(cs.get("backgroundColor") or "").lower() == str(expect_color).lower(),
        f"select={cs.get('backgroundColorSelect')} color={cs.get('backgroundColor')} expect={expect_color}",
    )
    if panel.get("imageUrl"):
        add(
            "M02",
            bool(cs.get("backgroundImageEnable"))
            and isinstance(cs.get("background"), str)
            and "static-resource" in (cs.get("background") or ""),
            f"bg={cs.get('background')}",
        )
    else:
        add("M02", True, "v1 无 imageUrl，跳过")
    theme = (cs.get("dashboard") or {}).get("themeColor") if isinstance(cs.get("dashboard"), dict) else None
    expect_theme = panel.get("themeColor") or "light"
    add("M03", (theme or "light") == expect_theme, f"theme={theme} expect={expect_theme}")

    # M04 / M05 rich-text
    rich_ok, rich_msg = True, []
    for c in comps:
        if c.get("innerType") != "rich-text":
            continue
        tv = ((c.get("propValue") or {}) if isinstance(c.get("propValue"), dict) else {}).get("textValue") or ""
        if "font-size" not in str(tv).lower() and _looks_need_font(c, v1_comps):
            rich_ok = False
            rich_msg.append("missing font-size HTML")
        if "&lt;br" in str(tv).lower() or "&amp;nbsp" in str(tv).lower():
            rich_ok = False
            rich_msg.append("escaped br/nbsp in HTML")
        # match v1 by position
        st = D(c.get("style"))
        for vc in v1_comps:
            if vc.get("component") not in ("v-text", "de-rich-text", "rich-text"):
                continue
            lx, ty = _approx(vc)
            if abs(lx - float(st.get("left") or 0)) > 2 or abs(ty - float(st.get("top") or 0)) > 2:
                continue
            vst = D(vc.get("style"))
            if vst.get("color") and str(vst.get("color")).lower() not in str(tv).lower():
                rich_ok = False
                rich_msg.append(f"color {vst.get('color')} not in HTML")
            if vst.get("fontSize") and f"{int(float(vst['fontSize']))}px" not in str(tv).replace(" ", ""):
                # allow "32px" with spaces
                if f"{int(float(vst['fontSize']))}px" not in str(tv).lower().replace(" ", ""):
                    rich_ok = False
                    rich_msg.append(f"fontSize {vst.get('fontSize')} not in HTML")
            break
    add("M04", rich_ok if any(c.get("innerType") == "rich-text" for c in comps) else True, "; ".join(rich_msg) or "ok")
    add("M05", rich_ok if any(c.get("innerType") == "rich-text" for c in comps) else True, "; ".join(rich_msg) or "ok")

    # M06 Picture
    pic_ok, pic_msg = True, []
    for c in comps:
        if c.get("component") != "Picture":
            continue
        pv = c.get("propValue")
        if not isinstance(pv, dict) or not pv.get("url"):
            pic_ok = False
            pic_msg.append("propValue not {url}")
    add("M06", pic_ok, "; ".join(pic_msg) or "ok")

    # M07 card backgrounds (best-effort by count)
    v1_bg_n = sum(
        1
        for c in v1_comps
        if isinstance(c.get("commonBackground"), dict)
        and c["commonBackground"].get("enable")
        and c["commonBackground"].get("outerImage")
    )
    v3_bg_n = sum(
        1
        for c in comps
        if isinstance(c.get("commonBackground"), dict)
        and c["commonBackground"].get("backgroundImageEnable")
        and c["commonBackground"].get("outerImage")
    )
    add(
        "M07",
        v1_bg_n == 0 or v3_bg_n >= max(1, v1_bg_n - 1),
        f"v1_outer={v1_bg_n} v3_outer={v3_bg_n}",
    )

    # views checks
    bad_render = []
    bad_type = []
    bad_map = []
    bad_axis = []
    bad_fmt = []
    bad_ind = []
    bad_cmp = []
    bad_leg = []
    bad_tip = []
    chart_types_need_axis = {
        "line", "area", "area-stack", "bar", "bar-horizontal", "bar-stack",
        "bar-stack-horizontal", "scatter",
    }

    for vid, v in views.items():
        if not isinstance(v, dict):
            continue
        typ = v.get("type") or ""
        render = v.get("render") or ""
        if typ in ("line-stack", "text"):
            bad_type.append(f"{v.get('title')}:{typ}")
        if typ in ANTV_TYPES and render == "echarts":
            bad_render.append(f"{v.get('title')}:{typ}/{render}")
        if typ == "map":
            mid = ((v.get("customAttr") or {}).get("map") or {}).get("id")
            if not mid or render != "antv":
                bad_map.append(f"{v.get('title')}:map.id={mid} render={render}")
        if typ in chart_types_need_axis:
            for ax in ("xAxis", "yAxis"):
                a = ((v.get("customStyle") or {}).get(ax) or {})
                al = a.get("axisLine") if isinstance(a, dict) else None
                if not isinstance(al, dict) or not isinstance(al.get("lineStyle"), dict) or "style" not in (al.get("lineStyle") or {}):
                    bad_axis.append(f"{v.get('title')}:{ax}")
        for axn in ("xAxis", "yAxis", "yAxisExt"):
            a = ((v.get("customStyle") or {}).get(axn) or {})
            if not isinstance(a, dict):
                continue
            fmt = a.get("axisLabelFormatter")
            if isinstance(fmt, dict) and (
                fmt.get("decimalCount") is not None or fmt.get("suffix")
            ):
                if (fmt.get("type") or "auto") == "auto":
                    bad_fmt.append(f"{v.get('title')}:{axn}")
        if typ == "indicator":
            ca = v.get("customAttr") or {}
            ind = ca.get("indicator") if isinstance(ca.get("indicator"), dict) else {}
            if not ind.get("color") or ind.get("fontSize") is None:
                bad_ind.append(str(v.get("title")))
        for axn in ("yAxis", "yAxisExt"):
            for f in v.get(axn) or []:
                if not isinstance(f, dict):
                    continue
                cc = f.get("compareCalc")
                if not isinstance(cc, dict) or not cc.get("type"):
                    bad_cmp.append(f"{v.get('title')}:{axn}")
        # M19 legend flat color（跳过无图例意义的类型）
        if typ not in ("indicator", "rich-text", "text"):
            leg = ((v.get("customStyle") or {}).get("legend") or {})
            if isinstance(leg, dict) and leg.get("show") is not False:
                if not leg.get("color"):
                    bad_leg.append(f"{v.get('title')}:no legend.color")
                if isinstance(leg.get("textStyle"), dict) and leg.get("textStyle", {}).get("color") and not leg.get("color"):
                    bad_leg.append(f"{v.get('title')}:textStyle not flattened")
        # M20 tooltip 色/底 + 地图 seriesTooltipFormatter
        if typ not in ("rich-text",):
            tip = ((v.get("customAttr") or {}).get("tooltip") or {})
            if isinstance(tip, dict) and tip.get("show") is not False:
                if not tip.get("color") or not tip.get("backgroundColor"):
                    bad_tip.append(f"{v.get('title')}:tip color/bg missing")
                else:
                    bg = str(tip.get("backgroundColor") or "").lower()
                    col = str(tip.get("color") or "").lower()
                    if bg in ("#ffffff", "#fff", "white") and col in ("#ffffff", "#fff", "white"):
                        bad_tip.append(f"{v.get('title')}:white-on-white tip")
                if typ in ("map", "bubble-map"):
                    stf = tip.get("seriesTooltipFormatter")
                    ok_stf = isinstance(stf, list) and any(
                        isinstance(x, dict) and x.get("id") and x.get("show") is not False for x in stf
                    )
                    if not ok_stf:
                        bad_tip.append(f"{v.get('title')}:map missing seriesTooltipFormatter")

    add("M08", not bad_map, "; ".join(bad_map) or "ok")
    add("M09", not bad_render, "; ".join(bad_render) or "ok")
    add("M10", not bad_type, "; ".join(bad_type) or "ok")
    add("M11", not bad_axis, "; ".join(bad_axis) or "ok")
    add("M12", not bad_fmt, "; ".join(bad_fmt) or "ok")
    add("M13", not bad_ind, "; ".join(bad_ind) or "ok")
    add("M14", not bad_cmp, "; ".join(bad_cmp) or "ok")
    add("M19", not bad_leg, "; ".join(bad_leg) or "ok")
    add("M20", not bad_tip, "; ".join(bad_tip) or "ok")

    # M21 padding / picture white border
    bad_pad, bad_pic_bg = [], []
    for c in comps:
        cb = c.get("commonBackground") if isinstance(c.get("commonBackground"), dict) else {}
        ip = cb.get("innerPadding")
        if isinstance(ip, dict):
            for side in ("top", "left", "right", "bottom"):
                if int(ip.get(side) or 0) != 0:
                    bad_pad.append(f"{c.get('innerType') or c.get('component')}:{side}={ip.get(side)}")
                    break
        elif isinstance(ip, (int, float)) and int(ip) != 0:
            bad_pad.append(f"{c.get('component')}:pad={ip}")
        if c.get("component") == "Picture":
            col = str(cb.get("backgroundColor") or "").lower()
            if cb.get("backgroundColorSelect") and col in ("#ffffff", "#fff", "white"):
                bad_pic_bg.append("Picture white select")
    add("M21", not bad_pad and not bad_pic_bg, "; ".join((bad_pad + bad_pic_bg)[:8]) or "ok")

    # M22 title style
    bad_title = []
    for vid, v in views.items():
        if not isinstance(v, dict) or v.get("type") in ("indicator", "rich-text", "text"):
            continue
        text = (v.get("customStyle") or {}).get("text") if isinstance(v.get("customStyle"), dict) else {}
        if not isinstance(text, dict):
            continue
        fs = text.get("fontSize")
        if fs is not None and type(fs) is str:
            bad_title.append(f"{v.get('title')}:fontSize str")
        if bool(text.get("show")) != bool(text.get("titleShow", text.get("show"))):
            # allow titleShow missing when show true via normalize
            if "titleShow" in text and bool(text.get("show")) != bool(text.get("titleShow")):
                bad_title.append(f"{v.get('title')}:show/titleShow mismatch")
    add("M22", not bad_title, "; ".join(bad_title[:8]) or "ok")

    # M23 table styles
    bad_tbl = []
    for vid, v in views.items():
        if not isinstance(v, dict) or v.get("type") != "table-info":
            continue
        ca = v.get("customAttr") or {}
        th = ca.get("tableHeader") if isinstance(ca.get("tableHeader"), dict) else {}
        tc = ca.get("tableCell") if isinstance(ca.get("tableCell"), dict) else {}
        if not th.get("tableHeaderBgColor") or not tc.get("tableFontColor"):
            bad_tbl.append(str(v.get("title")))
    add("M23", not bad_tbl, "; ".join(bad_tbl) or "ok")

    # M24 orphan UserView
    view_ids = {str(k) for k in views.keys()}
    orphans = []
    for c in comps:
        if c.get("component") != "UserView":
            continue
        if c.get("innerType") in ("rich-text", None, ""):
            continue
        if str(c.get("id")) not in view_ids:
            orphans.append(f"{c.get('innerType')}:{c.get('id')}")
    add("M24", not orphans, "; ".join(orphans[:8]) or "ok")

    # M25 refreshTime for editor calcData
    bad_rt = []
    for vid, v in views.items():
        if not isinstance(v, dict) or v.get("type") == "rich-text":
            continue
        if not v.get("tableId"):
            continue
        try:
            rt = int(float(v.get("refreshTime")))
        except (TypeError, ValueError):
            rt = 0
        if not (1 <= rt <= 3600):
            bad_rt.append(f"{v.get('title')}:refreshTime={v.get('refreshTime')!r}")
    add("M25", not bad_rt, "; ".join(bad_rt[:8]) or "ok")

    # M17 getData sample (bound views only)
    gd_fail = []
    for vid, v in views.items():
        if not isinstance(v, dict) or not v.get("tableId"):
            continue
        if v.get("type") in ("rich-text",):
            continue
        payload = dict(v)
        payload["id"] = int(vid) if str(vid).isdigit() else vid
        payload["chartExtRequest"] = {"user": 1}
        for k in ("xAxisExt", "yAxisExt", "extStack", "extBubble", "drillFields", "viewFields"):
            payload.setdefault(k, [])
        s2, r2 = call(base, ak, sk, "/de2api/chartData/getData", payload, timeout=60)
        if r2.get("code") != 0:
            gd_fail.append(f"{v.get('title')}:code={r2.get('code')}")
    add("M17", not gd_fail, "; ".join(gd_fail[:8]) or "ok")

    preview = f"{v3_ui(cfg)}/#/preview?dvId={bid}&dvType=dataV"
    add("M18", True, preview)

    gate = {
        "M01", "M02", "M03", "M04", "M06", "M07", "M08", "M09", "M10",
        "M11", "M12", "M13", "M14", "M17", "M19", "M20", "M21", "M22", "M23", "M24", "M25",
    }
    fails = [c for c in checks if c["id"] in gate and not c["pass"]]
    return {
        "board_id": bid,
        "name": d.get("name"),
        "preview": preview,
        "ok": len(fails) == 0,
        "fail_ids": [c["id"] for c in fails],
        "checks": checks,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--board-id", default=None)
    ap.add_argument("--zip", default=None)
    ap.add_argument("--summary", default=None, help="batch_summary.json（含 boards[].board_id/zip）")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    cfg = load_config(Path(args.config))

    reports = []
    if args.summary:
        summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
        for b in summary.get("boards") or []:
            if not b.get("board_id"):
                continue
            zp = Path(b["zip"]) if b.get("zip") else None
            reports.append(verify_board(cfg, str(b["board_id"]), zp))
    else:
        if not args.board_id:
            raise SystemExit("需要 --board-id 或 --summary")
        reports.append(verify_board(cfg, args.board_id, Path(args.zip) if args.zip else None))

    out = {
        "ok": all(r.get("ok") for r in reports),
        "boards": reports,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    sys.exit(0 if out["ok"] else 1)


if __name__ == "__main__":
    main()
