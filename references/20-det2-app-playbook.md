# 20 · DET2 / 应用迁移完整要点

> **权威流程手册**（通用规范）。配套：`17` 接口/硬约束、`18` 验收、`21` **标准化检查门禁**、`14` §十四短坑。  
> 主脚本：`de_app_pipeline.py` / `de_verify_migrate.py`。源码树见 `SOURCE-TREES.md`。  
> 单次任务产物、实验室配置、带 board_id 的复盘 → 只放 `runs/`，不写进本文件。

---

## 0. 一句话主路径

```
v1 应用 zip（TEMPLATE.DET + DATA_RELATION.DE + APP.json）
  → convert → *.DET2.json
  → templateManage/save
  → decompression(new_inner_template) → saveCanvas → publish
  → bind 数据集（轴重映射 + 样式规范化 + 卡背景/富文本回填）
  → #/preview?dvId=&dvType=dataV 验收（18）
```

**禁止**用 CDP 拖拽建板。CDP 只用于登录截图对账。

---

## 0.1 全量阶段闸门（数据层之后 · 强制）

数据源/数据集迁完并经用户确认后，**先分析再迁屏**，禁止直接全体 export：

1. **血缘**（只读）：`/api/relation/panel|dataset|datasource/{id}`（见 `16` §4）；空结果时仍须用检查项兜底。  
2. **逐板 `export2AppCheck`**，产出工作区分类清单（`det2` / `bypass` / `gap`）。  
3. **仅对 `det2` 队列**走本文 Phase A–E；`bypass` 走下节旁路；`gap` 进缺口。

| 结果 | 路径 |
|---|---|
| `checkStatus=true` | **主路径**（本文 Phase A–E）：应用 zip → DET2 → bind |
| `checkMes` ≈ 只能存在一个数据源 | **多源旁路**（下节）：v1 JSON API 重建 → v3 API 落板 |
| excel/api 数据集、template 视图、无数据集等 | 缺口清单；**禁止**硬导 DET2 |

**单数据源 + 多数据集** → 主路径可用。  
**多数据源** → 只能旁路（或先改板并源后再走主路径）。  
**用户迁移**建议在数据层前后完成，不要默认放到全部大屏验收之后。

### 多源旁路（规格，验收不降标）

```
v1 JSON（API 只读）
  findOne + chart/view/get + 数据集/数据源关系
    → 组件/视图/样式转换（复用 convert/bind 的 normalize：
       字号、提示、图例、图片 propValue、标题、padding、refreshTime…）
    → v3 API 落板（允许多 datasourceId；先建齐数据源/数据集再绑轴）
    → CDP 只验收
```

**验收与主路径完全同一套**：`21` 的 M01–M25 + P01–P07 + C01–C05 + `18` 肉眼  
（提示、可再编辑/换数、样式、文字大小、图表、标题样式、图片/背景、排序与 v1 一致、百分比标签、不错位等）。  
不得因「旁路」放宽任何一项。

**保真硬规则（双碳已踩）**：轴 `sort` 原样保留（禁止 year `none→asc`）；v1 `{c}%` 标签必须映到 v3 `labelFormatter.suffix=%`（见 `14.32` / P03 / P07）。

---

## 1. Phase A · v1 导出应用 zip

| 步骤 | 接口 / 动作 | 易忽略点 |
|---|---|---|
| 校验 | `GET/POST …/export2AppCheck/{panelId}` | `checkStatus=false` → 按 `checkMes` 分流旁路/缺口，**勿硬导** |
| 看板 | `GET /api/panel/group/findOne/{panelId}` | 含 `panelStyle` / `panelData` |
| 视图 | `POST /api/chart/view/get/{viewId}` | 客户端打包；**无**「下载应用」单接口 |
| 产物 | zip | `TEMPLATE.DET` / `DATA_RELATION.DE` / `APP.json` |
| 只读 | — | **禁止**一切 v1 写/删/改密 |

`DATA_RELATION` 常用键：`datasetTablesInfo`（不是 `datasetInfo`）、`chartViewsInfo`、`datasourceInfo`。

---

## 2. Phase B · convert → DET2

### 2.1 ID / JSON 形态（违反必炸）

1. 所有进 `decompression` 的 view/component **id = 雪花十进制字符串**（UUID → `Long.valueOf` 会挂）。  
2. `dynamicData` 的 value 必须是 **对象**；禁止双重 `json.dumps`（否则 views=0）。  
3. 序列化紧凑 `"id":"1324…"`；`canvasStyleData` / `componentData` / `dynamicData` 为 JSON 字符串字段。  
4. 只产出 **dataV**（数据大屏），不迁 dashboard。

### 2.2 画布 canvasStyle（39 键 + 底色）

1. 底稿：`fixtures/v3/canvas_style_template.json`（键少 →「内容加载失败」）。  
2. 覆盖 v1 `width` / `height` / 背景图。  
3. **白底陷阱**：dataV 在 `backgroundColorSelect=false` 时，前端 `getCanvasStyle` **强制 `#1a1a1a`**，与 v1 `#ffffff` 无关。  
   - 正确：`backgroundColorSelect=true` + `backgroundColor=#ffffff`（或 v1 `panel.color`）+ 可选 `background` 外置图。  
4. `dashboard.themeColor` 跟 v1（双碳为 `light`）；模板默认 `dark` 会让组件配色发黑。  
5. 用 `apply_canvas_panel_style()`，不要手写一半。

### 2.3 组件转换

| v1 | v3 | 要点 |
|---|---|---|
| `user-view` | `UserView` + dynamicData 视图 | `innerType` 走 `INNER_MAP`；**若 propValue 无 innerType，必须从 `dynamicData[viewId].type` 回填**（GDP） |
| `v-text` | `rich-text` | **字号/颜色写进 `propValue.textValue` HTML**；仅 `style.fontSize` **无效**；还原 `<br>`/`&nbsp;` |
| `Picture` | `Picture` | `propValue={url,flip}`；保留 `style.adaptation`；**禁白底 `backgroundColorSelect`** |
| `de-show-date` | `DeTimeClock` | 必带 `formatInfo` + `propValue={}`（禁空串） |
| 每个组件 `commonBackground` | 同名 | **innerPadding 默认 0**（禁模板 12）；卡框 `outerImage` 必须上传 |

### 2.4 图表类型 / 渲染

| 规则 | 说明 |
|---|---|
| `text` → `indicator` + `render=custom` | 指标卡 |
| `line-stack` → `area-stack` | v3 无 line-stack 注册 |
| `map` / `pie-rose` / 多数图 | **强制 `render=antv`**；留 `echarts` → 有框无 canvas |
| 地图 `areaCode` | `156100000` → `customAttr.map.id="156"`（内置 `/map/156/156.json`） |
| 配色 | v1 `color.colors` → `basicStyle.colors` |
| 玫瑰图 | `size.pieOuterRadius` → `basicStyle.radius` 等 |

### 2.5 指标卡样式（RGB / 字号）

不要用 `customStyle.text`（标题）去填数值样式。映射：

- `color.quotaColor` + `size.quotaFontSize` (+ bolder/family) → `customAttr.indicator`  
- `color.dimensionColor` + `size.dimensionFontSize` → `customAttr.indicatorName`  
- 例（双碳）：数值 `#085946` / 20px；名称 `#5B5B5B` / 10px  

### 2.6 轴精度

- 保留 `customStyle.*.axisLabelFormatter` 与 `axisValue`（min/max/splitCount）。  
- v3 `type=auto` **不截断小数** → 有 `decimalCount` / `suffix` 时改 `type=value`。  
- 数据已是 0–100 且 `suffix=%` 时 **不要**用 `percent`（会再 ×100）。

### 2.7 静态资源

- dataURI / `staticResource` → `POST /de2api/staticResource/upload/{fid}` → `/static-resource/{fid}.ext`  
- 认 `svg+xml` 扩展名；缓存按 dataURI 去重。

---

## 3. Phase C · 导入模板 / 建板

1. `POST /de2api/templateManage/save`  
   字段：`templateStyle` / `templateData` / `dynamicData`（**不是** panelStyle/panelData）。  
2. `decompression` `optType=new_inner_template` → **检查 orphan**（组件有、`canvasViewInfo` 无，常见 map/scatter）→ `_repair_orphan_views`（补视图并**清空含 UUID 的轴**）→ `saveCanvas` → `updatePublishStatus`。  
3. 写后以 `findById` / reload 为准，勿信瞬时 DOM；确认无 orphan。  
4. 名称前缀 `MIG-`；幂等按名查重。

---

## 4. Phase D · bind（最易翻车）

### 4.1 数据集映射

- zip 键：`datasetTablesInfo`。  
- 按表名模糊匹配 v3 数据集（`demo_demo_X` → `demo_X`）；或显式 `--map dataset_map.json`。  
- **不要**静默新建生产库连接。

### 4.2 轴字段 `enrich_axis`

- id / dataeaseName / originName ← v3 字段。  
- **保留** v1 中文 `name` / `chartShowName`（勿被 originName 盖掉）。  
- **必带** `compareCalc`：有同环比则**保留** v1 `type`（`year_yoy`/`month_mom`/…）与 `resultData`；缺省才补 `{type:"none",...}`（防 IndicatorHandler NPE）。  
- `compareCalc.field` / `custom.field` 须重映射到 **v3 字段 id**（勿留 v1 UUID）。  
- 快速计算聚合：保留 v1 `summary`（sum/avg/…，缺省 sum）；保留 `formatterCfg` 并规范化。  
- **年/日维度**：v1 `sort=none` 时库序常乱（`2015,2014,2013,2018…`）→ 强制 `sort=asc`（年度趋势左旧右新）。  
  - 对照：`none` 乱序 / `asc` 2013→2020 / `desc` 2020→2013。

### 4.3 样式回写（必须再 normalize）

bind 若用 v1 `chartViewsInfo.customAttr` 覆盖 DET2，会 **毁掉** convert 成果：

| 必须再次执行 | 否则症状 |
|---|---|
| `ensure_custom_attr(ca, type)` → `normalize_map_id` | 中间地图又空白（只剩 areaCode） |
| 同上 → 表 `tableColor`→`tableHeader/tableCell` | 明细表空白/看不清 |
| `map_indicator_styles` | 指标卡色/字号不对 |
| `normalize_custom_style`（含 legend 展平、标题 fontSize int） | 百分比乱、图例白、框标题丢 |
| `normalize_tooltip_attr` | 悬浮提示白字 |
| `render=antv/custom` | 有框不画 |
| 全量回写 `commonBackground`（padding=0、去白边） | 折线往下冒 / 白边 |

### 4.4 组件层回填

- 按坐标匹配 v1 组件 → 上传 `commonBackground.outerImage`。  
- Picture：`propValue` 对象 + `adaptation`。  
- 富文本：按 v1 `v-text` 重写 HTML `textValue`。  
- 画布：`apply_canvas_panel_style`（白底 select=true）。  
- 组件 `state=ready` 后 `updateCanvas`；验收 `getData` code=0 **且**浏览器有图。

---

## 5. Phase E · 检查与验收

1. **必跑** `de_verify_migrate.py`（`21` M 门）+ **`de_cdp_qa.py`**（P 对账 + C CDP；截图进 `runs/.../qa/`）。  
2. 实验室草稿：`--scan-drafts`；清理仅 `--cleanup-drafts --i-am-lab`（正式 config 禁止）。  
2. 预览：`#/preview?dvId={id}&dvType=dataV`（勿只开 `#/dvCanvas`）。  
3. 先登录；再按 `18` 做肉眼 A/B。  
4. 深色标题 RGB：先保背景与浅底，再贴 v1 色。  
5. API 通 ≠ 前端可画（`render`+`type`、geojson、控制台）。

---

## 6. 易忽略点速查（曾踩）

| # | 症状 | 根因一句话 |
|---|---|---|
| 1 | 板空白 views=0 | UUID 或 dynamicData 双重 stringify |
| 2 | 「内容加载失败」 | canvasStyle 键不齐 |
| 3 | 有框无数/无 canvas | echarts 未改 antv；或 line-stack 未改 area-stack |
| 4 | 地图空白 | 缺 `map.id=156`；或 bind 用 areaCode 盖掉 |
| 4b | 富文本裁切 / 字面 br | `<br>` 被 escape；框高 < 字号×1.25 → `fit_rich_text_style` |
| 4c | 悬浮图例/提示发白 | `legend.textStyle.color` 未展平；tooltip 缺色 |
| 4d | 折线往下冒 / 白边 | `innerPadding` 误用 12；Picture 白底 select |
| 4e | 有组件无视图 orphan | decompression 丢 map/scatter；须 repair 且清 UUID 轴 |
| 4f | 明细表空白 | 未映射 tableHeader/tableCell |
| 4g | 编辑换轴「请输入正确数值」 | `refreshTime` 为 null/0；须写 1–3600 整数 |
| 5 | 指标卡红字 | `compareCalc` null |
| 6 | 指标卡英文名 | originName 盖中文 name |
| 7 | 指标卡色/字号错 | 未映射 quota*/dimension* |
| 8 | 图片不显示 | propValue 字符串 |
| 9 | 图卡不像原图 | 漏迁 commonBackground.outerImage |
| 10 | 画布发黑 | backgroundColorSelect=false → #1a1a1a |
| 11 | 标题字号不对 | 富文本未写 HTML font-size |
| 12 | 排序与 v1 不一致 | 禁止擅自改 sort；`none` 保持 `none`（见 14.32 / P03） |
| 13 | 百分比一长串小数 | axisLabelFormatter type=auto |
| 14 | 「无权访问」 | 未登录或误开编辑链 |
| 15 | auto map=0 | 读错键名 datasetInfo≠datasetTablesInfo |
| 16 | getData=0 但白板 | 只看了 API，没看前端注册/地图包 |
| 17 | 折线/面积有图无坐标轴 | v1 缺 `axisLine`；v3 G2 读 `axisLine.lineStyle` 空引用 | 补 `axisLine`+`splitLine` 完整结构 |

---

## 7. CLI 速查

```bash
python scripts/de_app_pipeline.py pilot --config config.json --name 双碳 --out out/pilot
# 或分步：export-apps → convert → import-tpl → create-board → bind --map dataset_map.json
```

重绑已有板（样式/背景/轴）：

```bash
python scripts/de_app_pipeline.py bind --config <工作区>/env/config.json \
  --board-id <id> --zip <v1应用.zip> --map <dataset_map.json>
```

---

## 8. 回写纪律

1. 可复用规则 → `21`（检查项）+ 本文件 §6 + `14` §十四 + 脚本 normalize。  
2. 带具体环境/board 的复盘 → **工作区** `runs/cases/<看板>/`（不进 skill）。  
3. 换小版本：先 skill + **`/deApi#/home`** + 只读 API；仍不够且用户已在工作区参考资料放了源码时，再用 `17` 锚点名去搜。  
4. **客户环境 AI**：skill 无 `dataease-*`；禁止默认翻参考资料；缺接口先开 `/deApi#/home`。
