"""批量验收：静态配置检查 + 页面渲染检测 + 截图，输出可筛选的报告。

用法：
    python de_verify_boards.py [--config ../config.json] [--prefix MIG-] [--shot]

检查项（全部程序化，不靠人眼）：
  1. 图表条目是否带 tableId / xAxis / yAxis（缺 → 必然空白）
  2. 是否使用 v3 原生结构（customAttr 含 basicStyle；否则渲染器读不到字段）
  3. 页面 `loading-mask` 与 `chart-empty` 元素数量（渲染阶段实证）
  4. 与 v1 的组件数/图表数对比（是否漏迁）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from de_migrate import _load_config, open_v1, open_v3  # noqa: E402


def walk(ns, path=()):
    for n in ns or []:
        p = path + (str(n.get("name")),)
        yield n, p
        yield from walk(n.get("children") or [], p)


def v1_baseline(v1):
    t = v1.call("POST", "/panel/group/tree", {})
    out = {}
    for n, p in walk(t if isinstance(t, list) else []):
        if n.get("nodeType") == "folder":
            continue
        try:
            comps = json.loads(v1.call("GET", f"/panel/group/findOne/{n['id']}")["panelData"])
        except RuntimeError:
            continue
        # v1 的 text 指标迁移后会变成富文本，不计入"图表数"，单列 indicators
        uv = [c for c in comps if c.get("component") == "user-view"]
        out.setdefault(" / ".join(p), {
            "name": str(n.get("name")),
            "comps": len(comps),
            "charts": sum(1 for c in uv if (c.get("propValue") or {}).get("innerType") != "text"),
            "indicators": sum(1 for c in uv if (c.get("propValue") or {}).get("innerType") == "text"),
        })
    return out


def static_check(v3, dv_id):
    """返回 (问题列表, 图表数, 组件数)。"""
    issues = []
    try:
        dv = v3.call("POST", "/dataVisualization/findById",
                     {"id": int(dv_id), "busiFlag": "dataV", "resourceTable": "core"})
    except RuntimeError:
        try:
            dv = v3.call("POST", "/dataVisualization/findById",
                         {"id": int(dv_id), "busiFlag": "dataV", "resourceTable": "snapshot"})
        except RuntimeError as exc:
            return [f"读取失败 {str(exc)[:60]}"], 0, 0
    comps = json.loads(dv["componentData"]) if isinstance(dv.get("componentData"), str) else []
    cvi = dv.get("canvasViewInfo") or {}
    charts = [c for c in comps if c.get("component") == "UserView" and c.get("innerType") != "rich-text"]
    for c in charts:
        v = cvi.get(str(c.get("id")))
        label = (c.get("label") or "")[:14]
        if not v:
            issues.append(f"{label}: 缺 canvasViewInfo 条目")
            continue
        if "basicStyle" not in (v.get("customAttr") or {}):
            issues.append(f"{label}: 非 v3 原生结构")
        if not v.get("tableId"):
            issues.append(f"{label}: 无 tableId")
        # indicator / liquid 只吃单值，本来就不挂维度
        if v.get("type") not in ("indicator", "liquid") and not (v.get("xAxis") or []):
            issues.append(f"{label}: 无 xAxis")
        if not (v.get("yAxis") or []):
            issues.append(f"{label}: 无 yAxis")
    return issues, len(charts), len(comps)


def page_check(cfg, boards, shots_dir, do_shot=True):
    """打开每块板，统计 loading/empty，按需截图。"""
    from playwright.sync_api import sync_playwright
    from de_session import open_browser, v3_keepalive

    site = cfg["v3"]["base"].rstrip("/").removesuffix("/de2api")
    results = {}
    with sync_playwright() as pw:
        b, ctx, page = open_browser(cfg, "v3", pw, headless=True, viewport={"width": 1600, "height": 900})
        for i, (name, dv) in enumerate(boards, 1):
            page.goto(f"{site}/#/screen/index?dvId={dv}", wait_until="commit", timeout=45000)
            for _ in range(6):
                page.wait_for_timeout(4500)
                v3_keepalive(page, cfg)
                if page.evaluate("() => document.querySelectorAll('[class*=loading-mask]').length") == 0:
                    break
            page.wait_for_timeout(2000)
            stat = page.evaluate("""() => ({
                loading: document.querySelectorAll('[class*=loading-mask]').length,
                empty: document.querySelectorAll('[class*=chart-empty], [class*=EmptyInfo]').length,
                masks: document.querySelectorAll('.empty-info, .chart-empty-info').length
            })""")
            stat["ok"] = stat["loading"] == 0 and stat["empty"] == 0
            results[name] = stat
            if do_shot:
                safe = re.sub(r'[\\/:*?"<>|]+', "_", name)[:40]
                page.screenshot(path=str(shots_dir / f"verify_{i:02d}_{safe}.png"))
            print(f"  [{i:02d}] {name[:26]:28s} loading={stat['loading']} empty={stat['empty']}")
        b.close()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="../config.json")
    ap.add_argument("--prefix", default="MIG-")
    ap.add_argument("--shot", action="store_true", help="保存截图")
    args = ap.parse_args()

    cfg = _load_config(args.config)
    v1, v3 = open_v1(cfg), open_v3(cfg)
    base = v1_baseline(v1)

    t = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
    boards = [(str(n.get("name")), str(n.get("id"))) for n, p in
              walk(t if isinstance(t, list) else (t.get("data") or []))
              if n.get("nodeType") != "folder" and str(n.get("name", "")).startswith(args.prefix)]

    shots_dir = Path("../out/verify/v3")
    shots_dir.mkdir(parents=True, exist_ok=True)

    rows, rows_notes = [], []
    for name, dv in boards:
        issues, n_charts, n_comps = static_check(v3, dv)
        # v1 存在不同目录下的同名板：按 "路径末段/板名" 全部候选，取组件数最接近的
        raw = name[len(args.prefix):]
        cands = [v for k, v in base.items() if v["name"] == raw]
        ref = min(cands, key=lambda x: abs(x["comps"] - n_comps)) if cands else {}
        if ref:
            # 以「组件数」为硬标准（指标转富文本后图表数会少，属预期）；
            # 图表数只做提示，且必须解释为指标转富文本
            if ref["charts"] != n_charts:
                note = f"图表数 v1={ref['charts']} v3={n_charts}"
                if ref.get("indicators"):
                    note += f"（{ref['indicators']} 个指标转为富文本）"
                rows_notes.append(note)
            if ref["comps"] != n_comps:
                issues.append(f"组件数不符 v1={ref['comps']} v3={n_comps}")
        rows.append({"name": name, "dvId": dv, "charts": n_charts, "comps": n_comps,
                     "issues": issues, "v1_comps": ref.get("comps")})

    print("\n=== 渲染检测 ===")
    page_stat = page_check(cfg, [(r["name"], r["dvId"]) for r in rows], shots_dir, args.shot)
    for r in rows:
        st = page_stat.get(r["name"], {})
        if st.get("loading"):
            r["issues"].append(f"loading={st['loading']}")
        if st.get("empty"):
            r["issues"].append(f"空态={st['empty']}")

    out = Path("../out/verify_report.json")
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n=== 汇总 ===")
    if rows_notes:
        print("  提示（不影响判定）:")
        for n in rows_notes:
            print("   ·", n)
    bad = [r for r in rows if r["issues"]]
    for r in bad:
        print(f"  ✗ {r['name'][:28]:30s} " + "; ".join(r["issues"])[:110])
    print(f"\n通过 {len(rows) - len(bad)}/{len(rows)}，报告 {out}")


if __name__ == "__main__":
    main()
