# upstream —— 来自 dev3-skills 的只读参考

来源：<https://github.com/fit2cloud-east-de/dev3-skills>（DataEase 官方 v3 skill）
用途：**只作为字段合法性与界面可达性的判据**，本迁移器不调用其脚本，也不依赖其运行时。

## 为什么引入

迁移器做的是"把 v1 数据改写成 v3 数据"，最容易犯的错是**写进了 v3 界面上根本没有入口的字段**，
或者用了界面上不存在的枚举值。这类错误存得进去、不报错，但用户打不开、改不回。
这四份文档正好是这个判据。

## 各文件作用

| 文件 | 什么时候查 |
|---|---|
| `ui_parity.md` | 想往 `canvasStyleData` 或图表配置里加字段前，先确认界面有没有入口。无入口的字段一律不加。 |
| `panel_defaults.md` | 需要某个配置的默认值（180 项），不要凭记忆猜。 |
| `canvas_presets.md` | 要给整块屏套统一观感（底色/组件底/字色/标题/配色），先看有没有现成预设，别逐键手写。 |
| `datav_visual.md` | 生成或改写大屏构图（区域划分、层级、留白、指标卡位置）时的视觉规范。 |

## 本迁移器与它的分工

- **dev3-skills**：从零**制作**大屏（选题、选图、排版、绑数据、发布）。
- **本迁移器**：把**已有 v1 大屏**搬成 v3（坐标换算、组件映射、字段补全、写库前自检）。

所以这里只取它的**约束与默认值**，不取它的**制作流程**。

## 已内化的部分

`de_migrate.py` 已把其中可直接判定的规则实现为代码，不需要每次翻文档：

| 上游能力 | 本地实现 |
|---|---|
| `lint-plan`（保存前阻断） | `lint_canvas()` |
| `default_canvas_style` | `build_canvas_style()` |
| `base_view_config` | `build_view_config()` |
| `cmd_create_empty` 的 payload 字段集 | `build_save_payload()` |
| `canvas-presets` 的配色盘 | 暂未内化，需要换色时查 `canvas_presets.md` 的 `PALETTES` |

## 注意

这四份文件是**上游快照**，不要在本项目里改它们；需要偏离上游结论时，
把理由写进 `../13-大屏迁移清单.md`，保持这里的原文可对照。
