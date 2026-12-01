import json, collections
from de_migrate import _load_config, open_v3
cfg = _load_config("../config.json")
v3 = open_v3(cfg)
def walk(ns):
    for n in ns or []:
        yield n; yield from walk(n.get("children") or [])
t = v3.call("POST", "/dataVisualization/tree", {"busiFlag": "dataV"})
boards = [(n.get("name"), n.get("id")) for n in walk(t if isinstance(t, list) else (t.get("data") or [])) if not n.get("children") and n.get("id")]
TEXT_INNER = {"rich-text", "text", "rich_text", "richtext"}
for nm, dv in boards:
    d = v3.call("POST", "/dataVisualization/findById", {"id": dv, "busiFlag": "dataV", "resourceTable": "core"})
    comps = json.loads(d.get("componentData") or "[]")
    changed = 0
    for c in comps:
        inner = (c.get("innerType") or "").strip().lower()
        if inner in TEXT_INNER and c.get("component") != "VText":
            c["component"] = "VText"
            changed += 1
    if not changed:
        print(f"{str(nm)[:26]:28s} 无需改"); continue
    body = {
        "id": dv, "name": nm, "pid": d.get("pid"), "type": d.get("type"),
        "canvasStyleData": d.get("canvasStyleData"),
        "canvasViewInfo": json.dumps(d.get("canvasViewInfo") or {}, ensure_ascii=False),
        "componentData": json.dumps(comps, ensure_ascii=False),
        "busiFlag": "dataV", "orgId": d.get("orgId"), "watermarkOpen": False,
    }
    try:
        v3.call("POST", "/dataVisualization/saveCanvas", body)
        print(f"{str(nm)[:26]:28s} 改 {changed} 个 -> VText  [已保存]")
    except RuntimeError as e:
        print(f"{str(nm)[:26]:28s} 改 {changed} 个 -> 保存失败 {str(e)[:50]}")
