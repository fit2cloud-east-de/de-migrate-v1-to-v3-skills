# 证据快照（源码摘录）

> 正式发布时 skill 不带源码。本文件把支撑每个硬结论的**源码片段**摘录固化，行号对应只读区 `dataease-1.18.27` / `dataease-3.3.1`。
> 遇到争议或版本漂移时，先看这里；需要更多上下文才回源码库。

## 1. v1 是 px 绝对定位（不是横向占位）

`dataease-1.18.27/core/frontend/src/components/canvas/components/editor/DeEditor.vue:38-41`

```
:x="getShapeStyleIntDeDrag(item.style,'left')"
:y="getShapeStyleIntDeDrag(item.style,'top')"
:w="getShapeStyleIntDeDrag(item.style,'width',item)"
:h="getShapeStyleIntDeDrag(item.style,'height')"
```

渲染值 = 设计坐标 × 缩放（同文件 :1440-1455）：

```
result[attr] = this.format(style[attr], this.scaleWidth) + 'px'
```

预览等比缩放（`Preview.vue:814-817`）：

```
this.scaleWidth = (canvasWidth) * 100 / (this.canvasStyleData.width - 8)
this.scaleHeight = this.scaleWidth
```

## 2. v1 默认画布与矩阵

`views/panel/panel.js:56-66`：

```
width: 1600, height: 900, selfAdaption: true, auxiliaryMatrix: true,
aidedDesign: { showGrid: false, matrixBase: 4 }
```

矩阵只影响吸附格宽，不进定位公式（`DeEditor.vue:1513-1532`）。

## 3. v3 渲染 = 格索引乘法，无取整

`dataease-3.3.1/core/core-frontend/src/utils/style.ts:54-58`：

```
item.style.left   = cellWidth  * (item.x - 1)
item.style.top    = cellHeight * (item.y - 1)
item.style.width  = cellWidth  * item.sizeX
item.style.height = cellHeight * item.sizeY
```

`CanvasCore.vue:1050-1053` 同式。

## 4. 两端格宽来源

大屏 10px —— `views/data-visualization/indexV3.vue:142`：`baseWidth: 10`；
刻度下限 —— `custom-component/common/DeRulerV3.vue:89-93`：

```
tickSize = 10 * Math.max(Math.floor((2000 * radio) / (rulerSize * tScale)), 1)
```

仪表板 = 容器宽 / 72 —— `views/canvas/DeCanvas.vue:221-222`：

```
baseWidth.value  = state.screenWidth / pcMatrixCount.value.x
baseHeight.value = state.screenHeight / pcMatrixCount.value.y
```

`pcMatrixCount {x:72, y:36}` 见 `store/modules/data-visualization/dvMain.ts:205`。

## 5. 挂载时坐标改写（五类风险）

`CanvasCore.vue:908-945`（checkItemPosition，节选）：

```
if (item.x < 1)        { item.x = 1 }
if (item.sizeX > itemMaxX) { item.sizeX = itemMaxX }
if (item.sizeX < 1)    { item.sizeX = 1 }
if (item.x + item.sizeX - 1 > itemMaxX) { item.x = itemMaxX - item.sizeX + 1; ... }
if (item.sizeY < 1)    { item.sizeY = 1 }
if (item.y + item.sizeY > itemMaxY.value - 1) { fillPositionBox(...) }
```

## 6. 静默失败机制

`sdk/common/src/main/java/io/dataease/utils/JsonUtil.java:26`：

```
objectMapper.configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);
```

`data_visualization_info.component_data` 为 String（16MB），服务端不解析组件树。

## 7. v1 配置加密（迁移需解密）

`core/backend/.../commons/utils/EncryptUtils.java:8-9`：

```
private static final String secretKey = "www.fit2cloud.co";
private static final String iv = "1234567890123456";
```

v3 改为每实例随机密钥（`listener/sql/CoreDataVersion5.java` 注释：“一次性迁移：把历史版本用公开 legacy 密钥写入的加密配置，重新用每实例随机密钥加密”）。

## 8. v1 登录必须 RSA

`auth/server/AuthServer.java:110-111`：

```
String username = RsaUtil.decryptByPrivateKey(RsaProperties.privateKey, loginDto.getUsername());
String pwd = RsaUtil.decryptByPrivateKey(RsaProperties.privateKey, loginDto.getPassword());
```

公钥匿名可取：`auth/api/AuthApi.java:94`（`GET /api/auth/getPublicKey`，ShiroServiceImpl:98 放行）。

## 9. API Key 签名与 30 分钟窗口

`auth/handler/ApiKeyHandler.java:63-89`（节选）：

```
signatureDecrypt = CodingUtil.aesDecrypt(signature, userKey.getSecretKey(), accessKey);
... split("|") ... accessKey 必须匹配 ...
if (Math.abs(System.currentTimeMillis() - signatureTime) > 1800000) { throw expired }
```

## 10. 图表列级同名兼容

v1 `chart_view` 历次 ALTER 摘录（`db/migration/*.sql`）：`x_axis_ext`、`y_axis_ext`、`ext_stack`、`ext_bubble`、`drill_fields`、`senior`、`view_fields`、`render`、`result_count/mode`、`chart_type`、`is_plugin`、`data_from`、`refresh_*`、`aggregate`。
v3 `core_chart_view`（`sdk/common/.../CoreChartView.java`）同名列全部存在，另多 `ext_label / ext_tooltip / ext_color / custom_attr_mobile / custom_style_mobile / sort_priority / flow_map_* / linkage_active / jump_active`。

## 11. 发布语义（为什么不能直写库）

`visualization/server/DataVisualizationServer.java` saveCanvas 注释节选：

```
1.如果是文件夹直接保存在主表中，如果是仪表板（数据大屏），主表和镜像表各保存一份
  主表仅作为权限和预览控制此时主表状态为‘未发布’
3.发布（重新发布）：将snapshot表中的所有数据复制到主表中，同时变更主表状态为‘已发布’
```

`decompressionLocalFile` 直接 `return null`（企业版空实现）。
