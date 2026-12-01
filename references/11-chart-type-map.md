# 图表类型映射（chart_view.type）

> 机器可读源：`references/chart-type-map.json`（转换器直接读它做校验）。
> v1 清单来自 `frontend/views/chart/chart/util.js` 的 value 枚举（36 种）；
> v3 清单来自 `core-backend/chart/charts/impl/` 的 `registerChartHandler` 注册表（**后端查询能力的权威清单**）。

## 一、统计与处置

| 置信度 | 数量 | 处置 |
|---|---|---|
| verified（v3 同名处理器） | 28 | 直接搬 `type` |
| renamed（v3 有但改名） | 1：`richTextView` → `rich-text` | 改写 |
| pending（语义近似） | 3：`bar-time-range`→`bar-range`、`label`/`text`→`indicator` | Phase 1 实测后升级 |
| renamed（改名） | 另：`line-stack` → `area-stack`（v3 无 line-stack 注册） | 直接改 type；无 extStack 时为单系列面积 |
| none（无对应） | 1：`stock-line`（K 线） | 人工清单 + 占位组件 |

结论：**36 种里 31 种可自动迁移**，5 种有缺口但全部给了明确处置——不会出现“陌生图表类型导致迁移失败却不知原因”的情况。

## 二、v3 有而 v1 没有的类型（迁移不涉及，校准用）

`box-plot`、`bullet-graph`、`progress-bar`、`bar-range`、`heat-map`、`symbolic-map`、`bubble-map`、`multi-scatter`、`quadrant`、`sankey`、`t-heatmap`、`indicator`、`chart-mix-*` 系列、`area-stack`。
`calibrate` 探针若发现 v3 样本里的图表类型不在本表，同样按“扩充 json”处理。

## 三、校准方法（30 分钟）

对每个 `pending`：v1 建一个只放该图表的看板，v3 建对应图表，两端各调 `/chart/view/getData` 或 `/chartData/getData` 对行数；`type` 字符串以 **v3 创建接口回读值**为准。

## 四、其他 v1 资源类型的覆盖审计（防“陌生资源失败”）

| v1 资源 | v3 对应 | 状态与处置 |
|---|---|---|
| 图表 36 种 | 见上表 | 已全覆盖 |
| 组件 13+11 种 | `component-map.json` 28 条 | 已全覆盖（6 pending） |
| 数据源类型 | `09-schema-v3.md` 枚举表 | v1 有而 v3 枚举缺的进损耗清单 |
| 数据集六种（db/sql/excel/custom/union/api） | v3 同名枚举 | 已覆盖；excel 需重传文件 |
| 数据填报（`DataFillController`） | v3 数据源实体有 `enable_data_fill` 列 | **接口在 xpack，黑盒**：Phase 0 抓包或进人工清单 |
| 仪表板模板（`PanelTemplateController`） | v3 `templateManage`/`templateMarket` | 客户自建模板需单独批次，默认不迁 |
| 应用模板（`PanelAppTemplateController`） | v3 应用模板导出链路 | 默认不迁，进清单 |
| 消息/通知（`MsgController`） | v3 `msgCenter` | 不迁（历史消息无迁移价值，向客户声明） |
| 抽取任务（`dataset_table_task`） | v3 同名 | 引擎模式判定后随数据集迁 |
| 公共链接/分享 | v3 `/ticket` | 概念级损耗，默认不迁 |
| 自定义地图区域 | 后端表，无接口 | **必须 DB 直读**（唯一必须碰 v1 库的场景） |
| 插件图表（`is_plugin=1`） | — | **无对应**，人工清单 + 占位 |

## 五、统一防线（写进转换器，不是口头约定）

1. 图表 `type` 不在 map 的 `verified/renamed` → 报错进清单，不静默写。
2. 组件 `component` 不在白名单 → 占位组件（已有）。
3. 数据源 `type` 不在 v3 枚举 → 报错进清单。
4. 数据集 `type` 非六种之一 → 报错进清单。
5. 任何"陌生资源"最终都会在 `plan` 阶段被第 1–4 条拦下并具名输出，而不是 apply 阶段莫名失败。
