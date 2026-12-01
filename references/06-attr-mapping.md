# 属性级映射清单

> 回答「样式、提示、拖拽、数据集能映射到什么程度」。全部结论以两端源码为准，行号对应只读区代码。
> 两端表结构与 JSON 结构的完整字段清单见 `08-schema-v1.md` / `09-schema-v3.md`。

## 总判断：三层，成功率不同

| 层 | 内容 | 结论 |
|---|---|---|
| L1 列级 | 表字段名同名 | **直接搬运**，不需要改写 |
| L2 键级 | JSON 内部键名 | 大概率同源（v3 从 v1 演化而来），需 fixture 校准 |
| L3 概念级 | 同名但语义重定义，或无对应 | 进损耗清单，不硬凑 |

## 一、图表配置（含「提示」）

**L1 已核实：`chart_view` 列级完全兼容。** v1 经历次 migration 后拥有：`x_axis`、`y_axis`、`x_axis_ext`、`y_axis_ext`、`ext_stack`、`ext_bubble`、`custom_attr`、`custom_style`、`custom_filter`、`senior`、`drill_fields`、`view_fields`、`snapshot`、`style_priority`、`render`、`result_count`、`result_mode`、`chart_type`、`is_plugin`、`data_from`、`aggregate`、`refresh_*`。

v3 `core_chart_view`（`sdk/common/.../CoreChartView.java`）**同名列全部存在**，仅多出 v3 新特性列：`ext_label`、`ext_tooltip`、`ext_color`、`custom_attr_mobile`、`custom_style_mobile`、`sort_priority`、`flow_map_*`、`linkage_active`、`jump_active`。

→ **结论：图表搬运是「补空列」而不是「重造」，比预想轻。** 唯一必须重写的是 `table_id`（指向新数据集）与 `scene_id`（指向新看板）。

**L2 键级（提示在这里）**：`custom_attr` / `custom_style` 内部 JSON：

| v1 键 | v3 键 | 置信度 |
|---|---|---|
| `customStyle.text`（标题） | 标题配置 | 键名待 fixture |
| `customStyle.legend` | `legend` | 待 fixture |
| `customAttr.tooltip`（**提示**） | `tooltip` | 键同名，子键（show/trigger/formatter/背景色）待校准 |
| `customAttr.label`（标签） | `label` | 待校准 |
| `customAttr.color`（配色） | `basicStyle` | **键名已变**，需映射 |
| `senior`（辅助线/阈值） | `senior` | 键同名，结构待校准 |

校准方法：Phase 1 的样本里让两端各建一个柱线组合图，导出后逐键 diff，结果直接回填本表。

## 二、查询/筛选组件（「拖拽」交互）

v1 是**多种独立组件**（`components/widget/deWidget/`）：`DeDate`、`DeSelect`、`DeSelectGrid`、`DeSelectTree`、`DeTreeSelect`、`DeRadio`、`DeInputSearch`、`DeNumberRange`、`DeQuarter`、`DeResetButton`、`DeButton`。

v3 **归并为一个组件**：`VQuery`（`custom-component/component-list.ts:320`），用内部 `filterType` 区分（date / select / text / numberRange …），还带查询按钮与重置配置。

→ **可映射，但要做「拍平」**：v1 每种 widget 一个 `component` 值 + `propValue`，v3 是单组件多配置。转换规则：

1. `component` 统一改写为 `VQuery`；
2. v1 widget 类型 → `filterType` 映射表（Phase 1 用 fixture 建立）；
3. 字段绑定（关联哪个数据集字段、默认值、时间粒度）逐项重建；
4. v1 `serviceName`（如 `timeDateRangeWidget`）→ v3 的 `timeType` / 区间语义，此处最容易出错，单独进风险清单。

`DeResetButton` / `DeButton`（查询/重置按钮）：v3 是 `VQuery` 的内置按钮开关，不是独立组件，**按开关映射，丢弃组件本体**。

## 三、组件通用样式

| v1 键（`component-list.js` 尾部） | 说明 | v3 对应 | 置信度 |
|---|---|---|---|
| `commonStyle.rotate` | 旋转 | 组件 `style` | 待确认（大屏少用） |
| `commonStyle.opacity` | 透明度 | 同名 | 高 |
| `commonStyle.border*` | 边框 | 同名 | 高 |
| `COMMON_BACKGROUND.backgroundColorSelect / color / alpha` | 背景色 | 同名 | 高（键名明显同源） |
| `COMMON_BACKGROUND.backgroundType / innerImage / outerImage` | 背景图 | `background` / `backgroundImage` | 键名待 fixture |
| `COMMON_BACKGROUND.innerPadding` | 内边距 | 同名 | 待确认 |

v1 与 v3 组件都同时带 `style`（px）与矩阵字段，结构同源度高。**样式键的迁移策略：白名单逐键拷贝 + 未知键丢弃计数**，丢弃进报告。

## 四、画布样式（`canvasStyleData`）

| v1 键（`panel.js` CANVAS_STYLE） | v3 对应 | 置信度 |
|---|---|---|
| `width` / `height` | 同名 | 已核实 |
| `selfAdaption` | 大屏 `screenAdaptor`（keep/widthFirst/heightFirst） | 语义近似，**L3** |
| `autoSizeAdaptor` | 仪表板 `dashboardAdaptor` | 语义近似 |
| `panel.*`（画布背景/主题） | `background` / `backgroundColorSelect` | 键名待 fixture |
| `refreshViewEnable / refreshUnit / refreshTime` | 同名 | 高 |
| `themeId` | v3 主题体系不同 | **L3 损耗**，需人工重选主题 |
| `pdfPageLine`（PPT 分页线） | **无对应** | **L3 损耗**，报表场景客户需知晓 |
| `showPublicLinkButton`（公共链接） | v3 是 share/ticket（xpack） | **L3 语义变化**，单独一批处理 |
| `aidedDesign`（编辑辅助网格） | 编辑器本地设置 | 不迁移（无意义） |

## 五、数据集与字段

v1 `dataset_group` / `dataset_table` / `dataset_table_field` → v3 `core_dataset_group` / `core_dataset_table` / `core_dataset_table_field`，**表名与列名高度同源**。

| v1 | v3 对应 | 置信度 |
|---|---|---|
| 表类型 `db / sql / excel / union / api / custom` | 同名枚举 | 高（v3 DDL 同名） |
| 模式：直连 / 抽取（`mode`） | 同名 | 高 |
| 字段 `deType`（0-5） | 同名 | 高 |
| 计算字段（`customField` 的 originName/`type`） | 同名 | 高 |
| 联合（union 关系表） | v3 同名 | 待 fixture 确认结构 |

风险两处：自定义 SQL 方言差异（pitfall 8）、Excel 数据集需重新上传文件本体（文件不搬走就失败）。

## 六、交互四件套（v3 保留了 v1 的表名，同构性最好）

| v1 | v3 | 状态 |
|---|---|---|
| `panel_view_linkage` / 联动字段 | `visualization_linkage` / `_field` | 同构，待 fixture |
| `panel_link_jump` / 跳转 | `visualization_link_jump` / `_info` | 同构，待 fixture |
| `panel_outer_params` / 外参 | `visualization_outer_params` / `_info` | 同构，待 fixture |
| 组件 `hyperlinks`（超链接属性） | 组件事件/跳转配置 | 键名待 fixture |

v3 同时维护 `Snapshot*` 镜像表，说明发布时这些交互也进快照——**必须走接口链路，直写会漏**。

## 七、执行顺序（按性价比）

1. **L1 列级映射表**：现在就能写死（本文档一、五节），零风险。
2. 图表 JSON 键级（一节表格）：Phase 1 fixture 校准，一次校准全部受益。
3. 筛选组件拍平（二节）：工作量最大，单独排期。
4. 交互四件套（六节）：最后做，失败进清单不阻塞交付。

## 八、明确的损耗清单（不硬凑的部分）

- `pdfPageLine`（PPT 分页线）无对应，报表场景客户需确认
- 主题 `themeId` 需人工重选
- 公共链接 → v3 分享体系，语义变化，单独批次
- v1 移动端布局（`mobileLayout` + 组件 `mobileStyle`）：v3 仪表板有移动端布局、**大屏没有**——全量迁大屏意味着这批移动端布局放弃，需客户确认
