"""批量迁移 v1 全部看板 → v3 数据大屏（按 v1 目录树归位）。

策略：
  - 按 v1 panel id 精确定位（v1 存在 4+4 块同名看板，不能用名称）
  - 目录按 v1 路径逐级匹配 v3 目录树；缺失则自动创建
  - 每块建完立即记录 dvId，最后统一输出对账表
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from de_board import build  # noqa: E402
from de_migrate import _load_config, open_v3  # noqa: E402


def walk(ns, path=()):
    for n in ns or []:
        p = path + (str(n.get("name")),)
        yield n, p
        yield from walk(n.get("children") or [], p)


def v3_dirs(v3):
    t = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
    nodes = t if isinstance(t, list) else (t.get("data") or [])
    out = {}
    for n, p in walk(nodes):
        if not n.get("id"):
            continue
        # 去掉根节点名（默认组织），与 ensure_dir 的 walked 口径对齐
        key = " / ".join(p[1:]) if len(p) > 1 else " / ".join(p)
        out[key] = n.get("id")
    return out


def ensure_dir(v3, dirs, path_parts, org_id=2):
    """按路径确保 v3 目录存在，返回末级 id。"""
    parent = org_id
    walked = []
    for part in path_parts:
        walked.append(part)
        key = " / ".join(walked)
        if key in dirs and dirs[key]:
            parent = dirs[key]
            continue
        try:
            r = v3.call("POST", "/dataVisualization/saveCanvas",
                        {"name": part, "pid": parent, "nodeType": "folder", "type": "dataV",
                         "orgId": org_id, "componentData": "[]", "canvasStyleData": "{}"})
            nid = r if not isinstance(r, dict) else r.get("id")
        except RuntimeError as exc:
            if "资源名称已存在" not in str(exc):
                raise
            # 已存在：重读树按名称取 id（逻辑删除的记录不进树，故只查得存活的）
            fresh = v3_dirs(v3)
            nid = fresh.get(key)
            if not nid:
                # 名称被"已逻辑删除"的记录占用，用带序号的名字另建
                r = v3.call("POST", "/dataVisualization/saveCanvas",
                            {"name": f"{part}_{len(walked) + 1}MIG", "pid": parent, "nodeType": "folder",
                             "type": "dataV", "orgId": org_id, "componentData": "[]", "canvasStyleData": "{}"})
                nid = r if not isinstance(r, dict) else r.get("id")
        dirs[key] = nid
        parent = nid
    return parent


def main():
    cfg = _load_config("../config.json")
    v1 = __import__("de_migrate").open_v1(cfg)
    v3 = open_v3(cfg)

    tree = v1.call("POST", "/panel/group/tree", {})
    boards = [(n, p) for n, p in walk(tree if isinstance(tree, list) else [])
              if n.get("nodeType") != "folder"]
    print(f"v1 看板 {len(boards)} 块\n")

    # indicator 取数需要 v3 场景 id（不是 v1 panel id！用 v1 的 id 会返回空数据）
    t3_boot = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
    SCENE_ID = next((str(n.get("id")) for n, _p in walk(t3_boot if isinstance(t3_boot, list) else (t3_boot.get("data") or []))
                     if n.get("nodeType") != "folder" and n.get("id")), None)
    print(f"  取数上下文 sceneId={SCENE_ID}")
    dirs = v3_dirs(v3)
    results = []
    for n, p in boards:
        name = str(n.get("name"))
        v1_id = n.get("id")
        folder_path = list(p[:-1])          # 去掉末级看板名
        if folder_path and folder_path[0] == "默认组织":
            folder_path = folder_path[1:]
        try:
            folder_id = ensure_dir(v3, dirs, folder_path) if folder_path else 2
            dv, comps, charts, binds = build(cfg, name, folder_id,
                                             name=f"MIG-{name}", pic_map_path=None,
                                             board_id=v1_id, scene_id=SCENE_ID)
            results.append({"v1": name, "path": " / ".join(p), "dvId": dv,
                            "comps": len(comps), "charts": len(charts),
                            "binds": len(binds), "ok": True})
            print(f"[ok] {name[:22]:24s} 组件{len(comps):3d} 图表{len(charts):3d} -> dvId={dv}")
        except Exception as exc:  # noqa: BLE001
            results.append({"v1": name, "path": " / ".join(p), "ok": False, "err": str(exc)[:160]})
            print(f"[fail] {name[:22]:24s} {str(exc)[:110]}")

    Path("../out/batch_result.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in results if r["ok"])
    print(f"\n完成 {ok}/{len(results)}，明细 out/batch_result.json")


if __name__ == "__main__":
    main()
