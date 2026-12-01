"""v1 板 → v3 大屏（完整版配方实现）：组件 + 图片(data URI) + 图表数据绑定 + 发布。

CLI：
    python scripts/de_board.py --board "<v1看板名>" --folder <v3目录id> [--name MIG-xxx]
模板：优先读 ../out/template/field_templates.json（用界面建的板缓存的三套字段模板）。

思路（实测可行）：
  1. 用界面建的板做「字段模板」（样式 39 键 / 组件 37 字段 / 图表条目 65 字段）
  2. 用 v1 的真实数据覆盖坐标、文本、图片 URL
  3. 图表按 v1 tableId → 表名 → v3 数据集 → allFields 绑定 xAxis(维度)/yAxis(度量)
  4. 紧凑 JSON + 雪花 id + canvasViewInfo 键对齐 → saveCanvas → 发布
"""
from __future__ import annotations

import argparse
import base64
import io
import re
import copy
import json
import sys
import time
from pathlib import Path

from PIL import Image


from de_chart_map import INNER_MAP, build_view  # noqa: E402
from de_migrate import _load_config, load_map, map_component_name, open_v1, open_v3  # noqa: E402

TEMPLATE_BOARD = 1323761989935304704  # 界面建的 MIG-纯手动验证，用作字段模板


def walk(ns):
    for n in ns or []:
        yield n
        yield from walk(n.get("children") or [])



def _shrink_data_uri(uri, max_w=1602, quality=82, floor_kb=60):
    """压缩 base64 图片：v1 的背景图常是 1900px RGBA、base64 上 1MB，v3 每次渲染都要解码 → 浏览器卡死。
    实测 823KB → 16KB（缩到画布尺寸 + JPEG 82），视觉几乎无差。"""
    try:
        if not isinstance(uri, str) or not uri.startswith("data:image") or "," not in uri:
            return uri
        head, b64 = uri.split(",", 1)
        raw = base64.b64decode(b64)
        if len(raw) < floor_kb * 1024:
            return uri
        im = Image.open(io.BytesIO(raw))
        if im.mode in ("RGBA", "P", "L", "LA"):
            im = im.convert("RGB")
        w, h = im.size
        if w > max_w:
            im = im.resize((max_w, max(1, round(h * max_w / w))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=quality, optimize=True)
        out = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        if len(out) >= len(uri):
            return uri
        return out
    except Exception:
        return uri


def build(cfg, board_name, folder_id, name=None, pic_map_path=None, board_id=None, scene_id=None):
    v1, v3 = open_v1(cfg), open_v3(cfg)

    tmpl_path = Path("../out/template/field_templates.json")
    if tmpl_path.exists():
        t = json.loads(tmpl_path.read_text(encoding="utf-8"))
        style_tmpl, comp_tmpl, view_tmpl = t["canvasStyleData"], t["component"], t["view"]
        print("  使用本地模板缓存（字段模板法）")
    else:
        good = v3.call("POST", "/dataVisualization/findById",
                       {"id": TEMPLATE_BOARD, "busiFlag": "dataV", "resourceTable": "core"})
        style_tmpl = json.loads(good["canvasStyleData"])
        comp_tmpl = json.loads(good["componentData"])[0]
        cvi = good.get("canvasViewInfo") or {}
        view_tmpl = copy.deepcopy(list(cvi.values())[0]) if cvi else {}

    tree = v1.call("POST", "/panel/group/tree", {})
    if board_id:
        pid = str(board_id)          # 同名板必须按 id 定位（v1 存在 4+4 块同名看板）
    else:
        hit = [n for n in walk(tree if isinstance(tree, list) else [])
               if n.get("name") == board_name and n.get("nodeType") != "folder"]
        if not hit:
            raise RuntimeError(f"v1 找不到看板：{board_name}")
        pid = hit[0]["id"]
    panel = v1.call("GET", f"/panel/group/findOne/{pid}")
    comps_in = json.loads(panel["panelData"])
    v1style = json.loads(panel["panelStyle"])

    # v3 原生图表模板（含 basicStyle/misc 等 v3 专有结构）——v1 的 customAttr/customStyle 结构不兼容
    view_samples = {}
    vs_path = Path("../out/template/view_samples.json")
    if vs_path.exists():
        raw = json.loads(vs_path.read_text(encoding="utf-8"))
        view_samples = {k: v["view"] for k, v in raw.items()
                        if "basicStyle" in ((v.get("view") or {}).get("customAttr") or {})}
        print(f"  可用 v3 原生模板: {sorted(view_samples.keys())}")

    pic_map = {}
    if pic_map_path and Path(pic_map_path).exists():
        pic_map = json.loads(Path(pic_map_path).read_text(encoding="utf-8"))

    # v3 数据集索引：名称 -> id，并按需缓存 allFields
    t3 = v3.call("POST", "/datasetTree/tree", {"busiFlag": "dataset"})
    ds_index = {str(n.get("name")): n.get("id")
                for n in walk(t3 if isinstance(t3, list) else []) if n.get("leaf")}
    ds_fields_cache: dict[str, list] = {}

    def fields_of(ds_name):
        if ds_name in ds_fields_cache:
            return ds_fields_cache[ds_name]
        ds_id = ds_index.get(ds_name)
        if not ds_id:
            ds_fields_cache[ds_name] = []
            return []
        g = v3.call("POST", f"/datasetTree/get/{ds_id}")
        flds = g.get("allFields") or []
        for i, f in enumerate(flds):
            # 关键：真实图表字段必须带 datasetGroupId=数据集id，前端据此判定字段有效并发起查询
            f["datasetGroupId"] = str(ds_id)
            f["checked"] = True
            f["extField"] = f.get("extField") or 0
            f["columnIndex"] = f.get("columnIndex") or i
            if not f.get("datasetTableId"):
                f["datasetTableId"] = str(ds_id)
        ds_fields_cache[ds_name] = flds
        return flds

    base = int(time.time() * 1000) * 1000
    out_comps, charts, binds, overlays = [], {}, [], []
    pending_ind = []          # 指标待回填：建板拿到 dvId 后再取数（sceneId 必须是有效板）

    for seq, c in enumerate(comps_in, start=1):
        cid = base + seq
        st = c.get("style") or {}
        raw = (c.get("component") or "").strip()
        n = copy.deepcopy(comp_tmpl)
        n.update({
            "id": str(cid), "x": c.get("x"), "y": c.get("y"),
            "sizeX": c.get("sizex"), "sizeY": c.get("sizey"),
            "label": c.get("label") or raw,
            "state": "ready",
            "style": {"left": round(float(st.get("left") or 0), 2),
                      "top": round(float(st.get("top") or 0), 2),
                      "width": round(float(st.get("width") or 0), 2),
                      "height": round(float(st.get("height") or 0), 2)},
        })
        pv = c.get("propValue")

        if raw in ("v-text", "de-rich-text"):
            n["component"] = "UserView"
            n["innerType"] = "rich-text"
            n["render"] = "custom"
            html = pv if isinstance(pv, str) else ""
            # 只注入"有意义的非空值"：v1 的 lineHeight 常为空字符串，
            # 注入 `line-height:`（空值）会让行高塌陷，文字上半被裁——这是"标题显示不全"的根因。
            def clean(key, unit=""):
                v = st.get(key)
                if v is None:
                    return None
                v = str(v).strip()
                if not v or v.lower() in ("auto", "normal", "null", "none"):
                    return None
                return v + unit if unit else v

            css = []
            if clean("fontSize"):
                css.append("font-size:" + clean("fontSize", "px"))
            if clean("color"):
                css.append("color:" + clean("color"))
            if clean("fontWeight"):
                css.append("font-weight:" + clean("fontWeight"))
            if clean("textAlign"):
                css.append("text-align:" + clean("textAlign"))
            if clean("lineHeight"):
                css.append("line-height:" + clean("lineHeight", "px"))
            if html and "<" not in html:
                html = "<p>" + html + "</p>"      # 纯文本包成 HTML，避免富文本不渲染
            if css and html:
                style = ";".join(css)
                if "<p" in html:
                    html = html.replace("<p>", f'<p style="{style}">').replace("<p ", f'<p style="{style}" ')
                else:
                    html = '<p style="' + style + '">' + html + "</p>"
            # 字体度量差异：v3 与 v1 的行高计算不同，容器高度留 20% 余量并向上补 10%
            # v3 的富文本容器会裁切超出高度的内容（v1 允许溢出），而 v1 的高度常只够一行。
            # 对策：容器高度给足（原高 3 倍且不少于 60px），top 不动，向下扩展；容器透明不影响观感。
            # 容器自适应：v1 的宽高常只够"一行刚好"，v3 字宽/行高略有差异就会被裁。
            # 高度 1.6x（不低于 +6）；宽度按可见字数估算，不足则补到 1.25x（上限 1.6x，避免压住相邻卡片）
            orig_h = float(n["style"]["height"])
            orig_w = float(n["style"]["width"])
            n["style"]["height"] = round(max(orig_h * 1.6, orig_h + 6), 2)
            _txt = re.sub(r"<[^>]+>", "", html or "")
            _fs = st.get("fontSize") or 12
            try:
                _fs = float(_fs)
            except (TypeError, ValueError):
                _fs = 12.0
            _need = sum(1.0 if ord(ch) > 127 else 0.55 for ch in _txt) * _fs
            if _need > orig_w:
                n["style"]["width"] = round(min(max(orig_w * 1.25, _need * 0.92), orig_w * 1.6), 2)
            n["propValue"] = {"textValue": html, "urlList": []}
            _plain = re.sub(r"<[^>]+>", "", html or "").strip()
            if _plain:
                n["label"] = _plain[:10]
            v = copy.deepcopy(view_tmpl)
            v.update({"id": cid, "title": n["label"], "type": "rich-text", "render": "custom",
                      "dataFrom": "dataset", "chartType": "private"})
            charts[str(cid)] = v

        elif raw == "user-view":
            # 类型以 /chart/view/get 的 type 为准（部分板 propValue 无 innerType）
            inner = (pv or {}).get("innerType")
            cfgv = {}
            try:
                cfgv = v1.call("POST", f"/chart/view/get/{(pv or {}).get('viewId')}/{pid}",
                               {"id": (pv or {}).get("id"), "sceneId": pid}) or {}
            except RuntimeError:
                pass
            inner = inner or cfgv.get("type")
            v3_type = INNER_MAP.get(inner or "", "bar")

            base_v = view_samples.get("bar") or view_tmpl
            # 确定性映射：v1 的配色/字号/标签/坐标轴 → v3 统一超集结构
            v = build_view(base_v, v3_type, cfgv)
            v["id"] = cid
            v["title"] = ""
            n["component"] = "UserView"
            n["innerType"] = v3_type
            # v3 的 indicator 属 CUSTOM 类，render 必须是 "custom"（写 antv 查不到渲染器）
            # 但实测部分环境 indicator 取数返回 0 行、不出图，故仍转富文本渲染数值
            if v3_type in ("indicator", "liquid"):
                n["innerType"] = "rich-text"
                n["render"] = "custom"
            else:
                n["render"] = v.get("render") or "antv"
            v["render"] = n["render"]
            n["propValue"] = {"textValue": "", "urlList": [], "innerType": n["innerType"], "render": n["render"]}
            # 数据绑定
            try:
                t1 = cfgv.get("tableId")
                if t1:
                    tinfo = v1.call("POST", f"/dataset/table/get/{t1}")
                    tname = (tinfo or {}).get("name")
                    ds_name = f"MIG-{tname}"
                    flds = fields_of(ds_name)
                    if flds:
                        fmap = {f.get("name"): f for f in flds}
                        # 用 v1 图表「实际使用」的字段绑定（getData 的 sourceFields），
                        # 而不是"第一个维度/度量"——后者会把 dataease_uuid 之类的系统字段绑上去
                        use_d, use_q = [], []
                        try:
                            gd = v1.call("POST", f"/chart/view/getData/{(pv or {}).get('viewId')}/{pid}",
                                         {"id": (pv or {}).get("id"), "sceneId": pid})
                            sf = ((gd.get("data") or {}).get("sourceFields")) or []
                            use_d = [f.get("name") for f in sf
                                     if f.get("groupType") == "d" and f.get("name") in fmap
                                     and f.get("name") != "dataease_uuid"]
                            use_q = [f.get("name") for f in sf
                                     if f.get("groupType") == "q" and f.get("name") in fmap]
                        except RuntimeError:
                            pass
                        dims = [fmap[k] for k in use_d] or [f for f in flds if f.get("groupType") == "d"]
                        meas = [fmap[k] for k in use_q] or [f for f in flds if f.get("groupType") == "q"]
                        v["tableId"] = ds_index.get(ds_name)
                        v["viewFields"] = flds
                        if v3_type in ("indicator", "liquid"):
                            v["xAxis"] = []
                            # v1 三个指标的 sourceFields 完全相同、yAxis 又是 null，
                            # 只能按标题关键词挑字段（疆外→external / 疆内→internal / 总→total / gdp→gdp）
                            _title = (cfgv.get("title") or "")
                            # 排除 id / num 这类非指标字段，避免指标卡显示成 1
                            _cands = [f for f in flds if f.get("groupType") == "q"
                                      and str(f.get("name", "")).lower() not in ("id", "num")]
                            _pick = None
                            for kw, pat in (("疆外", "external"), ("疆内", "internal"),
                                            ("总", "total"), ("GDP", "2021gdp"), ("GDP", "gdp"),
                                            ("gdp", "gdp")):
                                if kw in _title:
                                    _pick = next((f for f in _cands if pat in str(f.get("name", "")).lower()), None)
                                    if _pick:
                                        break
                            v["yAxis"] = [_pick] if _pick else (meas[:1] or flds[:1])
                        else:
                            v["xAxis"] = dims[:1] or flds[:1]
                            v["yAxis"] = meas[:1]
                        if v3_type in ("indicator", "liquid"):
                            # 指标卡只吃单值：viewFields 只保留度量，否则前端按维度分组返回 0 行
                            v["viewFields"] = v["yAxis"]
                        binds.append((n["label"], ds_name, len(flds),
                                      [f.get("name") for f in v["xAxis"]],
                                      [f.get("name") for f in v["yAxis"]]))
            except RuntimeError as exc:
                binds.append((n["label"], f"绑定失败 {str(exc)[:40]}", 0, [], []))

            if v3_type in ("indicator", "liquid"):

                val = None
                try:
                    body = dict(v)
                    body["sceneId"] = str(scene_id or "")
                    body["type"] = "indicator"
                    body["xAxis"] = []
                    body["viewFields"] = flds      # 取数要用全量字段（只留度量会返回 0 行）
                    r = v3.call("POST", "/chartData/getData", body)
                    rows = ((r or {}).get("data") or {}).get("data") or []
                    if rows:
                        val = rows[0].get("value")
                except RuntimeError:
                    pass
                _cs1 = cfgv.get("customStyle")
                if isinstance(_cs1, str):
                    try:
                        _cs1 = json.loads(_cs1)
                    except ValueError:
                        _cs1 = {}
                tx = (_cs1 or {}).get("text") or {}
                color = tx.get("color") or "#FFFFFF"
                title_txt = cfgv.get("title") or n["label"]
                val_txt = f"{val:g}" if isinstance(val, (int, float)) else (str(val) if val is not None else "—")
                # 与 v1 指标卡布局对齐：数字居中偏上、名称在数字下方居中
                # 富文本只认 <p>，div 会被过滤（实测 div 版本完全不出文字）
                n["propValue"]["textValue"] = (
                    f'<p style="text-align:center;color:{color};font-size:32px;font-weight:600;margin:10px 0 0;line-height:1">{val_txt}</p>'
                    f'<p style="text-align:center;color:{color};font-size:13px;margin:2px 0 0">{title_txt}</p>')
                n["label"] = str(title_txt)[:40]
                pending_ind.append({"cid": cid, "body": dict(v), "flds": flds,
                                    "title": title_txt, "color": color})
                binds.append((title_txt, "指标→富文本", 1, [], [val_txt]))
                _v = {"id": cid, "title": title_txt, "type": "rich-text", "render": "custom"}
                charts[str(cid)] = _v
                out_comps.append(n)      # 必须显式加入（continue 会跳过循环末尾的统一 append）
                continue

            charts[str(cid)] = v

        elif raw == "Picture":
            n["component"] = "Picture"
            # 关键：v3 的 /static-resource 需要鉴权（401），前端加载不到；直接用 data URI 内嵌
            n["propValue"] = {"url": _shrink_data_uri(pv if isinstance(pv, str) else "")}
            # v3 的 Picture 只认 original / equiratio 两个枚举；v1 的 "adaptation" 在 v3 落默认分支，
            # 外层高度为 0 时会渲染成 0 高（图片"加载成功但看不见"）。用 equiratio 保持等比填充。
            n["style"]["adaptation"] = "equiratio"
            n.pop("innerType", None)
            # 图片同样必须有 canvasViewInfo 条目，否则不渲染（v1 里数字/图标大量用 Picture）
            _pv = copy.deepcopy(view_tmpl)
            _pv.update({"id": cid, "title": "", "type": "picture", "render": "custom",
                        "tableId": None, "xAxis": [], "yAxis": [], "viewFields": []})
            charts[str(cid)] = _pv

        else:
            v3n, _conf = map_component_name(raw, load_map())
            if not v3n:
                continue
            n["component"] = v3n
            n["propValue"] = pv if isinstance(pv, str) else {}

        out_comps.append(n)

    out_comps.extend(overlays)   # 指标置顶

    # 精简 canvasViewInfo：删重复的大小写字段，避免体积翻倍（v3 只认 xAxis/yAxis）
    for _k, _v in charts.items():
        if not isinstance(_v, dict):
            continue
        for _dup in ("xaxis", "yaxis", "xaxisExt", "yaxisExt"):
            _v.pop(_dup, None)
        if _v.get("type") in ("rich-text", "picture"):
            for _big in ("customAttr", "customStyle", "customAttrMobile", "customStyleMobile",
                         "senior", "viewFields", "xAxis", "yAxis", "xAxisExt", "yAxisExt", "sceneId"):
                _v.pop(_big, None)

    canvas = dict(style_tmpl)
    canvas["width"] = float(v1style.get("width") or 1600)
    canvas["height"] = float(v1style.get("height") or 900)
    panel_style = v1style.get("panel") or {}
    bg = panel_style.get("color") or "#F0F5FB"
    canvas["backgroundColor"] = bg
    canvas["background"] = bg
    # 背景图：v1 是 backgroundType=image + imageUrl(base64 字符串)；只取 panel.color 会把背景图丢掉
    bg_img = panel_style.get("imageUrl")
    if str(panel_style.get("backgroundType")) == "image" and isinstance(bg_img, str) and bg_img.startswith("data:"):
        canvas["backgroundType"] = "image"
        canvas["backgroundImageEnable"] = True
        canvas["background"] = _shrink_data_uri(bg_img)
    canvas["themeId"] = "10001"          # 亮色主题
    canvas["color"] = "#000000"
    # 注意：backgroundType 已在上面按 v1 设过（image/color），这里不能再无条件覆盖，
    # 否则背景图会被改回 color 而丢失
    canvas.setdefault("backgroundType", "color")
    canvas["backgroundColorSelect"] = True

    # orgId 必须是「组织 id」（如 1720255172903497728），不是树节点 id；
    # 传错会导致 orgId=None → 编辑器报"无权访问当前资源"、无法编辑
    ORG_ID = _org_id(v3) if "_org_id" in globals() else 1720255172903497728
    base_name = name or f"MIG-{board_name}"
    payload = {
        "name": base_name,
        "pid": int(folder_id), "type": "dataV", "orgId": ORG_ID,
        "componentData": json.dumps(out_comps, ensure_ascii=False, separators=(",", ":")),
        "canvasStyleData": json.dumps(canvas, ensure_ascii=False, separators=(",", ":")),
        "canvasViewInfo": charts, "resourceTable": "core",
    }
    # 幂等：同目录同名旧板先逻辑删除（按「父节点 id」匹配，树节点本身不带 pid 字段）
    def _walk_parent(ns, parent=None):
        for n in ns or []:
            yield n, parent
            yield from _walk_parent(n.get("children") or [], n.get("id"))

    try:
        tree_now = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
        nodes_now = tree_now if isinstance(tree_now, list) else (tree_now.get("data") or [])
        for n, parent in _walk_parent(nodes_now):
            if (n.get("name") == payload["name"] and n.get("nodeType") != "folder"
                    and str(parent) == str(payload["pid"])):
                v3.call("POST", "/dataVisualization/deleteLogic",
                        {"id": int(n["id"]), "busiFlag": "dataV", "rootOrgNode": False})
                print(f"  [清理] 同目录旧板 {payload['name']} id={n['id']}")
    except RuntimeError:
        pass
    # 重名处理：deleteLogic 是逻辑删除，名称仍被占用（同一环境反复建板必踩）
    for attempt in range(1, 6):
        try:
            dv = v3.call("POST", "/dataVisualization/saveCanvas", payload)
            break
        except RuntimeError as exc:
            if "资源名称已存在" not in str(exc) or attempt == 5:
                raise
            payload["name"] = f"{base_name}_{attempt + 1}"
            print(f"  名称冲突，改用 {payload['name']}")
    else:
        raise RuntimeError("重名重试 5 次仍失败")
    v3.call("POST", "/dataVisualization/updatePublishStatus",
            {"id": dv, "name": payload["name"], "mobileLayout": False, "status": 1,
             "activeViewIds": [int(k) for k in charts], "type": "dataV"})
    # 指标回填：建板后才能拿到有效 sceneId（用旧板/别的板 id 取数会返回 0 行）

    if pending_ind:
        changed = False
        for item in pending_ind:
            try:
                body = dict(item["body"])
                body["sceneId"] = str(dv)
                body["type"] = "indicator"
                body["xAxis"] = []
                body["viewFields"] = item["flds"]
                r = v3.call("POST", "/chartData/getData", body)
                rows = ((r or {}).get("data") or {}).get("data") or []

                if not rows:
                    continue
                val = rows[0].get("value")
                val_txt = f"{val:g}" if isinstance(val, (int, float)) else str(val)
                for c in out_comps:
                    if str(c.get("id")) == str(item["cid"]):
                        c["propValue"]["textValue"] = (
                            f'<p style="text-align:center;color:{item["color"]};font-size:32px;font-weight:600;margin:10px 0 0;line-height:1">{val_txt}</p>'
                            f'<p style="text-align:center;color:{item["color"]};font-size:13px;margin:2px 0 0">{item["title"]}</p>')
                        changed = True
                        break
            except RuntimeError as exc:
                pass
                continue
        if changed:
            try:
                v3.call("POST", "/dataVisualization/updateCanvas", {
                    "dvId": int(dv),
                    "componentData": json.dumps(out_comps, ensure_ascii=False, separators=(",", ":")),
                    "canvasViewInfo": charts,
                    "canvasStyleData": json.dumps(canvas, ensure_ascii=False, separators=(",", ":")),
                })
                print(f"  指标回填完成（{len(pending_ind)} 个）")
            except RuntimeError as exc:
                print(f"  指标回填失败 {str(exc)[:60]}")

    return dv, out_comps, charts, binds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="")
    ap.add_argument("--board-id", default="")
    ap.add_argument("--folder", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--pics", default="../out/assets/pic_map.json")
    ap.add_argument("--config", default="config.json")
    args = ap.parse_args()
    cfg = _load_config(args.config)
    if not args.board and not args.board_id:
        raise SystemExit("需要 --board 或 --board-id")
    dv, comps, charts, binds = build(cfg, args.board, args.folder, args.name or None, args.pics,
                                     board_id=args.board_id or None)
    print(f"[ok] dvId={dv} 组件={len(comps)} 图表条目={len(charts)}")
    for b in binds:
        print(f"  绑定 {b[0][:20]:22s} -> {b[1][:34]:36s} 字段{b[2]} x={b[3]} y={b[4]}")


if __name__ == "__main__":
    main()
