# 组件类型映射

机器可读源：`references/component-map.json`（脚本直接读它做白名单校验）。
本文件只解释判定规则与校准方法。**改映射只改 json，不要在这里另存一份。**

## 为什么这是首要风险

v1 用 kebab-case（`user-view`），v3 用 PascalCase（`UserView`）。`component` 字符串对不上时，前端注册表查不到该组件，**不报错、不渲染、留一片空白**。服务端也不会拦（组件树只是字符串字段）。

所以转换器必须做白名单校验：命中 `verified` 才写；`pending` 必须先实测；`none` 直接进人工清单并生成占位组件。

## 当前映射

| v1 | v3 | 状态 | 说明 |
|---|---|---|---|
| `user-view` | `UserView` | verified | 图表，两端配置结构不同，需拆分 render |
| `de-frame` | `DeFrame` | verified | 边框容器 |
| `de-tabs` | `DeTabs` | verified | 页签 |
| `rect-shape` | `RectShape` | verified | 矩形 |
| `circle-shape` | `CircleShape` | verified | 圆形 |
| `picture` | `Picture` | verified | 图片 |
| `video` / `de-video` | `DeVideo` | verified | 视频 |
| `stream-media` / `de-stream-media` | `DeStreamMedia` | verified | 流媒体 |
| `group` | `Group` | verified | 组合 |
| `de-show-date` | `DeTimeClock` | **pending** | 语义对应，名称不同，需实测 |
| `v-text` | `VText` | **pending** | v3 清单未见同名项，可能并入 rich-text |
| `de-rich-text` | `DeRichTextView` | **pending** | 待实测 |
| `triangle-shape` | `SvgTriangle` | **pending** | 待实测 |
| `line-shape` | — | **none** | 无直接对应，建议改用 RectShape 压扁或并入背景图 |
| `v-button` | `Indicator` | **pending** | 语义存疑，待实测 |

v1 不存在的 v3 组件（迁移不涉及，但转换时不要误用）：
`VQuery`、`GroupArea`、`CanvasIcon`、`CanvasBoard`、`DeDecoration`、`DynamicBackground`、`ScrollText`、`DeScreen`、`PictureGroup`、`Indicator`。

## Phase 1 校准方法（30 分钟）

对每个 `pending` 项：

1. 在 v1 建一个只放该组件的看板，导出，记下 `component` 值。
2. 在 v3 大屏里插入对应组件，保存后调 `findById` 看回读的 `component` 值。
3. 两个值都记进 `component-map.json`，`confidence` 改 `verified`。
4. 若 v3 回读值与预期不符，以**回读值**为准。

> 判定标准是"v3 回读的 `component` 字符串"，不是界面上的组件名。界面名会做本地化，字符串不会。

## 图表组件（`UserView`）的额外处理

`UserView` 不能只改类型名，还要拆配置：

| v1 | v3 |
|---|---|
| `chart_view.render` 一整块 JSON | 拆为 `x_axis` / `x_axis_ext` / `y_axis` / `y_axis_ext` / `ext_stack` / `ext_bubble` / `ext_label` 等列 |
| `chart_view.tableId` | 重写为新数据集 id |
| `chart_view.sceneId` | 重写为新看板 id |

拆分配置是 `plan` 阶段最耗时的部分，必须写单元测试，不能靠肉眼比对。
