# 17 · 应用导出 → DET2 → 建板 → 绑定（主路径）

> 本 skill **默认主路径**。CDP 逐点拖拽仅作验收补拍，不作建板手段。  
> 源码：**skill 不打包**；用户按需放到工作区参考资料（`SOURCE-TREES.md`）。排障：skill → v1 `/deApi#/home` → 只读 API，见 `SKILL.md`「AI 查证优先级」。  
> 下文「源码锚点」保留类名/路径供对照，**不是**要求 skill 内存在这些目录。  
> **完整要点手册**：`20-det2-app-playbook.md`（必读）。  
> **标准检查门禁**：`21-post-migrate-checks.md` + `scripts/de_verify_migrate.py`。  
> 短条目：`14` §十四。单板复盘（非标）见 `runs/cases/`。

## 1. 端到端数据流

```
v1 看板
  │  POST /api/panel/group/export2AppCheck/{panelId}/appData
  │  GET  /api/panel/group/findOne/{panelId}
  │  POST /api/chart/view/get/{viewId}   （客户端打包，无独立 download API）
  ▼
应用 zip
  ├─ TEMPLATE.DET      panelStyle / panelData / dynamicData / snapshot
  ├─ DATA_RELATION.DE  datasourceInfo / datasetInfo / chartViewsInfo
  └─ APP.json          名称与依赖清单
  │
  │  UUID → 雪花 Long 字符串（decompression 内 Long.valueOf）
  │  dynamicData 值保持 **对象**（禁止双重 JSON 字符串）
  │  canvasStyle 对齐 v3 实测 39 键（fixtures/v3/canvas_style_template.json）
  │  仅产出 dataV（数据大屏）
  ▼
*.DET2.json
  │  POST /de2api/templateManage/save
  │       字段：templateStyle / templateData / dynamicData（+ name/pid/snapshot）
  ▼
v3 模板
  │  POST /de2api/dataVisualization/decompression  optType=new_inner_template
  │  POST /de2api/dataVisualization/saveCanvas
  │  POST /de2api/dataVisualization/updatePublishStatus
  ▼
v3 大屏（空轴 / prepare）
  │  按名称匹配已有数据集
  │  POST /de2api/datasetField/listByDatasetGroup/{id}
  │  重映射 xAxis/yAxis/… → chart/save
  │  component.state = ready
  │  POST /de2api/chartData/getData   code=0
  ▼
可预览大屏 → 截图/肉眼按 18-acceptance 验收
```

## 2. 实现锚点名（读源码非必须）

> 客户现场：skill 里没有 `dataease-*` 目录是正常的。缺信息时先打开 **`http://<v1>/deApi#/home`**，再只读调接口。  
> 下表是符号/类名锚点（需要时到**用户自备**的参考源码里搜）；不要因为表里写了路径就去 skill 内找目录。

| 主题 | 树 | 路径（相对挂载根） | 要点 |
|---|---|---|---|
| v1 应用导出校验 | 1.18.27 | `backend/.../panel/PanelGroupController` + `export2AppCheck` | 无数据集的系统看板会失败 |
| v1 看板结构 | 1.18.27 | 前端 `panel` 导出打包 TEMPLATE.DET | 客户端组 zip，服务端无「下载应用」单接口 |
| v3 模板保存 | 3.3.1 | `template/manage` → `templateStyle/templateData/dynamicData` | 不是 panelStyle/panelData |
| v3 解压建板 | 3.3.1 | `dataVisualization` → `decompression` | `Long.valueOf(viewId)` → UUID 必换雪花 |
| v3 画布 | 3.3.1 | `saveCanvas` / `findById` | canvasStyleData + componentData 为 JSON 字符串 |
| 图表取数 | 3.3.1 | `chartData/getData` | 缺 `customAttr.basicStyle` 易 NPE；轴字段 id 必须是 v3 字段 |

用户更换源码版本时：只更新其工作区/参考资料下的目录，再对照本表锚点名重核；**不必**也不应把源码拷进 skill。

## 3. 硬约束（违反必炸）

1. **只读 v1**：禁止一切 v1 写/删/改密接口。  
2. **只迁 dataV**：本路径产物是数据大屏，不走 dashboard 仪表板。  
3. **ID**：所有进 `decompression` 的 view/component id 必须是十进制数字字符串（雪花），不能是 UUID。  
4. **dynamicData**：`Map<String, ChartViewDTO>` —— value 是对象；若整段再 `json.dumps` 成字符串，导入后 views=0。  
5. **紧凑 id 字段**：序列化时用 `"id":"1324…"`；错误类型会导致 findById 图表数为 0。  
6. **canvasStyleData**：键数过少 → 前端「内容加载失败」。以 `fixtures/v3/canvas_style_template.json`（39 键）为底，再覆盖 v1 的宽高/背景色。  
7. **绑定后 state**：解压后组件常为 `prepare`；轴写回后改 `ready` 再 getData。  
8. **数据集**：优先绑定 v3 **已存在** 同名/映射表数据集；不要静默新建生产库连接。  
9. **render+type 须前端可注册**：`map`/`pie-rose` 等强制 `antv`（勿留 v1 `echarts`）；`line-stack`→`area-stack`；`text`→`indicator`+`custom`。API getData=0 ≠ 能画出 canvas。  
10. **地图** `customAttr.map.id`：中国内置用 **`156`**，禁止照搬 `156100000`。  
11. **Picture.propValue**：必须 `{url, flip}` 对象，字符串无效。  
12. **轴字段**：id/dataeaseName 用 v3；**保留 v1 中文 `name`/`chartShowName`**；一律带 `compareCalc.type=none`；年/日维度默认 `sort=asc`；保留并规范化 `formatterCfg` / `axisLabelFormatter`（见下）。  
13. **组件卡背景**：v1 `commonBackground.outerImage`（图表装饰框）必须上传并写入；只迁画布背景不够。  
14. **轴精度**：v3 `axisLabelFormatter.type=auto` **不截断小数**；有 `decimalCount`/`suffix` 时改为 `type=value`（已是 % 数值勿用 `percent`）。

## 4. CLI（scripts/de_app_pipeline.py）

```bash
# 配置：复制 scripts/config.example.json → config.json
python scripts/de_app_pipeline.py export-apps --config config.json --out out/templates/v1_apps
python scripts/de_app_pipeline.py convert --input out/templates/v1_apps/某看板.zip --out out/templates/v3_det2
python scripts/de_app_pipeline.py import-tpl --config config.json --det2 out/templates/v3_det2/某看板.DET2.json
python scripts/de_app_pipeline.py create-board --config config.json --template-id <tid> --name MIG-某看板
python scripts/de_app_pipeline.py bind --config config.json --board-id <bid> --map out/dataset_name_map.json

# 单看板串跑
python scripts/de_app_pipeline.py pilot --config config.json --name 双碳 --out out/pilot
```

`dataset_name_map.json` 示例：`{"v1数据集名":"v3数据集名"}`。缺省按同名匹配。

## 5. 与旧 CDP 路径的关系

| 能力 | 主路径（本文件） | CDP |
|---|---|---|
| 建板 / 组件 / 粗样式 | ✅ DET2 | ❌ 不做 |
| 数据集绑定 / getData | ✅ API | ❌ |
| 验收：相对位置、居中、RGB、图例、标签、提示文字 | 基线 API 核对 + **截图肉眼** | ✅ 只用于截图基线与对账 |
| 像素级微调 | 改 DET2/customAttr 后重导或 patch saveCanvas | 可辅助定位，不手拖重建 |

## 6. 已知坑（试点已踩）

| 现象 | 原因 | 处置 |
|---|---|---|
| export2AppCheck 失败 | 多源 / 无数据集 / excel·api / template 视图 | 按 `checkMes` 分流：多源走 **JSON API 旁路**（见 `20` §0.1），其余缺口；**不要当 DET2 成功**；旁路验收仍跑 `21`+`18` |
| 模板导入成功但板子空白 | dynamicData 双重 stringify / UUID | 重跑 convert |
| 「内容加载失败」 | canvasStyle 键不齐 | 套 39 键模板 |
| 图有框无数 | 轴仍是 v1 字段 id | bind 重映射 |
| getData NPE | 缺 basicStyle | `ensure_basic_style` |
| 地图/玫瑰图缺块 | `render=echarts` 但 v3 只注册 `antv`；地图缺 `customAttr.map.id` | convert：强制 antv；`areaCode`→`map.id`；装好地图包 |
| line-stack 白板 | v3 无 `line-stack` 注册 | 映射为 `area-stack`（或降级 `line`） |
| 指标卡「获取数据异常」compareCalc null | yAxis 缺 `compareCalc` | bind 时补 `{type:"none",...}` |
| 图片不显示 | `propValue` 写成字符串 | 必须 `{url, flip}` |
| 图片有但看不见 | 装饰 SVG fill 与深色底同色阶 | 先保背景图；再对装饰层提亮或换色 |
| 指标卡英文副标题 | bind 用 originName 盖掉中文 name | `enrich_axis` 保留 v1 展示名 |
| 年份轴乱序 | 维度 sort=none，按库序返回 | year/date 等默认 `sort=asc` |
| 深色标题不可读 / RGB 对不上 | 无底图时贴 v1 `#0C654C` 看不见；提亮又不过验收 | 背景就绪后再贴 v1 色；见 `18`/`19` |
| 图表卡/图片与原图差 | 漏迁 `commonBackground.outerImage`；Picture 缺 adaptation | convert/bind 上传卡框图；见 `14.8` |
| 百分比小数位不对 | v3 `axisLabelFormatter.type=auto` 不截断 | 改 `type=value` 保留 decimalCount；见 `14.9` |
| auto map matched=0 | zip 键是 `datasetTablesInfo` 不是 `datasetInfo` | `build_dataset_map_from_names` 已兼容 |
| 打开链接「无权访问 / 暂时无权访问」 | 未登录，或误开 `#/dvCanvas` 编辑链且 `screen-weight` 未热 | 先用 admin 登录；验收用 `#/preview?dvId=…&dvType=dataV`；或从「数据大屏」列表点开 |

更多根因与分阶段经验见 **`19-gap-analysis-and-lessons.md`**。
