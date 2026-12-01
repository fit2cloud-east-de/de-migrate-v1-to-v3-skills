# 18 · 验收：与 v1 视觉/数据一致（硬门槛）

> **通过标准**：图片、相对位置、居中、样式、数据、提示、RGB、图例、标签、展示文字等，均须与 v1 **一致**。  
> 任一 A 类项失败 → 该看板迁移 **不通过**，禁止标「完成」。

## 1. 验收物

| 产物 | 路径约定 | 用途 |
|---|---|---|
| v1 基线截图 | `out/baseline/v1/<看板名>.png` + `.meta.json` | 唯一对照原件（含画布宽高、组件数、panelId） |
| v3 预览截图 | `out/baseline/v3/<看板名>.png` | 同视口、同缩放比对 |
| API 取数报告 | `out/reconcile/<看板名>-getdata.json` | 每图 `chartData/getData` code=0 与样例值 |
| 对账结论 | `out/reconcile/<看板名>.md` | A/B 分类问题列表 |
| 汇总 | `out/reconcile/summary.md` | 全量附件 |

基线必须在改 v3 **之前**冻结；之后只追加 v3 截图与对账，不覆盖 v1 基线。

## 2. 检查清单（逐项勾选）

### A 类 · 版式与视觉（必须修到过）

| # | 项 | 如何判 | 常见根因 |
|---|---|---|---|
| A1 | 画布宽高比 | meta 宽高与 v3 canvasStyle 一致；整板不裁切 | width/height 未从 v1 带入 |
| A2 | 相对位置 | 各组件左上角相对关系与 v1 一致（允许 ≤1 格网格误差） | style.left/top 或 x/y 丢失 |
| A3 | 居中/对齐 | 标题、指标、分组相对画布或父容器的居中方式一致 | textAlign / hPosition / vPosition |
| A4 | RGB / 色板 | 背景色、系列色、文字色目视一致（取色差 ΔE 明显则失败） | backgroundColor、basicStyle.colors、theme |
| A5 | 图例 | 有无、位置、朝向、文字 | customStyle.legend |
| A6 | 标签 | 数值/类目标签显隐、格式、位置 | customAttr.label |
| A7 | 提示（tooltip） | 悬停文案字段与格式 | customAttr.tooltip |
| A8 | 展示文字 | 标题、富文本、静态文案一字不差 | 文本组件 / title |
| A9 | 图片/背景图 | 资源在、尺寸与裁剪方式一致 | 静态资源未先迁移、URL 死链 |
| A10 | 样式杂项 | 边框、圆角、透明度、字体 | commonBackground / border* |

### B 类 · 数据（必须修到过）

| # | 项 | 如何判 | 常见根因 |
|---|---|---|---|
| B1 | getData | 每 UserView `code∈{0,200}` | 字段 id 未映射、缺 basicStyle |
| B2 | 数值一致 | 抽样 TopN / 合计与 v1 同过滤条件下一致 | 数据集绑错、聚合不同 |
| B3 | 类目/维度文案 | 轴标签、地图区域名与 v1 一致 | 字段映射错、地图包缺失 |
| B4 | 空态 | v1 有数而 v3 空 → 失败；两端同事空可标「数据源空」 | state=prepare、未 publish |

### C 类 · 可记录但不阻断「版式验收」的差异

仅当用户书面接受时下调：动画引擎差异、抗锯齿、滚动条皮肤、`line-stack`→`area-stack` 的面积填充语义差。  
**不得**把 A/B 项降为 C。

### 深色大屏 RGB 特别说明

v1 标题色常为深青绿（如 `#0C654C`），依赖**背景图/装饰层**才可读。若 v3 背景未生效就强行贴同色，会「RGB 一致但人眼看不见」。  
对账顺序：先 A9 背景/图片 → 再 A4 RGB；背景未就绪时允许临时提亮并在报告注明，**背景就绪后必须改回 v1 色再验收 A4**。  
详见 `19-gap-analysis-and-lessons.md`。

## 3. 执行顺序（每个看板）

1. CDP/浏览器打开 v1 预览 → 截全画布基线。  
2. 跑通 `de_app_pipeline` pilot/bind，确认 getData 全绿。  
3. 打开 v3 大屏同分辨率截图。  
4. 按 A1–A10、B1–B4 填 `out/reconcile/<看板名>.md`。  
5. A/B 有红项 → 改 DET2 或 patch `saveCanvas`/`chart/save` 后重截，**禁止**只改报告措辞。  
6. 用户肉眼确认「与 v1 一致」后，该板才算验收通过。

## 4. 对账报告模板

```markdown
# 对账：<看板名>
- v1 panelId: …
- v3 boardId: …
- 基线: out/baseline/v1/….png
- v3: out/baseline/v3/….png

## A 版式
| ID | 结果 | 说明 |
| A1 | PASS/FAIL | …

## B 数据
| viewId | 标题 | getData | 抽样 |
| … | … | 0 | 北京 78.7 … |

## 结论
- [ ] 通过（A/B 全 PASS）
- [ ] 不通过（列出必修项）
```

## 5. 回归时用源码

视觉字段对不上时，到挂载源码里追：

- v1 图表样式：`references/dataease-1.18.27` 内 chart 的 `customAttr` / `customStyle`  
- v3 渲染：`references/dataease-3.3.1` 内同名组件 default + `chart-view`  
- 差异记入 `references/04-component-map.md`，并回写 convert 映射，而不是单板手改了事
