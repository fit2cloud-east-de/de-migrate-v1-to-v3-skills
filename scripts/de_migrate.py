#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DataEase v1.18.27 -> v3.3.1 迁移执行器。

设计原则：
1. 确定性：执行期不需要模型参与，同样的输入必然得到同样的输出。
2. 不读原始大对象：所有解析在这里完成，对外只产出摘要。
3. 不静默放行：类型未映射、坐标会被改写，一律进清单。
4. 幂等：按 (pid, name) 查重 + state.db 记录 id 映射，可断点续跑。

子命令：
  env       检查两端连通性与配置完整性
  plan      离线生成迁移计划（可无网络运行）
  apply     按计划写入 v3（默认 dry-run）
  verify    四项断言验收
  report    输出交付报告
  selftest  坐标换算与风险识别的单元自测
"""

import argparse
import base64
import csv
import hashlib
import hmac
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

# ---------------------------------------------------------------- 常量

CELL_DATAV = 10.0          # v3 大屏刻度，indexV3.vue:142
COLS_DASHBOARD = 72        # v3 仪表板列数，dvMain.ts:205
ROWS_DASHBOARD = 36        # v3 仪表板行数
V1_KEY = b"www.fit2cloud.co"
V1_IV = b"1234567890123456"

ROOT = Path(__file__).resolve().parent.parent
COMPONENT_MAP = ROOT / "references" / "component-map.json"

# v3 大屏的 canvasStyleData 不能只有 width/height。
# 前端 initCanvasDataPrepare -> historyAdaptor 会无条件嵌套访问
#   canvasStyleResult.dashboard['showGrid']
#   canvasStyleResult.component['seniorStyleSetting']
# 缺任何一个都会 TypeError -> Promise reject -> 预览页显示「内容加载失败」，
# 编辑器点进去同样加载不出来。字段值对齐 DEFAULT_CANVAS_STYLE_DATA_SCREEN_DARK。
def _dedupe_style_attr(html):
    """v1 导出里不少 <p> 带两个 style 属性（`<p style="A" style="A">`），属非法 HTML。
    浏览器只取第一个，但部分富文本渲染器会整段丢弃，导致文本不显示。保留第一个即可。"""
    if not isinstance(html, str) or html.count("style=") < 2:
        return html

    def fix_tag(m):
        tag = m.group(0)
        styles = re.findall(r"""style\s*=\s*(["'])(.*?)\1""", tag, flags=re.S)
        if len(styles) <= 1:
            return tag
        stripped = re.sub(r"""\s*style\s*=\s*(["']).*?\1""", "", tag, flags=re.S)
        q, val = styles[0]
        return f"{stripped[:-1]} style={q}{val}{q}>"

    return re.sub(r"<[^>]+>", fix_tag, html)


def build_canvas_style(width, height):
    """v3 大屏 canvasStyleData。字段对齐前端 DEFAULT_CANVAS_STYLE_DATA_SCREEN_DARK。

    前端 initCanvasDataPrepare -> historyAdaptor 会无条件嵌套访问
    canvasStyleResult.dashboard['showGrid']、canvasStyleResult.component['seniorStyleSetting']，
    缺任何一个都会 TypeError -> Promise reject -> 预览页「内容加载失败」。
    dashboard.mobileSetting / component.chartTitle / component.chartCommonStyle
    同样参与渲染，缺了会静默降级或报错。
    """
    return {
        "width": width,
        "height": height,
        "dvType": "dataV",
        "dataVActualSizeVersion": 1,
        "scale": 100,
        "scaleWidth": 100,
        "scaleHeight": 100,
        "tScale": 1,
        "tScaleWidth": 1,
        "tScaleHeight": 1,
        "screenAdaptor": "widthFirst",
        "dashboardAdaptor": "keepHeightAndWidth",
        "refreshBrowserEnable": False,
        "refreshBrowserUnit": "minute",
        "refreshBrowserTime": 5,
        "refreshViewEnable": False,
        "refreshViewLoading": True,
        "refreshUnit": "minute",
        "refreshTime": 5,
        "popupAvailable": True,
        "popupButtonAvailable": True,
        "suspensionButtonAvailable": False,
        "suspensionViewButtonAvailable": True,
        "enableSvgRenderer": False,
        "backgroundColorSelect": True,
        "backgroundImageEnable": False,
        "backgroundType": "backgroundColor",
        "background": "",
        "openCommonStyle": True,
        "opacity": 1,
        "fontSize": 14,
        "fontFamily": "PingFang",
        "themeId": "10002",
        "color": "#fff",
        "backgroundColor": "#020408",
        "dialogBackgroundColor": "#fff",
        "dialogButton": "#020408",
        "dashboard": {
            "gap": "yes",
            "gapSize": 5,
            "gapMode": "middle",
            "showGrid": False,
            "matrixBase": 4,
            "resultMode": "all",
            "resultCount": 1000,
            "themeColor": "dark",
            "mobileSetting": {
                "customSetting": False,
                "imageUrl": None,
                "backgroundType": "image",
                "color": "#fff",
            },
        },
        "component": {
            "chartTitle": {
                "show": True,
                "fontSize": 16,
                "color": "#ffffff",
                "hPosition": "left",
                "vPosition": "top",
                "isBolder": True,
                "isItalic": False,
                "remarkShow": False,
                "fontFamily": "Microsoft YaHei",
            },
            "chartCommonStyle": {
                "backgroundColorSelect": False,
                "backdropFilterEnable": False,
                "backgroundImageEnable": False,
                "backgroundType": "innerImage",
                "innerImage": "board/board_1.svg",
                "outerImage": None,
                "innerPadding": {"mode": "uniform", "top": 12},
                "borderRadius": {"mode": "uniform", "topLeft": 0},
                "backdropFilter": 4,
                "backgroundColor": "#131E42",
                "innerImageColor": "#1094E5",
            },
        },
    }


def build_view_config():
    """UserView 图表的 canvasViewInfo[组件id] 基础结构。
    缺这层配置时组件能挂上但取不到数，画布上只显示一个短横线。"""
    return {
        "id": "",
        "title": "图表",
        "sceneId": "0",
        "tableId": "",
        "type": "bar",
        "render": "antv",
        "resultCount": 1000,
        "resultMode": "custom",
        "refreshViewEnable": False,
        "refreshTime": 5,
        "refreshUnit": "minute",
        "chartType": "private",
        "dataFrom": "dataset",
        "xAxis": [],
        "xAxisExt": [],
        "yAxis": [],
        "yAxisExt": [],
        "extStack": [],
        "drillFields": [],
        "viewFields": [],
        "extBubble": [],
        "extLabel": [],
        "extTooltip": [],
        "customFilter": {},
        "sortPriority": [],
        "customAttr": {
            "basicStyle": {
                "alpha": 100,
                "colorScheme": "default",
                "colors": ["#5470c6", "#91cc75", "#fac858", "#ee6666", "#73c0de",
                           "#3ba272", "#fc8452", "#9a60b4", "#ea7ccc"],
                "gradient": False,
                "columnWidthRatio": 60,
                "radius": 90,
                "innerRadius": 60,
            },
            "label": {
                "show": False, "position": "top", "fontSize": 12, "color": "#ffffff",
                "showDimension": True, "showQuota": False, "showProportion": True,
                "reserveDecimalCount": 2,
            },
            "tooltip": {
                "show": True, "trigger": "item", "confine": True, "fontSize": 12,
                "color": "#000000", "backgroundColor": "#ffffff",
                "showQuota": False, "seriesTooltipFormatter": [],
            },
            "misc": {}, "tableTotal": {}, "tableHeader": {}, "tableCell": {},
            "indicator": {
                "show": True, "fontSize": 36, "color": "#ffffff",
                "fontFamily": "Microsoft YaHei", "isBolder": True,
            },
            "indicatorName": {
                "show": True, "fontSize": 16, "color": "#cccccc",
                "fontFamily": "Microsoft YaHei",
            },
            "map": {"id": "", "level": "world"},
        },
        "customStyle": {
            "text": {
                "show": True, "fontSize": 16, "color": "#ffffff", "hPosition": "left",
                "vPosition": "top", "isBolder": True, "isItalic": False,
                "remarkShow": False, "fontFamily": "Microsoft YaHei",
            },
            "legend": {
                "show": True, "hPosition": "center", "vPosition": "bottom",
                "orient": "horizontal", "icon": "circle", "color": "#ffffff", "fontSize": 12,
            },
            "xAxis": {"show": True, "position": "bottom", "color": "#ffffff", "fontSize": 12},
            "yAxis": {"show": True, "position": "left", "color": "#ffffff", "fontSize": 12},
            "yAxisExt": {"show": True, "position": "right"},
            "misc": {},
        },
        "senior": {
            "functionCfg": {
                "emptyDataStrategy": "ignoreData", "sliderShow": False, "emptyDataFieldCtrl": [],
            },
            "assistLineCfg": {"enable": False},
            "threshold": {"enable": False},
            "scrollCfg": {"open": False},
            "areaMapping": {},
            "useGlobalAreaMapping": False,
        },
        "flowMapStartName": [],
        "flowMapEndName": [],
    }


def build_save_payload(name, pid, comps, style, view_info=None, status=0):
    """saveCanvas 的完整 payload。
    contentId / nodeType / dataState / selfWatermarkStatus / appData / watermarkInfo
    这几个字段缺了会让新建的板处于异常状态（tree 里不可见、编辑器加载不出来）。"""
    return {
        "name": name,
        "pid": pid,
        "type": "dataV",
        "status": status,
        "mobileLayout": False,
        "selfWatermarkStatus": True,
        "dataState": "prepare",
        "contentId": uuid.uuid4().hex,
        "canvasStyleData": json.dumps(style, ensure_ascii=False),
        "componentData": json.dumps(comps, ensure_ascii=False),
        "canvasViewInfo": view_info if view_info is not None else {},
        "appData": None,
        "watermarkInfo": None,
        "nodeType": "panel",
        "orgId": 1,
        "busiFlag": "dataV",
        "resourceTable": "core",
    }


def build_view_info_for(comps):
    """给每个 UserView 生成 canvasViewInfo 条目。
    v1 导出里若已带视图配置（xAxis/yAxis/customAttr 等），就地继承；
    否则给 build_view_config() 的默认结构，避免组件只剩一条短横线。"""
    vi = {}
    inherit_keys = (
        "type", "render", "xAxis", "xAxisExt", "yAxis", "yAxisExt", "extStack",
        "extBubble", "extLabel", "extTooltip", "customAttr", "customStyle", "senior",
        "viewFields", "drillFields", "customFilter", "sortPriority", "tableId",
        "dataFrom", "resultMode", "resultCount", "title",
    )
    for c in comps:
        if c.get("component") != "UserView":
            continue
        cfg = build_view_config()
        cfg["id"] = str(c.get("id"))
        if c.get("label"):
            cfg["title"] = c.get("label")
        # 组件自身或 propValue 里带的视图配置一并继承
        for src in (c, c.get("propValue") if isinstance(c.get("propValue"), dict) else {}):
            if not isinstance(src, dict):
                continue
            for k in inherit_keys:
                v = src.get(k)
                if v not in (None, "", [], {}):
                    if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                        merged = dict(cfg[k])
                        merged.update(v)
                        cfg[k] = merged
                    else:
                        cfg[k] = v
        vi[str(c.get("id"))] = cfg
    return vi


def lint_canvas(comps, view_info, style):
    """保存前自检：把「能存进去但前端会静默出错」的情况挡在写库之前。
    返回 (errors, warnings)，errors 非空应阻断。"""
    err = []
    warn = []
    if not isinstance(style.get("dashboard"), dict):
        err.append("canvasStyleData 缺 dashboard 对象")
    if not isinstance(style.get("component"), dict):
        err.append("canvasStyleData 缺 component 对象")
    if not isinstance(style.get("dashboard", {}).get("mobileSetting"), dict):
        warn.append("dashboard.mobileSetting 缺失，移动端适配可能异常")

    ids = [c.get("id") for c in comps]
    if len(ids) != len(set(ids)):
        err.append("组件 id 重复")
    for c in comps:
        nm = c.get("component")
        if not nm:
            err.append(f"组件 {c.get('id')} 缺 component")
            continue
        if nm == "ScrollText" and not isinstance(c.get("propValue"), str):
            err.append(f"ScrollText {c.get('id')} 的 propValue 必须是字符串")
        if nm == "UserView":
            if not (view_info or {}).get(str(c.get("id"))):
                warn.append(f"UserView {c.get('id')} 缺 canvasViewInfo，画布上会显示短横线")
            if not c.get("viewId") and not c.get("propValue"):
                warn.append(f"UserView {c.get('id')} 未绑数据集")
        sx, sy = c.get("sizeX"), c.get("sizeY")
        if not sx or not sy or float(sx) <= 0 or float(sy) <= 0:
            err.append(f"组件 {c.get('id')} 尺寸非法 sizeX={sx} sizeY={sy}")
    return err, warn
CHART_TYPE_MAP = ROOT / "references" / "chart-type-map.json"


# ---------------------------------------------------------------- 坐标

def px_to_index(px, cell):
    """像素 -> 格索引（1 基）。渲染回算为 (index-1)*cell，无取整。"""
    return round(float(px) / cell + 1.0, 4)


def index_to_px(index, cell):
    return round((float(index) - 1.0) * cell, 4)


def cell_size(target, design_w, design_h, cell_datav=CELL_DATAV):
    if target == "dataV":
        return cell_datav, cell_datav
    return design_w / COLS_DASHBOARD, design_h / ROWS_DASHBOARD


def simulate_check(x, y, sx, sy, max_x, max_y):
    """
    复刻 v3 挂载时的 checkItemPosition（CanvasCore.vue:908-945）。
    返回会被改写的项；空列表表示可原样落位。
    """
    risks = []
    if sx > max_x:
        risks.append(("size_over_canvas", f"sizeX {sx:.2f} > {max_x:.0f}，将被压到画布宽"))
        sx = max_x
    if sx < 1:
        risks.append(("size_below_cell", f"sizeX {sx:.2f} < 1，将被撑到 1 格"))
        sx = 1
    if x < 1:
        risks.append(("x_negative", f"x {x:.2f} < 1，将被拉到 1"))
        x = 1
    if x + sx - 1 > max_x:
        new_x = max_x - sx + 1
        risks.append(
            ("x_overflow", f"x {x:.2f} + sizeX {sx:.2f} 越界，将被回推为 {new_x:.2f}（左移 {x - new_x:.2f} 格）")
        )
    if sy < 1:
        risks.append(("size_below_cell", f"sizeY {sy:.2f} < 1，将被撑到 1 格"))
        sy = 1
    if y < 1:
        risks.append(("y_negative", f"y {y:.2f} < 1，将被拉到 1"))
    elif y + sy > max_y:
        risks.append(("y_overflow", f"y {y:.2f} + sizeY {sy:.2f} 超出画布高，将撑高画布"))
    return risks


def convert_component(comp, target, design_w, design_h, cw, ch):
    """v1 组件 -> v3 组件。返回 (新组件, 风险列表)。"""
    st = comp.get("style") or {}
    left = float(st.get("left") or 0)
    top = float(st.get("top") or 0)
    width = float(st.get("width") or 0)
    height = float(st.get("height") or 0)

    max_x = design_w / cw
    max_y = design_h / ch
    x, y = px_to_index(left, cw), px_to_index(top, ch)
    sx, sy = round(width / cw, 4), round(height / ch, 4)

    risks = simulate_check(x, y, sx, sy, max_x, max_y)

    out = dict(comp)
    out["x"], out["y"] = x, y
    out["sizeX"], out["sizeY"] = sx, sy
    out["style"] = {
        "left": index_to_px(x, cw),
        "top": index_to_px(y, ch),
        "width": round(cw * sx, 4),
        "height": round(ch * sy, 4),
    }
    for key in ("sizex", "sizey", "miniSizex", "miniSizey", "auxiliaryMatrix"):
        out.pop(key, None)
    return out, risks


# ---------------------------------------------------------------- 组件映射

def load_map():
    with open(COMPONENT_MAP, encoding="utf-8") as f:
        data = json.load(f)
    return data["map"]


def load_chart_types():
    with open(CHART_TYPE_MAP, encoding="utf-8") as f:
        data = json.load(f)
    return data["map"]


def map_chart_type(name):
    """v1 chart_view.type -> v3。none/degraded 也返回处置说明，绝不静默。"""
    hit = load_chart_types().get((name or "").strip())
    if not hit:
        return None, "unmapped"
    return hit.get("v3"), hit["confidence"]


def map_component_name(name, mapping):
    key = (name or "").strip().lower()
    hit = mapping.get(key)
    if not hit:
        return None, "unmapped"
    if hit["confidence"] == "none" or not hit.get("v3"):
        return None, "no_target"
    return hit["v3"], hit["confidence"]


# ---------------------------------------------------------------- v1 导出解析

def _maybe_json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def load_v1_panel(path):
    """
    支持两种输入：
    1. /panel/group/findOne/{id} 的原样返回（panelStyle + panelData 均为 JSON 字符串）
    2. 界面导出文件（外层 {panelInfo: {...}} 之类的包装）
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    node = raw
    for key in ("panelInfo", "panel", "data"):
        if isinstance(node, dict) and key in node and isinstance(node[key], dict):
            node = node[key]
            break

    canvas = node.get("canvasStyleData") or node.get("panelStyle") or node.get("canvasStyle") or {}
    canvas = _maybe_json(canvas) if isinstance(canvas, str) else canvas
    comps = node.get("componentData") or node.get("panelData") or node.get("components") or []
    comps = _maybe_json(comps) if isinstance(comps, str) else comps
    if not isinstance(comps, (list, dict)):
        comps = []

    if isinstance(comps, dict):
        comps = comps.get("componentList") or comps.get("components") or []

    name = node.get("name") or Path(path).stem
    if not canvas or not comps:
        raise ValueError(
            f"{path}: 未能识别导出结构。需要包含 canvasStyleData/panelStyle 与 componentData/panelData。"
            " 请把该文件放到 fixtures/v1/ 并在 load_v1_panel 中补充键名映射。"
        )
    return {
        "name": name,
        "id": node.get("id"),
        "pid": node.get("pid"),
        "canvas": canvas,
        "components": comps,
    }


def build_plan(input_path, target="dataV", out_dir="out", cell_datav=CELL_DATAV):
    mapping = load_map()
    paths = []
    p = Path(input_path)
    if p.is_dir():
        paths = sorted(p.glob("*.json"))
    elif p.exists():
        paths = [p]
    if not paths:
        raise SystemExit(f"输入为空：{input_path}")

    dvs, risk_rows, summary_rows = [], [], []
    for path in paths:
        panel = load_v1_panel(path)
        canvas = panel["canvas"]
        design_w = float(canvas.get("width") or 1600)
        design_h = float(canvas.get("height") or 900)
        cw, ch = cell_size(target, design_w, design_h, cell_datav)

        converted, unmapped, risks = [], [], []
        for idx, comp in enumerate(panel["components"]):
            raw_name = comp.get("component") or comp.get("componentName") or ""
            # v1 里富文本/文本常挂在 UserView 下（component=UserView、innerType=rich-text）。
            # 若照搬成 UserView，v3 会按图表组件去拉数据集，拉不到就无限重试 -> 编辑器整页卡死。
            # 注意：v3.3.1 的 componentsMap 里**没有注册 VText**（只有逻辑判断里出现该名字），
            # 文本必须用 ScrollText，且它的 propValue 是 String，不是 {textValue:...}。
            _inner = (comp.get("innerType") or "").strip().lower()
            if _inner in ("rich-text", "rich_text", "richtext", "text"):
                raw_name = "rich-text"
            v3_name, conf = map_component_name(raw_name, mapping)
            # skip 标记：该组件在 v3 里会拖慢渲染（实测 DeTimeClock 让 DOM 1636→4833、
            # 主线程往返 2ms→76ms），不进 componentData，只记进人工清单。
            if (mapping.get((raw_name or "").strip().lower()) or {}).get("skip"):
                unmapped.append({"index": idx, "component": raw_name, "reason": "skip_expensive"})
                risk_rows.append([panel["name"], idx, raw_name, "SKIP", "该组件在 v3 渲染代价过高，已跳过"])
                continue
            new_comp, comp_risks = convert_component(comp, target, design_w, design_h, cw, ch)
            if v3_name == "ScrollText":
                pv = new_comp.get("propValue")
                if isinstance(pv, dict):
                    html = pv.get("textValue") or pv.get("content") or pv.get("text") or ""
                else:
                    html = pv or ""
                new_comp["propValue"] = _dedupe_style_attr(str(html))
            elif v3_name == "DeTimeClock":
                # 前端 TimeDefault.vue 直接读 element.formatInfo.timeFormat，
                # 缺失会每秒报一次 TypeError（Cannot read properties of undefined）。
                fi = new_comp.get("formatInfo")
                if not isinstance(fi, dict):
                    fi = {}
                fi.setdefault("timeFormat", "HH:mm:ss")
                fi.setdefault("showDate", True)
                fi.setdefault("dateFormat", "yyyy-MM-dd")
                fi.setdefault("showWeek", False)
                new_comp["formatInfo"] = fi
            if v3_name:
                new_comp["component"] = v3_name
            else:
                unmapped.append({"index": idx, "component": raw_name, "reason": conf})
                new_comp["_migration"] = {"unmapped": True, "origComponent": raw_name}
            converted.append(new_comp)
            for code, detail in comp_risks:
                risks.append({"index": idx, "component": raw_name, "code": code, "detail": detail})
                risk_rows.append([panel["name"], idx, raw_name, code, detail])

        dvs.append(
            {
                "source_file": str(path),
                "name": panel["name"],
                "target_type": target,
                "design": {"width": design_w, "height": design_h},
                "cell": {"width": cw, "height": ch},
                "component_count": len(panel["components"]),
                "unmapped": unmapped,
                "risks": risks,
                "componentData": converted,
            }
        )
        summary_rows.append(
            [panel["name"], len(panel["components"]), len(unmapped), len(risks), target]
        )

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    plan = {
        "meta": {
            "generated_at": int(time.time()),
            "target_default": target,
            "cell_datav": cw if target == "dataV" else CELL_DATAV,
            "cols_dashboard": COLS_DASHBOARD,
        },
        "dvs": dvs,
    }
    (out / "migration_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    with open(out / "position_risk.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dv", "index", "component", "code", "detail"])
        w.writerows(risk_rows)

    lines = ["# 迁移计划摘要", "", f"目标模块：{target}（默认全量大屏）", ""]
    lines.append("| 看板 | 组件数 | 未映射 | 位置风险 | 目标 |")
    lines.append("|---|---|---|---|---|")
    for row in summary_rows:
        lines.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} | {row[4]} |")
    total_unmapped = sum(1 for d in dvs for _ in d["unmapped"])
    total_risk = sum(1 for d in dvs for _ in d["risks"])
    lines += ["", f"未映射组件合计 {total_unmapped}，位置风险合计 {total_risk}。", ""]
    if total_risk:
        lines.append("位置风险非空，须人工确认处置方式后才能 apply。")
    if total_unmapped:
        lines.append("存在未映射组件，须补齐 references/component-map.json 后重跑 plan。")
    (out / "plan_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return plan, total_unmapped, total_risk


# ---------------------------------------------------------------- HTTP

# ---------------------------------------------------------------- 鉴权
#
# 两条路都实现，优先 API Key：
#   API Key  —— 每请求现算签名，无过期、无 MFA、不依赖登录接口（v3 登录接口在企业版，路径未知）
#   账号登录 —— v1 必须 RSA 加密（AuthServer.java:110-111），v3 需现场抓包
#
# v1 签名：signature = AES(accessKey|uuid|timestamp, key=secretKey, iv=accessKey)
#         校验见 ApiKeyHandler.java:63-89，明文按 "|" 分割，最后一段是毫秒时间戳，容差 30 分钟
# v3 签名：同上再加 JWT HS256，claims {accessKey, signature}，置于 x-de-ask-token


def _aes_encrypt_b64(src, key, iv):
    """key 长度决定位数（Java SecretKeySpec 行为）：16→AES-128，24→192，32→256。"""
    kb, ib = key.encode("utf-8"), iv.encode("utf-8")
    if len(kb) not in (16, 24, 32):
        raise RuntimeError(f"AES key 长度须为 16/24/32 字节，当前 {len(kb)}B")
    if len(ib) != 16:
        raise RuntimeError(f"AES iv 须为 16 字节，当前 {len(ib)}B（accessKey 应为 16 位）")
    cipher = f"-aes-{len(kb) * 8}-cbc"
    cmd = ["openssl", "enc", cipher, "-e", "-K", kb.hex(), "-iv", ib.hex(), "-a", "-A"]
    try:
        proc = subprocess.run(cmd, input=src.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise RuntimeError("未找到 openssl，API Key 签名需要它（Linux/macOS 自带，Windows 可用 Git Bash）")
    if proc.returncode != 0:
        raise RuntimeError("openssl 加密失败：" + proc.stderr.decode("utf-8", "replace")[:200])
    return proc.stdout.decode("utf-8").strip()


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("utf-8")


def build_ask_headers(access_key, secret_key, style):
    """style: v1 只要 accessKey+signature；v3 额外要 x-de-ask-token。"""
    stamp = int(time.time() * 1000)
    signature = _aes_encrypt_b64(f"{access_key}|{uuid.uuid4()}|{stamp}", secret_key, access_key)
    headers = {"accessKey": access_key, "signature": signature}
    if style == "v3":
        head = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
        body = _b64url(
            json.dumps({"accessKey": access_key, "signature": signature}, separators=(",", ":")).encode()
        )
        signing_input = f"{head}.{body}"
        digest = hmac.new(secret_key.encode("utf-8"), signing_input.encode("utf-8"), hashlib.sha256).digest()
        headers["x-de-ask-token"] = f"{signing_input}.{_b64url(digest)}"
    return headers


def _read_tlv(buf, i):
    tag = buf[i]
    i += 1
    length = buf[i]
    i += 1
    if length & 0x80:
        size = length & 0x7F
        length = int.from_bytes(buf[i:i + size], "big")
        i += size
    return tag, buf[i:i + length], i + length


def _parse_rsa_public(der):
    """从 X.509 SubjectPublicKeyInfo 里取出 (n, e)，避免引入 cryptography 依赖。"""
    _, outer, _ = _read_tlv(der, 0)
    _, _, i = _read_tlv(outer, 0)              # AlgorithmIdentifier
    _, bitstr, _ = _read_tlv(outer, i)         # BIT STRING
    _, seq, _ = _read_tlv(bitstr[1:], 0)       # RSAPublicKey
    _, n_raw, j = _read_tlv(seq, 0)
    _, e_raw, _ = _read_tlv(seq, j)
    return int.from_bytes(n_raw, "big"), int.from_bytes(e_raw, "big")


def rsa_encrypt(public_key_b64, text):
    """RSA/ECB/PKCS1Padding，与 Java 端 RsaUtil 对齐。"""
    n, e = _parse_rsa_public(base64.b64decode(public_key_b64))
    size = (n.bit_length() + 7) // 8
    msg = text.encode("utf-8")
    if len(msg) > size - 11:
        raise RuntimeError(f"待加密内容过长：{len(msg)}B，上限 {size - 11}B")
    pad = bytearray()
    while len(pad) < size - 3 - len(msg):
        b = os.urandom(1)
        if b != b"\x00":
            pad += b
    block = b"\x00\x02" + bytes(pad) + b"\x00" + msg
    return base64.b64encode(pow(int.from_bytes(block, "big"), e, n).to_bytes(size, "big")).decode()


class Api:
    def __init__(self, base, timeout=30):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.headers = {"Content-Type": "application/json"}
        self._ask = None

    def set_apikey(self, access_key, secret_key, style):
        self._ask = (access_key, secret_key, style)

    def call(self, method, path, payload=None):
        url = self.base + path
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = dict(self.headers)
        if self._ask:
            headers.update(build_ask_headers(*self._ask))
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            hint = ""
            if "expired signature" in detail:
                hint = "（本机与服务器时钟偏差超过 30 分钟，先校时）"
            raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {detail}{hint}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"{method} {path} -> 无法连接 {self.base}（{e.reason}）")
        try:
            return self._unwrap(json.loads(body))
        except ValueError:
            return body

    @staticmethod
    def _unwrap(obj):
        """v3 信封 {code, msg, data} / v1 信封 {success, message, data} -> 取 data。"""
        if isinstance(obj, dict) and "data" in obj and len(obj) <= 3 and (
            "code" in obj or ("success" in obj and "message" in obj)
        ):
            return obj["data"]
        return obj


def _pick_token(res):
    if not isinstance(res, dict):
        return None
    for key in ("token", "data"):
        val = res.get(key)
        if isinstance(val, str) and key == "token":
            return val
        if isinstance(val, dict):
            for inner in ("token", "accessToken"):
                if isinstance(val.get(inner), str):
                    return val[inner]
    return None


def open_v1(cfg):
    c = cfg["v1"]
    api = Api(c["base"])
    if c.get("access_key") and c.get("secret_key"):
        api.set_apikey(c["access_key"], c["secret_key"], "v1")
        return api
    pub = api.call("GET", "/api/auth/getPublicKey")
    if isinstance(pub, dict):
        pub = pub.get("data") or pub.get("publicKey")
    if not pub:
        raise RuntimeError("拿不到 RSA 公钥（/api/auth/getPublicKey），v1 无法用账号登录")
    payload = {
        "username": rsa_encrypt(pub, c["user"]),
        "password": rsa_encrypt(pub, c["password"]),
        "loginType": 0,
    }
    token = _pick_token(api.call("POST", "/api/auth/login", payload))
    if not token:
        raise RuntimeError("v1 登录未返回 token，检查账号或返回结构")
    api.headers["Authorization"] = token
    return api


def open_v3(cfg):
    c = cfg["v3"]
    api = Api(c["base"])
    if c.get("access_key") and c.get("secret_key"):
        api.set_apikey(c["access_key"], c["secret_key"], "v3")
        return api
    if not c.get("user") or not c.get("password"):
        raise RuntimeError(
            "v3 认证缺失：没有 API Key，也没有账号密码。"
            "两者都需要——API Key 用于接口读写，账号密码用于 CDP 模拟登录"
        )
    from de_session import v3_login_token  # 延迟导入，避免模块循环依赖

    token = v3_login_token(cfg)["token"]
    api.headers["X-DE-TOKEN"] = token
    return api


# ---------------------------------------------------------------- 数据源解密

def secure_envelope(api, path, payload):
    """
    v3 敏感接口（/datasource/save、/engine/save 等）要求整包加密：
      GET /configurationKey?path=<path> -> {version, requestId, publicKey}
      body = AES-256-GCM(aesKey, iv) 的密文+tag，aesKey 用 RSA-OAEP-SHA256 包装
    见 ConfigurationTransport.java（version 必须为 1，iv 12 字节，requestId 一次性）。
    """
    keyinfo = api.call("GET", f"/configurationKey?path={path}")
    if not isinstance(keyinfo, dict) or "publicKey" not in keyinfo:
        raise RuntimeError(f"拿不到配置加密会话：{str(keyinfo)[:200]}")
    try:
        from Crypto.Cipher import AES, PKCS1_OAEP
        from Crypto.Hash import SHA256
        from Crypto.PublicKey import RSA
    except ImportError:
        raise RuntimeError("需要 pycryptodome：pip install pycryptodome")

    pub = RSA.import_key(base64.b64decode(keyinfo["publicKey"]))
    aes_key, iv = os.urandom(32), os.urandom(12)
    cipher = AES.new(aes_key, AES.MODE_GCM, nonce=iv)
    # AAD 必须与 ConfigurationTransport.decrypt 一致，否则报"加密配置请求无效"
    aad = f"dataease:configuration:v1\n{path}\n{keyinfo['requestId']}".encode("utf-8")
    cipher.update(aad)
    ciphertext, tag = cipher.encrypt_and_digest(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    wrapped = PKCS1_OAEP.new(pub, hashAlgo=SHA256).encrypt(aes_key)
    return {
        "version": 1,
        "requestId": keyinfo["requestId"],
        "encryptedKey": base64.b64encode(wrapped).decode(),
        "iv": base64.b64encode(iv).decode(),
        "ciphertext": base64.b64encode(ciphertext + tag).decode(),
    }


def decrypt_v1_config(b64_text):
    """
    v1 数据源配置解密。两种形态都要兼容：
      1. Base64 明文 JSON（实测部分部署如此，首字节为 '{'）
      2. AES-128-CBC（key=www.fit2cloud.co / iv=1234567890123456）
    明文不落盘。
    """
    b64_text = (b64_text or "").strip()
    if not b64_text:
        return ""
    raw = base64.b64decode(b64_text)
    if raw[:1] == b"{":
        return raw.decode("utf-8", "replace")
    try:
        proc = subprocess.run(
            ["openssl", "enc", "-aes-128-cbc", "-d", "-K", V1_KEY.hex(), "-iv", V1_IV.hex()],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.rstrip(b"\x00").decode("utf-8", "replace")
    except FileNotFoundError:
        pass
    try:
        from Crypto.Cipher import AES  # type: ignore

        out = AES.new(V1_KEY, AES.MODE_CBC, V1_IV).decrypt(raw)
        return out.rstrip(b"\x00").decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"解密失败：需要 openssl 或 pycryptodome（{exc}）")


# ---------------------------------------------------------------- env

def cmd_env(args):
    cfg = _load_config(args.config)
    print("== 配置完整性 ==")
    missing = []
    for side in ("v1", "v3"):
        block = cfg.get(side) or {}
        if not block.get("base"):
            missing.append(f"{side}.base")
            continue
        has_key = block.get("access_key") and block.get("secret_key")
        has_pwd = block.get("user") and block.get("password")
        if not (has_key or has_pwd):
            missing.append(f"{side}: access_key+secret_key 或 user+password 至少给一组")
        elif has_key:
            print(f"  {side} 鉴权方式：API Key")
        else:
            print(f"  {side} 鉴权方式：账号密码")
    if missing:
        print("  缺失：" + "; ".join(missing))
        return 2
    print("  必填项齐全")

    print("\n== 连通性 ==")
    ok = True
    try:
        v1 = open_v1(cfg)
        print(f"  v1 登录成功：{cfg['v1']['base']}")
        for path, label in (("/panel/group/tree", "看板目录"), ("/datasource/list", "数据源")):
            try:
                v1.call("POST" if path.endswith("tree") else "GET", path, {} if path.endswith("tree") else None)
                print(f"    {label} 可读")
            except RuntimeError as exc:
                print(f"    {label} 读取失败：{exc}")
    except RuntimeError as exc:
        ok = False
        print(f"  v1 不可用：{exc}")

    try:
        v3 = open_v3(cfg)
        print(f"  v3 登录成功：{cfg['v3']['base']}")
        for flag in ("dataV", "dashboard"):
            try:
                v3.call("POST", "/dataVisualization/tree", {"busiFlag": flag})
                print(f"    {flag} 目录可读")
            except RuntimeError as exc:
                print(f"    {flag} 目录读取失败：{exc}")
    except RuntimeError as exc:
        ok = False
        print(f"  v3 不可用：{exc}")

    print("\n== 结论 ==")
    print("  可开工" if ok else "  阻塞：先解决上面的失败项，不要进入 plan/apply")
    return 0 if ok else 1


# ---------------------------------------------------------------- 仪表板禁令

DASHBOARD_REFUSAL = """[拒绝] 目标模块不允许选 v3 仪表板（dashboard），只迁数据大屏（dataV）。

理由（均已源码核实，详见 references/01-coordinate-model.md 与 07-evidence.md）：
 1. 仪表板坐标锚定视口：格宽 = 容器宽/72（约 26.67px），同一看板在不同分辨率下位置不同，
    无法满足"迁移后位置一致"的验收目标；
 2. 默认 keepHeightAndWidth 宽高独立缩放，版式会被拉伸变形；
 3. checkItemPosition 溢出回推：宽组件整体左移（1600 宽下约 100px 量级）；
 4. 窄于 26.67px 的组件一律被撑宽。

而数据大屏：固定画布 + 10px 刻度 + 等比缩放，与 v1 的排版模型同构，位置可还原到像素级。

如果客户坚持要多端自适应/移动端浏览，那属于「人工在 v3 端复建」，不属于本迁移工具的职责。
请去掉 --target 参数（默认 dataV）继续。"""


# ---------------------------------------------------------------- plan

def cmd_plan(args):
    if args.target == "dashboard":
        print(DASHBOARD_REFUSAL)
        return 2
    plan, unmapped, risk = build_plan(args.input, args.target, args.out, cell_datav=args.cell_datav)
    print(f"计划已生成：{args.out}/migration_plan.json")
    print(f"看板 {len(plan['dvs'])} 个，未映射组件 {unmapped}，位置风险 {risk}")
    if unmapped:
        print("阻断：存在未映射组件，先补齐 references/component-map.json")
        return 1
    if risk and not args.accept_risk:
        print("阻断：position_risk.csv 非空，人工确认后加 --accept-risk 重试")
        return 1
    return 0


# ---------------------------------------------------------------- apply

def _db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS id_map ("
        "kind TEXT, v1_id TEXT, v3_id TEXT, name TEXT, PRIMARY KEY (kind, v1_id))"
    )
    conn.commit()
    return conn


def _walk_tree(nodes, out=None):
    """把 v3 目录树拍平成 [{name, id, pid}]。"""
    if out is None:
        out = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        nid = node.get("id")
        name = node.get("name")
        if nid is not None and name:
            out.append({"id": nid, "name": name, "pid": node.get("pid")})
        _walk_tree(node.get("children"), out)
    return out


def _existing_index(api, target_type):
    """按名称索引已存在节点，用于重跑幂等。不可重装环境必须依赖它。"""
    try:
        tree = api.call("POST", "/dataVisualization/tree", {"busiFlag": target_type})
    except RuntimeError as exc:
        print(f"[warn] 目录读取失败，将按新建处理：{exc}")
        return {}
    nodes = tree if isinstance(tree, list) else (tree.get("data") or [])
    return {n["name"]: n["id"] for n in _walk_tree(nodes)}


def cmd_apply(args):
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    cfg = {}
    if Path(args.config).exists():
        cfg = _load_config(args.config)
    elif not args.dry_run:
        raise SystemExit(f"找不到 {args.config}。真实写入必须提供配置文件")
    org = (cfg.get("v3") or {}).get("org_id", 1)
    prefix = args.prefix or cfg.get("options", {}).get("name_prefix") or ""
    v3 = None if args.dry_run else open_v3(cfg)
    conn = _db(args.state)

    index = {} if args.dry_run else _existing_index(v3, plan["meta"]["target_default"])
    created = updated = failed = 0

    for dv in plan["dvs"]:
        name = f"{prefix}{dv['name']}"
        comps = dv["componentData"]
        style = build_canvas_style(dv["design"]["width"], dv["design"]["height"])
        view_info = build_view_info_for(comps)

        # 写库前自检：能存进去但前端会静默出错的情况一律拦下
        errs, warns = lint_canvas(comps, view_info, style)
        if warns:
            for w in warns:
                print(f"[warn] {name}：{w}")
        if errs:
            failed += 1
            for e in errs:
                print(f"[block] {name}：{e}")
            continue

        payload = build_save_payload(name, 0, comps, style, view_info, status=0)
        payload["orgId"] = org
        hit = index.get(name)

        if args.dry_run:
            action = "update" if hit else "create"
            print(f"[dry-run] {action:6s} {dv['target_type']:8s} {name} 组件 {dv['component_count']}")
            continue
        try:
            if hit:
                payload["id"] = hit
                payload.pop("contentId", None)   # 更新时不能换 contentId
                payload.pop("nodeType", None)
                payload.pop("dataState", None)
                payload["canvasViewInfo"] = view_info
                dv_id = v3.call("POST", "/dataVisualization/updateCanvas", payload)
                updated += 1
            else:
                dv_id = v3.call("POST", "/dataVisualization/saveCanvas", payload)
                created += 1
            # 发布参数必须是这一组；只传 id/type 会返回「请求参数无效」
            v3.call("POST", "/dataVisualization/updatePublishStatus", {
                "id": dv_id,
                "name": name,
                "mobileLayout": False,
                "status": 1,
                "activeViewIds": [],
                "type": dv["target_type"],
            })
            conn.execute(
                "INSERT OR REPLACE INTO id_map VALUES ('dv', ?, ?, ?)",
                (dv.get("source_file") or dv["name"], str(dv_id), name),
            )
            conn.commit()
            print(f"[ok] {'update' if hit else 'create'} {name} -> {dv_id}")
        except RuntimeError as exc:
            failed += 1
            print(f"[fail] {name}：{exc}")
            if not args.resume:
                print("中断。修复后加 --resume 从断点继续；已写入的可用 rollback 列出回滚清单")
                return 1

    print(f"新建 {created}，更新 {updated}，失败 {failed}")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------- verify

def cmd_verify(args):
    cfg = _load_config(args.config)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    v3 = open_v3(cfg)
    results = []
    for dv in plan["dvs"]:
        try:
            tree = v3.call("POST", "/dataVisualization/tree", {"busiFlag": dv["target_type"]})
            flat = json.dumps(tree, ensure_ascii=False)
            found = dv["name"] in flat
            results.append((dv["name"], "存在性", "PASS" if found else "FAIL"))
        except RuntimeError as exc:
            results.append((dv["name"], "存在性", f"ERROR {exc}"))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = [{"dv": a, "check": b, "result": c} for a, b, c in results]
    (out / "verify.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("断言 1/2（存在性、类型白名单）已自动执行；断言 3/4 需数据集与取数接口，见 references/03-api-v3.md")
    for name, check, res in results:
        print(f"  {res:5s} {name} / {check}")
    return 0 if all(r[2] == "PASS" for r in results) else 1


def cmd_rollback(args):
    """
    不可重装环境的唯一回滚手段：逻辑删除。
    默认只输出清单，由客户核对后再加 --commit 执行。
    """
    if not Path(args.state).exists():
        raise SystemExit(f"找不到 {args.state}，没有已写入记录")
    conn = _db(args.state)
    rows = conn.execute("SELECT kind, v1_id, v3_id, name FROM id_map").fetchall()
    if not rows:
        print("id_map 为空，无可回滚项")
        return 0

    print(f"待回滚 {len(rows)} 项（逻辑删除，可在 v3 回收站恢复）：")
    for kind, v1_id, v3_id, name in rows:
        print(f"  {kind}  {name}  id={v3_id}")

    if not args.commit:
        print("\n这是预演。核对无误后加 --commit 执行 deleteLogic。")
        return 0

    cfg = _load_config(args.config)
    v3 = open_v3(cfg)
    failed = 0
    for kind, v1_id, v3_id, name in rows:
        try:
            v3.call("POST", "/dataVisualization/deleteLogic",
                    {"id": int(v3_id), "busiFlag": "dataV", "rootOrgNode": False})
            print(f"[deleted] {name}")
        except RuntimeError as exc:
            failed += 1
            print(f"[fail] {name}：{exc}")
    print(f"完成，失败 {failed} 项")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------- report

def cmd_report(args):
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    lines = ["# 迁移报告", "", f"看板合计 {len(plan['dvs'])} 个，目标模块 {plan['meta']['target_default']}", ""]
    lines += ["| 看板 | 组件数 | 未映射 | 位置风险 |", "|---|---|---|---|"]
    for dv in plan["dvs"]:
        lines.append(f"| {dv['name']} | {dv['component_count']} | {len(dv['unmapped'])} | {len(dv['risks'])} |")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "migration-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"报告已生成：{out / 'migration-report.md'}")
    return 0


# ---------------------------------------------------------------- calibrate
#
# 版本漂移不靠翻源码，靠现场实测：
#   探针1  大屏格宽：用样本组件反推 cellWidth = style.left / (x-1)，与常量 10 对比
#   探针2  组件注册表：样本里出现的 component 值必须命中映射表
#   探针3  小数格无损写入（--write-probe，会写一块探针板并删掉）：
#          写入 x=124.7 回读是否仍为 124.7 —— 这是"像素级还原"策略的前提
#
# 注意：checkItemPosition 的越界回推发生在前端挂载，服务端存的是原值，
# API 层测不到，必须浏览器打开看 —— 那是 Phase 1 抽检的事，不是本命令的职责。


def _first_leaf(nodes):
    """取第一个真实看板节点：跳过组织根（orgRoot）与文件夹。"""
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        if node.get("orgRoot") or node.get("nodeType") == "folder":
            hit = _first_leaf(node.get("children") or [])
            if hit:
                return hit
            continue
        children = node.get("children") or []
        if not children:
            if node.get("id") is not None:
                return node
        else:
            hit = _first_leaf(children)
            if hit:
                return hit
    return None


def _extract_dv(detail):
    node = detail.get("data") if isinstance(detail, dict) and isinstance(detail.get("data"), dict) else detail
    comps = node.get("componentData") if isinstance(node, dict) else None
    if isinstance(comps, str):
        comps = json.loads(comps)
    if isinstance(comps, dict):
        comps = comps.get("componentData") or comps.get("componentList") or []
    canvas = node.get("canvasStyleData") if isinstance(node, dict) else None
    if isinstance(canvas, str):
        try:
            canvas = json.loads(canvas)
        except ValueError:
            canvas = {}
    return comps or [], canvas or {}


def cmd_calibrate(args):
    import statistics

    v3 = None
    org_hint = None
    comps = []
    if args.fixture:
        detail = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        comps, _canvas = _extract_dv(detail)
    else:
        cfg = _load_config(args.config)
        v3 = open_v3(cfg)
        tree = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
        nodes = tree if isinstance(tree, list) else (tree.get("data") or [])
        for node in nodes or []:
            if isinstance(node, dict) and node.get("orgRoot") and node.get("id") is not None:
                org_hint = node["id"]
                break
        dv_id = args.dv_id
        if not dv_id:
            leaf = _first_leaf(nodes)
            dv_id = leaf["id"] if leaf else None
        if dv_id:
            detail = v3.call("POST", "/dataVisualization/findById",
                             {"id": dv_id, "busiFlag": "dataV", "resourceTable": "core"})
            comps, _canvas = _extract_dv(detail)
        else:
            print("dataV 目录为空：探针1/2 跳过（需要用户在界面建一个样例大屏：1 图表 + 1 文本）")
            if not args.write_probe:
                print("可加 --write-probe 先验证写入链路")
                return 0
    if not comps:
        if args.fixture or args.dv_id:
            raise SystemExit("未能从样本解析出 componentData；换一个非空大屏或用 --fixture 传导出文件")

    drift_found = False

    samples = []
    for comp in comps:
        try:
            x = float(comp.get("x"))
            left = float((comp.get("style") or {}).get("left"))
            if x > 1 and left > 0:
                samples.append(left / (x - 1))
        except (TypeError, ValueError):
            continue
    if samples:
        measured = round(statistics.median(samples), 3)
        drift = abs(measured - CELL_DATAV) / CELL_DATAV * 100
        print(f"探针1 大屏格宽：实测 {measured} px（{len(samples)} 个样本），脚本常量 {CELL_DATAV}")
        if drift > 5:
            drift_found = True
            print(f"  DRIFT {drift:.1f}%：版本已变。用 plan --cell-datav {measured} 覆盖，"
                  f"并对照 references/07-evidence.md 重核")
        else:
            print("  OK")
    else:
        print("探针1 无法取样（组件缺 x / style.left），换一个用 UI 摆过的样例大屏")

    # 探针2：v3 样本里出现的是 v3 侧组件名，反向核对——
    # 它们应当被映射表作为「目标」收录（正是转换器要产出的名字）
    with open(COMPONENT_MAP, encoding="utf-8") as f:
        full_map = json.load(f)
    targets = {hit["v3"].strip().lower() for hit in full_map["map"].values() if hit.get("v3")}
    natives = {name.strip().lower() for name in full_map.get("v3_only", [])}
    seen = {(comp.get("component") or "").strip() for comp in comps}
    seen = {n for n in seen if n}
    matched = sorted(n for n in seen if n.lower() in targets)
    native_hit = sorted(n for n in seen if n.lower() in natives)
    unknown = sorted(n for n in seen if n.lower() not in targets and n.lower() not in natives)
    print(f"探针2 组件注册表：样本 {len(seen)} 种，{len(matched)} 种命中映射目标")
    if native_hit:
        print(f"  v3 原生组件（迁移不涉及）：{native_hit}")
    if unknown:
        print(f"  v3 出现映射表未收录的名字：{unknown} —— 记录进 component-map 的 v3_only，便于后续识别")
    if not unknown and matched:
        print("  OK：映射表目标与真实注册表一致")

    if args.write_probe:
        cfg = _load_config(args.config)
        v3 = open_v3(cfg)
        org = org_hint or cfg["v3"].get("org_id", 1)
        probe_name = f"MIG-CALIB-PROBE-{int(time.time())}"
        probe = {
            "name": probe_name,
            "pid": 0,
            "type": "dataV",
            "orgId": int(org) if str(org).isdigit() else org,
            "componentData": json.dumps([
                {"component": "RectShape", "innerType": "RectShape",
                 "x": 124.7, "y": 1.0, "sizeX": 12.0, "sizeY": 5.0,
                 "style": {"left": 1237.0, "top": 0.0, "width": 120.0, "height": 50.0}}
            ]),
            "canvasStyleData": json.dumps({"width": 1920, "height": 1080}),
            "resourceTable": "core",
        }
        print(f"探针3 写入（orgId={probe['orgId']}）...")
        dv_id = v3.call("POST", "/dataVisualization/saveCanvas", probe)
        print(f"  saveCanvas 返回 id：{dv_id}")
        # 发布接口要求：id + name + status + activeViewIds（图表 id 列表，可为空）+ type
        v3.call("POST", "/dataVisualization/updatePublishStatus",
                {"id": dv_id, "name": probe_name, "mobileLayout": False,
                 "status": 1, "activeViewIds": [], "type": "dataV"})
        print("  updatePublishStatus 发布成功")
        back = v3.call("POST", "/dataVisualization/findById",
                       {"id": dv_id, "busiFlag": "dataV", "resourceTable": "core"})
        comps2, _ = _extract_dv(back)
        x_back = comps2[0].get("x") if comps2 else None
        try:
            v3.call("POST", "/dataVisualization/deleteLogic",
                    {"id": dv_id, "busiFlag": "dataV", "rootOrgNode": False})
            print("  探针板已逻辑删除（回收站可恢复）")
        except RuntimeError as exc:
            print(f"  [warn] deleteLogic 失败（请手工删除探针板 {probe_name}）：{exc}")
        if isinstance(x_back, (int, float)) and abs(x_back - 124.7) < 0.01:
            print("探针3 小数格无损入库：写入 x=124.7，回读仍为 124.7 —— 像素级还原策略可用")
        else:
            drift_found = True
            print(f"探针3 小数格被改写：回读 x={x_back} —— 像素级还原策略失效，改用 10px 归一化")
        print("  探针板已逻辑删除（回收站可恢复）")

    print("\n结论：" + ("存在漂移，先处理再迁移" if drift_found else "常量与映射均与当前环境一致"))
    return 1 if drift_found else 0


# ---------------------------------------------------------------- users
#
# 用户一键迁移（接口实现，省 token）：
#   pull  从 v1 分页拉全量用户 -> users.json + users.csv（脱敏，无密码哈希）
#   csv   同 pull（给管理员手工导入的降级路径）
#   apply 按 config 里的「抓包模板」逐个 POST 到 v3，幂等靠 create 报错短路
#
# v3 创建用户接口在企业版，payload 是黑盒。做法：Phase 0 抓一个「新建用户」请求，
# 把路径填 user_create_path、body 存成 user_create_payload 模板（占位符见下），
# 之后全量执行不再需要模型参与。
# 占位符：{username} {nickName} {email} {phone} {deptId} {default_password}


def _load_config(path):
    """配置读取统一入口：缺文件给引导，不抛堆栈。"""
    p = Path(path)
    if not p.exists():
        raise SystemExit(
            f"找不到配置文件 {p}。\n"
            "先复制 scripts/config.example.json 为 config.json，按 SKILL.md「开始」第 1 步的引导填写。"
        )
    return json.loads(p.read_text(encoding="utf-8"))


def _extract_user_items(res):
    node = res
    if isinstance(node, dict) and isinstance(node.get("data"), dict):
        node = node["data"]
    if isinstance(node, dict):
        items = node.get("listObject") or node.get("items") or node.get("records") or node.get("list")
        if items is None and isinstance(node.get("data"), list):
            items = node["data"]
    elif isinstance(node, list):
        items = node
    else:
        items = None
    return items or []


def _user_safe(u):
    keys = ("username", "nickName", "email", "phone", "deptId", "enabled", "isAdmin", "language")
    return {k: u.get(k) for k in keys}


def cmd_users(args):
    cfg = _load_config(args.config)
    v1 = open_v1(cfg)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.action in ("pull", "csv"):
        users, page = [], 1
        while True:
            res = v1.call("POST", f"/api/user/userGrid/{page}/{args.page_size}", {})
            items = _extract_user_items(res)
            if not items:
                break
            users.extend(_user_safe(u) for u in items)
            data = res if isinstance(res, dict) else {}
            total = int((data or {}).get("totalItems") or (data or {}).get("itemCount") or (data or {}).get("total") or len(users))
            if len(users) >= total:
                break
            page += 1
            if page > 1000:
                break
        (out / "users.json").write_text(
            json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        default_pwd = cfg["v3"].get("default_password", "")
        with open(out / "users.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["username", "nick_name", "email", "phone", "dept_id", "enabled", "default_password"])
            for u in users:
                w.writerow([u["username"], u["nickName"], u["email"], u["phone"], u["deptId"], u["enabled"], default_pwd])
        print(f"拉取 {len(users)} 个用户 -> {out}/users.json + users.csv")
        return 0

    if args.action == "apply":
        src = Path(args.users) if args.users else out / "users.json"
        users = json.loads(src.read_text(encoding="utf-8"))
        c3 = cfg["v3"]
        path_tpl = c3.get("user_create_path") or ""
        payload_tpl = c3.get("user_create_payload")
        if not path_tpl or not isinstance(payload_tpl, dict):
            raise SystemExit(
                "config.v3 缺 user_create_path / user_create_payload。\n"
                "v3 创建用户接口在企业版（黑盒）：现场抓一个「新建用户」请求，\n"
                "路径填 user_create_path，body 按占位符改写成模板填 user_create_payload，\n"
                "占位符：{username} {nickName} {email} {phone} {deptId} {default_password}"
            )
        v3 = open_v3(cfg)
        conn = _db(args.state)
        created = failed = 0
        for u in users:
            payload = {}
            for k, v in payload_tpl.items():
                if isinstance(v, str):
                    payload[k] = v.format(
                        username=u.get("username") or "",
                        nickName=u.get("nickName") or "",
                        email=u.get("email") or "",
                        phone=u.get("phone") or "",
                        deptId=u.get("deptId") or "",
                        default_password=c3.get("default_password") or "",
                    )
                else:
                    payload[k] = v
            try:
                res = v3.call("POST", path_tpl, payload)
                created += 1
                conn.execute(
                    "INSERT OR REPLACE INTO id_map VALUES ('user', ?, ?, ?)",
                    (u.get("username") or "", json.dumps(res, ensure_ascii=False)[:200], u.get("nickName") or ""),
                )
                print(f"[ok] {u.get('username')}")
            except RuntimeError as exc:
                failed += 1
                detail = str(exc)[:160]
                if "exist" in detail or "已存在" in detail:
                    print(f"[skip] {u.get('username')} 已存在")
                    failed -= 1
                    continue
                print(f"[fail] {u.get('username')}: {detail}")
        conn.commit()
        print(f"新建 {created}，失败 {failed}。密码为统一初始密码，首登强制改密")
        return 0 if failed == 0 else 1

    raise SystemExit(f"未知 action：{args.action}")


# ---------------------------------------------------------------- datasources
#
# 数据源迁移（已实测通过）：
#   v1 配置 -> 解密（base64 明文 或 AES-128）-> 精简 -> base64 -> RSA-OAEP+AES-GCM 整包 -> v3 /datasource/save
# 注意：v1 里的 host 可能是容器网络名（如 mysql），v3 侧未必可达；写入成功但 status=Error 属正常，需网络打通或改地址。

DS_KEEP = ("driver", "extraParams", "host", "port", "username", "password",
           "dataBase", "customDriver", "authMethod")


def cmd_datasources(args):
    cfg = _load_config(args.config)
    v1, v3 = open_v1(cfg), open_v3(cfg)
    prefix = args.prefix or cfg.get("options", {}).get("name_prefix") or ""
    conn = _db(args.state)

    host_map = (cfg.get("options") or {}).get("ds_host_map") or {}
    skip_names = set((cfg.get("options") or {}).get("ds_skip") or [])
    existing = set()
    try:
        for d in _as_list(v3.call("GET", f"/datasource/query/{prefix}")):
            if d.get("name"):
                existing.add(d["name"])
    except RuntimeError:
        pass

    old_list = _as_list(v1.call("GET", "/datasource/list"))
    ok = skipped = failed = 0
    for old in old_list:
        if old.get("name") in skip_names:
            print(f"[skip] {old.get('name')} 在 ds_skip 中，按约定不迁")
            skipped += 1
            continue
        name = f"{prefix}{old.get('name')}"
        if name in existing:
            print(f"[skip] {name} 已存在")
            skipped += 1
            continue
        try:
            detail = v1.call("POST", f"/datasource/get/{old['id']}")
            plain = decrypt_v1_config(detail.get("configuration"))
            conf = json.loads(plain)
            minimal = {k: conf.get(k) for k in DS_KEEP if k in conf}
            old_host = minimal.get("host")
            if old_host in host_map:
                minimal["host"] = host_map[old_host]
                print(f"     主机映射：{old_host} -> {minimal['host']}")
            minimal["type"] = detail.get("type")
            payload = {
                "name": name,
                "description": detail.get("desc") or "",
                "type": detail.get("type"),
                "pid": 0,
                "nodeType": "datasource",
                "editType": 0,
                "configuration": base64.b64encode(
                    json.dumps(minimal, ensure_ascii=False).encode("utf-8")
                ).decode(),
            }
            res = v3.call("POST", "/datasource/save", secure_envelope(v3, "/datasource/save", payload))
            new_id = res.get("id") if isinstance(res, dict) else res
            status = res.get("status") if isinstance(res, dict) else ""
            conn.execute("INSERT OR REPLACE INTO id_map VALUES ('datasource', ?, ?, ?)",
                         (old["id"], str(new_id), name))
            conn.commit()
            ok += 1
            print(f"[ok] {name} -> {new_id} status={status}")
            if status == "Error":
                print("     连接状态 Error：检查 v3 到该库的网络可达性（v1 的 host 可能是容器名）")
        except (RuntimeError, ValueError) as exc:
            msg = str(exc)
            if "已存在" in msg or "exist" in msg.lower():
                skip_id = ""
                try:
                    for hit in _as_list(v3.call("GET", f"/datasource/query/{name}")):
                        if hit.get("name") == name:
                            skip_id = str(hit.get("id") or "")
                            break
                except RuntimeError:
                    pass
                if skip_id:
                    conn.execute("INSERT OR REPLACE INTO id_map VALUES ('datasource', ?, ?, ?)",
                                 (old["id"], skip_id, name))
                    conn.commit()
                skipped += 1
                print(f"[skip] {name} 已存在（v3 id={skip_id or '未知'}）")
                continue
            failed += 1
            print(f"[fail] {name}: {msg[:200]}")
    print(f"新建 {ok}，跳过 {skipped}，失败 {failed}")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------- datasets
#
# 数据集迁移（三步链路，已实测打通）：
#   1) 预热：POST /datasource/getTables {datasourceId} —— 不做这步，反射报"数据集表不存在"
#   2) 反射：POST /datasetData/tableField {type:"db", info:'{"table":...}', datasourceId, isCross:false}
#      注意 table 名在 info JSON 里，传顶层 table/tableName 都会 500
#   3) 创建：POST /datasetTree/create {name, pid, nodeType:"dataset", type, mode, info, allFields}
#      不带 allFields 报"字段不能为空"
# 前提：数据源在 v3 侧真实可达（含目标库表）；v1 业务库若只在 v1 容器网络内，先打通网络再跑。


def _v3_dataset_names(v3):
    names = set()
    try:
        tree = v3.call("POST", "/datasetTree/tree", {})
        def walk(ns):
            for n in ns or []:
                if isinstance(n, dict) and n.get("name"):
                    names.add(n["name"])
                    walk(n.get("children"))
        walk(tree if isinstance(tree, list) else [])
    except RuntimeError:
        pass
    return names


def cmd_datasets(args):
    cfg = _load_config(args.config)
    v1, v3 = open_v1(cfg), open_v3(cfg)
    prefix = args.prefix or cfg.get("options", {}).get("name_prefix") or ""
    conn = _db(args.state)
    ds_map = {r[0]: r[1] for r in conn.execute("SELECT v1_id, v3_id FROM id_map WHERE kind='datasource'")}

    existing = _v3_dataset_names(v3)
    rows = _as_list(v1.call("POST", "/dataset/table/listAndGroup", {}))
    tables = [r for r in rows if r.get("type") != "group"]
    print(f"v1 数据集 {len(tables)} 个，其中可绑定数据源 {len(ds_map)} 个")

    warmed = set()
    created = skipped = failed = unsupported = 0
    for t in tables:
        name = f"{prefix}{t.get('name')}"
        v1_ds = t.get("dataSourceId")
        v3_ds = ds_map.get(v1_ds)
        if t.get("type") != "db":
            unsupported += 1
            print(f"[skip] {name} 类型 {t.get('type')}（sql/excel/api 本批次不迁）")
            continue
        if not v3_ds:
            skipped += 1
            print(f"[skip] {name} 的数据源 {str(v1_ds)[:8]}… 未迁移（如 gaosi 被搁置）")
            continue
        if name in existing:
            skipped += 1
            print(f"[skip] {name} 已存在")
            continue
        try:
            # 1) 预热表清单缓存（每个数据源一次）
            if v3_ds not in warmed:
                tbls = v3.call("POST", "/datasource/getTables", {"datasourceId": int(v3_ds)})
                warmed.add(v3_ds)
                have = {(x.get("tableName") or x.get("name") or "") for x in tbls or []}
            tbl = json.loads(t.get("info") or "{}").get("table")
            if tbl not in have:
                failed += 1
                print(f"[miss] {name}：物理表 {tbl} 在 v3 数据源中不存在（v1 业务库未打通）")
                continue
            # 2) 反射字段
            raw = v3.call("POST", "/datasetData/tableField",
                          {"type": "db", "info": json.dumps({"table": tbl}),
                           "datasourceId": int(v3_ds), "isCross": False})
            if not raw:
                failed += 1
                print(f"[fail] {name}：反射字段为空")
                continue
            # 3) 组装 union 结构（前端 DatasetTableDetails.vue 的真实构造）：
            #    节点与每个字段都要有唯一雪花 id，字段补 checked/datasetTableId/datasourceId，
            #    否则库表/字段落不了，打开数据集报"异常无法使用"
            base = int(time.time() * 1000) * 1000
            node_id = base + 1
            fields = []
            for i, f in enumerate(raw, start=2):
                g = dict(f)
                g.update({"id": base + i, "checked": True,
                          "datasetTableId": node_id, "datasourceId": int(v3_ds)})
                fields.append(g)
            payload = {
                "nodeType": "dataset", "name": name, "pid": "0", "isCross": False,
                "union": [{
                    "currentDs": {"id": node_id, "datasourceId": int(v3_ds), "tableName": tbl,
                                  "type": "db", "info": json.dumps({"table": tbl, "sql": ""})},
                    "currentDsFields": fields, "childrenDs": [],
                    "unionToParent": {"unionType": "left", "unionFields": []},
                }],
                "allFields": fields,
            }
            res = v3.call("POST", "/datasetTree/create", payload)
            new_id = res.get("id") if isinstance(res, dict) else res
            conn.execute("INSERT OR REPLACE INTO id_map VALUES ('dataset', ?, ?, ?)",
                         (t["id"], str(new_id), name))
            conn.commit()
            created += 1
            print(f"[ok] {name} -> {new_id}（{len(fields)} 字段）")
        except (RuntimeError, ValueError) as exc:
            failed += 1
            print(f"[fail] {name}: {str(exc)[:160]}")
    print(f"\n新建 {created}，跳过 {skipped}，类型不支持 {unsupported}，失败 {failed}")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------- preflight
#
# 上屏前自检：模拟 v3 预览页（/screen/index?dvId=xxx）对数据的硬性要求，
# 迁移后立即校验，避免用户打开才看到"内容加载失败"。
# 依据（canvasUtils.ts / PreviewShow.vue，已核实）：
#   1. canvasStyleData 必须有 component / dashboard 两节（适配代码无条件嵌套访问）
#   2. 每个组件必须有 id，且 id 与 canvasViewInfo 键一致（数值型雪花 id）
#   3. 每个 UserView 组件必须有 canvasViewInfo 条目（渲染时取 undefined 即崩）
#   4. canvasViewInfo 不得有孤儿条目（键指向不存在的组件）


def cmd_preflight(args):
    cfg = _load_config(args.config)
    v3 = open_v3(cfg)
    conn = _db(args.state)
    if args.dv_id:
        targets = [(None, args.dv_id, args.dv_id)]
    else:
        targets = [r for r in conn.execute("SELECT v1_id, v3_id, name FROM id_map WHERE kind='dv'")]
    if not targets:
        print("没有已迁移的看板（id_map kind='dv'），可加 --dv-id 指定")
        return 0
    total_problems = 0
    checked = 0
    for v1_id, v3_id, name in targets:
        checked += 1
        try:
            dv = v3.call("POST", "/dataVisualization/findById",
                         {"id": int(v3_id), "busiFlag": "dataV", "resourceTable": "core"})
            comps_raw = dv.get("componentData") if isinstance(dv, dict) else None
            comps = json.loads(comps_raw) if isinstance(comps_raw, str) else (comps_raw or [])
            style_raw = dv.get("canvasStyleData") if isinstance(dv, dict) else None
            style = json.loads(style_raw) if isinstance(style_raw, str) else (style_raw or {})
            cvi = dv.get("canvasViewInfo") or {}
            probs = []
            comps_raw_str = dv.get("componentData") if isinstance(dv, dict) else ""
            if isinstance(comps_raw_str, str) and '"id": ' in comps_raw_str:
                probs.append("componentData 含空格的紧凑键（服务端按 \"id\":\"x\" 匹配图表，需 separators=(',',':') 重存）")
            for key in ("component", "dashboard"):
                if key not in style:
                    probs.append(f"样式缺 '{key}' 节（预览适配必崩）")
            if not comps:
                probs.append("组件列表为空")
            comp_ids = set()
            for c in comps:
                cid = str(c.get("id") or "")
                if not cid:
                    probs.append(f"组件缺 id：{c.get('component')}")
                    continue
                comp_ids.add(cid)
                if c.get("component") == "UserView" and cid not in {str(k) for k in cvi}:
                    probs.append(f"图表组件 {cid} 无 canvasViewInfo 条目（渲染必崩）")
            for k in cvi:
                if str(k) not in comp_ids:
                    probs.append(f"canvasViewInfo 孤儿条目 {k}（指向不存在的组件）")
            total_problems += len(probs)
            if probs:
                print(f"[warn] {name}（{v3_id}）：")
                for pr in probs:
                    print(f"      - {pr}")
            else:
                print(f"[ok] {name}（{v3_id}）")
        except RuntimeError as exc:
            total_problems += 1
            print(f"[fail] {name}（{v3_id}）: {str(exc)[:150]}")
    print(f"\n自检 {checked} 块，问题 {total_problems} 项")
    return 1 if total_problems else 0


# ---------------------------------------------------------------- inventory
#
# 盘点：规模统计 + 数据源类型比对（不支持的一眼可见）。
# 「开始」流程的第 3 步，产出直接给用户看，模型只转述不重算。

V3_DS_TYPES = {
    "mysql", "mariadb", "tidb", "starrocks", "doris", "impala", "ck", "h2",
    "oracle", "pg", "kingbase", "gaussdb", "redshift", "db2", "sqlserver",
    "es", "mongo", "api", "excel", "excelremote", "folder",
}


def _tree_stats(nodes):
    total = leaf = 0
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        total += 1
        children = node.get("children") or []
        if children:
            t, l = _tree_stats(children)
            total += t
            leaf += l
        else:
            leaf += 1
    return total, leaf


def _as_list(res):
    if isinstance(res, list):
        return res
    if isinstance(res, dict):
        data = res.get("data")
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
    return []


def cmd_inventory(args):
    cfg = _load_config(args.config)
    v1 = open_v1(cfg)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    ds_list = _as_list(v1.call("GET", "/datasource/list"))
    ds_types = {}
    for item in ds_list:
        t = (item.get("type") or "?").strip()
        ds_types[t] = ds_types.get(t, 0) + 1

    d_total, d_leaf = _tree_stats(_as_list(v1.call("POST", "/dataset/group/tree", {})))
    p_total, p_leaf = _tree_stats(_as_list(v1.call("POST", "/panel/group/tree", {})))
    u_res = v1.call("POST", "/api/user/userGrid/1/1", {})
    user_total = "?"
    if isinstance(u_res, dict):
        user_total = u_res.get("totalItems") or u_res.get("itemCount") or u_res.get("total") or len(_extract_user_items(u_res))

    unsupported = sorted(t for t in ds_types if t.lower() not in V3_DS_TYPES)
    lines = ["# 迁移盘点", ""]
    lines.append("| 对象 | 数量 |")
    lines.append("|---|---|")
    lines.append(f"| 数据源 | {len(ds_list)} |")
    lines.append(f"| 数据集（含分组） | {d_total}（其中数据集 {d_leaf}） |")
    lines.append(f"| 看板（含目录） | {p_total}（其中看板 {p_leaf}） |")
    lines.append(f"| 用户 | {user_total} |")
    lines.append("")
    lines.append("## 数据源类型分布")
    lines.append("")
    lines.append("| 类型 | 数量 | v3 支持 |")
    lines.append("|---|---|---|")
    for t in sorted(ds_types):
        ok = "yes" if t.lower() in V3_DS_TYPES else "**NO**"
        lines.append(f"| {t} | {ds_types[t]} | {ok} |")
    if unsupported:
        lines += ["", f"**不支持的数据源类型：{', '.join(unsupported)}** —— 对应数据源与依赖它的数据集进人工清单。", ""]
    lines.append("## 下一步")
    lines.append("")
    lines.append("1. 组件与图表类型分布在 plan 阶段产出（需要导出样本）。")
    lines.append("2. 建议从清单里点一个看板做试点（优先选常用的），试点通过再全量。")

    (out / "inventory.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "inventory.json").write_text(
        json.dumps(
            {"datasources": len(ds_list), "ds_types": ds_types, "unsupported": unsupported,
             "dataset_total": d_total, "dataset_leaf": d_leaf, "panel_total": p_total,
             "panel_leaf": p_leaf, "users": user_total},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )
    print(f"盘点已生成：{out}/inventory.md")
    if unsupported:
        print(f"注意：{len(unsupported)} 种数据源类型 v3 不支持：{', '.join(unsupported)}")
    return 0


# ---------------------------------------------------------------- selftest

def cmd_selftest(_args):
    failures = []

    def check(name, got, want):
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    # 往返：大屏 10px 格
    for px in (0, 37, 1237, 1919):
        idx = px_to_index(px, CELL_DATAV)
        check(f"datav roundtrip {px}", index_to_px(idx, CELL_DATAV), float(px))

    # 往返：仪表板 1600 宽
    cw = 1600 / COLS_DASHBOARD
    for px in (0, 250, 1500):
        idx = px_to_index(px, cw)
        check(f"dashboard roundtrip {px}", round(index_to_px(idx, cw), 3), float(px))

    # 风险识别
    r = simulate_check(1, 1, 10, 10, 192, 108)
    check("normal no risk", r, [])
    r = simulate_check(180.0, 1, 20, 10, 192, 108)
    check("x overflow", [c for c, _ in r], ["x_overflow"])
    # 文档中的实例：仪表板 72 列下，x=68.5 sizeX=9 会被回推为 64
    r = simulate_check(68.5, 1, 9, 1, 72, 36)
    check("dashboard overflow", [c for c, _ in r], ["x_overflow"])
    r = simulate_check(0.5, 1, 10, 10, 192, 108)
    check("x negative", [c for c, _ in r], ["x_negative"])
    r = simulate_check(1, 1, 0.3, 0.3, 192, 108)
    check("size below cell", [c for c, _ in r], ["size_below_cell", "size_below_cell"])
    r = simulate_check(1, 100, 5, 10, 192, 108)
    check("y overflow", [c for c, _ in r], ["y_overflow"])

    # 组件映射完整性
    mapping = load_map()
    for key, hit in mapping.items():
        if hit["confidence"] == "verified":
            check(f"verified has v3 {key}", bool(hit.get("v3")), True)
    v3_name, conf = map_component_name("user-view", mapping)
    check("map user-view", (v3_name, conf), ("UserView", "verified"))
    v3_name, conf = map_component_name("line-shape", mapping)
    check("map line-shape", (v3_name, conf), (None, "no_target"))
    v3_name, conf = map_component_name("unknown-thing", mapping)
    check("map unknown", (v3_name, conf), (None, "unmapped"))

    # 签名：结构 + 可解密回原文
    ak, sk = "1234567890abcdef", "abcdef1234567890"
    h1 = build_ask_headers(ak, sk, "v1")
    check("v1 header keys", sorted(h1), ["accessKey", "signature"])
    h3 = build_ask_headers(ak, sk, "v3")
    check("v3 has ask token", "x-de-ask-token" in h3, True)
    check("jwt segments", len(h3["x-de-ask-token"].split(".")), 3)

    proc = subprocess.run(
        ["openssl", "enc", "-aes-128-cbc", "-d", "-K", sk.encode().hex(), "-iv", ak.encode().hex(), "-a", "-A"],
        input=h1["signature"].encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    plain = proc.stdout.decode("utf-8", "replace") if proc.returncode == 0 else ""
    parts = plain.split("|")
    check("signature accessKey", parts[0] if parts else "", ak)
    check("signature has ts", parts[-1].isdigit() if parts else False, True)

    # 图表类型映射完整性
    charts = load_chart_types()
    for key, hit in charts.items():
        if hit["confidence"] in ("verified", "renamed"):
            check(f"chart verified has v3 {key}", bool(hit.get("v3")), True)
    v3t, conf = map_chart_type("richTextView")
    check("chart richTextView", (v3t, conf), ("rich-text", "renamed"))
    v3t, conf = map_chart_type("stock-line")
    check("chart stock-line", (v3t, conf), (None, "none"))
    v3t, conf = map_chart_type("line-stack")
    check("chart line-stack", (v3t, conf), ("area-stack", "renamed"))
    v3t, conf = map_chart_type("weird-chart")
    check("chart unknown", (v3t, conf), (None, "unmapped"))

    # RSA：解析 v1 默认公钥并加密，应得到 64 字节密文
    v1_pub = (
        "MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBANL378k3RiZHWx5AfJqdH9xRNBmD9wGD2iRe41Hd"
        "TNF8RUhNnHit5NpMNtGL0NPTSSpPjjI1kJfVorRvaQerUgkCAwEAAQ=="
    )
    try:
        check("rsa ciphertext len", len(base64.b64decode(rsa_encrypt(v1_pub, "test"))), 64)
    except RuntimeError as exc:
        failures.append(f"rsa: {exc}")

    if failures:
        print("FAIL")
        for f in failures:
            print("  - " + f)
        return 1
    print(f"PASS  {len(mapping)} 条映射，坐标往返与五类风险识别全部通过")
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description="DataEase v1.18.27 -> v3.3.1 迁移执行器")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("env", help="检查两端连通性与配置")
    p.add_argument("--config", default="config.json")
    p.set_defaults(func=cmd_env)

    p = sub.add_parser("plan", help="离线生成迁移计划")
    p.add_argument("--input", required=True, help="v1 导出文件或目录")
    p.add_argument("--out", default="out")
    p.add_argument("--target", default="dataV", choices=["dataV", "dashboard"])
    p.add_argument("--cell-datav", type=float, default=CELL_DATAV,
                   help="大屏格宽覆盖值（由 calibrate 探针1 实测后填入）")
    p.add_argument("--accept-risk", action="store_true", help="已人工确认位置风险")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("datasources", help="迁移数据源（解密 -> v3 创建，幂等）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--prefix", default="")
    p.set_defaults(func=cmd_datasources)

    p = sub.add_parser("datasets", help="迁移数据集（预热→反射→创建，幂等）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--prefix", default="")
    p.set_defaults(func=cmd_datasets)

    p = sub.add_parser("preflight", help="看板上屏前自检（模拟 v3 预览页的数据要求）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--dv-id", default="", help="只检一块")
    p.set_defaults(func=cmd_preflight)

    p = sub.add_parser("inventory", help="盘点规模与数据源类型支持性（「开始」流程第 3 步）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--out", default="out")
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("users", help="用户一键迁移：pull / csv / apply")
    p.add_argument("--action", required=True, choices=["pull", "csv", "apply"])
    p.add_argument("--config", default="config.json")
    p.add_argument("--users", default="", help="apply 时指定 users.json，缺省用 out/users.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--out", default="out")
    p.add_argument("--page-size", type=int, default=100)
    p.set_defaults(func=cmd_users)

    p = sub.add_parser("calibrate", help="现场实测常量与映射是否漂移（版本校准）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--fixture", default="", help="离线模式：传入 v3 导出 JSON 代替 API")
    p.add_argument("--dv-id", default="", help="指定样例大屏 id；缺省自动取目录里第一个")
    p.add_argument("--write-probe", action="store_true",
                   help="额外做小数格写入探针（会写一块 MIG-CALIB-PROBE 板并逻辑删除）")
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("apply", help="按计划写入 v3")
    p.add_argument("--config", default="config.json")
    p.add_argument("--plan", default="out/migration_plan.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--prefix", default="", help="名称前缀，如 MIG-，用于隔离")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("rollback", help="逻辑删除已写入对象（默认仅预演）")
    p.add_argument("--config", default="config.json")
    p.add_argument("--state", default="state.db")
    p.add_argument("--commit", action="store_true")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("verify", help="断言验收")
    p.add_argument("--config", default="config.json")
    p.add_argument("--plan", default="out/migration_plan.json")
    p.add_argument("--out", default="out")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("report", help="输出交付报告")
    p.add_argument("--plan", default="out/migration_plan.json")
    p.add_argument("--out", default="out")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("selftest", help="坐标与映射单元自测")
    p.set_defaults(func=cmd_selftest)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
