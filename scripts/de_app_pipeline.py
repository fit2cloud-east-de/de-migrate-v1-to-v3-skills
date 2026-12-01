#!/usr/bin/env python3
"""DataEase v1 应用 zip → v3 DET2 → 模板 → 大屏 → 绑定数据集（正式主路径）。

子命令：export-apps | convert | import-tpl | create-board | bind | pilot | reconcile-stub

实现对齐 out/probe 已验证脚本（trial_app_to_v3_template / finalize_bind_and_preview）。
细节：references/17-app-det2-pipeline.md ；验收：18-acceptance-pixel-parity.md
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import re
import sys
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
WORKSPACE = SKILL.parent
sys.path.insert(0, str(HERE))
from de_apikey import build_headers, call  # noqa: E402

TINY_PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

# v3 前端 chartViewManager 注册名；line-stack 已废弃 → area-stack
INNER_MAP = {
    "pie-rose": "pie-rose",
    "bar-horizontal": "bar-horizontal",
    "bar-stack-horizontal": "bar-stack-horizontal",
    "map": "map",
    "text": "indicator",
    "table-info": "table-info",
    "line": "line",
    "line-stack": "area-stack",
    "area-stack": "area-stack",
    "bar": "bar",
    "pie": "pie",
    "gauge": "gauge",
    "radar": "radar",
    "funnel": "funnel",
    "scatter": "scatter",
}

# 这些类型在 v3 只挂在 antv（含 L7 map），带 echarts 会导致 getChartView 空 → 白板
ANTV_TYPES = {
    "map", "pie-rose", "pie", "area-stack", "line", "bar", "bar-horizontal",
    "bar-stack", "bar-stack-horizontal", "scatter", "radar", "funnel", "gauge",
}


def load_config(path: Path) -> dict:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for side in ("v1", "v3"):
        if not cfg.get(side, {}).get("access_key"):
            raise SystemExit(f"config.{side}.access_key 缺失")
    return cfg


def v3_ui(cfg: dict) -> str:
    b = cfg["v3"]["base"].rstrip("/")
    return b[: -len("/de2api")] if b.endswith("/de2api") else b


def v3_ak(cfg: dict) -> tuple[str, str, str]:
    return v3_ui(cfg), cfg["v3"]["access_key"], cfg["v3"]["secret_key"]


def v1_base(cfg: dict) -> str:
    return cfg["v1"]["base"].rstrip("/")


def snow() -> str:
    return str(int(time.time() * 1000) * 1000 + random.randint(0, 999))


def D(v: Any) -> dict:
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            x = json.loads(v)
            return x if isinstance(x, dict) else {}
        except Exception:
            return {}
    return {}


def maybe_obj(v: Any) -> Any:
    if isinstance(v, (dict, list)) or v is None:
        return v
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return {}
        try:
            return json.loads(s)
        except Exception:
            return v
    return v


def parse_maybe(v: Any, default: Any = None) -> Any:
    if default is None:
        default = []
    if isinstance(v, (list, dict)):
        return v
    if isinstance(v, str) and v.strip():
        try:
            return json.loads(v)
        except Exception:
            return default
    return default


EVENTS = {
    "checked": False,
    "showTips": False,
    "type": "jump",
    "typeList": [
        {"key": "jump", "label": "jump"},
        {"key": "download", "label": "download"},
        {"key": "share", "label": "share"},
        {"key": "fullScreen", "label": "fullScreen"},
        {"key": "showHidden", "label": "showHidden"},
        {"key": "refreshDataV", "label": "refreshDataV"},
        {"key": "refreshView", "label": "refreshView"},
    ],
    "jump": {"value": "https://", "type": "_blank"},
    "download": {"value": True},
    "share": {"value": True},
    "showHidden": {"value": True},
    "refreshDataV": {"value": True},
    "refreshView": {"value": True, "target": "all"},
}

BG = {
    "backgroundColorSelect": False,
    "backdropFilterEnable": False,
    "backgroundImageEnable": False,
    "backgroundType": "innerImage",
    "innerImage": "",
    "outerImage": None,
    "backdropFilter": 4,
    # 勿默认深色/白底：会在大屏上冒出「白边/色块」
    "backgroundColor": "",
    "innerImageColor": "#1094E5",
    # v1 大屏组件 padding 多为 0；12px 会挤爆绘图区（折线「往下冒」、图展示不全）
    "innerPadding": {"mode": "uniform", "top": 0, "left": 0, "right": 0, "bottom": 0},
    "borderRadius": {
        "mode": "uniform",
        "topLeft": 0,
        "topRight": 0,
        "bottomLeft": 0,
        "bottomRight": 0,
    },
}


def _map_padding(v1_pad: Any) -> dict:
    """v1 innerPadding 可能是 int 或对象 → v3 uniform 对象。"""
    zero = {"mode": "uniform", "top": 0, "left": 0, "right": 0, "bottom": 0}
    if v1_pad is None or v1_pad == "":
        return dict(zero)
    if isinstance(v1_pad, (int, float)):
        n = int(v1_pad)
        return {"mode": "uniform", "top": n, "left": n, "right": n, "bottom": n}
    if isinstance(v1_pad, dict):
        if all(k in v1_pad for k in ("top", "left", "right", "bottom")):
            return {
                "mode": v1_pad.get("mode") or "uniform",
                "top": int(v1_pad.get("top") or 0),
                "left": int(v1_pad.get("left") or 0),
                "right": int(v1_pad.get("right") or 0),
                "bottom": int(v1_pad.get("bottom") or 0),
            }
        if v1_pad.get("mode") == "uniform" and v1_pad.get("top") is not None:
            n = int(v1_pad.get("top") or 0)
            return {"mode": "uniform", "top": n, "left": n, "right": n, "bottom": n}
    return dict(zero)


def _map_radius(v1_r: Any) -> dict:
    zero = {
        "mode": "uniform",
        "topLeft": 0,
        "topRight": 0,
        "bottomLeft": 0,
        "bottomRight": 0,
    }
    if v1_r is None or v1_r == "":
        return dict(zero)
    if isinstance(v1_r, (int, float)):
        n = int(v1_r)
        return {"mode": "uniform", "topLeft": n, "topRight": n, "bottomLeft": n, "bottomRight": n}
    if isinstance(v1_r, dict):
        return {
            "mode": v1_r.get("mode") or "uniform",
            "topLeft": int(v1_r.get("topLeft") or v1_r.get("top") or 0),
            "topRight": int(v1_r.get("topRight") or v1_r.get("top") or 0),
            "bottomLeft": int(v1_r.get("bottomLeft") or v1_r.get("bottom") or 0),
            "bottomRight": int(v1_r.get("bottomRight") or v1_r.get("bottom") or 0),
        }
    return dict(zero)


def _looks_like_rich_html(text: str) -> bool:
    t = (text or "").lower()
    return "<p" in t or "<span" in t or "font-size" in t or "<div" in t


def _plain_v1_text_for_html(text: str) -> str:
    """v1 v-text 常把 <br>/&nbsp; 写进「纯文本」；先还原再 escape，避免字面量 &lt;br&gt; 撑破/遮挡。"""
    import html as _html

    raw = text or ""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    # 常见实体：勿二次转义成 &amp;nbsp;
    raw = raw.replace("&nbsp;", "\u00a0").replace("&#160;", "\u00a0")
    raw = _html.unescape(raw)
    return raw


def vtext_to_rich_html(text: str, style: dict | None = None) -> str:
    """v3 富文本只认 textValue 内联 HTML；组件 style.fontSize 不会作用到字号。"""
    import html as _html

    if _looks_like_rich_html(text or ""):
        return text or ""

    st = style if isinstance(style, dict) else {}
    try:
        fs = int(float(st.get("fontSize") or 14))
    except (TypeError, ValueError):
        fs = 14
    color = st.get("color") or "#333333"
    weight = str(st.get("fontWeight") if st.get("fontWeight") is not None else "400")
    if weight in ("0", "normal", "false", "None"):
        weight = "400"
    elif weight in ("bold", "true"):
        weight = "700"
    align = st.get("textAlign") or "center"
    family = st.get("fontFamily") or ""
    fam_css = f"font-family:{family};" if family else ""
    ls = st.get("letterSpacing")
    ls_css = ""
    if ls is not None and str(ls) != "":
        try:
            ls_css = f"letter-spacing:{float(ls)}px;"
        except (TypeError, ValueError):
            ls_css = f"letter-spacing:{ls};"
    lh = st.get("lineHeight")
    try:
        lh_css = f"line-height:{float(lh)};" if lh not in (None, "") else "line-height:1.2;"
    except (TypeError, ValueError):
        lh_css = "line-height:1.2;"
    plain = _plain_v1_text_for_html(text or "")
    safe = _html.escape(plain).replace("\n", "<br/>")
    return (
        f'<p style="text-align:{align};margin:0;padding:0;{lh_css}">'
        f'<span style="font-size:{fs}px;color:{color};font-weight:{weight};'
        f'{fam_css}{ls_css}{lh_css}">'
        f"{safe}</span></p>"
    )


def fit_rich_text_style(st: dict, text: str | None = None, *, allow_grow: bool = True) -> dict:
    """框高不足以放下字号时会被 overflow 裁切。

    注意：de-rich-text 已是 HTML 时**禁止**按标签字符串估行（会把 77px 撑到 300+ 导致中间布局全乱）。
    仅对「纯文本 v-text」且 style 带 fontSize 时做小幅抬升，且不超过原高 1.35 倍。
    bind 还原 v1 几何后应 allow_grow=False（江苏省<br> 尾随换行曾把 22→39）。
    """
    out = dict(st) if isinstance(st, dict) else {}
    raw = text or ""
    # 已是富文本 HTML：保持 v1 宽高，绝不自动长高
    if _looks_like_rich_html(raw):
        return out
    if not allow_grow or out.get("fontSize") in (None, ""):
        return out
    try:
        fs = float(out.get("fontSize") or 14)
    except (TypeError, ValueError):
        return out
    try:
        w = float(out.get("width") or 100)
        h = float(out.get("height") or 100)
    except (TypeError, ValueError):
        return out
    plain = _plain_v1_text_for_html(raw)
    # 去掉残余标签再估；尾随空行不计（v1 常写「江苏省<br>」）
    plain = re.sub(r"<[^>]+>", "", plain).strip("\n\r\t\u00a0 ")
    if not plain:
        return out
    explicit = max(1, plain.count("\n") + 1)
    est = max(1, int((len(plain.replace("\n", "")) * fs * 0.92) // max(w, 1)) + 1)
    lines = max(explicit, est)
    need = lines * fs * 1.25 + 4
    # 硬顶：最多比原高低抬 35%，避免叠加误估毁掉布局
    cap = max(h, fs * 1.35) * 1.35
    need = min(need, cap)
    if h + 0.05 < need:
        out["height"] = round(need, 1)
    return out


def normalize_legend_style(leg: Any, *, theme: str = "light") -> dict:
    """v1 legend.color 在 textStyle 内；v3 antv 读 legend.color / fontSize。不展平 → 色空 → dataV 常落成白字。"""
    out = dict(leg) if isinstance(leg, dict) else {"show": True}
    ts = out.get("textStyle") if isinstance(out.get("textStyle"), dict) else {}
    color = out.get("color") or ts.get("color")
    if not color:
        color = "#ffffff" if str(theme).lower() == "dark" else "#333333"
    out["color"] = color
    fs = out.get("fontSize") if out.get("fontSize") is not None else ts.get("fontSize")
    try:
        out["fontSize"] = int(float(fs)) if fs is not None and str(fs) != "" else 12
    except (TypeError, ValueError):
        out["fontSize"] = 12
    out.setdefault("show", True)
    out.setdefault("hPosition", out.get("hPosition") or "center")
    out.setdefault("vPosition", out.get("vPosition") or "bottom")
    out.setdefault("orient", out.get("orient") or "horizontal")
    out.setdefault("icon", out.get("icon") or "circle")
    return out


def _parse_hex_rgb(color: Any) -> tuple[int, int, int] | None:
    s = str(color or "").strip().lower()
    if s.startswith("rgb(") and s.endswith(")"):
        try:
            parts = [int(float(x.strip())) for x in s[4:-1].split(",")[:3]]
            if len(parts) == 3:
                return parts[0], parts[1], parts[2]
        except (TypeError, ValueError):
            return None
    if s in ("white",):
        return 255, 255, 255
    if s in ("black",):
        return 0, 0, 0
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) >= 6:
            try:
                return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            except ValueError:
                return None
    return None


def _rel_luma(rgb: tuple[int, int, int]) -> float:
    r, g, b = [c / 255.0 for c in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def normalize_tooltip_attr(tip: Any, *, theme: str = "light") -> dict:
    """悬浮提示：补 color/bg、同步 textStyle、保证对比度；清 echarts 占位 formatter。

    v3 G2/L7 读 tooltip.color / backgroundColor；地图还依赖 seriesTooltipFormatter，
    缺省时 customItems 直接返回 [] → 地图悬浮空白。
    """
    out = dict(tip) if isinstance(tip, dict) else {"show": True}
    dark = str(theme).lower() == "dark"
    ts = out.get("textStyle") if isinstance(out.get("textStyle"), dict) else {}
    # v1 字色在 textStyle；若顶层空或与 textStyle 冲突，以 textStyle 为准
    color = out.get("color") or ts.get("color")
    if not color:
        color = "#ffffff" if dark else "#333333"
    elif ts.get("color") and str(out.get("color") or "").lower() in ("#333333", "#333") and str(
        ts.get("color")
    ).lower() not in ("#333333", "#333", "#909399"):
        # normalize 曾默认填 #333，覆盖了 v1 白字（深色底地图）
        color = ts.get("color")
    out["color"] = color
    if not out.get("backgroundColor"):
        out["backgroundColor"] = "#5a5c62" if dark else "#ffffff"
    bg = str(out.get("backgroundColor") or "").lower()
    col = str(out.get("color") or "").lower()
    bg_rgb = _parse_hex_rgb(out.get("backgroundColor"))
    col_rgb = _parse_hex_rgb(out.get("color"))
    # 白底禁白字；深色底禁深色字
    if bg in ("#ffffff", "#fff", "white", "rgb(255,255,255)") and col in (
        "#ffffff",
        "#fff",
        "white",
        "rgb(255,255,255)",
    ):
        out["color"] = "#333333"
    elif bg_rgb and col_rgb:
        if abs(_rel_luma(bg_rgb) - _rel_luma(col_rgb)) < 0.25:
            out["color"] = "#ffffff" if _rel_luma(bg_rgb) < 0.55 else "#333333"
    # 同步 textStyle，避免编辑器/旧路径仍读 textStyle.color
    ts = dict(ts)
    ts["color"] = out["color"]
    if ts.get("fontSize") is None and out.get("fontSize") is not None:
        ts["fontSize"] = out.get("fontSize")
    out["textStyle"] = ts
    fs = out.get("fontSize") if out.get("fontSize") is not None else ts.get("fontSize")
    try:
        out["fontSize"] = int(float(fs)) if fs is not None and str(fs) != "" else 12
    except (TypeError, ValueError):
        out["fontSize"] = 12
    out.setdefault("show", True)
    # v3 tooltipCss 会读 carousel.enable；缺省直接 TypeError → 样式挂掉
    car = out.get("carousel") if isinstance(out.get("carousel"), dict) else {}
    out["carousel"] = {
        "enable": bool(car.get("enable", False)),
        "stayTime": car.get("stayTime", 3),
        "intervalTime": car.get("intervalTime", 0),
    }
    # echarts `{a}{b}{c}{d}` 在 antv 无效，留着易误导；清空走默认项
    fmt = str(out.get("formatter") or "")
    if fmt and any(tok in fmt for tok in ("{a}", "{b}", "{c}", "{d}")):
        out["formatter"] = ""
    if not isinstance(out.get("seriesTooltipFormatter"), list):
        out["seriesTooltipFormatter"] = []
    return out


def ensure_series_tooltip_formatter(view: dict) -> None:
    """仅地图类：无 seriesTooltipFormatter 时 L7 customItems 恒返回 [] → 悬浮空白。

    注意：G2 柱/饼/线在 seriesTooltipFormatter 非空时会按 id 过滤；
    若 id 与 quotaList 对不上 → 提示列表被滤空。非地图保持 []，走「全量 originalItems」。
    """
    if not isinstance(view, dict):
        return
    typ = str(view.get("type") or "")
    ca = view.get("customAttr") if isinstance(view.get("customAttr"), dict) else None
    if ca is None:
        return
    tip = ca.get("tooltip") if isinstance(ca.get("tooltip"), dict) else {}
    if typ not in ("map", "bubble-map", "symbolic-map", "heat-map", "flow-map"):
        # 非地图：清空误填的 formatter 列表，避免 G2 过滤成空提示
        if tip.get("seriesTooltipFormatter"):
            tip["seriesTooltipFormatter"] = []
            ca["tooltip"] = tip
            view["customAttr"] = ca
        return
    existing = tip.get("seriesTooltipFormatter")
    if isinstance(existing, list) and any(
        isinstance(x, dict) and x.get("show") is not False and x.get("id") for x in existing
    ):
        for x in existing:
            if isinstance(x, dict) and x.get("id") and x.get("show") is None:
                x["show"] = True
        tip["seriesTooltipFormatter"] = existing
        ca["tooltip"] = tip
        view["customAttr"] = ca
        return
    axes: list[dict] = []
    for axn in ("yAxis", "yAxisExt", "extBubble"):
        for f in view.get(axn) or []:
            if isinstance(f, dict) and f.get("id"):
                axes.append(f)
    tip["seriesTooltipFormatter"] = [
        {
            "id": f.get("id"),
            "name": f.get("name"),
            "chartShowName": f.get("chartShowName") or f.get("name"),
            "dataeaseName": f.get("dataeaseName"),
            "summary": f.get("summary") or "sum",
            "formatterCfg": f.get("formatterCfg"),
            "deType": f.get("deType"),
            "seriesId": f.get("id"),
            "show": True,
        }
        for f in axes
    ]
    ca["tooltip"] = normalize_tooltip_attr(tip)
    view["customAttr"] = ca


def apply_canvas_panel_style(canvas_style: dict, style_v1: dict, bg_url: str | None) -> dict:
    """对齐 v1 画布底：有图也必须 backgroundColorSelect=true，否则 dataV 默认 #1a1a1a 黑底。"""
    panel = style_v1.get("panel") if isinstance(style_v1.get("panel"), dict) else {}
    panel_bg = panel.get("color") or style_v1.get("color") or "#ffffff"
    canvas_style["width"] = style_v1.get("width") or canvas_style.get("width") or 1920
    canvas_style["height"] = style_v1.get("height") or canvas_style.get("height") or 1080
    canvas_style["dvType"] = "dataV"
    canvas_style["backgroundColor"] = panel_bg
    # 关键：select=true 时 getCanvasStyle 才用 backgroundColor，否则大屏固定 #1a1a1a
    canvas_style["backgroundColorSelect"] = True
    if bg_url:
        canvas_style["backgroundImageEnable"] = True
        canvas_style["backgroundType"] = "outerImage"
        canvas_style["background"] = bg_url
    else:
        canvas_style["backgroundImageEnable"] = False
        canvas_style["backgroundType"] = "backgroundColor"
        canvas_style["background"] = ""
    # 主题随 v1；勿回落到模板 dark（无 themeColor 时默认 light）
    dash = canvas_style.get("dashboard") if isinstance(canvas_style.get("dashboard"), dict) else {}
    dash = dict(dash)
    dash["themeColor"] = panel.get("themeColor") or "light"
    canvas_style["dashboard"] = dash
    return canvas_style


def style_of(c: dict) -> dict:
    st = D(c.get("style"))
    out = {
        "rotate": st.get("rotate", 0),
        "opacity": st.get("opacity", 1),
        "borderStyle": st.get("borderStyle", "solid"),
        "borderWidth": st.get("borderWidth", 0),
        "borderRadius": st.get("borderRadius", 0),
        "width": round(float(st.get("width") or 100), 1),
        "height": round(float(st.get("height") or 100), 1),
        "top": round(float(st.get("top") or 0), 1),
        "left": round(float(st.get("left") or 0), 1),
    }
    # Picture：adaptation / original / equiratio；缺省 adaptation（铺满）
    if st.get("adaptation"):
        out["adaptation"] = st["adaptation"]
    # 富文本/标题：v1 字号颜色在 style 上，必须原样带上
    for k in (
        "fontSize", "color", "fontWeight", "fontFamily",
        "letterSpacing", "textAlign", "lineHeight", "verticalAlign",
    ):
        if st.get(k) is not None and st.get(k) != "":
            out[k] = st[k]
    return out


def normalize_map_id(ca: dict) -> dict:
    """v1 areaCode=156100000 → v3 customAttr.map.id=156（否则 L7 白板）。"""
    area = str(
        ca.get("areaCode")
        or (ca.get("map") or {}).get("id")
        or ""
    ).strip()
    if not area:
        area = "156"
    if area.startswith("156") and len(area) >= 9 and area[3:] == "100000":
        area = "156"
    elif area.startswith("156") and area != "156" and len(area) > 3 and area.endswith("00000"):
        # 其它国家级冗余码也归 156
        if area[3:6] == "100":
            area = "156"
    level = "country" if area == "156" or len(area) == 3 else (
        "province" if len(area) >= 9 and area[5:] == "0000" else "city"
    )
    mp = ca.get("map") if isinstance(ca.get("map"), dict) else {}
    mp = dict(mp)
    mp["id"] = area
    mp["level"] = mp.get("level") or level
    ca["map"] = mp
    return ca


def map_indicator_styles(ca: dict) -> dict:
    """v1 text 指标：quotaColor/quotaFontSize → indicator；dimension* → indicatorName。"""
    color = ca.get("color") if isinstance(ca.get("color"), dict) else {}
    size = ca.get("size") if isinstance(ca.get("size"), dict) else {}
    ind = ca.get("indicator") if isinstance(ca.get("indicator"), dict) else {}
    ind = dict(ind)
    ind.setdefault("show", True if size.get("quotaShow") is None else bool(size.get("quotaShow")))
    if color.get("quotaColor"):
        ind["color"] = color["quotaColor"]
    if size.get("quotaFontSize") is not None:
        try:
            ind["fontSize"] = int(float(size["quotaFontSize"]))
        except (TypeError, ValueError):
            ind["fontSize"] = 20
    if size.get("quotaFontIsBolder") is not None:
        ind["isBolder"] = bool(size.get("quotaFontIsBolder"))
    else:
        ind.setdefault("isBolder", True)
    if size.get("quotaFontIsItalic") is not None:
        ind["isItalic"] = bool(size.get("quotaFontIsItalic"))
    if size.get("quotaFontFamily"):
        ind["fontFamily"] = size["quotaFontFamily"]
    if size.get("quotaLetterSpace") is not None:
        ind["letterSpace"] = size["quotaLetterSpace"]
    ind.setdefault("hPosition", "center")
    ind.setdefault("vPosition", "center")
    ind.setdefault("suffixEnable", False)
    ind.setdefault("suffix", "")
    ca["indicator"] = ind

    nm = ca.get("indicatorName") if isinstance(ca.get("indicatorName"), dict) else {}
    nm = dict(nm)
    nm["show"] = True if size.get("dimensionShow") is None else bool(size.get("dimensionShow"))
    if color.get("dimensionColor"):
        nm["color"] = color["dimensionColor"]
    if size.get("dimensionFontSize") is not None:
        try:
            nm["fontSize"] = int(float(size["dimensionFontSize"]))
        except (TypeError, ValueError):
            nm["fontSize"] = 10
    if size.get("dimensionFontIsBolder") is not None:
        nm["isBolder"] = bool(size.get("dimensionFontIsBolder"))
    else:
        nm.setdefault("isBolder", False)
    if size.get("dimensionFontIsItalic") is not None:
        nm["isItalic"] = bool(size.get("dimensionFontIsItalic"))
    if size.get("dimensionFontFamily"):
        nm["fontFamily"] = size["dimensionFontFamily"]
    if size.get("dimensionLetterSpace") is not None:
        nm["letterSpace"] = size["dimensionLetterSpace"]
    if size.get("spaceSplit") is not None:
        try:
            nm["nameValueSpacing"] = int(float(size["spaceSplit"]))
        except (TypeError, ValueError):
            pass
    nm.setdefault("namePosition", "bottom")
    ca["indicatorName"] = nm
    return ca


def normalize_formatter_cfg(fmt: Any) -> dict | None:
    """v1/v3 共用 FormatterCfg；v3 valueFormatter 在 type=auto 时**不截断小数位**。"""
    if not isinstance(fmt, dict) or not fmt:
        return None
    out = {
        "type": fmt.get("type") or "auto",
        "unitLanguage": fmt.get("unitLanguage") or "ch",
        "unit": fmt.get("unit") if fmt.get("unit") is not None else 1,
        "suffix": fmt.get("suffix") if fmt.get("suffix") is not None else "",
        "decimalCount": int(fmt["decimalCount"]) if fmt.get("decimalCount") is not None else 0,
        "thousandSeparator": bool(fmt.get("thousandSeparator"))
        if fmt.get("thousandSeparator") is not None
        else False,
    }
    # auto 路径忽略 decimalCount → 会出现 11.1111…%；有精度意图时改 value
    # 数据已是 0–100 且 suffix=% 时用 value（勿用 percent，percent 会再 *100）
    if out["type"] == "auto" and (
        out["decimalCount"] != 2
        or out["suffix"]
        or out["unit"] != 1
        or fmt.get("decimalCount") is not None
    ):
        # 仅当明确带了 decimalCount/suffix/unit 时才改写；纯默认 auto+decimalCount=2 也改写以对齐肉眼
        if fmt.get("decimalCount") is not None or out["suffix"] or out["unit"] != 1:
            out["type"] = "value"
    # suffix=% 且仍写 percent → 会再 *100，强制 value
    if out["suffix"] == "%" and out["type"] == "percent":
        out["type"] = "value"
    return out


def _axis_has_percent_suffix(view: dict) -> bool:
    for ax in ("yAxis", "yAxisExt", "xAxis"):
        for a in view.get(ax) or []:
            if not isinstance(a, dict):
                continue
            fc = a.get("formatterCfg")
            if isinstance(fc, dict) and fc.get("suffix") == "%":
                return True
    cs = view.get("customStyle")
    if isinstance(cs, dict):
        for axn in ("yAxis", "xAxis"):
            axis = cs.get(axn)
            if isinstance(axis, dict):
                af = axis.get("axisLabelFormatter")
                if isinstance(af, dict) and af.get("suffix") == "%":
                    return True
    return False


def _ensure_percent_label_from_axes(view: dict) -> None:
    """若轴 formatterCfg/axisLabelFormatter 带 %，保证 label 侧也有 suffix=%。"""
    if not _axis_has_percent_suffix(view):
        return
    ca = view.get("customAttr") if isinstance(view.get("customAttr"), dict) else {}
    lab = ca.get("label") if isinstance(ca.get("label"), dict) else {}
    lf = lab.get("labelFormatter") if isinstance(lab.get("labelFormatter"), dict) else {}
    qf = lab.get("quotaLabelFormatter") if isinstance(lab.get("quotaLabelFormatter"), dict) else {}
    if lf.get("suffix") == "%" or qf.get("suffix") == "%" or "%" in str(lab.get("formatter") or ""):
        return
    fmt = str(lab.get("formatter") or "{c}")
    if "%" not in fmt:
        fmt = fmt.rstrip() + "%"
    ca = dict(ca)
    ca["label"] = normalize_label_attr({**lab, "formatter": fmt, "show": lab.get("show", True)}, view.get("type"))
    view["customAttr"] = ca


def normalize_label_attr(lab: Any, ctype: str | None = None) -> dict:
    """把 v1 echarts 风格 label.formatter（如 `{c}%` / `{b}\\n\\n{c} %`）映到 v3 antv 字段。

    v3 G2 读 labelFormatter / quotaLabelFormatter / showQuota，不吃 `{c}%` 字符串。
    """
    lab = dict(lab) if isinstance(lab, dict) else {"show": True}
    fmt = str(lab.get("formatter") or "")
    wants_pct = "%" in fmt
    wants_quota = ("{c}" in fmt) or wants_pct
    wants_dim = "{b}" in fmt
    wants_pie_prop = "{d}" in fmt  # echarts 扇区占比

    if lab.get("fontSize") is not None:
        try:
            lab["fontSize"] = int(float(lab["fontSize"]))
        except (TypeError, ValueError):
            lab["fontSize"] = 12

    def _fmt_with_pct(base: Any) -> dict:
        raw = dict(base) if isinstance(base, dict) else {}
        if wants_pct and not raw.get("suffix"):
            raw["suffix"] = "%"
        if wants_pct and raw.get("type") in (None, "", "auto", "percent"):
            raw["type"] = "value"
        if raw.get("decimalCount") is None:
            raw["decimalCount"] = int(lab.get("reserveDecimalCount") or 2)
        nf = normalize_formatter_cfg(raw)
        return nf or raw

    # 主标签格式（折线/柱等）
    lab["labelFormatter"] = _fmt_with_pct(lab.get("labelFormatter"))
    # 指标数值格式（地图/饼 showQuota）
    lab["quotaLabelFormatter"] = _fmt_with_pct(lab.get("quotaLabelFormatter"))

    if wants_quota:
        if lab.get("showQuota") is None:
            lab["showQuota"] = True
    if wants_dim:
        lab.setdefault("showDimension", True)

    if ctype in ("pie", "pie-donut", "pie-rose"):
        lab.setdefault("showDimension", True if wants_dim or lab.get("show") else True)
        # v1 用 `{c} %` 表示数值后缀，不是扇区 {d} 占比 → 勿默认打开 showProportion
        if wants_pie_prop:
            lab["showProportion"] = True
        elif lab.get("showProportion") is None:
            lab["showProportion"] = False
        if wants_quota or wants_pct:
            lab["showQuota"] = True
        if lab.get("reserveDecimalCount") is None:
            lab["reserveDecimalCount"] = 2
    elif ctype in ("map", "bubble-map"):
        # 地图常见 `{b}\n {c}` → 开维度+数值
        if wants_dim and lab.get("showDimension") is None:
            lab["showDimension"] = True
        if wants_quota and lab.get("showQuota") is None:
            lab["showQuota"] = True

    return lab


_DEFAULT_AXIS_LINE = {
    "show": True,
    "lineStyle": {"color": "#cccccc", "width": 1, "style": "solid"},
}
_DEFAULT_SPLIT_LINE = {
    "show": False,
    "lineStyle": {"color": "#cccccc", "width": 1, "style": "solid"},
}


def _ensure_axis_line(axis: dict, *, is_y: bool) -> dict:
    """v1 常无 axisLine；v3 G2 area/line 会读 axis.axisLine.lineStyle.style，缺则轴整段挂掉。"""
    al = axis.get("axisLine")
    if not isinstance(al, dict):
        al = dict(_DEFAULT_AXIS_LINE)
        # 与 v3 DEFAULT_YAXIS 一致：数值轴默认轴线可关，但必须有对象；有 show 轴时强制露出轴线
        if axis.get("show") is not False:
            al["show"] = True
    else:
        al = dict(al)
        al.setdefault("show", True)
        ls = al.get("lineStyle") if isinstance(al.get("lineStyle"), dict) else {}
        ls = dict(ls)
        ls.setdefault("color", "#cccccc")
        ls.setdefault("width", 1)
        ls.setdefault("style", ls.get("type") or "solid")
        al["lineStyle"] = ls
    axis["axisLine"] = al
    sl = axis.get("splitLine")
    if not isinstance(sl, dict):
        sl = dict(_DEFAULT_SPLIT_LINE)
        # v1 y 轴常开 splitLine
        if is_y and axis.get("show") is not False:
            sl["show"] = True if axis.get("splitLine") is None else sl["show"]
        # 若 v1 原样带了 splitLine 字典则上面不会进；这里仅缺省
        if is_y:
            sl["show"] = True
    else:
        sl = dict(sl)
        sl.setdefault("show", bool(is_y))
        ls = sl.get("lineStyle") if isinstance(sl.get("lineStyle"), dict) else {}
        ls = dict(ls)
        ls.setdefault("color", "#cccccc")
        ls.setdefault("width", 1)
        ls.setdefault("style", ls.get("type") or "solid")
        sl["lineStyle"] = ls
    axis["splitLine"] = sl
    # axisLabel 补全
    lab = axis.get("axisLabel") if isinstance(axis.get("axisLabel"), dict) else {}
    lab = dict(lab)
    lab.setdefault("show", True)
    lab.setdefault("color", axis.get("color") or "#333333")
    if lab.get("fontSize") is not None:
        try:
            lab["fontSize"] = int(float(lab["fontSize"]))
        except (TypeError, ValueError):
            lab["fontSize"] = 12
    else:
        lab["fontSize"] = 12
    lab.setdefault("rotate", 0)
    lab.setdefault("formatter", "{value}")
    lab.setdefault("showTick", True)
    axis["axisLabel"] = lab
    # axisValue 数字化（min/max/splitCount 在 G2 tickMethod 里做算术）
    av = axis.get("axisValue") if isinstance(axis.get("axisValue"), dict) else {}
    if av:
        av = dict(av)
        for k in ("min", "max", "split", "splitCount"):
            if av.get(k) is not None and av.get(k) != "":
                try:
                    av[k] = float(av[k]) if k != "splitCount" else int(float(av[k]))
                except (TypeError, ValueError):
                    pass
        # v1 常只写 max=60、min/splitCount=null；v3 G2 会刻出 48.89 这类脏刻度
        auto = av.get("auto")
        has_max = av.get("max") is not None and av.get("max") != ""
        has_min = av.get("min") is not None and av.get("min") != ""
        has_split = av.get("splitCount") is not None and av.get("splitCount") != ""
        if auto is False and has_max and (not has_min or not has_split):
            if not has_min:
                av["min"] = 0.0
            if not has_split:
                av["splitCount"] = 5
        axis["axisValue"] = av
    # 轴标签小数：仅 max 取整场景用 0 位，避免 60.00/48.89
    fmt = axis.get("axisLabelFormatter") if isinstance(axis.get("axisLabelFormatter"), dict) else None
    if fmt:
        fmt = dict(fmt)
        nf = normalize_formatter_cfg(fmt)
        if nf:
            av2 = axis.get("axisValue") if isinstance(axis.get("axisValue"), dict) else {}
            if (
                av2
                and av2.get("auto") is False
                and av2.get("max") is not None
                and float(av2.get("min") or 0) == 0
                and float(av2["max"]) == int(float(av2["max"]))
            ):
                nf["decimalCount"] = 0
            axis["axisLabelFormatter"] = nf
    axis.setdefault("show", True)
    if axis.get("fontSize") is not None:
        try:
            axis["fontSize"] = int(float(axis["fontSize"]))
        except (TypeError, ValueError):
            axis["fontSize"] = 12
    return axis


def normalize_title_style(text: Any, *, title: str | None = None, theme: str = "light") -> dict:
    """v3 标题读 customStyle.text.show / fontSize(number) / color；字符串字号与 titleShow 不同步会导致框标题丢失。"""
    out = dict(text) if isinstance(text, dict) else {}
    if title and not out.get("title"):
        out["title"] = title
    show = out.get("show")
    if show is None:
        show = True
    out["show"] = bool(show)
    # titleShow 跟随 show，避免 show=false 仍显示
    out["titleShow"] = bool(out.get("titleShow")) if "titleShow" in out and show else bool(show)
    if not show:
        out["titleShow"] = False
    fs = out.get("fontSize")
    try:
        out["fontSize"] = int(float(fs)) if fs is not None and str(fs) != "" else 14
    except (TypeError, ValueError):
        out["fontSize"] = 14
    if not out.get("color"):
        out["color"] = "#ffffff" if str(theme).lower() == "dark" else "#333333"
    out.setdefault("hPosition", "center")
    out.setdefault("vPosition", "top")
    out.setdefault("isItalic", False)
    out.setdefault("isBolder", False)
    return out


def normalize_custom_style(cs: Any, *, theme: str = "light", title: str | None = None) -> dict:
    cs = dict(cs) if isinstance(cs, dict) else {}
    for ax in ("xAxis", "yAxis", "yAxisExt"):
        a = cs.get(ax)
        if not isinstance(a, dict):
            continue
        a = dict(a)
        a = _ensure_axis_line(a, is_y=(ax != "xAxis"))
        nf = normalize_formatter_cfg(a.get("axisLabelFormatter"))
        if nf:
            a["axisLabelFormatter"] = nf
        cs[ax] = a
    cs["legend"] = normalize_legend_style(cs.get("legend"), theme=theme)
    cs["text"] = normalize_title_style(cs.get("text"), title=title, theme=theme)
    return cs


def map_common_background(v1_cb: Any, resolve_image) -> dict:
    """v1 commonBackground → v3（图表卡背景图几乎全靠 outerImage）。"""
    bg = dict(BG)
    bg["innerPadding"] = dict(BG["innerPadding"])
    bg["borderRadius"] = dict(BG["borderRadius"])
    cb = v1_cb if isinstance(v1_cb, dict) else {}
    if not cb:
        return bg

    bg["innerPadding"] = _map_padding(cb.get("innerPadding"))
    bg["borderRadius"] = _map_radius(cb.get("borderRadius"))

    color = cb.get("backgroundColor") or cb.get("color")
    if color:
        bg["backgroundColor"] = color
    if cb.get("innerImageColor"):
        bg["innerImageColor"] = cb["innerImageColor"]

    outer = cb.get("outerImage")
    if isinstance(outer, dict):
        outer = (
            outer.get("url")
            or outer.get("imageUrl")
            or next(
                (
                    v
                    for v in outer.values()
                    if isinstance(v, str) and (v.startswith("data:") or "static-resource" in v)
                ),
                None,
            )
        )
    url = resolve_image(outer) if isinstance(outer, str) and outer else None
    enable = cb.get("backgroundImageEnable")
    if enable is None:
        enable = cb.get("enable")
    btype = cb.get("backgroundType") or ("outerImage" if url else None)

    # 无有效色时禁止 select=true（否则白边）
    if cb.get("backgroundColorSelect") is not None:
        bg["backgroundColorSelect"] = bool(cb.get("backgroundColorSelect")) and bool(color)
    else:
        bg["backgroundColorSelect"] = False

    if url:
        bg["outerImage"] = url
        bg["backgroundType"] = "outerImage"
        bg["backgroundImageEnable"] = True if enable is None else bool(enable)
        # 有外置图时关掉纯色底，避免盖住装饰框 / 白边
        if not color:
            bg["backgroundColorSelect"] = False
    elif btype == "innerImage":
        ii = cb.get("innerImage")
        if isinstance(ii, str) and ii:
            bg["innerImage"] = ii
        bg["backgroundType"] = "innerImage"
        bg["backgroundImageEnable"] = bool(enable) if enable is not None else bool(ii)
    return bg


def base_comp(style: dict, cid: str, common_bg: dict | None = None) -> dict:
    return {
        "id": cid,
        "canvasId": "canvas-main",
        "isShow": True,
        "isLock": False,
        "category": "base",
        "dashboardHidden": False,
        "maintainRadio": False,
        "aspectRatio": 1,
        "dragging": False,
        "resizing": False,
        "collapseName": [
            "position", "background", "style", "picture", "frameLinks",
            "videoLinks", "streamLinks", "carouselInfo", "events", "decoration_style",
        ],
        "linkage": {
            "duration": 0,
            "data": [{"id": "", "label": "", "event": "", "style": [{"key": "", "value": ""}]}],
        },
        "animations": [],
        "groupStyle": {},
        "matrixStyle": {},
        "commonBackground": common_bg if isinstance(common_bg, dict) else dict(BG),
        "events": EVENTS,
        "carousel": {"enable": False, "time": 10},
        "multiDimensional": {"enable": False, "x": 0, "y": 0, "z": 0},
        "editing": False,
        "canvasActive": False,
        "actionSelection": {"linkageActive": "custom"},
        "x": 1,
        "y": 1,
        "sizeX": 36,
        "sizeY": 14,
        "linkageFilters": [],
        "mobileSelected": False,
        "style": style,
    }


def load_style_template() -> dict:
    p = SKILL / "fixtures" / "v3" / "canvas_style_template.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _svg_intrinsic_size(raw: bytes) -> tuple[float, float] | None:
    """读 SVG width/height 或 viewBox，供装饰虚线判断极端宽高比。"""
    try:
        text = raw.decode("utf-8", "replace")
    except Exception:
        return None
    vb = re.search(r'viewBox\s*=\s*"([^"]+)"', text, re.I)
    if vb:
        parts = re.split(r"[\s,]+", vb.group(1).strip())
        if len(parts) >= 4:
            try:
                return float(parts[2]), float(parts[3])
            except ValueError:
                pass
    wm = re.search(r'\bwidth\s*=\s*"([0-9.]+)', text, re.I)
    hm = re.search(r'\bheight\s*=\s*"([0-9.]+)', text, re.I)
    if wm and hm:
        try:
            return float(wm.group(1)), float(hm.group(1))
        except ValueError:
            return None
    return None


def is_svg_datauri(data_uri: str | None) -> bool:
    return bool(re.match(r"data:image/svg\+xml;", data_uri or "", re.I))


def svg_needs_equiratio(data_uri: str | None, *, box_w: float | None = None, box_h: float | None = None) -> bool:
    """细长装饰 SVG（标题下虚线箭头等）非等比铺满会被拉成实线。"""
    if not is_svg_datauri(data_uri):
        return False
    m = re.match(r"data:image/svg\+xml;base64,(.+)", data_uri or "", re.S | re.I)
    if not m:
        return True
    try:
        raw = base64.b64decode(m.group(1))
    except Exception:
        return True
    size = _svg_intrinsic_size(raw)
    if not size:
        return True
    sw, sh = size
    if sw <= 0 or sh <= 0:
        return True
    aspect = max(sw, sh) / min(sw, sh)
    if aspect >= 8:
        return True
    if box_w and box_h and box_w > 0 and box_h > 0:
        box_aspect = max(box_w, box_h) / min(box_w, box_h)
        # 框比例与 SVG 差很多 → adaptation 会严重非等比拉伸
        if box_aspect >= 3 and abs(box_aspect - aspect) / aspect > 0.8:
            return True
    return False


def _svg_datauri_to_png_bytes(data_uri: str) -> bytes | None:
    """v3 仅接受「安全」静态 SVG；iconfont 外链字体会 40001。统一栅格成 PNG。

    细长虚线装饰用更高分辨率，减轻抗锯齿把空隙糊成实线。
    """
    m = re.match(r"data:image/svg\+xml;base64,(.+)", data_uri or "", re.S | re.I)
    if not m:
        return None
    raw = base64.b64decode(m.group(1))
    # 去掉外链 @font-face，避免渲染器拉网
    try:
        text = raw.decode("utf-8", "replace")
        text = re.sub(r"<defs>.*?</defs>", "", text, flags=re.S | re.I)
        raw = text.encode("utf-8")
    except Exception:
        pass
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=raw, filetype="svg")
        page = doc[0]
        size = _svg_intrinsic_size(raw)
        # 细长装饰（虚线箭头）提高采样，避免 1px 段被糊实
        dpi = 320
        if size:
            sw, sh = size
            aspect = max(sw, sh) / max(min(sw, sh), 0.01)
            if aspect >= 8:
                dpi = 480
        pix = page.get_pixmap(alpha=True, dpi=dpi)
        return pix.tobytes("png")
    except Exception as e1:
        try:
            import cairosvg  # type: ignore

            return cairosvg.svg2png(bytestring=raw, scale=3)
        except Exception as e2:
            print("  svg→png fail", str(e1)[:60], "|", str(e2)[:60])
            return None


def upload_datauri(cfg: dict, data_uri: str) -> str | None:
    m = re.match(r"data:image/([A-Za-z0-9.+\-]+);base64,(.+)", data_uri or "", re.S)
    if not m:
        return None
    mime = m.group(1).lower()
    raw = base64.b64decode(m.group(2))
    # svg 上传易 500：统一栅格成 png
    if mime in ("svg+xml", "svg"):
        png = _svg_datauri_to_png_bytes(data_uri)
        if not png:
            return None
        mime, raw = "png", png
    ext = {"jpeg": "jpg", "svg+xml": "svg", "x-icon": "ico"}.get(mime, mime.split("+")[0] or "bin")
    fid = snow()
    boundary = "----WB" + uuid.uuid4().hex[:16]
    ctype = f"image/{mime}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{fid}.{ext}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode() + raw + f"\r\n--{boundary}--\r\n".encode()
    base, ak, sk = v3_ak(cfg)
    headers = build_headers(ak, sk)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    import urllib.request

    req = urllib.request.Request(
        f"{base}/de2api/staticResource/upload/{fid}", data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.loads(r.read().decode() or "{}")
        if resp.get("code") == 0:
            return f"/static-resource/{fid}.{ext}"
    except Exception as e:
        print("  upload fail", str(e)[:80])
    return None


def adapt_chart(ch: dict, new_id: str, *, theme: str = "light") -> dict:
    ctype = ch.get("type") or ch.get("chartType") or "bar"
    ctype = INNER_MAP.get(ctype, ctype)
    title = ch.get("title") or ch.get("name") or ctype
    # v1 常带 echarts，但 v3 地图/玫瑰图等只注册在 antv
    render = "custom" if ctype == "indicator" else ("antv" if ctype in ANTV_TYPES else (ch.get("render") or "antv"))
    if render == "echarts" and ctype in ANTV_TYPES:
        render = "antv"
    ca = maybe_obj(ch.get("customAttr")) or {}
    if not isinstance(ca, dict):
        ca = {}
    # 先做通用 attr 规范化（含 map.id / indicator 色号 / tooltip 色）
    ca = ensure_custom_attr(ca, ctype, theme=theme)
    # 玫瑰图尺寸（ensure 已带部分 size；这里强制 radius）
    if ctype == "pie-rose" and isinstance(ca.get("size"), dict):
        size = ca["size"]
        bs = ca.get("basicStyle") if isinstance(ca.get("basicStyle"), dict) else {}
        bs["radius"] = int(size.get("pieOuterRadius") or bs.get("radius") or 80)
        bs["innerRadius"] = int(size.get("pieInnerRadius") or 0)
        bs["roseType"] = size.get("pieRoseType") or "area"
        ca["basicStyle"] = bs
    return {
        "id": int(new_id),
        "title": title,
        "name": title,
        "type": ctype,
        "render": render,
        "resultCount": ch.get("resultCount") or 1000,
        "resultMode": ch.get("resultMode") or "custom",
        # 编辑换轴会校验 refreshTime∈[1,3600] 整数；缺省/null →「请输入正确数值」
        "refreshViewEnable": False,
        "refreshTime": 5,
        "refreshUnit": "minute",
        "dataFrom": "template",
        "tableId": None,
        "sourceTableId": None,
        "sceneId": None,
        "isPlugin": False,
        "customAttr": ca,
        "customStyle": normalize_custom_style(
            maybe_obj(ch.get("customStyle")) or {}, theme=theme, title=title
        ),
        "customFilter": {},
        "senior": maybe_obj(ch.get("senior")) or {},
        "xAxis": maybe_obj(ch.get("xAxis")) or [],
        "yAxis": maybe_obj(ch.get("yAxis")) or [],
        "xAxisExt": maybe_obj(ch.get("xAxisExt")) or [],
        "yAxisExt": maybe_obj(ch.get("yAxisExt")) or [],
        "extStack": maybe_obj(ch.get("extStack")) or [],
        "extBubble": maybe_obj(ch.get("extBubble")) or [],
        "drillFields": maybe_obj(ch.get("drillFields")) or [],
        "viewFields": maybe_obj(ch.get("viewFields")) or [],
    }


# ── convert ────────────────────────────────────────────────────

def convert_zip(cfg: dict | None, zip_path: Path, out_dir: Path, prefix: str = "MIG-") -> tuple[dict, Path]:
    with zipfile.ZipFile(zip_path) as zf:
        det = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
        rel = json.loads(zf.read("DATA_RELATION.DE").decode("utf-8"))
        app = json.loads(zf.read("APP.json").decode("utf-8"))

    name = det.get("name") or app.get("appName") or zip_path.stem
    comps_v1 = json.loads(det["panelData"])
    style_v1 = json.loads(det["panelStyle"])
    dyn_v1 = json.loads(det.get("dynamicData") or "{}")
    static_map = parse_maybe(det.get("staticResource") or "{}", {})
    if not isinstance(static_map, dict):
        static_map = {}
    print(f"[src] {name} comps={len(comps_v1)} views={len(dyn_v1)} static={len(static_map)}")

    id_map = {vid: snow() for vid in dyn_v1.keys()}
    img_cache: dict[str, str] = {}

    def resolve_image_ref(ref: str) -> str | None:
        """path / dataURI / staticResource key → v3 /static-resource/…"""
        if not isinstance(ref, str) or not ref:
            return None
        if "static-resource" in ref and not ref.startswith("data:"):
            return ref
        # TEMPLATE.DET 的 staticResource：key 常为相对路径，value 为 dataURI
        data_uri = None
        if ref.startswith("data:"):
            data_uri = ref
        elif ref in static_map:
            data_uri = static_map[ref]
        else:
            # 尝试去前缀匹配
            for k, v in static_map.items():
                if k.endswith(ref) or ref.endswith(k) or ref in k or k in ref:
                    data_uri = v if isinstance(v, str) else None
                    break
        if not data_uri:
            return None
        if not isinstance(data_uri, str):
            return None
        if "static-resource" in data_uri and not data_uri.startswith("data:"):
            return data_uri
        if not data_uri.startswith("data:") or not cfg:
            return None
        key = hashlib.sha1(data_uri.encode("utf-8", "ignore")).hexdigest()
        if key in img_cache:
            return img_cache[key]
        url = upload_datauri(cfg, data_uri)
        if url:
            img_cache[key] = url
        return url

    def ensure_url(data_uri: str) -> str | None:
        return resolve_image_ref(data_uri)

    bg_raw = (style_v1.get("panel") or {}).get("imageUrl")
    bg_url = ensure_url(bg_raw) if isinstance(bg_raw, str) else None
    theme = ((style_v1.get("panel") or {}).get("themeColor") or "light")

    comps_v3: list[dict] = []
    skipped: list[str] = []
    dyn_v3: dict[str, Any] = {}

    for c in comps_v1:
        kind = c.get("component")
        st = style_of(c)
        cbg = map_common_background(c.get("commonBackground"), ensure_url)
        if kind == "user-view":
            pv = D(c.get("propValue"))
            vid = pv.get("viewId")
            new_id = id_map.get(vid) or snow()
            if vid and vid not in id_map:
                id_map[vid] = new_id
            ch = {}
            if vid and vid in dyn_v1:
                try:
                    ch = json.loads(dyn_v1[vid]) if isinstance(dyn_v1[vid], str) else dyn_v1[vid]
                except Exception:
                    ch = {}
                if not isinstance(ch, dict):
                    ch = {}
            # GDP 等板 propValue 无 innerType，必须从 dynamicData.type 取
            raw_inner = pv.get("innerType") or ch.get("type") or ch.get("chartType") or "bar"
            inner = INNER_MAP.get(raw_inner, raw_inner)
            item = base_comp(st, new_id, cbg)
            item.update(
                {
                    "component": "UserView",
                    "label": c.get("label") or ch.get("title") or "用户视图",
                    "name": c.get("label") or ch.get("title") or "用户视图",
                    "icon": c.get("icon") or inner or "bar",
                    "innerType": inner,
                    "propValue": {"textValue": "", "urlList": []},
                    "state": "prepare",
                    "render": "custom" if inner == "indicator" else "antv",
                    "isPlugin": False,
                }
            )
            comps_v3.append(item)
            if ch:
                dyn_v3[new_id] = adapt_chart(ch, new_id, theme=theme)

        elif kind in ("v-text", "de-rich-text", "rich-text"):
            new_id = snow()
            raw_pv = c.get("propValue")
            if isinstance(raw_pv, str):
                text = raw_pv
            else:
                pv = D(raw_pv)
                text = pv.get("textContent") or pv.get("textValue") or pv.get("content") or ""
            html = vtext_to_rich_html(str(text or ""), st)
            st = fit_rich_text_style(st, str(text or ""))
            try:
                fs_n = float(st.get("fontSize") or 14)
                h_n = float(st.get("height") or 0)
            except (TypeError, ValueError):
                fs_n, h_n = 14.0, 0.0
            valign = "top-align" if h_n and h_n < fs_n * 1.6 else "center-align"
            item = base_comp(st, new_id, cbg)
            item.update(
                {
                    "component": "UserView",
                    "label": "富文本",
                    "name": "富文本",
                    "icon": "rich-text",
                    "innerType": "rich-text",
                    "propValue": {
                        "textValue": html,
                        "urlList": [],
                        "innerType": "rich-text",
                        "render": "custom",
                        "verticalAlign": valign,
                    },
                    "state": "prepare",
                    "render": "custom",
                    "isPlugin": False,
                }
            )
            dyn_v3[new_id] = {
                "id": int(new_id),
                "type": "rich-text",
                "render": "custom",
                "title": "富文本",
                "dataFrom": "template",
                "customAttr": {},
                # customStyle.text 必须是标题样式对象；误塞正文 string 会触发
                #「Cannot create property fontFamily on string」并连带搞乱提示层
                "customStyle": {
                    "text": normalize_title_style(
                        {
                            "show": False,
                            "titleShow": False,
                            "fontSize": st.get("fontSize") or 14,
                            "color": st.get("color") or "#333333",
                        },
                        title="富文本",
                        theme=theme,
                    )
                },
                "tableId": None,
            }
            comps_v3.append(item)

        elif kind == "Picture":
            raw = c.get("propValue")
            url = None
            if isinstance(raw, str):
                url = ensure_url(raw)
            elif isinstance(raw, dict):
                url = ensure_url(raw.get("url") or "") if raw.get("url") else None
            if not url:
                skipped.append("Picture(no-url)")
                continue
            new_id = snow()
            src_uri = raw if isinstance(raw, str) else None
            if svg_needs_equiratio(
                src_uri,
                box_w=float(st.get("width") or 0) or None,
                box_h=float(st.get("height") or 0) or None,
            ):
                st["adaptation"] = "equiratio"
            else:
                st.setdefault("adaptation", "adaptation")
            item = base_comp(st, new_id, cbg)
            flip = {"horizontal": False, "vertical": False}
            if isinstance(raw, dict) and isinstance(raw.get("flip"), dict):
                flip = {
                    "horizontal": bool(raw["flip"].get("horizontal")),
                    "vertical": bool(raw["flip"].get("vertical")),
                }
            item.update(
                {
                    "component": "Picture",
                    "label": "图片",
                    "name": "图片",
                    "icon": "",
                    "type": "picture-add",
                    # v3 Picture 组件读 propValue.url，字符串无效
                    "propValue": {"url": url, "flip": flip},
                    "innerType": "Picture",
                }
            )
            comps_v3.append(item)
        elif kind in ("rect-shape", "RectShape"):
            # GDP 顶栏白底等装饰矩形；漏迁会导致标题悬空、背景不一致
            new_id = snow()
            st2 = dict(st)
            if not st2.get("backgroundColor"):
                st2["backgroundColor"] = "#FFFFFF"
            st2.setdefault("borderActive", True)
            item = base_comp(st2, new_id, cbg)
            item.update(
                {
                    "component": "RectShape",
                    "label": "矩形",
                    "name": "矩形",
                    "icon": "icon_graphical",
                    "innerType": "RectShape",
                    "propValue": c.get("propValue") if c.get("propValue") not in (None, "") else "&nbsp;",
                    "style": st2,
                }
            )
            comps_v3.append(item)
        elif kind in ("de-show-date", "DeTimeClock"):
            # 双碳右上角时间；v1 propValue 常为空串，v3 必须对象 + formatInfo，否则每秒 TypeError
            new_id = snow()
            st2 = dict(st)
            try:
                st2["fontSize"] = int(float(st2.get("fontSize") or 22))
            except (TypeError, ValueError):
                st2["fontSize"] = 22
            st2.setdefault("fontWeight", "normal")
            st2.setdefault("fontStyle", "normal")
            st2.setdefault("textAlign", st2.get("textAlign") or "left")
            st2.setdefault("color", st2.get("color") or "#000000")
            fmt = c.get("formatInfo") if isinstance(c.get("formatInfo"), dict) else {}
            format_info = {
                "openMode": str(fmt.get("openMode") if fmt.get("openMode") is not None else "0"),
                "showWeek": bool(fmt.get("showWeek")) if fmt.get("showWeek") is not None else False,
                "showDate": True if fmt.get("showDate") is None else bool(fmt.get("showDate")),
                "dateFormat": fmt.get("dateFormat") or "yyyy-MM-dd",
                "timeFormat": fmt.get("timeFormat") or "hh:mm:ss",
            }
            pv = c.get("propValue")
            if not isinstance(pv, dict):
                pv = {}
            item = base_comp(st2, new_id, cbg)
            item.update(
                {
                    "component": "DeTimeClock",
                    "label": "时间",
                    "name": "时间",
                    "icon": "dv-more-time-clock",
                    "innerType": "DeTimeClock",
                    "propValue": pv,
                    "formatInfo": format_info,
                    "style": st2,
                    "editing": False,
                    "canvasActive": False,
                }
            )
            comps_v3.append(item)
        else:
            skipped.append(str(kind))

    canvas_style = apply_canvas_panel_style(load_style_template(), style_v1, bg_url)

    det2 = {
        "name": f"{prefix}{name}",
        "templateType": "self",
        "snapshot": TINY_PNG,
        "dvType": "dataV",
        "nodeType": "template",
        "version": 3,
        "canvasStyleData": json.dumps(canvas_style, ensure_ascii=False, separators=(",", ":")),
        "componentData": json.dumps(comps_v3, ensure_ascii=False, separators=(",", ":")),
        "dynamicData": json.dumps(dyn_v3, ensure_ascii=False, separators=(",", ":")),
        "staticResource": "{}",
        "appData": None,
        "_meta": {
            "source_name": name,
            "id_map": id_map,
            "skipped": skipped,
            "relation_tables": maybe_obj(rel.get("datasetInfo") or rel.get("datasetList")),
            "source_zip": zip_path.name,
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]+', "_", name)
    det2_path = out_dir / f"{prefix}{safe}-TEMPLATE.DET2.json"
    # 落盘时拆出 _meta
    meta = det2.pop("_meta")
    det2_path.write_text(json.dumps(det2, ensure_ascii=False), encoding="utf-8")
    meta_path = out_dir / f"{prefix}{safe}.meta.json"
    meta.update({"comps": len(comps_v3), "dyn": len(dyn_v3), "imgs": len(img_cache), "det2": det2_path.name})
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    # 旁路保存 id_map 供 bind 用（雪花已变，bind 按 title 对齐 chartViewsInfo）
    print(f"[convert] ok={len(comps_v3)} skipped={skipped} dyn={len(dyn_v3)} -> {det2_path.name}")
    det2["_meta"] = meta  # 内存仍带
    return det2, det2_path


# ── import / create ────────────────────────────────────────────

def find_category(cfg: dict) -> str:
    opt = (cfg.get("options") or {}).get("template_category_id")
    if opt:
        return str(opt)
    base, ak, sk = v3_ak(cfg)
    s, r = call(base, ak, sk, "/de2api/templateManage/findCategories", {}, timeout=60)
    data = r.get("data") or []
    if isinstance(data, list) and data:
        return str(data[0].get("id"))
    raise RuntimeError(f"无模板分类: {r}")


def import_template(cfg: dict, det2: dict) -> str:
    cat = find_category(cfg)
    payload = {
        "id": None,
        "level": 1,
        "pid": cat,
        "categories": [cat],
        "dvType": "dataV",
        "nodeType": "template",
        "name": det2["name"],
        "templateStyle": det2["canvasStyleData"],
        "templateData": det2["componentData"],
        "dynamicData": det2["dynamicData"],
        "appData": det2.get("appData"),
        "staticResource": det2.get("staticResource") or "{}",
        "snapshot": det2.get("snapshot") or TINY_PNG,
        "templateType": "self",
        "version": 3,
    }
    base, ak, sk = v3_ak(cfg)
    s, r = call(base, ak, sk, "/de2api/templateManage/save", payload, timeout=120)
    print(f"[import] status={s} code={r.get('code')} msg={r.get('msg')}")
    tid = (r.get("data") or {}).get("id")
    if not tid:
        raise RuntimeError(f"template save 无 id: {r}")
    print(f"[import] templateId={tid}")
    return str(tid)


def _repair_orphan_views(comps: list, views: dict, det2: dict | None) -> tuple[list, dict, int]:
    """decompression 常丢掉 map/scatter 的 canvasViewInfo，组件却留着旧 id → 白板。用 DET2.dynamicData 按类型+标题补回。"""
    if not det2:
        return comps, views, 0
    dyn_raw = det2.get("dynamicData")
    dyn = json.loads(dyn_raw) if isinstance(dyn_raw, str) else (dyn_raw or {})
    if not isinstance(dyn, dict):
        return comps, views, 0
    pool: list[dict] = []
    for v in dyn.values():
        if isinstance(v, dict) and v.get("type") not in (None, "rich-text"):
            pool.append(dict(v))
    used: set[int] = set()
    views_out = {str(k): v for k, v in views.items()}
    repaired = 0
    for c in comps:
        if c.get("component") != "UserView":
            continue
        if c.get("innerType") in ("rich-text", None, ""):
            continue
        cid = str(c.get("id"))
        if cid in views_out:
            continue
        # 找未使用的同类型视图，优先标题匹配
        label = (c.get("label") or c.get("name") or "").strip()
        cand_idx = None
        for i, v in enumerate(pool):
            if i in used:
                continue
            if INNER_MAP.get(v.get("type"), v.get("type")) != c.get("innerType"):
                continue
            if label and (v.get("title") or v.get("name")) == label:
                cand_idx = i
                break
            if cand_idx is None:
                cand_idx = i
        if cand_idx is None:
            continue
        used.add(cand_idx)
        src = pool[cand_idx]
        new_id = snow()
        view = dict(src)
        view["id"] = int(new_id)
        view["title"] = src.get("title") or label or c.get("innerType")
        view["name"] = view["title"]
        # 模板轴里常残留 v1 UUID，saveCanvas 要 Long → 必须清空，bind 再按标题重绑
        for ax in (
            "xAxis", "yAxis", "xAxisExt", "yAxisExt",
            "extStack", "extBubble", "extLabel", "extTooltip",
            "drillFields", "viewFields",
        ):
            view[ax] = []
        view["tableId"] = None
        view["sourceTableId"] = None
        view["sceneId"] = None
        view["dataFrom"] = "template"
        view["refreshViewEnable"] = False
        view["refreshTime"] = 5
        view["refreshUnit"] = "minute"
        c["id"] = new_id
        views_out[new_id] = view
        repaired += 1
        print(f"[repair] orphan {c.get('innerType')} → {new_id} title={view['title']}")
    return comps, views_out, repaired


def create_board(cfg: dict, template_id: str, board_name: str, det2: dict | None = None) -> str:
    base, ak, sk = v3_ak(cfg)
    body = {
        "newFrom": "new_inner_template",
        "templateId": template_id,
        "name": board_name,
        "type": "dataV",
    }
    s, r = call(base, ak, sk, "/de2api/dataVisualization/decompression", body, timeout=120)
    print(f"[decompression] status={s} code={r.get('code')} msg={r.get('msg')}")
    if r.get("code") != 0:
        raise RuntimeError(f"decompression failed: {r}")
    vo = r.get("data") or {}
    comps = json.loads(vo.get("componentData") or "[]")
    for c in comps:
        if "id" in c:
            c["id"] = str(c["id"])
    views = vo.get("canvasViewInfo") or {}
    comps, views, n_rep = _repair_orphan_views(comps, views, det2)
    if n_rep:
        print(f"[repair] restored {n_rep} orphan views")
    # Picture：禁止白底 select（装饰图白边）
    for c in comps:
        if c.get("component") != "Picture":
            continue
        bg = c.get("commonBackground") if isinstance(c.get("commonBackground"), dict) else dict(BG)
        bg = dict(bg)
        bg["backgroundColorSelect"] = False
        bg["backgroundColor"] = ""
        bg["innerPadding"] = _map_padding(0)
        c["commonBackground"] = bg
    save_body = {
        "canvasStyleData": vo.get("canvasStyleData"),
        "componentData": json.dumps(comps, ensure_ascii=False, separators=(",", ":")),
        "canvasViewInfo": views,
        "appData": vo.get("appData"),
        "dataState": "ready",
        "name": board_name,
        "pid": "0",
        "type": "dataV",
        "status": 0,
        "selfWatermarkStatus": True,
        "mobileLayout": False,
        "weight": 9,
        "checkVersion": "3.3.1",
        "checkHistory": True,
        "expectedContentId": "0",
    }
    s2, r2 = call(base, ak, sk, "/de2api/dataVisualization/saveCanvas", save_body, timeout=120)
    print(f"[saveCanvas] status={s2} code={r2.get('code')} msg={r2.get('msg')} data={r2.get('data')}")
    nid = r2.get("data") or vo.get("id")
    if s2 >= 400 or r2.get("code") not in (0, None) or not nid or (
        isinstance(nid, str) and not str(nid).isdigit()
    ):
        raise RuntimeError(f"saveCanvas failed status={s2} code={r2.get('code')} data={r2.get('data')}")
    avs = [int(k) for k in views.keys() if str(k).isdigit()]
    call(
        base,
        ak,
        sk,
        "/de2api/dataVisualization/updatePublishStatus",
        {
            "id": int(nid) if str(nid).isdigit() else nid,
            "name": board_name,
            "status": 1,
            "type": "dataV",
            "activeViewIds": avs,
        },
        timeout=60,
    )
    print(f"[board] id={nid} name={board_name}")
    return str(nid)


# ── bind ───────────────────────────────────────────────────────

def enrich_axis(axis: Any, by_origin: dict, dsid: int | str) -> list:
    out = []
    for item in parse_maybe(axis, []):
        if not isinstance(item, dict):
            continue
        src = by_origin.get(item.get("originName")) or by_origin.get(item.get("name")) or {}
        if not src:
            for f in by_origin.values():
                if str(f.get("id")) == str(item.get("id")):
                    src = f
                    break
        if not src:
            continue
        # IndicatorHandler 等会直接 getCompareCalc().getType()，缺省必 NPE
        # 同环比/快速计算：保留 v1 type（year_yoy/month_mom…）；缺省才补 none
        compare = item.get("compareCalc") if isinstance(item.get("compareCalc"), dict) else None
        if not compare:
            compare = {
                "type": "none",
                "field": "",
                "custom": None,
                "resultData": "absolute",
                "escape": False,
            }
        else:
            compare = dict(compare)
            # 对比日期字段 id 须换成 v3 字段；否则编辑/取数对不上
            cf = compare.get("field")
            if cf:
                hit_f = by_origin.get(cf) if not str(cf).isdigit() else None
                if not hit_f:
                    for f in by_origin.values():
                        if str(f.get("id")) == str(cf) or f.get("originName") == cf or f.get("name") == cf:
                            hit_f = f
                            break
                if hit_f and hit_f.get("id") is not None:
                    compare["field"] = hit_f.get("id")
            cust = compare.get("custom")
            if isinstance(cust, dict) and cust.get("field"):
                cust = dict(cust)
                cf2 = cust.get("field")
                hit2 = None
                for f in by_origin.values():
                    if str(f.get("id")) == str(cf2) or f.get("originName") == cf2 or f.get("name") == cf2:
                        hit2 = f
                        break
                if hit2 and hit2.get("id") is not None:
                    cust["field"] = hit2.get("id")
                compare["custom"] = cust
        # 展示名：优先保留 v1 轴上的中文 name/chartShowName（勿用 originName 盖掉）
        display_name = (
            item.get("chartShowName")
            or item.get("name")
            or src.get("name")
            or src.get("originName")
        )
        # 排序必须与 v1 一致：禁止擅自把 year/date 的 none 改成 asc（双碳等板 v1 明确未排序）
        sort = item.get("sort") if item.get("sort") not in (None, "") else "none"
        fc = normalize_formatter_cfg(item.get("formatterCfg"))
        row = {
            "id": src.get("id"),
            "originName": src.get("originName"),
            "name": display_name,
            "chartShowName": item.get("chartShowName") or display_name,
            "dataeaseName": src.get("dataeaseName"),
            "fieldShortName": src.get("fieldShortName") or src.get("dataeaseName"),
            "deType": src.get("deType"),
            "deExtractType": src.get("deExtractType"),
            "groupType": item.get("groupType") or src.get("groupType"),
            "type": src.get("type"),
            "extField": src.get("extField") or 0,
            "checked": True,
            "summary": item.get("summary") or "sum",
            "sort": sort,
            "filter": [],
            "compareCalc": compare,
            "datasourceId": src.get("datasourceId"),
            "datasetTableId": src.get("datasetTableId"),
            "datasetGroupId": dsid,
            "columnIndex": item.get("columnIndex")
            if item.get("columnIndex") is not None
            else src.get("columnIndex") or 0,
        }
        if fc:
            row["formatterCfg"] = fc
        out.append(row)
    return out


def ensure_custom_attr(ca: Any, ctype: str | None = None, *, theme: str = "light") -> dict:
    ca = dict(ca) if isinstance(ca, dict) else {}
    # v1 color/size → basicStyle
    color = ca.get("color")
    if isinstance(color, dict) and isinstance(color.get("colors"), list):
        bs = ca.get("basicStyle") if isinstance(ca.get("basicStyle"), dict) else {}
        bs["colors"] = list(color["colors"])
        if color.get("alpha") is not None:
            bs["alpha"] = color["alpha"]
        if color.get("value"):
            bs["colorScheme"] = color["value"]
        ca["basicStyle"] = bs
    size = ca.get("size")
    if isinstance(size, dict):
        bs = ca.get("basicStyle") if isinstance(ca.get("basicStyle"), dict) else {}
        for k in (
            "barWidth", "barGap", "lineWidth", "lineSmooth", "lineArea",
            "pieInnerRadius", "pieOuterRadius", "pieRoseType", "pieRoseRadius",
        ):
            if size.get(k) is not None:
                bs[k] = size[k]
        if size.get("pieOuterRadius") is not None:
            bs["radius"] = int(size.get("pieOuterRadius") or 80)
        if size.get("pieInnerRadius") is not None:
            bs["innerRadius"] = int(size.get("pieInnerRadius") or 0)
        ca["basicStyle"] = bs
    if "basicStyle" not in ca:
        ca["basicStyle"] = {
            "colorScheme": "default",
            "colors": ["#5470c6", "#91cc75", "#fac858", "#ee6666", "#73c0de", "#3ba272"],
            "alpha": 100,
            "gradient": False,
        }
    # label：v1 echarts formatter（如 {c}%）→ v3 labelFormatter/quota 字段
    ca["label"] = normalize_label_attr(ca.get("label"), ctype)
    ca["tooltip"] = normalize_tooltip_attr(ca.get("tooltip"), theme=theme)
    ca.setdefault("misc", {})
    # 明细表：v1 tableColor → v3 tableHeader / tableCell（否则左下表空白/看不清）
    if ctype in ("table-info", "table-normal", "table-pivot"):
        src = {}
        if isinstance(ca.get("tableColor"), dict):
            src.update(ca["tableColor"])
        if isinstance(ca.get("color"), dict):
            for k, v in ca["color"].items():
                src.setdefault(k, v)
        th = dict(ca.get("tableHeader") or {}) if isinstance(ca.get("tableHeader"), dict) else {}
        tc = dict(ca.get("tableCell") or {}) if isinstance(ca.get("tableCell"), dict) else {}
        if src.get("tableHeaderBgColor"):
            th["tableHeaderBgColor"] = src["tableHeaderBgColor"]
        if src.get("tableFontColor") or src.get("dimensionColor"):
            th["tableHeaderFontColor"] = src.get("dimensionColor") or src.get("tableFontColor")
        if src.get("tableItemBgColor"):
            tc["tableItemBgColor"] = src["tableItemBgColor"]
        if src.get("tableFontColor") or src.get("quotaColor"):
            tc["tableFontColor"] = src.get("quotaColor") or src.get("tableFontColor") or "#000000"
        if src.get("tableBorderColor"):
            th.setdefault("showHorizonBorder", True)
            th.setdefault("showVerticalBorder", True)
            tc.setdefault("showHorizonBorder", True)
            tc.setdefault("showVerticalBorder", True)
        th.setdefault("tableHeaderBgColor", "#e1eaff")
        th.setdefault("tableHeaderFontColor", "#000000")
        th.setdefault("showTableHeader", True)
        tc.setdefault("tableItemBgColor", "#ffffff")
        tc.setdefault("tableFontColor", "#000000")
        size = ca.get("size") if isinstance(ca.get("size"), dict) else {}
        if size.get("tableTitleFontSize") is not None:
            try:
                th["tableTitleFontSize"] = int(float(size["tableTitleFontSize"]))
            except (TypeError, ValueError):
                pass
        if size.get("tableItemFontSize") is not None:
            try:
                tc["tableItemFontSize"] = int(float(size["tableItemFontSize"]))
            except (TypeError, ValueError):
                pass
        if size.get("tableTitleHeight") is not None:
            try:
                th["tableTitleHeight"] = int(float(size["tableTitleHeight"]))
            except (TypeError, ValueError):
                pass
        if size.get("tableItemHeight") is not None:
            try:
                tc["tableItemHeight"] = int(float(size["tableItemHeight"]))
            except (TypeError, ValueError):
                pass
        ca["tableHeader"] = th
        ca["tableCell"] = tc
        bs = ca.get("basicStyle") if isinstance(ca.get("basicStyle"), dict) else {}
        if src.get("tableBorderColor"):
            bs["tableBorderColor"] = src["tableBorderColor"]
        if src.get("tableStripe") is not None:
            bs["tableStripe"] = src["tableStripe"]
        ca["basicStyle"] = bs
    # 地图 / 指标卡专属（bind 用 v1 原样 customAttr 时也必须走这里）
    if ctype == "map" or ca.get("areaCode") or (isinstance(ca.get("map"), dict) and ca["map"].get("id")):
        if ctype == "map" or ca.get("areaCode"):
            ca = normalize_map_id(ca)
    if ctype == "indicator" or ctype == "text":
        ca = map_indicator_styles(ca)
    return ca


def build_dataset_map_from_names(cfg: dict, zip_path: Path) -> dict:
    """用 DATA_RELATION 表名与 v3 数据集名模糊匹配（demo_demo_X → demo_X）。"""
    with zipfile.ZipFile(zip_path) as zf:
        rel = json.loads(zf.read("DATA_RELATION.DE").decode("utf-8"))
    # 应用导出里常见键是 datasetTablesInfo（不是 datasetInfo）
    tables = parse_maybe(
        rel.get("datasetTablesInfo")
        or rel.get("datasetInfo")
        or rel.get("datasetList")
        or "[]",
        [],
    )
    base, ak, sk = v3_ak(cfg)
    s, r = call(base, ak, sk, "/de2api/datasetTree/tree", {"busiFlag": "dataset"}, timeout=60)
    v3_list: list[dict] = []

    def walk(n: Any) -> None:
        if isinstance(n, list):
            for x in n:
                walk(x)
            return
        if not isinstance(n, dict):
            return
        if n.get("leaf") or n.get("nodeType") == "dataset" or (n.get("id") and not n.get("children")):
            if n.get("name") and n.get("id") not in (None, "0", 0):
                v3_list.append(n)
        for c in n.get("children") or []:
            walk(c)

    walk(r.get("data"))
    by_name = {d.get("name"): d for d in v3_list if d.get("name")}
    mapping = {}
    for t in tables if isinstance(tables, list) else []:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("id") or "")
        tname = t.get("name") or ""
        # v1 常带 demo_demo_ 前缀
        candidates = [tname, tname.replace("demo_demo_", "demo_"), tname.replace("demo_", "", 1)]
        hit = None
        for c in candidates:
            if c in by_name:
                hit = by_name[c]
                break
        if not hit:
            for vn, vd in by_name.items():
                if vn and (vn in tname or tname.endswith(vn)):
                    hit = vd
                    break
        if hit and tid:
            mapping[tid] = {"v3_id": str(hit["id"]), "v3_name": hit.get("name")}
    return {"map": mapping, "v1_tables": tables, "matched": len(mapping)}


def bind_board(cfg: dict, board_id: str, zip_path: Path, ds_map: dict | None = None) -> dict:
    base, ak, sk = v3_ak(cfg)
    bid = int(board_id) if str(board_id).isdigit() else board_id

    with zipfile.ZipFile(zip_path) as zf:
        rel = json.loads(zf.read("DATA_RELATION.DE").decode("utf-8"))
        det0 = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
    charts = parse_maybe(rel.get("chartViewsInfo") or "[]", [])
    by_title: dict[str, dict] = {}
    for ch in charts:
        t = ch.get("title") or ch.get("name")
        if t and t not in by_title:
            by_title[t] = ch
    style_v1_bind = parse_maybe(det0.get("panelStyle"), {}) or {}
    theme_bind = ((style_v1_bind.get("panel") or {}).get("themeColor") or "light")

    if not ds_map:
        ds_map = build_dataset_map_from_names(cfg, zip_path)
        print(f"[bind] auto map matched={ds_map.get('matched')}")
    v1_to_v3 = {k: int(v["v3_id"]) for k, v in (ds_map.get("map") or {}).items() if v.get("v3_id")}

    s, r = call(base, ak, sk, "/de2api/dataVisualization/findById", {"id": bid, "busiFlag": "dataV"}, timeout=60)
    d = r.get("data") or {}
    if s >= 400 or r.get("code") not in (0, None) or not d or not (
        d.get("componentData") or d.get("canvasViewInfo")
    ):
        raise RuntimeError(
            f"findById failed status={s} code={r.get('code')} msg={r.get('msg')} "
            f"keys={list(d.keys()) if isinstance(d, dict) else d}"
        )
    views = d.get("canvasViewInfo") or {}
    field_cache: dict[Any, dict] = {}
    getdata_report = []

    for vid, view in list(views.items()):
        title = view.get("title")
        ch = by_title.get(title)
        if not ch:
            continue
        v1_tid = str(ch.get("tableId") or "")
        dsid = v1_to_v3.get(v1_tid)
        if not dsid:
            getdata_report.append({"title": title, "ok": False, "reason": "no dataset map"})
            continue
        if dsid not in field_cache:
            s2, r2 = call(base, ak, sk, f"/de2api/datasetTree/details/{dsid}", {}, timeout=60)
            fl = (r2.get("data") or {}).get("allFields") or []
            m = {}
            for f in fl:
                if f.get("originName"):
                    m[f["originName"]] = f
                if f.get("name"):
                    m[f["name"]] = f
            field_cache[dsid] = m
        by_o = field_cache[dsid]

        view["tableId"] = dsid
        view["dataFrom"] = "dataset"
        view["chartType"] = "private"
        view["aggregate"] = True
        view["isPlugin"] = False
        view["render"] = view.get("render") or "antv"
        view["sceneId"] = bid
        # 编辑器 calcData：Number(refreshTime) 须为 1–3600 整数
        try:
            rt = int(float(view.get("refreshTime")))
        except (TypeError, ValueError):
            rt = 0
        if not (1 <= rt <= 3600):
            view["refreshTime"] = 5
        else:
            view["refreshTime"] = rt
        view["refreshUnit"] = view.get("refreshUnit") or "minute"
        if view.get("refreshViewEnable") is None:
            view["refreshViewEnable"] = False
        for ax in (
            "xAxis", "yAxis", "xAxisExt", "yAxisExt",
            "extStack", "extBubble", "extLabel", "extTooltip", "drillFields",
        ):
            src_ax = ch.get(ax) if ch.get(ax) is not None else view.get(ax)
            view[ax] = enrich_axis(src_ax, by_o, dsid)
        view["viewFields"] = []
        view["customFilter"] = {}
        # 类型映射先做，ensure_custom_attr 依赖 ctype（map.id / indicator 色号）
        vt = view.get("type") or ch.get("type")
        view["type"] = INNER_MAP.get(vt, vt)
        if view["type"] in ANTV_TYPES:
            view["render"] = "antv"
        elif view["type"] == "indicator":
            view["render"] = "custom"
        # 以 v1 样式为准，并规范化轴精度 / map.id / 指标卡 RGB / legend·tooltip 色
        view["customAttr"] = ensure_custom_attr(
            parse_maybe(ch.get("customAttr"), view.get("customAttr") or {}),
            view["type"],
            theme=theme_bind,
        )
        # 轴/样式带 suffix=% 但 label 未带 % 时补齐（antv 不吃 echarts `{c}%` 时的兜底）
        _ensure_percent_label_from_axes(view)
        # 地图等依赖 seriesTooltipFormatter；轴字段已 remap 后再补
        ensure_series_tooltip_formatter(view)
        cs = normalize_custom_style(
            parse_maybe(ch.get("customStyle"), view.get("customStyle") or {}),
            theme=theme_bind,
            title=title,
        )
        if not isinstance(cs, dict):
            cs = {}
        # 指标卡：v1 标题（疆内游客…）常 show=true；勿强关，否则只剩轴名「（万人）」
        if view["type"] == "indicator":
            text = dict(cs.get("text") or {})
            if title and not text.get("title"):
                text["title"] = title
            # 保留 v1 show；缺省才 true（与字段名单位并存）
            if text.get("show") is None:
                text["show"] = True
            text["titleShow"] = bool(text.get("show"))
            text["show"] = bool(text.get("show"))
            cs["text"] = text
        view["customStyle"] = cs
        view["senior"] = parse_maybe(ch.get("senior"), {}) if isinstance(parse_maybe(ch.get("senior"), {}), dict) else {}
        views[vid] = view

        payload = dict(view)
        payload["id"] = int(vid) if str(vid).isdigit() else vid
        payload["chartExtRequest"] = {"user": 1}
        for k in ("xAxisExt", "yAxisExt", "extStack", "extBubble", "extLabel", "extTooltip", "drillFields", "viewFields"):
            payload.setdefault(k, [])
        s3, r3 = call(base, ak, sk, "/de2api/chartData/getData", payload, timeout=60)
        rows = None
        if r3.get("code") == 0 and isinstance(r3.get("data"), dict):
            rows = r3["data"].get("data")
        n = len(rows) if isinstance(rows, list) else ("obj" if rows else 0)
        print(f"  getData {str(title)[:28]:28s} type={str(view.get('type')):16s} code={r3.get('code')} rows={n}")
        getdata_report.append({"title": title, "type": view.get("type"), "code": r3.get("code"), "ok": r3.get("code") == 0, "rows": n})

    comps = json.loads(d.get("componentData") or "[]")

    # 回填组件卡背景图 / Picture.propValue（convert 早期版本会漏）
    img_cache: dict[str, str] = {}
    static_map: dict = {}
    v1_comps: list = []
    try:
        with zipfile.ZipFile(zip_path) as zf:
            det = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
            v1_comps = json.loads(det.get("panelData") or "[]")
            static_map = parse_maybe(det.get("staticResource") or "{}", {})
            if not isinstance(static_map, dict):
                static_map = {}
    except Exception as e:
        print(f"[bind] skip bg patch: {e}")

    def resolve_image_ref(ref: str) -> str | None:
        if not isinstance(ref, str) or not ref:
            return None
        if "static-resource" in ref and not ref.startswith("data:"):
            return ref
        data_uri = None
        if ref.startswith("data:"):
            data_uri = ref
        elif ref in static_map:
            data_uri = static_map[ref]
        else:
            for k, v in static_map.items():
                if k.endswith(ref) or ref.endswith(k) or ref in k or k in ref:
                    data_uri = v if isinstance(v, str) else None
                    break
        if not isinstance(data_uri, str):
            return None
        if "static-resource" in data_uri and not data_uri.startswith("data:"):
            return data_uri
        if not data_uri.startswith("data:"):
            return None
        # 勿用前缀截断：svg+xml;base64 头 120 字几乎相同，会把 1/2/3 徽章合成一张
        key = hashlib.sha1(data_uri.encode("utf-8", "ignore")).hexdigest()
        if key in img_cache:
            return img_cache[key]
        url = upload_datauri(cfg, data_uri)
        if url:
            img_cache[key] = url
        return url

    def v1_kind(c: dict) -> str:
        k = c.get("component")
        if k == "user-view":
            return "UserView"
        if k in ("v-text", "de-rich-text", "rich-text"):
            return "UserView"
        if k == "Picture":
            return "Picture"
        if k in ("rect-shape", "RectShape"):
            return "RectShape"
        if k in ("de-show-date", "DeTimeClock"):
            return "DeTimeClock"
        return str(k or "")

    def approx_pos(c: dict) -> tuple[float, float]:
        st = D(c.get("style"))
        return (round(float(st.get("left") or 0), 0), round(float(st.get("top") or 0), 0))

    v1_by_pos: dict[tuple, list] = {}
    for vc in v1_comps:
        v1_by_pos.setdefault((v1_kind(vc),) + approx_pos(vc), []).append(vc)

    bg_patched = 0
    pic_patched = 0
    used_v1: set[int] = set()
    for c in comps:
        c["id"] = str(c["id"])
        if c.get("component") == "UserView":
            c["state"] = "ready"
        st = D(c.get("style"))
        key = (c.get("component"), round(float(st.get("left") or 0), 0), round(float(st.get("top") or 0), 0))
        candidates = v1_by_pos.get(key) or []
        # 宽松：同类型最近邻
        hit = None
        if candidates:
            for vc in candidates:
                i = id(vc)
                if i not in used_v1:
                    hit = vc
                    used_v1.add(i)
                    break
        if not hit:
            best, best_d = None, 1e18
            for vc in v1_comps:
                if v1_kind(vc) != c.get("component"):
                    continue
                if id(vc) in used_v1:
                    continue
                lx, ty = approx_pos(vc)
                dlt = abs(lx - float(st.get("left") or 0)) + abs(ty - float(st.get("top") or 0))
                if dlt < best_d:
                    best, best_d = vc, dlt
            if best is not None and best_d < 40:
                hit = best
                used_v1.add(id(best))
        if not hit:
            # 无命中也清掉错误默认 padding/白底
            cur_bg = c.get("commonBackground") if isinstance(c.get("commonBackground"), dict) else {}
            fixed = dict(BG)
            fixed["innerPadding"] = dict(BG["innerPadding"])
            fixed["borderRadius"] = dict(BG["borderRadius"])
            if isinstance(cur_bg.get("outerImage"), str) and cur_bg.get("outerImage"):
                fixed["outerImage"] = cur_bg["outerImage"]
                fixed["backgroundType"] = "outerImage"
                fixed["backgroundImageEnable"] = True
            c["commonBackground"] = fixed
            bg_patched += 1
            continue
        new_bg = map_common_background(hit.get("commonBackground"), resolve_image_ref)
        # 始终回写（含 innerPadding=0、去白边）；保留已上传的 outerImage
        cur_bg = c.get("commonBackground") if isinstance(c.get("commonBackground"), dict) else {}
        if not new_bg.get("outerImage") and isinstance(cur_bg.get("outerImage"), str) and cur_bg.get("outerImage"):
            new_bg["outerImage"] = cur_bg["outerImage"]
            new_bg["backgroundType"] = "outerImage"
            new_bg["backgroundImageEnable"] = True
            new_bg["backgroundColorSelect"] = False
        c["commonBackground"] = new_bg
        bg_patched += 1
        if c.get("component") == "Picture":
            # 装饰图禁止白底 select，否则阿勒泰等深色板冒白边
            pbg = c.get("commonBackground") if isinstance(c.get("commonBackground"), dict) else {}
            pbg = dict(pbg)
            pbg["backgroundColorSelect"] = False
            pbg["backgroundColor"] = ""
            pbg["innerPadding"] = _map_padding(pbg.get("innerPadding") or 0)
            c["commonBackground"] = pbg
            raw = hit.get("propValue")
            url = None
            if isinstance(raw, str):
                url = resolve_image_ref(raw)
            elif isinstance(raw, dict) and raw.get("url"):
                url = resolve_image_ref(raw["url"]) if not str(raw["url"]).startswith("/static") else raw["url"]
            pv = c.get("propValue")
            if isinstance(pv, str) and pv:
                url = url or (pv if "static-resource" in pv else resolve_image_ref(pv))
            if url:
                c["propValue"] = {
                    "url": url,
                    "flip": {"horizontal": False, "vertical": False},
                }
                st2 = dict(st)
                src_uri = raw if isinstance(raw, str) else None
                if svg_needs_equiratio(
                    src_uri,
                    box_w=float(st2.get("width") or 0) or None,
                    box_h=float(st2.get("height") or 0) or None,
                ):
                    st2["adaptation"] = "equiratio"
                else:
                    st2.setdefault(
                        "adaptation",
                        (D(hit.get("style")).get("adaptation") or "adaptation"),
                    )
                c["style"] = st2
                pic_patched += 1

    # convert 阶段 SVG 上传失败会整图丢弃；这里把未匹配到的 v1 Picture 补回
    pic_added = 0
    shape_added = 0
    for vc in v1_comps:
        if v1_kind(vc) != "Picture":
            continue
        if id(vc) in used_v1:
            continue
        raw = vc.get("propValue")
        url = None
        if isinstance(raw, str):
            url = resolve_image_ref(raw)
        elif isinstance(raw, dict) and raw.get("url"):
            url = resolve_image_ref(raw["url"])
        if not url:
            continue
        new_id = snow()
        st_v = dict(D(vc.get("style")))
        src_uri = raw if isinstance(raw, str) else None
        if svg_needs_equiratio(
            src_uri,
            box_w=float(st_v.get("width") or 0) or None,
            box_h=float(st_v.get("height") or 0) or None,
        ):
            st_v["adaptation"] = "equiratio"
        else:
            st_v.setdefault("adaptation", "adaptation")
        for k in ("left", "top", "width", "height"):
            if st_v.get(k) is not None and st_v.get(k) != "":
                try:
                    st_v[k] = round(float(st_v[k]), 1)
                except (TypeError, ValueError):
                    pass
        cbg = map_common_background(vc.get("commonBackground"), resolve_image_ref)
        cbg["backgroundColorSelect"] = False
        cbg["backgroundColor"] = ""
        cbg["innerPadding"] = _map_padding(cbg.get("innerPadding") or 0)
        item = base_comp(st_v, new_id, cbg)
        item.update(
            {
                "component": "Picture",
                "label": "图片",
                "name": "图片",
                "icon": "",
                "type": "picture-add",
                "propValue": {"url": url, "flip": {"horizontal": False, "vertical": False}},
                "innerType": "Picture",
                "state": "ready",
            }
        )
        comps.append(item)
        used_v1.add(id(vc))
        pic_added += 1
    for vc in v1_comps:
        if v1_kind(vc) != "RectShape":
            continue
        if id(vc) in used_v1:
            continue
        # 已有同位置矩形则跳过
        st_v = dict(D(vc.get("style")))
        try:
            lx, ty = round(float(st_v.get("left") or 0), 0), round(float(st_v.get("top") or 0), 0)
        except (TypeError, ValueError):
            lx, ty = 0, 0
        exists = False
        for c in comps:
            if c.get("component") != "RectShape":
                continue
            stc = D(c.get("style"))
            if abs(round(float(stc.get("left") or 0), 0) - lx) <= 2 and abs(
                round(float(stc.get("top") or 0), 0) - ty
            ) <= 2:
                exists = True
                break
        if exists:
            used_v1.add(id(vc))
            continue
        new_id = snow()
        for k in ("left", "top", "width", "height"):
            if st_v.get(k) is not None and st_v.get(k) != "":
                try:
                    st_v[k] = round(float(st_v[k]), 1)
                except (TypeError, ValueError):
                    pass
        if not st_v.get("backgroundColor"):
            st_v["backgroundColor"] = "#FFFFFF"
        st_v.setdefault("borderActive", True)
        cbg = map_common_background(vc.get("commonBackground"), resolve_image_ref)
        item = base_comp(st_v, new_id, cbg)
        item.update(
            {
                "component": "RectShape",
                "label": "矩形",
                "name": "矩形",
                "icon": "icon_graphical",
                "innerType": "RectShape",
                "propValue": vc.get("propValue") if vc.get("propValue") not in (None, "") else "&nbsp;",
                "style": st_v,
                "state": "ready",
            }
        )
        comps.append(item)
        used_v1.add(id(vc))
        shape_added += 1
    time_added = 0
    for vc in v1_comps:
        if v1_kind(vc) != "DeTimeClock":
            continue
        if id(vc) in used_v1:
            continue
        st_v = dict(D(vc.get("style")))
        try:
            lx, ty = round(float(st_v.get("left") or 0), 0), round(float(st_v.get("top") or 0), 0)
        except (TypeError, ValueError):
            lx, ty = 0, 0
        exists = False
        for c in comps:
            if c.get("component") != "DeTimeClock":
                continue
            stc = D(c.get("style"))
            if abs(round(float(stc.get("left") or 0), 0) - lx) <= 2 and abs(
                round(float(stc.get("top") or 0), 0) - ty
            ) <= 2:
                exists = True
                break
        if exists:
            used_v1.add(id(vc))
            continue
        new_id = snow()
        for k in ("left", "top", "width", "height"):
            if st_v.get(k) is not None and st_v.get(k) != "":
                try:
                    st_v[k] = round(float(st_v[k]), 1)
                except (TypeError, ValueError):
                    pass
        try:
            st_v["fontSize"] = int(float(st_v.get("fontSize") or 22))
        except (TypeError, ValueError):
            st_v["fontSize"] = 22
        st_v.setdefault("fontWeight", "normal")
        st_v.setdefault("fontStyle", "normal")
        st_v.setdefault("textAlign", st_v.get("textAlign") or "left")
        st_v.setdefault("color", st_v.get("color") or "#000000")
        fmt = vc.get("formatInfo") if isinstance(vc.get("formatInfo"), dict) else {}
        format_info = {
            "openMode": str(fmt.get("openMode") if fmt.get("openMode") is not None else "0"),
            "showWeek": bool(fmt.get("showWeek")) if fmt.get("showWeek") is not None else False,
            "showDate": True if fmt.get("showDate") is None else bool(fmt.get("showDate")),
            "dateFormat": fmt.get("dateFormat") or "yyyy-MM-dd",
            "timeFormat": fmt.get("timeFormat") or "hh:mm:ss",
        }
        cbg = map_common_background(vc.get("commonBackground"), resolve_image_ref)
        item = base_comp(st_v, new_id, cbg)
        item.update(
            {
                "component": "DeTimeClock",
                "label": "时间",
                "name": "时间",
                "icon": "dv-more-time-clock",
                "innerType": "DeTimeClock",
                "propValue": {},
                "formatInfo": format_info,
                "style": st_v,
                "editing": False,
                "canvasActive": False,
                "state": "ready",
            }
        )
        comps.append(item)
        used_v1.add(id(vc))
        time_added += 1
    print(
        f"[bind] bg_patched={bg_patched} picture_patched={pic_patched} "
        f"picture_added={pic_added} shape_added={shape_added} time_added={time_added} "
        f"uploads={len(img_cache)}"
    )

    # 画布背景：始终按 v1 panel.imageUrl 重传对齐（勿沿用可能错误的旧 static-resource）
    canvas_style = parse_maybe(d.get("canvasStyleData"), {})
    if not isinstance(canvas_style, dict):
        canvas_style = {}
    try:
        with zipfile.ZipFile(zip_path) as zf:
            det = json.loads(zf.read("TEMPLATE.DET").decode("utf-8"))
        style_v1 = json.loads(det.get("panelStyle") or "{}")
        panel = style_v1.get("panel") or {}
        bg_raw = panel.get("imageUrl")
        bg_url = resolve_image_ref(bg_raw) if isinstance(bg_raw, str) else None
        canvas_style = apply_canvas_panel_style(canvas_style, style_v1, bg_url)
        print(f"[bind] canvas bg → {bg_url} color={canvas_style.get('backgroundColor')} select={canvas_style.get('backgroundColorSelect')}")
    except Exception as e:
        print(f"[bind] canvas bg skip: {e}")

    # 兜底：富文本 customStyle.text 必须是样式对象（正文在 propValue.textValue）
    for vid, view in list(views.items()):
        if not isinstance(view, dict):
            continue
        cs = view.get("customStyle") if isinstance(view.get("customStyle"), dict) else {}
        cs = dict(cs)
        if view.get("type") == "rich-text" or not isinstance(cs.get("text"), dict):
            cs["text"] = normalize_title_style(
                cs.get("text") if isinstance(cs.get("text"), dict) else {},
                title="富文本" if view.get("type") == "rich-text" else (view.get("title") or ""),
                theme=theme_bind,
            )
            if view.get("type") == "rich-text":
                cs["text"]["show"] = False
                cs["text"]["titleShow"] = False
            view["customStyle"] = cs
            views[vid] = view

    # 富文本：字号进 HTML；还原 <br>/&nbsp;；框高不够则抬升，避免裁切
    for c in comps:
        if c.get("component") != "UserView" or c.get("innerType") != "rich-text":
            continue
        st = D(c.get("style"))
        hit = None
        for vc in v1_comps:
            if vc.get("component") not in ("v-text", "de-rich-text", "rich-text"):
                continue
            lx, ty = approx_pos(vc)
            if abs(lx - float(st.get("left") or 0)) < 2 and abs(ty - float(st.get("top") or 0)) < 2:
                hit = vc
                break
        if not hit:
            continue
        vst = D(hit.get("style"))
        st2 = dict(st)
        # 几何以 v1 为准（曾被 fit 误抬高的 de-rich-text 必须压回）
        for k in ("width", "height", "left", "top"):
            if vst.get(k) is not None and vst.get(k) != "":
                try:
                    st2[k] = round(float(vst[k]), 1)
                except (TypeError, ValueError):
                    st2[k] = vst[k]
        for k in (
            "fontSize", "color", "fontWeight", "fontFamily",
            "letterSpacing", "textAlign", "lineHeight", "verticalAlign",
        ):
            if vst.get(k) is not None and vst.get(k) != "":
                st2[k] = vst[k]
        raw_pv = hit.get("propValue")
        if isinstance(raw_pv, str):
            plain = raw_pv
        else:
            pv = D(raw_pv)
            plain = pv.get("textContent") or pv.get("textValue") or pv.get("content") or ""
        # 几何已按 v1 还原，禁止再抬高（尾随 <br> 会误估行数）
        st2 = fit_rich_text_style(st2, str(plain or ""), allow_grow=False)
        c["style"] = st2
        cur = c.get("propValue") if isinstance(c.get("propValue"), dict) else {}
        cur = dict(cur)
        cur["textValue"] = vtext_to_rich_html(str(plain or ""), st2)
        try:
            fs_n = float(st2.get("fontSize") or 14)
            h_n = float(st2.get("height") or 0)
        except (TypeError, ValueError):
            fs_n, h_n = 14.0, 0.0
        cur["verticalAlign"] = "top-align" if h_n and h_n < fs_n * 1.6 else (
            cur.get("verticalAlign") or "center-align"
        )
        cur["innerType"] = "rich-text"
        cur["render"] = "custom"
        c["propValue"] = cur

    # 矮图上方已有装饰标题时关掉图内 title，避免标题+图例把绘图区挤「往下沉」
    rich_boxes = []
    for c in comps:
        if c.get("component") == "UserView" and c.get("innerType") == "rich-text":
            st = D(c.get("style"))
            try:
                rich_boxes.append(
                    (
                        float(st.get("left") or 0),
                        float(st.get("top") or 0),
                        float(st.get("width") or 0),
                        float(st.get("height") or 0),
                    )
                )
            except (TypeError, ValueError):
                pass
    for c in comps:
        if c.get("component") != "UserView":
            continue
        vid = str(c.get("id"))
        view = views.get(vid)
        if not isinstance(view, dict):
            continue
        if view.get("type") in ("rich-text", "indicator", "text"):
            continue
        st = D(c.get("style"))
        try:
            left = float(st.get("left") or 0)
            top = float(st.get("top") or 0)
            width = float(st.get("width") or 0)
            height = float(st.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if height > 240:
            continue
        has_header = False
        for rl, rt, rw, rh in rich_boxes:
            if rt + rh < top - 8 or rt > top + 8:
                continue
            if rl + rw < left or rl > left + width:
                continue
            has_header = True
            break
        if not has_header:
            continue
        cs = view.get("customStyle") if isinstance(view.get("customStyle"), dict) else {}
        cs = dict(cs)
        text = dict(cs.get("text") or {})
        text["show"] = False
        text["titleShow"] = False
        cs["text"] = text
        # 单系列矮图底图例也占高，易裁切/把曲线挤上去
        y_fields = view.get("yAxis") if isinstance(view.get("yAxis"), list) else []
        leg = cs.get("legend") if isinstance(cs.get("legend"), dict) else {}
        if len(y_fields) <= 1 and leg.get("show") and str(leg.get("vPosition") or "bottom") == "bottom":
            leg = dict(leg)
            leg["show"] = False
            cs["legend"] = leg
        view["customStyle"] = cs
        views[vid] = view

    body = {
        "id": bid,
        "name": d.get("name"),
        "pid": d.get("pid") if d.get("pid") is not None else 0,
        "type": "dataV",
        "canvasStyleData": json.dumps(canvas_style, ensure_ascii=False, separators=(",", ":"))
        if isinstance(canvas_style, dict)
        else d.get("canvasStyleData"),
        "componentData": json.dumps(comps, ensure_ascii=False, separators=(",", ":")),
        "canvasViewInfo": views,
        "mobileLayout": False,
        "selfWatermarkStatus": True,
        "checkHistory": False,
        "contentId": d.get("contentId"),
        "expectedContentId": d.get("contentId") or "0",
    }
    s4, r4 = call(base, ak, sk, "/de2api/dataVisualization/updateCanvas", body, timeout=120)
    print(f"[updateCanvas] status={s4} code={r4.get('code')} msg={r4.get('msg')}")
    if s4 >= 400 or r4.get("code") not in (0, None):
        raise RuntimeError(f"updateCanvas failed status={s4} code={r4.get('code')} msg={r4.get('msg')}")
    avs = [int(k) for k in views.keys() if str(k).isdigit()]
    call(
        base, ak, sk, "/de2api/dataVisualization/updatePublishStatus",
        {"id": bid, "name": d.get("name"), "status": 1, "type": "dataV", "activeViewIds": avs},
        timeout=60,
    )
    ok_n = sum(1 for x in getdata_report if x.get("ok"))
    report = {
        "board_id": bid,
        "name": d.get("name"),
        "getData_ok": ok_n,
        "getData_total": len(getdata_report),
        "getData": getdata_report,
        # 预览用 /preview（免编辑权校验）；dvCanvas 是编辑器，未登录/权重缓存未热会弹无权
        "preview": f"{base}/#/preview?dvId={bid}&dvType=dataV",
        "edit": f"{base}/#/dvCanvas?dvId={bid}",
        "list_hint": "数据大屏列表搜索板名 → 预览/编辑",
    }
    return report


# ── export (v1) ────────────────────────────────────────────────

def cmd_export_apps(args: argparse.Namespace) -> None:
    """委托已验证的批量导出逻辑（需要 de_migrate.Api）。"""
    cfg = load_config(Path(args.config))
    sys.path.insert(0, str(WORKSPACE / "out" / "probe"))
    try:
        from de_migrate import Api  # type: ignore
        from export_det_via_api import unwrap, walk_panels  # type: ignore
        from probe_app_export import build_det_from_panel, pack_app_zip  # type: ignore
    except ImportError as e:
        raise SystemExit(
            f"export 需要 out/probe 辅助模块与 de_migrate.Api：{e}\n"
            "也可直接使用已有 zip：out/templates/v1_apps_batch/*.zip"
        ) from e

    api = Api(v1_base(cfg), timeout=90)
    api.set_apikey(cfg["v1"]["access_key"], cfg["v1"]["secret_key"], "v1")
    panels = walk_panels(unwrap(api.call("POST", "/panel/group/tree", {})))
    if args.name:
        panels = [p for p in panels if args.name in (p.get("name") or "")]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = []
    for p in panels:
        try:
            rel = unwrap(api.call("GET", f"/panel/group/export2AppCheck/{p['id']}"))
        except Exception as e:
            print("FAIL", p.get("name"), e)
            continue
        if not isinstance(rel, dict) or not rel.get("checkStatus"):
            print("SKIP", p.get("name"), (rel or {}).get("checkMes"))
            continue
        one = unwrap(api.call("GET", f"/panel/group/findOne/{p['id']}"))
        det, ncomp, nview, nstatic = build_det_from_panel(api, p["id"], one)
        app_meta = {
            "appName": p["name"],
            "icon": None,
            "version": "1.18.27",
            "creator": "migrator",
            "required": "1.16.0",
            "description": "de_app_pipeline export",
        }
        safe = re.sub(r'[\\/:*?"<>|]+', "_", p["name"])
        zpath = out_dir / f"{safe}.zip"
        pack_app_zip(det, rel, app_meta, zpath)
        print(f"OK {p['name']} comps={ncomp} views={nview} static={nstatic}")
        ok.append(zpath.name)
        if args.limit and len(ok) >= args.limit:
            break
    print(f"exported {len(ok)}")


# ── CLI cmds ───────────────────────────────────────────────────

def cmd_convert(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config)) if args.config else None
    src = Path(args.input)
    out = Path(args.out)
    zips = [src] if src.is_file() else sorted(src.glob("*.zip"))
    for z in zips:
        convert_zip(cfg, z, out, prefix=args.prefix)


def cmd_import_tpl(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config))
    det2 = json.loads(Path(args.det2).read_text(encoding="utf-8"))
    tid = import_template(cfg, det2)
    print(json.dumps({"template_id": tid}, ensure_ascii=False))


def cmd_create_board(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config))
    nid = create_board(cfg, args.template_id, args.name)
    print(json.dumps({"board_id": nid}, ensure_ascii=False))


def cmd_bind(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config))
    ds_map = None
    if args.map:
        ds_map = json.loads(Path(args.map).read_text(encoding="utf-8"))
    report = bind_board(cfg, args.board_id, Path(args.zip), ds_map)
    out = Path(args.out) if args.out else Path(args.zip).parent
    out.mkdir(parents=True, exist_ok=True)
    (out / "bind_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("board_id", "name", "getData_ok", "getData_total", "preview")}, ensure_ascii=False, indent=2))


def cmd_pilot(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    prefix = (cfg.get("options") or {}).get("name_prefix") or "MIG-"

    zip_path = Path(args.zip) if args.zip else None
    if not zip_path:
        # 优先用已有 batch
        cand = WORKSPACE / "out" / "templates" / "v1_apps_batch"
        hits = list(cand.glob(f"*{args.name}*.zip")) if cand.exists() else []
        if hits:
            zip_path = hits[0]
            print(f"[pilot] reuse zip {zip_path}")
        else:
            raise SystemExit("请提供 --zip，或先 export-apps")

    det2, det2_path = convert_zip(cfg, zip_path, out / "det2", prefix=prefix)
    tid = import_template(cfg, det2)
    board_name = f"{prefix}{det2['name'].replace(prefix, '', 1)}-{int(time.time()) % 100000}"
    # det2 name 已带 prefix
    board_name = f"{det2['name']}-{int(time.time()) % 100000}"
    nid = create_board(cfg, tid, board_name, det2=det2)

    ds_map = None
    if args.map:
        ds_map = json.loads(Path(args.map).read_text(encoding="utf-8"))
    report = bind_board(cfg, nid, zip_path, ds_map)
    summary = {
        "zip": str(zip_path),
        "det2": str(det2_path),
        "template_id": tid,
        "board_id": nid,
        "board_name": board_name,
        "bind": report,
        "acceptance": "按 references/18-acceptance-pixel-parity.md 截图对账",
    }
    (out / "pilot_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=== PILOT DONE ===")
    print(json.dumps({k: summary[k] for k in ("board_id", "board_name", "template_id")}, ensure_ascii=False, indent=2))
    print(f"getData {report['getData_ok']}/{report['getData_total']} preview={report.get('preview')}")


def cmd_batch(args: argparse.Namespace) -> None:
    """批量：目录下每个 v1 应用 zip → convert → import → create → bind。产物写入 --out（建议 runs/）。"""
    cfg = load_config(Path(args.config))
    zdir = Path(args.zip_dir)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    prefix = (cfg.get("options") or {}).get("name_prefix") or "MIG-"
    ds_map = json.loads(Path(args.map).read_text(encoding="utf-8")) if args.map else None
    zips = sorted(zdir.glob("*.zip"))
    if args.exclude:
        ex = {x.strip() for x in args.exclude.split(",") if x.strip()}
        zips = [z for z in zips if not any(e in z.stem for e in ex)]
    if args.only:
        only = {x.strip() for x in args.only.split(",") if x.strip()}
        zips = [z for z in zips if any(o in z.stem for o in only)]
    boards = []
    for zp in zips:
        print(f"\n===== BATCH {zp.name} =====")
        try:
            det2, det2_path = convert_zip(cfg, zp, out / "det2" / zp.stem, prefix=prefix)
            tid = import_template(cfg, det2)
            board_name = f"{det2['name']}-{int(time.time()) % 100000}"
            nid = create_board(cfg, tid, board_name, det2=det2)
            report = bind_board(cfg, nid, zp, ds_map)
            boards.append(
                {
                    "zip": str(zp),
                    "name": zp.stem,
                    "det2": str(det2_path),
                    "template_id": tid,
                    "board_id": nid,
                    "board_name": board_name,
                    "getData_ok": report.get("getData_ok"),
                    "getData_total": report.get("getData_total"),
                    "preview": report.get("preview"),
                    "ok": report.get("getData_ok", 0) == report.get("getData_total", -1)
                    and report.get("getData_total", 0) > 0,
                    "error": None,
                }
            )
        except Exception as e:
            print(f"[batch] FAIL {zp.name}: {e}")
            boards.append(
                {
                    "zip": str(zp),
                    "name": zp.stem,
                    "board_id": None,
                    "ok": False,
                    "error": str(e)[:300],
                }
            )
    summary = {
        "zip_dir": str(zdir),
        "out": str(out),
        "total": len(boards),
        "ok": sum(1 for b in boards if b.get("ok")),
        "boards": boards,
    }
    path = out / "batch_summary.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== BATCH DONE ===")
    print(json.dumps({"total": summary["total"], "ok": summary["ok"], "out": str(path)}, ensure_ascii=False, indent=2))
    for b in boards:
        print(
            f"  {'OK' if b.get('ok') else 'FAIL'} {b.get('name')} "
            f"board={b.get('board_id')} getData={b.get('getData_ok')}/{b.get('getData_total')} err={b.get('error')}"
        )


def cmd_reconcile_stub(args: argparse.Namespace) -> None:
    """生成对账 md 骨架（截图需人工/CDP 补）。"""
    name = args.name
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    md = f"""# 对账：{name}

- v1 panelId: （填）
- v3 boardId: {args.board_id or '（填）'}
- 基线: out/baseline/v1/{name}.png
- v3: out/baseline/v3/{name}.png

## A 版式
| ID | 结果 | 说明 |
| A1 画布宽高 |  |  |
| A2 相对位置 |  |  |
| A3 居中对齐 |  |  |
| A4 RGB/色板 |  |  |
| A5 图例 |  |  |
| A6 标签 |  |  |
| A7 提示 tooltip |  |  |
| A8 展示文字 |  |  |
| A9 图片/背景 |  |  |
| A10 样式杂项 |  |  |

## B 数据
| view | getData | 抽样 |
|  |  |  |

## 结论
- [ ] 通过（A/B 全 PASS，且与 v1 一致）
- [ ] 不通过
"""
    path = out / f"{name}.md"
    path.write_text(md, encoding="utf-8")
    print(f"wrote {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="DataEase v1→v3 应用模板迁移管线")
    sp = ap.add_subparsers(dest="cmd", required=True)

    e = sp.add_parser("export-apps")
    e.add_argument("--config", required=True)
    e.add_argument("--out", default=str(WORKSPACE / "out" / "templates" / "v1_apps"))
    e.add_argument("--name", default="")
    e.add_argument("--limit", type=int, default=0)
    e.set_defaults(func=cmd_export_apps)

    c = sp.add_parser("convert")
    c.add_argument("--input", required=True)
    c.add_argument("--out", default=str(SKILL / "out" / "templates" / "v3_det2"))
    c.add_argument("--prefix", default="MIG-")
    c.add_argument("--config", default=None, help="有则上传背景/图片到 v3")
    c.set_defaults(func=cmd_convert)

    i = sp.add_parser("import-tpl")
    i.add_argument("--config", required=True)
    i.add_argument("--det2", required=True)
    i.set_defaults(func=cmd_import_tpl)

    b = sp.add_parser("create-board")
    b.add_argument("--config", required=True)
    b.add_argument("--template-id", required=True)
    b.add_argument("--name", required=True)
    b.set_defaults(func=cmd_create_board)

    n = sp.add_parser("bind")
    n.add_argument("--config", required=True)
    n.add_argument("--board-id", required=True)
    n.add_argument("--zip", required=True, help="原 v1 应用 zip（取 chartViewsInfo）")
    n.add_argument("--map", default=None)
    n.add_argument("--out", default=None)
    n.set_defaults(func=cmd_bind)

    p = sp.add_parser("pilot")
    p.add_argument("--config", required=True)
    p.add_argument("--name", required=True, help="看板名关键词（找 zip）")
    p.add_argument("--zip", default=None)
    p.add_argument("--map", default=None)
    p.add_argument("--out", default=str(SKILL / "runs" / "pilot"))
    p.set_defaults(func=cmd_pilot)

    bat = sp.add_parser("batch", help="批量迁移 zip 目录")
    bat.add_argument("--config", required=True)
    bat.add_argument("--zip-dir", required=True)
    bat.add_argument("--out", required=True, help="建议 runs/<run-id>/")
    bat.add_argument("--map", default=None)
    bat.add_argument("--only", default="", help="逗号分隔名关键词，仅迁匹配 zip")
    bat.add_argument("--exclude", default="", help="逗号分隔名关键词，排除")
    bat.set_defaults(func=cmd_batch)

    r = sp.add_parser("reconcile-stub")
    r.add_argument("--name", required=True)
    r.add_argument("--board-id", default="")
    r.add_argument("--out", default=str(WORKSPACE / "out" / "reconcile"))
    r.set_defaults(func=cmd_reconcile_stub)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
