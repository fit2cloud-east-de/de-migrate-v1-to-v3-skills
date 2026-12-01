# 扩展接口清单（按迁移场景分组）

> 看板规模大时，真正的坑在这些“边角依赖”上。每个场景给出两端接口、迁移用途与顺序。
> 基础接口（数据源/数据集/可视化）见 `02-api-v1.md` / `03-api-v3.md`。

## 场景 A：看板里的图片与媒体（静态资源）——**最容易整批遗漏**

看板多时几乎每块板都有图片/背景图/logo。流程是**先搬图片、再搬看板**，否则看板里的 URL 全是死链。

| 端 | 接口 | 用途 |
|---|---|---|
| v1 | `POST /staticResource/findResourceAsBase64` | 按 URL 拉取图片内容 |
| v3 | `POST /staticResource/upload/{fileId}` | 上传，返回新 URL |
| v3 | `POST /staticResource/findResourceAsBase64` | 上传后回读校验 |

两端路径同名。转换器要建 `url_map.json`（旧 URL → 新 URL），在 componentData 里做字符串替换——和 viewId 重写是同一种手法。
v3 另有素材库：`POST /material/export`（导出素材包）、`POST /material/select/{page}/{size}`（设计器素材），仅在客户用了素材库时涉及。

## 场景 B：图表取数（验收断言 4 的实现）

| 端 | 接口 | 用途 |
|---|---|---|
| v1 | `POST /chart/view/getData/{id}/{panelId}` | 迁移前抽样，拿基准行数 |
| v1 | `POST /chart/view/get/{id}/{panelId}` | 图表详情读取 |
| v1 | `POST /chart/view/list` / `listAndGroup` | 图表批量枚举（规模大时用） |
| v3 | `POST /chartData/getData` | 迁移后抽样对行数 |
| v3 | `POST /chartData/validateCalcField` | **校验计算字段**（计算字段重建后必调） |
| v3 | `POST /chartData/getFieldData/{fieldId}/{fieldType}` | 取字段枚举值 |
| v3 | `POST /chartView/getChart/{id}` | 查详情并同时计算数据 |
| v3 | `POST /chartView/listByDQ/{id}/{chartId}` | 获取图表字段 |
| v3 | `POST /chartView/save` | 保存图表 |
| v3 | `GET /chartView/checkSameDataSet/{源viewId}/{目标viewId}` | **联动前提校验**（联动只在同数据集图表间成立） |
| v3 | `GET /chartView/viewOption/{resourceId}` | 查某看板下的视图清单（对账） |

## 场景 C：数据集数据与 SQL 校验（自定义 SQL 数据集的关卡）

| 端 | 接口 | 用途 |
|---|---|---|
| v3 | `POST /datasetData/previewSql` | **SQL 方言自动校验**：把 v1 的自定义 SQL 在 v3 试跑，报错即进清单（替代人工逐条看） |
| v3 | `POST /datasetData/previewData` | 数据集数据预览 |
| v3 | `POST /datasetData/tableField` | 取数据集节点字段 |
| v3 | `POST /datasetData/enumValue` | 字段枚举值 |
| v1 | `POST /dataset/function/listByTableId/{tableId}` | v1 数据库函数列表（对照用） |

## 场景 D：地理与地图（用了地图图表才涉及）

| 端 | 接口 | 用途 |
|---|---|---|
| v3 | `GET /map/worldTree` | 区域树 |
| v3 | `POST /geometry/save`（multipart）、`POST /geometry/{id}/mapping`、`POST /geometry/delete/{id}` | 地理信息保存/地名映射/删除 |
| v3 | `/geoArea/list|save|{id}`、`/geoSubArea/save|{id}` | 自定义地理区域 |

v1 的区域数据在后端 `area` 表（migration V14/V19），**无对应读取接口**——自定义区域要走 DB 直读，这是少数必须碰 v1 库的场景之一。

## 场景 E：主题（画布样式的一部分）

| 端 | 接口 | 用途 |
|---|---|---|
| v1 | `POST /panel/subject/query`、`/querySubjectWithGroup`、`/update` | 读取客户自建主题 |
| v3 | `POST /visualizationSubject` 系列 | 主题重建 |

`themeId` 是已声明的概念级损耗（两端主题体系不同），客户自建主题需人工重配；本场景仅在客户要求“尽量保”时启用。

## 场景 F：交互四件套之三——**两端路径同名**，同构性最好的部分

| 路径（两端同名） | v1 关键方法 | v3 对应 | 用途 |
|---|---|---|---|
| `/linkage` | `getPanelAllLinkageInfo/{panelId}`、`saveLinkage`、`getViewLinkageGather` | 同名 | 联动读取与重建 |
| `/linkJump` | `queryPanelJumpInfo/{panelId}`、`updateJumpSet`、`queryTargetPanelJumpInfo` | 同名 | 跳转 |
| `/outerParams` | `queryWithPanelId/{panelId}`、`updateOuterParamsSet`、`getOuterParamsInfo/{panelId}` | 同名 | 外部参数 |

迁移流程：v1 按 panelId 读取 → 字段/视图 id 全部替换为新 id → v3 update*Set 写回。`checkSameDataSet`（场景 B）在联动重建前先校验。

## 场景 G：引擎、驱动与抽取模式（mode=1 的数据集才涉及）

| 端 | 接口 | 用途 |
|---|---|---|
| v1 | `GET /engine/mode` | 引擎模式（cluster/standalone）——**抽取数据集能否迁移的前置判定** |
| v1 | `GET /engine/info`、`POST /engine/validate`、`POST /engine/save` | 引擎信息/校验/保存 |
| v3 | `/engine` 系列（同名） | v3 引擎配置 |
| v1 | `POST /dataset/table/task` 系列 | 抽取任务定义（增量同步规则要搬） |
| v3 | `/driver` 系列（`core/drivers` 目录） | 自定义驱动 |

判定规则：v1 数据集 `mode=1`（抽取）的，先确认 v3 引擎可用，否则降级为直连重建 + 声明差异。Excel/API 数据集天然是抽取语义，必须走此场景。

## 场景 H：导出中心（大规模对账的辅助）

两端均为 `/exportCenter`：`POST /exportTasks/{status}`（任务列表）、`GET /download/{id}`（下载）。数据集明细对账（抽样比行数）可以用它，避免自己拼 SQL。

## 场景 I：分享与公共链接（概念级损耗，单独批次）

| 端 | 接口 | 用途 |
|---|---|---|
| v1 | `panel_share` / `panel_link` 表 + 相关接口 | v1 公共链接 |
| v3 | `/ticket` 系列（ShareTicketServer） | v3 分享票据 |

语义已变（详见 pitfalls 14 与定稿 2.4），**默认不迁**，客户点名才做，且要单独验收。

## 规模化运行纪律（看板很多时）

1. **枚举用树不用遍历**：`/panel/group/tree` 一次拿全量 id，`findOne/{id}` 逐个取——不要用列表翻页再猜层级。
2. **图片先于看板**：静态资源全部入库并生成 `url_map.json` 后才开始 `saveCanvas`，避免半路死链。
3. **并发上限 2**：v3 的 `saveCanvas` 会写快照与权限行，高并发易触发数据库锁等待；出错的用指数退避重试一次，再失败入 `errors.jsonl`。
4. **批量失败不中断**：`apply --resume` 语义是“跳过已完成”，个别失败留给 `verify` 汇总，不要在循环里反复重试同一个对象。
5. **id 映射表先建后用**：`state.db` 的 `id_map` 在 apply 前要预填数据源与数据集两层的映射，看板转换时直接查表，避免边转换边调 API。
