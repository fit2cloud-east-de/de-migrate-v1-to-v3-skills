# 面板全局风格预设

> 本文件由 `python datav.py canvas-presets --markdown` 生成，请勿手改；
> 与代码不一致时以命令输出为准。

plan 里写一行就套用整套风格，显式写的键覆盖预设：

```json
{ "canvas": { "preset": "dark_tech", "fontSize": 16 } }
```

## `dark_tech` · 深蓝科技

- 适用：数据大屏
- 场景：运营监控、实时数据大屏；产品默认观感，最稳的一张牌

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#020408` |
| `color` | `#FFFFFF` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `component.chartTitle.color` | `#FFFFFF` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#131E42` |
| `component.filterStyle.labelColor` | `#FFFFFF` |
| `component.filterStyle.borderColor` | `#3A4A6B` |
| `component.filterStyle.bgColor` | `#131E42` |
| `component.seniorStyleSetting.linkageIconColor` | `#FFFFFF` |
| `component.seniorStyleSetting.drillLayerColor` | `#FFFFFF` |
| `component.seniorStyleSetting.pagerColor` | `#FFFFFF` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | technology |
| `customAttr.basicStyle.colors` | ["#05f8d6", "#0082fc", "#fdd845", "#22ed7c", "#09b0d3", "#1d27c9", "#f9e264", "#f47a75", "#009db2"] |

## `dark_graphite` · 石墨灰

- 适用：数据大屏
- 场景：财报、供应链、内部管理；低饱和中性色，久看不累

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#0F1115` |
| `color` | `#E6E8EB` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `component.chartTitle.color` | `#E6E8EB` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#1A1E24` |
| `component.filterStyle.labelColor` | `#E6E8EB` |
| `component.filterStyle.borderColor` | `#333A42` |
| `component.filterStyle.bgColor` | `#1A1E24` |
| `component.seniorStyleSetting.linkageIconColor` | `#E6E8EB` |
| `component.seniorStyleSetting.drillLayerColor` | `#E6E8EB` |
| `component.seniorStyleSetting.pagerColor` | `#E6E8EB` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | business |
| `customAttr.basicStyle.colors` | ["#194f97", "#555555", "#bd6b08", "#00686b", "#c82d31", "#625ba1", "#898989", "#9c9800", "#007f54"] |

## `dark_emerald` · 墨绿

- 适用：数据大屏
- 场景：能耗、环保、碳排放；深绿底 + 青色系数据

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#04120E` |
| `color` | `#E8F5F0` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `component.chartTitle.color` | `#E8F5F0` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#0C2A22` |
| `component.filterStyle.labelColor` | `#E8F5F0` |
| `component.filterStyle.borderColor` | `#2A5045` |
| `component.filterStyle.bgColor` | `#0C2A22` |
| `component.seniorStyleSetting.linkageIconColor` | `#E8F5F0` |
| `component.seniorStyleSetting.drillLayerColor` | `#E8F5F0` |
| `component.seniorStyleSetting.pagerColor` | `#E8F5F0` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | spiritual |
| `customAttr.basicStyle.colors` | ["#00a3af", "#4da798", "#57baaa", "#62d0bd", "#6ee4d0", "#86e7d6", "#aeede1", "#bde1e6", "#e5e5e5"] |

## `dark_amber` · 暖橙

- 适用：数据大屏
- 场景：商城、营销、订单实时大屏；暖色更抓眼

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#150F08` |
| `color` | `#FFF3E6` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `component.chartTitle.color` | `#FFF3E6` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#2A1E12` |
| `component.filterStyle.labelColor` | `#FFF3E6` |
| `component.filterStyle.borderColor` | `#5A422A` |
| `component.filterStyle.bgColor` | `#2A1E12` |
| `component.seniorStyleSetting.linkageIconColor` | `#FFF3E6` |
| `component.seniorStyleSetting.drillLayerColor` | `#FFF3E6` |
| `component.seniorStyleSetting.pagerColor` | `#FFF3E6` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | energy |
| `customAttr.basicStyle.colors` | ["#ef8b07", "#2a83a2", "#f07474", "#c55784", "#274a78", "#7058a3", "#0095d9", "#75c24b", "#808080"] |

## `light_clean` · 清爽白

- 适用：仪表板
- 场景：通用仪表板；产品默认观感，白卡片 + 浅灰底

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#F5F6F7` |
| `color` | `#1F2329` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `dashboard.themeColor` | `light` |
| `component.chartTitle.color` | `#1F2329` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#FFFFFF` |
| `component.filterStyle.labelColor` | `#1F2329` |
| `component.filterStyle.borderColor` | `#D9DCDF` |
| `component.filterStyle.bgColor` | `#FFFFFF` |
| `component.seniorStyleSetting.linkageIconColor` | `#a6a6a6` |
| `component.seniorStyleSetting.drillLayerColor` | `#a6a6a6` |
| `component.seniorStyleSetting.pagerColor` | `#a6a6a6` |
| `component.chartColor.basicStyle.colorScheme` | `default` |
| `component.chartColor.basicStyle.colors` | `["#1E90FF", "#90EE90", "#00CED1", "#E2BD84", "#7A90E0", "#3BA272", "#2BE7FF", "#0A8ADA", "#FFD700"]` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | default |
| `customAttr.basicStyle.colors` | ["#1E90FF", "#90EE90", "#00CED1", "#E2BD84", "#7A90E0", "#3BA272", "#2BE7FF", "#0A8ADA", "#FFD700"] |

## `light_warm` · 暖白

- 适用：仪表板
- 场景：人事、行政、对外汇报；米白底更柔和

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#FAF7F2` |
| `color` | `#3B3A36` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `dashboard.themeColor` | `light` |
| `component.chartTitle.color` | `#3B3A36` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#FFFFFF` |
| `component.filterStyle.labelColor` | `#3B3A36` |
| `component.filterStyle.borderColor` | `#E4DCD0` |
| `component.filterStyle.bgColor` | `#FFFFFF` |
| `component.seniorStyleSetting.linkageIconColor` | `#a6a6a6` |
| `component.seniorStyleSetting.drillLayerColor` | `#a6a6a6` |
| `component.seniorStyleSetting.pagerColor` | `#a6a6a6` |
| `component.chartColor.basicStyle.colorScheme` | `gentle` |
| `component.chartColor.basicStyle.colors` | `["#5b9bd5", "#ed7d31", "#70ad47", "#ffc000", "#4472c4", "#91d024", "#b235e6", "#02ae75", "#5b9bd5"]` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | gentle |
| `customAttr.basicStyle.colors` | ["#5b9bd5", "#ed7d31", "#70ad47", "#ffc000", "#4472c4", "#91d024", "#b235e6", "#02ae75", "#5b9bd5"] |

## `light_blue` · 冷蓝

- 适用：仪表板
- 场景：金融、风控、B 端后台；淡蓝底 + 商务蓝数据

| 配置键 | 取值 |
|--------|------|
| `backgroundColorSelect` | `true` |
| `backgroundColor` | `#F3F6FB` |
| `color` | `#1B2A41` |
| `fontSize` | `14` |
| `fontFamily` | `PingFang` |
| `dashboard.themeColor` | `light` |
| `component.chartTitle.color` | `#1B2A41` |
| `component.chartTitle.fontSize` | `16` |
| `component.chartTitle.hPosition` | `left` |
| `component.chartTitle.vPosition` | `top` |
| `component.chartCommonStyle.backgroundColorSelect` | `true` |
| `component.chartCommonStyle.backgroundColor` | `#FFFFFF` |
| `component.filterStyle.labelColor` | `#1B2A41` |
| `component.filterStyle.borderColor` | `#D5DFEC` |
| `component.filterStyle.bgColor` | `#FFFFFF` |
| `component.seniorStyleSetting.linkageIconColor` | `#a6a6a6` |
| `component.seniorStyleSetting.drillLayerColor` | `#a6a6a6` |
| `component.seniorStyleSetting.pagerColor` | `#a6a6a6` |
| `component.chartColor.basicStyle.colorScheme` | `business` |
| `component.chartColor.basicStyle.colors` | `["#194f97", "#555555", "#bd6b08", "#00686b", "#c82d31", "#625ba1", "#898989", "#9c9800", "#007f54"]` |
| `dashboard.gap` | `yes` |
| `dashboard.gapMode` | `middle` |

图表级铺底（每张图默认套用，`charts[].config` 里写同名键可覆盖）：

| 配置键 | 取值 |
|--------|------|
| `customAttr.basicStyle.colorScheme` | business |
| `customAttr.basicStyle.colors` | ["#194f97", "#555555", "#bd6b08", "#00686b", "#c82d31", "#625ba1", "#898989", "#9c9800", "#007f54"] |

