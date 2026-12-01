"""像素级空白检测：按组件坐标裁剪截图，逐图判断"有没有画出东西"。

为什么需要它：
  `loading-mask=0` 只说明加载结束，不代表画出内容；v3 的图表在数据为空时
  会在 `drawChart` 里直接 return（源码：`if (!chart?.data?.data?.length) return`），
  页面不报错、loading 也归零，肉眼不看才发现是"空白"。必须做像素判定。

判定方法：
  对每个图表组件在截图中的区域，计算像素"颜色种类数"与"非背景像素占比"。
  纯空白区域的像素几乎全是同一种颜色（方差极小）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

# 判定阈值（实测标定）
MIN_UNIQUE_COLORS = 12      # 少于这么多种颜色 → 基本是纯色块
MIN_INK_RATIO = 0.012       # 非主色像素占比低于 1.2% → 视为空白


def region_is_blank(img: Image.Image, box, pad: int = 2) -> tuple[bool, float, int]:
    """返回 (是否空白, 非主色像素占比, 颜色种类数)。"""
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    x1, y1 = max(x1 + pad, 0), max(y1 + pad, 0)
    x2, y2 = min(x2 - pad, img.width), min(y2 - pad, img.height)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return True, 0.0, 0
    crop = img.crop((x1, y1, x2, y2)).convert("RGB")
    # 缩小采样，加速
    crop.thumbnail((160, 160))
    px = list(crop.getdata())
    total = len(px)
    if not total:
        return True, 0.0, 0
    from collections import Counter
    cnt = Counter(px)
    (main_color, main_n), = cnt.most_common(1)
    ink_ratio = 1 - main_n / total
    blank = (len(cnt) < MIN_UNIQUE_COLORS) or (ink_ratio < MIN_INK_RATIO)
    return blank, round(ink_ratio, 4), len(cnt)


def chart_boxes(v3, board_id, canvas_w, canvas_h, screen_w, screen_h, offset_x, offset_y):
    """从 canvasViewInfo/componentData 取每个图表的屏幕坐标框。"""
    dv = v3.call("POST", "/dataVisualization/findById",
                 {"id": int(board_id), "busiFlag": "dataV", "resourceTable": "core"})
    comps = json.loads(dv["componentData"])
    cvi = dv.get("canvasViewInfo") or {}
    sx = screen_w / canvas_w
    sy = screen_h / canvas_h
    out = []
    for c in comps:
        st = c.get("style") or {}
        left, top = float(st.get("left") or 0), float(st.get("top") or 0)
        w, h = float(st.get("width") or 0), float(st.get("height") or 0)
        if w < 20 or h < 20:
            continue
        kind = c.get("component")
        inner = c.get("innerType") or ""
        if kind != "UserView" or inner == "rich-text":
            continue
        out.append({
            "label": (c.get("label") or "")[:18],
            "type": inner,
            "box": (offset_x + left * sx, offset_y + top * sy,
                    offset_x + (left + w) * sx, offset_y + (top + h) * sy),
        })
    return out


def check_board(page, v3, board_id, shot_path, canvas=(1600, 900)):
    """截图 + 逐图判定。返回 [{label,type,blank,ink,colors}]。"""
    page.screenshot(path=str(shot_path))
    img = Image.open(shot_path)
    # 画布在页面中的实际位置：用 canvas 元素定位（若找不到则用常见偏移）
    # 画布容器是 .dv-preview（不是图表自己的 canvas，之前取错导致坐标全偏、全部误判空白）
    origin = page.evaluate("""() => {
        const el = document.querySelector('.dv-preview') || document.querySelector('[class*=canvas-main]');
        if (el) { const q = el.getBoundingClientRect(); return {x:q.x, y:q.y, w:q.width, h:q.height}; }
        return null;
    }""")
    if origin and origin["w"] > 200:
        ox, oy, cw, ch = origin["x"], origin["y"], origin["w"], origin["h"]
    else:
        ox, oy, cw, ch = 0, 0, img.width, img.height
    boxes = chart_boxes(v3, board_id, canvas[0], canvas[1], cw, ch, ox, oy)
    res = []
    for b in boxes:
        blank, ink, colors = region_is_blank(img, b["box"])
        res.append({"label": b["label"], "type": b["type"], "blank": blank,
                    "ink": ink, "colors": colors})
    return res
