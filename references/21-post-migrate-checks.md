# 21 · 迁移后标准化检查（机器 + 肉眼）

> 每板 **落板/bind 完成后必须跑**（**主路径 DET2 与多源 JSON 旁路同一套，不降标**）。  
> 机器项：`scripts/de_verify_migrate.py`；对账/浏览器：`de_cdp_qa.py`；肉眼：`18`。  
> 本文件只写**可复用规则**，不含具体 board_id / 实验室 IP。  
> 覆盖：提示、可再编辑、样式、字号、图表、标题、图片/背景、几何不错位等。

---

## A. 机器检查（结构 / 配置）

对 `findById` 返回的 `canvasStyleData` + `componentData` + `canvasViewInfo`：

| ID | 检查项 | PASS 条件 | 失败常见根因 |
|---|---|---|---|
| M01 | 画布底色 | `backgroundColorSelect===true` 且 `backgroundColor` 等于 v1 `panel.color`（无则 `#ffffff`） | select=false → dataV 固定 `#1a1a1a` |
| M02 | 画布背景图 | v1 有 `panel.imageUrl` 时：`backgroundImageEnable` 且 `background` 为 `/static-resource/…` | 未上传 / 未重传 |
| M03 | 主题 | `dashboard.themeColor` 与 v1 一致；**v1 未声明时必须 light**（禁止回落模板 dark） | 套了 dark 模板 |
| M04 | 富文本字号 | 每个由 v-text 迁来的 `rich-text`：`textValue` 含 `font-size:`；**禁止**字面量 `&lt;br&gt;` / `&amp;nbsp;` | 只写了 `style.fontSize`；`<br>` 被 escape |
| M05 | 富文本色/字重 | 若 v1 `v-text.style` 有 color/fontWeight，HTML 中应出现对应值；框高不够应抬升避免裁切 | 未走 `vtext_to_rich_html` / `fit_rich_text_style` |
| M06 | Picture | `propValue` 为对象且含 `url`；建议有 `style.adaptation` | propValue 字符串 |
| M07 | 组件卡背景 | v1 `commonBackground.enable`+outerImage 的组件，v3 对应 `backgroundImageEnable`+`outerImage` | 只迁了画布底 |
| M08 | 地图 | `type=map` → `render=antv` 且 `customAttr.map.id` 非空（中国全国为 `156`） | 残留 areaCode / echarts |
| M09 | 渲染注册 | `map`/`pie-rose`/`area-stack`/`line`/`bar*` 等 → `render≠echarts`（indicator/rich-text 用 custom） | 白板 |
| M10 | 类型映射 | 无 `line-stack`/`text` 残留（应为 area-stack / indicator） | INNER_MAP 未跑 |
| M11 | 坐标轴 | 折线/面积/柱：`customStyle.xAxis/yAxis` 均含完整 `axisLine.lineStyle.style` | v1 缺 axisLine → G2 挂轴 |
| M12 | 轴精度 | 若存在 `axisLabelFormatter.decimalCount` 或非空 `suffix`，则 `type≠auto`（应为 value） | 11.1111…% |
| M13 | 指标卡样式 | `type=indicator` → 存在 `customAttr.indicator.color` 与 `fontSize`；`indicatorName` 同理 | 未映射 quota*/dimension* |
| M14 | compareCalc | 所有 yAxis/yAxisExt 字段含 `compareCalc.type` | 指标卡 NPE |
| M15 | 中文展示名 | 指标卡 yAxis[].name 不得整段等于 originName（若 v1 有中文名） | enrich 盖名 |
| M16 | 排序保真 | 轴字段 `sort` 与 v1 一致（含 `none`）；不以「时间维」为由改写 | 曾强制 year→asc |
| M17 | getData | 每个绑定视图 `chartData/getData` code=0 | 字段未映射 |
| M18 | 预览 URL | 报告中为 `#/preview?dvId=&dvType=dataV` | 误用 dvCanvas |
| M19 | 图例色 | 需图例的视图：`customStyle.legend.color` 有值（v1 `textStyle.color` 必须展平） | 只留 textStyle → antv 读空 → 白字 |
| M20 | 悬浮提示 | `tooltip` 有 `color`+`backgroundColor`（禁白底白字）；`map`/`bubble-map` 须有非空 `seriesTooltipFormatter` | 缺色白字；地图无 formatter → 悬浮空白 |
| M21 | 内边距/白边 | 组件 `commonBackground.innerPadding` 四边均为 0（或与 v1 一致）；Picture 不得 `backgroundColorSelect=true` 且色为白 | 默认 12 挤图；白底冒边 |
| M22 | 图表标题 | 非指标卡：`customStyle.text.fontSize` 为 number；`titleShow` 与 `show` 一致 | 字符串字号/不同步 → 框标题丢 |
| M23 | 明细表样式 | `type=table-info` → 存在 `customAttr.tableHeader.tableHeaderBgColor` 与 `tableCell.tableFontColor` | 只留 tableColor |
| M24 | 无 orphan 视图 | 每个非 rich-text 的 `UserView` 组件 id 均在 `canvasViewInfo` | decompression 丢 map/scatter |
| M25 | 刷新间隔 | 每个绑定视图 `refreshTime` 为 1–3600 的 int（可关 refreshViewEnable） | null → 编辑换轴报「请输入正确数值」 |

**机器门禁**：M01–M14、M17、M19–M25 全 PASS 才允许进入肉眼验收；M15/M16 按板约定。

---

## B. v1 对账门禁（`de_cdp_qa.py` · api-parity）

| ID | 检查项 | PASS 条件 |
|---|---|---|
| P01 | 组件数量 | UserView/Rich/Picture/RectShape **不得少于** v1 |
| P02 | 几何 | 同类型最近邻 left/top 命中；宽高偏差 ≤8px 或 8% |
| P03 | 排序 | 各轴 `sort` **与 v1 逐字段一致**（`none` 保持 `none`，**禁止**擅自改 year→asc） |
| P04 | 同环比 | v1 `compareCalc.type≠none` 必须原样保留 |
| P05 | 标题 | 指标卡有 title；图 `text.show` 时 title 非空 |
| P06 | 可编辑换数 | `refreshTime∈[1,3600]` 且 `getData` code=0 |
| P07 | 百分比标签 | v1 `label.formatter` 含 `%` 或轴/`axisLabelFormatter` `suffix=%` → v3 `labelFormatter`/`quotaLabelFormatter`/轴格式须带 `suffix=%` |

---

## C. CDP/浏览器门禁（`de_cdp_qa.py` · selenium）

| ID | 检查项 | PASS 条件 |
|---|---|---|
| C01 | 预览可开 | 有正文、无「无权/不存在」；落盘 `preview_<id>.png` |
| C02 | 图表渲染 | `canvas+svg≥1`；无「获取数据异常」短文案 |
| C03 | 控制台 | 无 SEVERE（忽略 favicon 等噪音） |
| C04 | 编辑器 | 打开 `#/dvCanvas` 不出现「请输入正确数值」 |
| C05 | 标题可见 | 预览 DOM 文本含各视图标题（前 6 字） |

**自检门禁**：M 门 + P01–P04/P06/P07 + C01/C02/C04/C05 全 PASS。

---

## D. 肉眼检查（摘要，细则见 18）

| ID | 检查项 |
|---|---|
| V01 | 相对位置 / 居中与 v1 一致 |
| V02 | 标题字号目视接近（对照 M04） |
| V03 | 指标卡数字色/名称色接近 v1 |
| V04 | 图例、标签、tooltip |
| V05 | 图片与装饰层可见、对比度足够 |
| V06 | 地图有填色；折线/面积有坐标轴刻度 |

---

## E. 实验室卫生（禁止污染正式环境）

```bash
# 只扫描草稿（config/out 均在 skill 外工作区）
python scripts/de_cdp_qa.py --config <工作区>/env/config.lab.json --scan-drafts --out <工作区>/runs/qa

# 删除非 keep 的 MIG/试用板（必须 --i-am-lab，且仅实验室 config）
python scripts/de_cdp_qa.py --config <工作区>/env/config.lab.json --cleanup-drafts --i-am-lab \
  --keep-id <id1>,<id2>,... --out <工作区>/runs/qa
```

客户正式环境的 `config.json` **禁止** `--cleanup-drafts`。

---

## F. CLI

```bash
# 结构门禁
python scripts/de_verify_migrate.py --config <工作区>/env/config.json --board-id <id> --zip <v1.zip>

# 完整自检 = 结构 + v1对账 + CDP
python scripts/de_cdp_qa.py --config <工作区>/env/config.json \
  --board-id <id> --zip <v1.zip> --out <工作区>/runs/<run>/qa
```

退出码：有 FAIL → 1；全 PASS → 0。
