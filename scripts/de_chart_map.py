"""v1 图表配置 → v3 图表配置 的确定性转换器（迁移核心，不依赖逐块调参）。

设计依据（实测）：
  · v3 的 customAttr / customStyle 是「统一超集结构」，bar/map/indicator/table 的 keys 完全相同，
    因此只需一套原生模板作基底，按 type 改值即可覆盖全部图表类型。
  · v1 的 customAttr = {color, tableColor, size, label, tooltip, totalCfg}
    v3 的 customAttr = {basicStyle, misc, label, centerContent, tooltip, tableTotal, tableHeader, tableCell, indicator, indicatorName, map}
    二者语义可逐项映射，而不是整块覆盖（整块覆盖会导致渲染器读不到字段、静默不画）。

对外只有一个函数：build_view(v3_base, v3_type, v1_attr, v1_style, v1_chart) -> dict
"""
from __future__ import annotations

import copy
import json

# v1 图表类型 → v3 图表类型（v3 原生支持的类型名，不再降级）
TYPE_MAP = {
    "bar": "bar",
    "bar-horizontal": "bar-horizontal",
    "bar-stack": "bar-stack",
    "bar-stack-horizontal": "bar-stack-horizontal",
    "line": "line",
    # v3 前端无 line-stack 注册；主路径 DET2 映为 area-stack（见 chart-type-map / de_app_pipeline）
    "line-stack": "area-stack",
    "area": "area",
    "area-stack": "area-stack",
    "scatter": "scatter",
    "pie": "pie",
    "pie-rose": "pie-rose",
    "pie-donut": "pie-donut",
    "table-info": "table-info",
    "table-normal": "table-normal",
    "map": "map",
    "word-cloud": "word-cloud",
    "indicator": "indicator",
    "text": "indicator",
    "liquid": "liquid",
    "gauge": "gauge",
}

# v1 图表类型 → v3 innerType（组件上的 innerType 必须与 view.type 一致）
INNER_MAP = {k: v for k, v in TYPE_MAP.items()}


def _j(v, default=None):
    if isinstance(v, str) and v.strip().startswith(("{", "[")):
        try:
            return json.loads(v)
        except ValueError:
            return default
    return v if v is not None else default


def _num(v, default=None):
    try:
        f = float(str(v).strip())
        return f
    except (TypeError, ValueError):
        return default


def build_view(v3_base: dict, v3_type: str, v1_chart: dict) -> dict:
    """用 v3 原生模板做基底，把 v1 图表的语义值映射进去。

    v1_chart: /chart/view/get 返回的原始配置（customAttr/customStyle 为 JSON 字符串）
    """
    v = copy.deepcopy(v3_base)
    v["type"] = v3_type
    v["render"] = v.get("render") or "antv"

    v1_attr = _j(v1_chart.get("customAttr"), {}) or {}
    v1_style = _j(v1_chart.get("customStyle"), {}) or {}

    ca = v.get("customAttr") or {}
    cs = v.get("customStyle") or {}

    # ---------- 配色：v1 color.colors / alpha → v3 basicStyle ----------
    v1_color = v1_attr.get("color") or {}
    bs = ca.get("basicStyle") or {}
    if isinstance(v1_color.get("colors"), list) and v1_color["colors"]:
        bs["colors"] = list(v1_color["colors"])
    if v1_color.get("alpha") is not None:
        bs["alpha"] = _num(v1_color.get("alpha"), 100)
    if v1_color.get("value"):
        bs["colorScheme"] = v1_color["value"]
    ca["basicStyle"] = bs

    # ---------- 标签：v1 label → v3 label ----------
    v1_label = v1_attr.get("label") or {}
    if v1_label:
        lb = ca.get("label") or {}
        for src, dst in (("show", "show"), ("position", "position"), ("color", "color"),
                         ("formatter", "formatter")):
            if v1_label.get(src) is not None:
                lb[dst] = v1_label[src]
        if v1_label.get("fontSize") is not None:
            lb["fontSize"] = _num(v1_label.get("fontSize"), 10)
        ca["label"] = lb

    # ---------- 提示：v1 tooltip → v3 tooltip ----------
    v1_tip = v1_attr.get("tooltip") or {}
    if v1_tip:
        tp = ca.get("tooltip") or {}
        for key in ("show", "trigger", "confine", "formatter"):
            if v1_tip.get(key) is not None:
                tp[key] = v1_tip[key]
        if isinstance(v1_tip.get("textStyle"), dict):
            ts = tp.get("textStyle") or {}
            for key in ("fontSize", "color"):
                if v1_tip["textStyle"].get(key) is not None:
                    val = v1_tip["textStyle"][key]
                    ts[key] = _num(val, val) if key == "fontSize" else val
            tp["textStyle"] = ts
        ca["tooltip"] = tp

    # ---------- 尺寸：v1 size → v3（饼图半径、柱宽、线宽等语义同名） ----------
    v1_size = v1_attr.get("size") or {}
    if v1_size:
        for key in ("barWidth", "barGap", "lineWidth", "lineSmooth", "lineArea",
                    "pieInnerRadius", "pieOuterRadius", "pieRoseType", "pieRoseRadius"):
            if v1_size.get(key) is not None:
                bs[key] = v1_size[key]
        ca["basicStyle"] = bs

    # ---------- 文本样式：v1 customStyle.text → v3 customStyle.text ----------
    v1_text = v1_style.get("text") or {}
    if v1_text:
        tx = cs.get("text") or {}
        tx.setdefault("show", False)          # 标题默认不显示（v1 由独立文本组件承担）
        for key in ("color", "hPosition", "vPosition", "isItalic", "fontFamily"):
            if v1_text.get(key) is not None:
                tx[key] = v1_text[key]
        if v1_text.get("fontSize") is not None:
            tx["fontSize"] = _num(v1_text.get("fontSize"), 14)
        cs["text"] = tx
    else:
        tx = cs.get("text") or {}
        tx["show"] = False
        cs["text"] = tx

    # ---------- 图例：v1 legend → v3 legend ----------
    v1_legend = v1_style.get("legend") or {}
    if v1_legend:
        lg = cs.get("legend") or {}
        for key in ("show", "hPosition", "vPosition", "orient", "icon"):
            if v1_legend.get(key) is not None:
                lg[key] = v1_legend[key]
        if isinstance(v1_legend.get("textStyle"), dict):
            v1ts = v1_legend["textStyle"]
            if v1ts.get("color") is not None:
                lg["color"] = v1ts["color"]
            if v1ts.get("fontSize") is not None:
                lg["fontSize"] = _num(v1ts.get("fontSize"), 12)
        cs["legend"] = lg

    # ---------- 坐标轴：v1 xAxis/yAxis → v3 同名字段 ----------
    # v3 G2 必有 axisLine.lineStyle，否则 area/line 配轴时空引用直接挂
    _ax_line = {
        "show": True,
        "lineStyle": {"color": "#cccccc", "width": 1, "style": "solid"},
    }
    for axis in ("xAxis", "yAxis", "yAxisExt"):
        src = v1_style.get(axis)
        if not isinstance(src, dict):
            continue
        dst = cs.get(axis) or {}
        for key in ("show", "position", "name", "color", "fontSize"):
            if src.get(key) is not None:
                dst[key] = _num(src[key], src[key]) if key == "fontSize" else src[key]
        if isinstance(src.get("axisLabel"), dict):
            al = dst.get("axisLabel") or {}
            for key in ("show", "color", "rotate", "formatter"):
                if src["axisLabel"].get(key) is not None:
                    al[key] = src["axisLabel"][key]
            if src["axisLabel"].get("fontSize") is not None:
                al["fontSize"] = _num(src["axisLabel"].get("fontSize"), 12)
            al.setdefault("showTick", True)
            dst["axisLabel"] = al
        # axisLine：v1 常缺；缺则补默认（show=true）
        if isinstance(src.get("axisLine"), dict):
            dst["axisLine"] = dict(src["axisLine"])
            dst["axisLine"].setdefault("show", True)
            ls = dst["axisLine"].get("lineStyle") or {}
            if not isinstance(ls, dict):
                ls = {}
            ls.setdefault("color", "#cccccc")
            ls.setdefault("width", 1)
            ls.setdefault("style", ls.get("type") or "solid")
            dst["axisLine"]["lineStyle"] = ls
        else:
            dst["axisLine"] = dict(_ax_line)
        if isinstance(src.get("splitLine"), dict):
            dst["splitLine"] = dict(src["splitLine"])
            ls = dst["splitLine"].get("lineStyle") or {}
            if isinstance(ls, dict):
                ls = dict(ls)
                ls.setdefault("style", ls.get("type") or "solid")
                dst["splitLine"]["lineStyle"] = ls
        elif axis != "xAxis":
            dst["splitLine"] = {
                "show": True,
                "lineStyle": {"color": "#cccccc", "width": 1, "style": "solid"},
            }
        # 精度/单位：axisLabelFormatter（v3 type=auto 不截断小数，有 decimalCount/suffix 时改 value）
        alf = src.get("axisLabelFormatter")
        if isinstance(alf, dict) and alf:
            nf = dict(alf)
            if (nf.get("type") or "auto") == "auto" and (
                nf.get("decimalCount") is not None or nf.get("suffix") or (nf.get("unit") not in (None, 1))
            ):
                # 已是百分数 + suffix=% → value；勿用 percent（会再 *100）
                nf["type"] = "value"
            dst["axisLabelFormatter"] = nf
        if isinstance(src.get("axisValue"), dict):
            av = dict(src["axisValue"])
            for k in ("min", "max", "split", "splitCount"):
                if av.get(k) is not None and av.get(k) != "":
                    try:
                        av[k] = float(av[k]) if k != "splitCount" else int(float(av[k]))
                    except (TypeError, ValueError):
                        pass
            dst["axisValue"] = av
        cs[axis] = dst

    # ---------- 图表背景：v1 customStyle.background → v3 ----------
    v1_bg = v1_style.get("background")
    if isinstance(v1_bg, dict) and v1_bg.get("color"):
        cs["background"] = {"color": v1_bg["color"], "alpha": _num(v1_bg.get("alpha"), 100)}

    # ---------- 类型专属节 ----------
    if v3_type == "map":
        # v3 的 geo 文件按 `/map/{国家码}/{areaId}.json` 取：
        #   全国 = "156"（不是 v1 的 156100000，后者 404）
        #   省级 = 9 位完整码（如新疆 156650000）
        #   市/区 = 9 位完整码
        area = str(_j(v1_attr.get("areaCode")) or v1_attr.get("areaCode") or "").strip()
        mp = ca.get("map") or {}
        if area:
            if len(area) >= 9 and area[3:] == "100000":      # 全国
                mp["id"] = area[:3]
                mp["level"] = "country"
            elif len(area) >= 9 and area[5:] == "0000":      # 省级
                mp["id"] = area
                mp["level"] = "province"
            elif len(area) == 3:                             # 已是国家码
                mp["id"] = area
                mp["level"] = "country"
            else:
                mp["id"] = area
                mp["level"] = "city"
        ca["map"] = mp
    if v3_type == "indicator":
        # v1 text：quota* → 数值；dimension* → 名称（勿用图表 title 色/字号）
        v1_color = v1_attr.get("color") or {}
        v1_size = v1_attr.get("size") or {}
        ind = ca.get("indicator") or {}
        ind["show"] = True if v1_size.get("quotaShow") is None else bool(v1_size.get("quotaShow"))
        if v1_color.get("quotaColor"):
            ind["color"] = v1_color["quotaColor"]
        if v1_size.get("quotaFontSize") is not None:
            ind["fontSize"] = int(_num(v1_size.get("quotaFontSize"), 20) or 20)
        if v1_size.get("quotaFontIsBolder") is not None:
            ind["isBolder"] = bool(v1_size.get("quotaFontIsBolder"))
        else:
            ind.setdefault("isBolder", True)
        if v1_size.get("quotaFontFamily"):
            ind["fontFamily"] = v1_size["quotaFontFamily"]
        ind.setdefault("hPosition", "center")
        ind.setdefault("vPosition", "center")
        ind.setdefault("suffixEnable", False)
        ca["indicator"] = ind
        nm = ca.get("indicatorName") or {}
        nm["show"] = True if v1_size.get("dimensionShow") is None else bool(v1_size.get("dimensionShow"))
        if v1_color.get("dimensionColor"):
            nm["color"] = v1_color["dimensionColor"]
        if v1_size.get("dimensionFontSize") is not None:
            nm["fontSize"] = int(_num(v1_size.get("dimensionFontSize"), 10) or 10)
        if v1_size.get("dimensionFontIsBolder") is not None:
            nm["isBolder"] = bool(v1_size.get("dimensionFontIsBolder"))
        else:
            nm.setdefault("isBolder", False)
        if v1_size.get("dimensionFontFamily"):
            nm["fontFamily"] = v1_size["dimensionFontFamily"]
        if v1_size.get("spaceSplit") is not None:
            nm["nameValueSpacing"] = int(_num(v1_size.get("spaceSplit"), 0) or 0)
        nm.setdefault("namePosition", "bottom")
        ca["indicatorName"] = nm

    v["customAttr"] = ca
    v["customStyle"] = cs
    return v
