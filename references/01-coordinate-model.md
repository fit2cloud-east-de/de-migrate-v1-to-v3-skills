# 坐标与版式换算规范

> 所有结论均在 DataEase 1.18.27 / 3.3.1 源码中核实，行号对应只读区代码。

## 一、v1 的定位模型

| 事实 | 证据 |
|---|---|
| 组件渲染用 px 绝对坐标 | `DeEditor.vue:38-41`，`:x="item.style.left"` |
| 渲染值 = 设计坐标 × 缩放比 | `DeEditor.vue:1440-1455`，`format(style[attr], scaleWidth) + 'px'` |
| 预览为等比缩放 | `Preview.vue:814-817`，`scaleHeight = scaleWidth` |
| 默认设计画布 1600×900 | `panel.js:56-57` |
| 辅助矩阵 128×72（12.5px） | `DeEditor.vue:1510` 注释 |
| 矩阵只做吸附与占位，不参与定位 | `PGrid.vue` / `positionBox` / `auxiliaryMatrix` 均不进入 `getShapeStyle` |

结论：v1 = **固定设计画布 + px 绝对坐标 + 等比缩放**。组件可自由叠放，数组顺序即 z-order（`store/layer.js`）。

## 二、v3 的定位模型

| 事实 | 证据 |
|---|---|
| 渲染值由格索引乘法得出 | `CanvasCore.vue:1050-1053`，`left = cellWidth × (x-1)` |
| x → style 的推导**不取整** | `utils/style.ts:54-58` |
| 大屏格宽固定 10px | `indexV3.vue:142`，`baseWidth: 10`；`DeRulerV3.vue:89` 保证 ≥10 |
| 大屏整体等比缩放 | `indexV3.vue:667`，`transform: scale(tScale)` |
| 大屏适配模式 | `DePreview.vue`，`screenAdaptor ∈ keep / widthFirst / heightFirst` |
| 仪表板格宽 = 容器宽 / 72 | `DeCanvas.vue:221`；`dvMain.ts:205` `pcMatrixCount {x:72, y:36}` |
| 仪表板铺满视口 | `getCanvasStyle` 不设宽高（`utils/style.ts:196`），容器 `width:100%` |
| 仪表板默认宽高独立缩放 | `dataVisualization.ts:103`，`dashboardAdaptor: 'keepHeightAndWidth'` |

结论：v3 的坐标是**格索引**，`style.left/top/width/height` 是派生物，每次挂载由 `syncShapeItemStyle` 重算。

## 三、换算公式

### 大屏（默认目标）

```
x      = px / 10 + 1
sizeX  = w  / 10
y      = px / 10 + 1
sizeY  = h  / 10
```

画布固定，格宽恒为 10，回算 `(x-1)*10` 可精确还原原始 px，**误差 0**。

### 仪表板（仅例外场景）

```
x      = px / designWidth × 72 + 1
sizeX  = w  / designWidth × 72
y      = py / designHeight × 36 + 1
sizeY  = h  / designHeight × 36
```

只保证相对比例，不保证物理像素。换算基准必须用 v1 的 `canvasStyleData.width/height`，不是 1600×900 常量。

## 四、会被改写的五种情况

v3 挂载组件时执行 `checkItemPosition`（`CanvasCore.vue:908-945`）：

| 条件 | 改写 | 影响 |
|---|---|---|
| `x < 1` | `x = 1` | 左移 |
| `sizeX > 列数` | `sizeX = 列数` | 变窄 |
| `sizeX < 1` | `sizeX = 1` | 撑到一格（大屏 10px / 仪表板 26.67px） |
| `x + sizeX - 1 > 列数` | `x = 列数 - sizeX + 1` | **整块左移**，与邻居错位 |
| `sizeY < 1` 或 `y + sizeY` 越界 | 撑到 1 格 / 撑高画布 | 变高、出现滚动 |

**必做预检**：转换前本地模拟一次上表，输出 `position_risk.csv`。不允许静默写入。

## 五、悬浮组件的处理

| 情形 | 是否安全 | 处置 |
|---|---|---|
| 浮在其它组件之上（重叠） | 安全 | 数组顺序保持即 z-order 保持 |
| 在画布内但贴边 | 安全 | 直接换算 |
| 部分超出画布右/下边界 | 不安全 | 迁前平移进画布，或加大画布尺寸容纳 |
| 负坐标 | 不安全 | 同上 |
| 宽度 < 10px 的装饰条 | 不安全 | 改用线/形状组件，或并入背景图 |

## 六、z-order 保持

两端都按 `componentData` 数组顺序渲染，迁移时**不得重排数组**。分组（v1 `Group` / v3 `Group`）内部组件的相对顺序同样保持。

## 七、自检与校准

```bash
python scripts/de_migrate.py selftest     # 单元自测：往返、风险识别、映射、签名、RSA
python scripts/de_migrate.py calibrate    # 现场校准：实测格宽与注册表，检测版本漂移
```

遇到换算结果与预期不符（位置整体偏移）时，先跑 `calibrate`：格宽漂移会以 DRIFT 形式给出实测值，用 `plan --cell-datav <实测值>` 覆盖即可，不需要改代码。
