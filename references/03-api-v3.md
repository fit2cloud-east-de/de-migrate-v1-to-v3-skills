# v3 接口速查（DataEase 3.3.1 企业版）

## 敏感接口的整包加密（数据源相关，已实测）

`/datasource/save|update|validate|getSchema`、`/engine/save` 等被 `@ConfigurationSecurity(encryptedRequest=true)` 保护，**整个请求体必须加密**（`ConfigurationTransport.java`）：

```
1) GET /configurationKey?path=/datasource/save
   -> {version:1, requestId, publicKey}     （requestId 一次性，2 分钟有效）
2) aesKey = 32B 随机；iv = 12B 随机
3) ciphertext = AES-256-GCM(aesKey, iv, bodyJson)
   AAD = "dataease:configuration:v1\n" + path + "\n" + requestId   ← 少了必失败
4) encryptedKey = RSA-OAEP-SHA256(aesKey, publicKey)
5) POST 目标接口，body = {version:1, requestId, encryptedKey, iv, ciphertext(base64=密文+tag)}
```

另外：`configuration` 字段本身还要 **Base64** 一次（服务端 `restoreConfiguration` 会 decode），否则 500。

## 数据源迁移实测结论

| 步骤 | 结果 |
|---|---|
| v1 配置解密 | 该环境是 **Base64 明文 JSON**（首字节 `{`），不是 AES；两种形态都要兼容 |
| v3 创建 | 成功，返回雪花 id；重名报"资源名称已存在" |
| 连接状态 | 两个数据源 `status=Error`——v1 的 host 是容器名（`mysql`）/内网地址，v3 侧不可达 |

## 数据集创建的三步链路（实测打通，`datasets` 子命令已固化）

| 步骤 | 接口 | 入参要点（踩过的坑） |
|---|---|---|
| 1 预热 | `POST /datasource/getTables` `{datasourceId}` | **必须先做**，否则反射报"数据集表不存在"（服务端校验表在缓存清单里） |
| 2 反射 | `POST /datasetData/tableField` | 表名放 `info` JSON 里：`{type:"db", info:'{"table":"xx"}', datasourceId, isCross:false}`；传顶层 `table`/`tableName` 都 500 |
| 3 创建 | `POST /datasetTree/create` | **必须带 `union` 树**（表信息在 `currentDs` 里，不是传 `info`）；节点与每个字段都要**唯一雪花 id**，字段补 `checked:true / datasetTableId / datasourceId`——缺任何一样，创建虽成功但打开数据集报「异常无法使用」 |

union 结构（照抄前端 `DatasetTableDetails.vue` 的构造）：

```json
{"nodeType":"dataset","name":"…","pid":"0","isCross":false,
 "union":[{"currentDs":{"id":<雪花>,"datasourceId":<ds>,"tableName":"xx","type":"db",
                        "info":"{\"table\":\"xx\",\"sql\":\"\"}"},
            "currentDsFields":[<反射字段+补id等>],
            "childrenDs":[],"unionToParent":{"unionType":"left","unionFields":[]}}],
 "allFields":[同上字段]}
```

验证方式：`POST /datasetTree/get/{id}` 回读正常 + `POST /datasetData/previewData`（**必须传 union，不能只传 id**）能出数据行。

环境前提：**数据源在 v3 侧真实可达且含目标表**。v1 业务库若只在 v1 容器网络内（host 是容器名、3306 不对公网开放），先打通网络或提供可达地址，否则 db 型数据集全部 miss（命令会逐个具名报告，不会静默）。

## 目录树还原（数据集分组 / 看板目录，实测可用）

目标：v1 的分组层级在 v3 中逐级一致，v3 原有文件夹保留。

| 动作 | 接口 | 要点 |
|---|---|---|
| 读 v1 分组树 | `POST /dataset/group/tree`、`POST /panel/group/tree` | 分组节点 `type=group`，看板目录 `nodeType=folder` |
| 归属映射 | `POST /dataset/table/listAndGroup` | 每条表带 `sceneId` → 逐级向上找 pid 拼出路径 |
| v3 建分组 | `POST /datasetTree/create` `{name, pid, nodeType:"folder"}` | 同名同父已存在则**复用**，不要重复建（会报"资源名称已存在"） |
| v3 移动归属 | `POST /datasetTree/move` `{id, pid}` | 移动后必须重新读树校验 |
| 看板归属 | `saveCanvas` 的 `pid` 指向目标目录 id | 目录同样用 `dataVisualization` 的目录节点 |

**树匹配不能用 `pid` 字段**：v3 的树节点可能不带 `pid`，要按 `children` 层级递归、把父节点 id 传下去匹配。

## SQL 型数据集（当前已知缺口，待补）

- v1 SQL 数据集：`info = {"sql": "..."}`,`type=sql`，字段用 `POST /dataset/field/list/{tableId}`。
- v3 `POST /datasetData/previewSql` 直接调会 500（入参结构未匹配）；用列表字段直构 `union` 创建时报
  `Illegal base64 character 20`——服务端 `DatasetUtils.dsDecode` 会对 `extField=EXT_CALC` 的 `originName`
  做 base64 解码，字段元数据里 `extField` 的取值必须与真实含义一致（计算字段才置 CALC 并 base64 编码表达式）。
- 结论：db 型数据集已跑通；SQL 型需按上面规则构造 `extField` 后再建，未验证前单列缺口，不要混入"已完成"。

## 大屏迁移配方（v1 板 → v3 大屏 JSON，端到端实测）

> 一句话：**用"界面建的板"当字段模板，只用 v1 的真实数据覆盖坐标与内容**。
> 字段不全时前端渲染会静默抛错（服务端返回 200），所以"接口成功"绝不等于"能看见"。

### 一、四个决定成败的字段

| # | 项 | 要求 | 缺失表现 |
|---|---|---|---|
| 1 | 组件字段完整度 | **36~37 个字段**（含 `canvasId:"canvas-main"`、`sizeX/sizeY`、`commonBackground`、`category`、`name`、`render`、`linkage`、`matrixStyle`、`aspectRatio`…） | 渲染抛错 → 「内容加载失败，请重新打开」 |
| 2 | canvasStyleData | **39 个键**（含 `dvType`、`themeId`、`fontFamily`、`backgroundType`、`backgroundColor`、`refresh*`、`dashboardAdaptor`） | 预览适配代码取 undefined → 同上 |
| 3 | 图表字段 | `xAxis`/`yAxis` 内每个字段必须带 **`datasetGroupId` = 数据集 id**，且 `checked=true`、`columnIndex` 递增 | 前端判字段无效 → 不查询 → 显示 `chart-list-empty` 空态图 |
| 3b | 图表数据来源 | `canvasViewInfo` 条目必须显式写 **`dataFrom:"dataset"` + `chartType:"private"` + `aggregate:true`**（模板取自 rich-text 条目时这三项是 `null`） | 部分类型（pie-rose/word-cloud/table-info/bar 等）**静默不取数**：整板只有条形图出数，其余空白；补上后取数请求从 8 条涨到 33 条 |
| 4 | 组件状态 | `state` 必须为 **`"ready"`**（模板默认给的是 `"prepare"`） | 字段全对也不取数（不发 `chartData/getData`） |

### 二、六个转换规则（决定"像不像"）

| 对象 | 规则 | 踩过的坑 |
|---|---|---|
| **坐标** | 用 v1 `component.style` 里的**绝对像素** `left/top/width/height`，不要用网格 `x/y/sizex/sizey` | 网格值只是编辑器栅格，直接当像素会全错位 |
| **图片** | `propValue` 必须是**对象** `{"url": "data:image/png;base64,…"}`，且**用 data URI 内嵌** | ① v3 源码读 `propValue?.url`，传字符串读不到；② `/static-resource/xxx` 需鉴权返回 **401**，前端加载不到 |
| **画布背景** | 取 v1 `panelStyle.panel.color`（本例 `#F0F5FB`），并设 `themeId="10001"`(亮色)、`backgroundType="color"` | 硬编码深色背景 → 与 v1 观感完全两样 |
| **文本样式** | v1 `style` 的 `fontSize/color/fontWeight/textAlign/lineHeight` 注入 HTML 内联样式；**空值必须跳过**；无 `<p>` 要包一层 `<p style="…">` | ① 只搬文字不搬样式 → 字号颜色全丢；② v1 的 `lineHeight` 常为空串，注入成 `line-height:`（空值）会让**行高塌陷、文字上半被裁** |
| **文本容器高度** | 容器高度给足：`max(原高 × 3, 60px)`，**top 不动、只向下扩展** | v3 富文本容器会**裁切**超出高度的内容（v1 允许溢出），v1 的高度常只够一行 → 标题第二行被吃掉；**不能靠上移容器**解决（会压住卡片边框/相邻元素，反而更像"被遮一半"） |
| **卡片外观** | 图表组件 `style` 补 `backgroundColor:"#ffffff"`、`borderWidth:1`、`borderColor:"#dbe4ef"`、`borderRadius:4` | 无白底边框 → 浅色板上"没有卡片感" |
| **标题** | 图表 `label`/`title` 用 v1 `chart/view/get` 返回的 `title`（如「"端午奇妙游" 节目关注度」） | 用组件名 → 每张图顶部都写「用户视图」 |

### 三、通用步骤（可照抄执行）

1. **备模板**（一次性）：界面建一块最小板（1 个富文本）→ 保存 → 发布 → `findById` 读回三套：
   `canvasStyleData`(39 键)、`componentData[0]`(36~37 字段)、`canvasViewInfo` 任一条目(65 字段)。
   **落盘缓存到 `out/template/field_templates.json`**，不要每次依赖某块板存活。
2. **读 v1 板**：`panel/group/tree` 定位 → `panel/group/findOne/{pid}` 取 `panelData`(组件) + `panelStyle`(画布样式)。
3. **换组件**：逐个 `deepcopy(组件模板)`，只覆盖
   `id / x / y / sizeX / sizeY / label / state="ready" / style{left,top,width,height}/ propValue`，其余字段原样保留。
4. **分类型填内容**
   - `v-text` / `de-rich-text` → `UserView` + `innerType:"rich-text"` + `render:"custom"`，`propValue={textValue: html, urlList: []}`
     ；样式注入时**跳过空值**（尤其 `lineHeight`），并把容器高度设为 `max(原高×3, 60px)`（top 不动，只向下扩）
   - `user-view` → `UserView` + 映射后的图表类型；`propValue={textValue:"",urlList:[],innerType,render}`
   - `Picture` → `propValue={"url": <data URI>}`
   - 其余按 `map_component_name` 映射
5. **绑图表**：`chart/view/get/{viewId}/{panelId}` → `tableId` → `dataset/table/get` 拿表名 →
   v3 数据集 `MIG-<表名>` → `datasetTree/get` 取 `allFields` → **逐字段补 `datasetGroupId/checked/columnIndex`** →
   `xAxis`=维度(`groupType='d'`)、`yAxis`=度量(`groupType='q'`)、`viewFields`=全部、`tableId`=数据集 id。
6. **画布样式**：`canvasStyleData` 用模板(39 键)，覆盖 `width/height`(v1 画布尺寸)、`backgroundColor/background`(v1 panel.color)、`themeId:"10001"`。
7. **写入**：`componentData` 用 **`json.dumps(..., separators=(",",":"))`**（紧凑！带空格会导致服务端 `"id":"x"` 匹配失败、图表关联全丢）；
   `canvasViewInfo` 键 = 组件 id 字符串；`saveCanvas` 的 `pid` 指向 v1 对应目录。
8. **发布**：`updatePublishStatus {id, name, status:1, type:"dataV", activeViewIds:[图表id]}`。
   **不发布则 `tree` 里没有、`findById(core)` 报 403「该资源未发布」**，平台看不到。
9. **校验**：CDP 打开 `#/screen/index?dvId=<id>` → 等画布出现（`innerText` 含看板标题）→ 截图 →
   同时监听 `chartData/getData` 是否 200（有=真取数；只有 `chart-list-empty` 资源=空态）。

### 四、脚本要点（`scratch/migrate_board_full.py`）

- 幂等：建板前先查 `tree`，**同目录同名旧板先 `deleteLogic`**，否则报"资源名称已存在"。
- **别把模板板当成普通旧板删掉**——早期脚本按名清理，把模板板一起删了导致后续跑挂；模板必须落盘缓存。
- 组件 id：`int(time.time()*1000)*1000 + seq`（雪花形态、唯一、数值字符串）。
- 图表类型映射用 `map_chart_type`（`bar-horizontal / bar / line / pie-rose / table-info / word-cloud / scatter` 均已 verified）。


### 六、批量迁移的三个坑（10 块板实测）

| 坑 | 现象 | 对策 |
|---|---|---|
| **逻辑删除仍占名** | 同一环境反复建同名板，`saveCanvas` 报「资源名称已存在」，而 `tree` 里查不到该板 | `deleteLogic` 只是逻辑删除，名称仍被唯一索引占用；catch 后把名称改为 `<name>_2/_3` 重试（脚本已内置，最多 5 次） |
| **建目录也走 saveCanvas** | 报"资源名称已存在"时看起来像建板失败，实际是 `ensure_dir` 建目录失败 | 建目录必须单独处理重名：已存在则重读 `tree` 按路径取 id；再不行才用带后缀的名字 |
| **同名板跨目录互相删除** | v1 有 4+4 块同名看板，批量时后建的把先建的删了 | 幂等清理必须按「**父节点 id**」匹配：v3 树节点**不带 `pid` 字段**，要 walk 时把父 id 传下去 |

另：v3 树含根节点「默认组织」，目录 key 必须**剥掉根节点名**再比对，否则会重复建目录（实测建出过 `Dashboard_2MIG`）。

**批量脚本**：`scripts/de_batch_boards.py`（按 v1 panel id 定位、目录自动补齐、同名自动改名）


### 八、三类"图表转圈/空白"的根因（实测定位）

| 现象 | 根因 | 修法 |
|---|---|---|
| **整板图表一直转圈或全空** | 图表类型判断错了：v1 部分板（如 GDP）的 `user-view.propValue` **没有 `innerType`**，若默认成 `table-info`，v3 会一直等表格配置 | **类型必须以 `POST /chart/view/get/{viewId}/{panelId}` 返回的 `type` 为准**，`propValue.innerType` 只作兜底 |
| **该有背景图的板变成纯色** | v1 是 `panel.backgroundType="image"` + `panel.imageUrl`（**base64 字符串**），只取 `panel.color` 会把背景图丢掉 | `canvasStyleData` 同时写：`backgroundType:"image"`、`backgroundImageEnable:true`、`background:<data URI>` |
| **个别图表仍空白** | 这些类型除 xAxis/yAxis 外还需各自配置 | 见下 |

需额外配置的类型（当前已知，按实测收敛）：
- ✅ `pie-rose` / `word-cloud` / `table-info` / `bar` / `line` / `scatter` / `bar-horizontal`：补 `dataFrom:"dataset"` 后**均已出数**，无需额外配置
- ⚠️ `map`（地图）：条目已有 `customAttr.areaCode`（如新疆 `156650000`）、字段与数据集，仍空白 → 说明 v3 渲染地图还依赖**环境侧的 geo 数据**（区域边界文件），不是 JSON 能补的
- ⚠️ `indicator` / `text`（数字指标）：条目已有度量字段与 `dataFrom`，仍空白 → v3 的指标组件有独立配置结构（模板取自富文本时不完整）

**这两类的最快解法（推荐，同样用模板法）**：在 v3 界面里手工拖一个「地图」/「指标」组件、绑好数据集并让它正常显示 → `findById` 读回该条目 → 作为这两类的专用模板（`view_samples.json` 里存起来），再用真实数据覆盖。不要凭猜测补字段。

判定方法：截图看是否 `loading-mask` 归零 + `chartData/getData` 是否 200；两者都正常但仍空白，就是该类型的配置缺失，不是数据问题。


### 十、v3 图表类型可渲染性（实测清单 + 降级策略）

**实测结论**：同一块板、同一个数据集、条目结构完全一致（逐字段 diff 为 0 处差异），但**只有部分 type 能渲染**：

| 能稳定渲染 ✅ | 结构相同但空白 ❌ |
|---|---|
| `bar-horizontal`、`line`、`scatter`、`pie`、`table-normal`、`rich-text` | 早期 CDP 模板坑；DET2 主路径见 `chart-type-map`（`line-stack`→`area-stack`，map/pie 强制 antv） |

说明：`bar-horizontal` 出数、`bar` 空白，二者配置几乎一致，差异只在 `type` —— 说明这些类型的渲染器依赖各自的专属配置结构，而我们从"富文本条目"继承的模板不含这些，**不是数据问题**（`chartData/getData` 全部 200）。

**降级映射（保证"有图有数据"，代价是视觉与 v1 不完全一致）**：

```python
FALLBACK = {
  "bar": "bar-horizontal", "bar-stack": "bar-horizontal",
  "bar-stack-horizontal": "bar-horizontal", "word-cloud": "bar-horizontal",
  "indicator": "bar-horizontal", "text": "bar-horizontal",
  "map": "bar-horizontal", "liquid": "bar-horizontal",
  "line-stack": "area-stack", "area-stack": "area-stack",
  "pie-rose": "pie", "pie-donut": "pie",
  "table-info": "table-normal",
}
```

取舍原则：
- **内容优先**（默认）：先降级，保证每块板没有空白、数据全部可见；`loading-mask=0` 且 `getData` 200 作为验收线。
- **保真优先**（客户要求外观一致时）：必须先在 v3 界面手工拖出该类型图表并绑好数据，`findById` 读回**该类型的真实条目**作为专用模板，再用真实数据覆盖——这是唯一可靠路径，不要凭猜字段。


### 十二、图表必须用「v3 原生条目模板」（本日最关键的修复）

**不要用 v1 的 `customAttr` / `customStyle` 覆盖 v3 条目**——两套结构完全不同：

| | v1 | v3 |
|---|---|---|
| customAttr | `color / tableColor / size / label / tooltip / totalCfg` | `basicStyle / misc / label / centerContent / tooltip / tableTotal / tableHeader / tableCell / indicator / indicatorName / map` |
| customStyle | `text / legend / xAxis / yAxis / yAxisExt / split` | `text / legend / xAxis / yAxis / yAxisExt / misc`（且 xAxis 内含 `nameShow/color/fontSize/axisLabel{lengthLimit,showTick}/axisLine`） |

覆盖后渲染器读不到必需字段 → `chart.data` 为空 → `drawChart` 里 `if (!chart?.data?.data?.length) return` 直接不画。**表现就是"空白但不报错"**。

**采集 v3 原生模板的方法（已打通）**：
1. 打开任意大屏编辑器（`#/dvCanvas?dvId=...`）
2. 点顶部「图表」(637,46) 展开面板；左侧分类在 `x=672`，y 依次为：指标 90 / 表格 123 / 线面图 156 / 柱条图 189 / 分布图 222 / 地图 255
3. 分类下图标是 `DIV.ed-col.item`，网格中心 `x=783 / 878 / 974`，`y=133 / 166 / 199`
4. 把图标**拖到画布**（`mouse.move→down→逐段move→up`），图层"大屏区域(N)"递增即成功
5. 点「保存」（编辑已有板不会弹确认框）
6. **读 `resourceTable:"snapshot"`**（编辑态保存进 snapshot，读 core 看不到刚拖的组件——这是最容易误判"没保存"的地方）
7. 从 `canvasViewInfo` 里取该 type 的条目，检查 `customAttr` 是否含 `basicStyle`（含才是 v3 原生结构），存进 `out/template/view_samples.json`

**已采集**：`bar / indicator / map / table-info / pie-donut / area / rich-text`
生成时按 type 取对应原生模板，只覆盖 `id / title / tableId / xAxis / yAxis / viewFields`。

### 十三、图表内部标题必须关闭

v1 的看板标题通常由**独立的 v-text 组件**承担，图表自身标题不显示。迁移时若把 `title` 也设成 v1 chart 的 title，v3 会再画一遍 → **与文本组件重叠成"双影"**。
处置：`customStyle.text.show = false` + `title = ""`，让 v-text 负责显示。

### 十四、文本容器高度不要过度加高

为防裁切把高度设成 3 倍会**压住相邻文字**（实测阿勒泰多行标题重叠）。经验值：`max(原高 × 1.6, 原高 + 6)`。


### 十六、大屏迁移管道（面向 200+ 张的规模化做法，替代"逐块调"）

**为什么之前做不完（教训）**：把大屏当成"逐块手工修"的活 —— 每张板试错、每次只解决眼前那一个图表。
图表配置不是死数据，而是 **v1 语义 → v3 语义的映射问题**；映射规则没建起来，板子一多必然崩。

**管道的三个组件**（`scripts/` 下，全部代码化、无手工步骤）：

| 组件 | 职责 | 关键设计 |
|---|---|---|
| `de_chart_map.py` | **v1 图表配置 → v3 图表配置**的确定性转换 | 一套 `build_view()` 覆盖全部类型；配色/字号/标签/坐标轴/地图区域/指标逐项映射 |
| `de_board.py` | 单板 → v3 大屏（组件+图片+数据绑定+归目录+发布） | 幂等；模板来自缓存；类型不降级 |
| `de_verify_boards.py` | 批量验收（静态+渲染+与 v1 对账+截图） | 输出 `verify_report.json`，只列失败项 |

**规模化的两个支点**（这是能撑住 200 张的原因）：

1. **v3 的 `customAttr` 是统一超集结构** —— `bar / map / indicator / table-info` 的 keys 完全相同
   （`basicStyle / misc / label / centerContent / tooltip / tableTotal / tableHeader / tableCell / indicator / indicatorName / map`）。
   因此只需**一套原生模板作基底**，按 `type` 改值即可覆盖所有图表类型，**不需要为每个类型单独采集**。
2. **类型映射表（`TYPE_MAP`）+ 语义映射（`build_view`）** 一次性写对，与板子数量无关。
   `bar→bar / bar-horizontal→bar-horizontal / pie-rose→pie-rose / map→map / text→indicator …` 全部**不降级**。

**批量执行（200 张同此）**：

```bash
python scripts/de_batch_boards.py           # 按 v1 目录树逐块迁移（自动补目录、同名改名、发布）
python scripts/de_verify_boards.py --shot   # 静态+渲染验收，输出失败清单与截图
```

**验收口径（程序判定，不看人眼）**：
- 每个图表条目：有 `tableId` + `yAxis`（`indicator/liquid` 不要求 xAxis）+ `customAttr.basicStyle`
- 页面：`loading-mask = 0` 且 `chart-empty = 0`
- 与 v1 对账：组件数、图表数一致（同名板按组件数就近匹配）
- 任一不满足即列入 `verify_report.json` 的 `issues`，人工只处理这份清单

**已修掉的规模化阻塞点**：
- 图表类型曾经降级（map→bar 等），导致"类型不对"→ 现按 `TYPE_MAP` 原样映射
- 图表内部标题与 v1 文本组件重复渲染成"双影"→ `customStyle.text.show=false` + `title=""`
- 文本容器裁切/重叠 → 高度 `max(1.6x, +6)`，宽度按可见字数估算补到 1.25~1.6x
- 静态资源 401 → 图片用 data URI 内嵌
- 图表背景：v1 组件本就透明无边框，**不要自加白底**


### 十七、全面检查：必须做"像素级空白检测"（假验收教训）

**教训**：`loading-mask = 0` + `chart-empty = 0` 不等于"图画出来了"。
v3 的图表在数据为空时于 `drawChart` 里直接 `return`（源码 `if (!chart?.data?.data?.length) return`），
页面不报错、loading 归零、DOM 里也没有空态元素 —— **只有看图才发现是空白**。
10 块板"通过验收"却仍有 63 处空白，就是被这种假验收放过去的。

**正确做法（`scripts/de_blank_check.py`）**：
1. 画布容器取 **`.dv-preview`**（注意：不是图表自己的 `canvas`，取错会让坐标整体偏移、全部误判为空白）
2. 从 `componentData` 取每个 `UserView`（排除 `rich-text`）的 `style.left/top/width/height`，
   按 `预览尺寸 / 画布尺寸` 换算成截图像素框
3. 裁剪该区域 → 统计**颜色种类数**与**非主色像素占比**
4. 判定：`颜色种类 < 12` 或 `非主色占比 < 1.2%` → 空白

**验收口径（四项全过才算通过）**：

| 项 | 判定 |
|---|---|
| 配置完整性 | 每个图表条目有 `tableId` + `yAxis` + `customAttr.basicStyle`（`indicator/liquid` 不要求 xAxis） |
| 数量对账 | 组件数、图表数与 v1 一致（同名板按组件数就近匹配） |
| 渲染状态 | `loading-mask = 0`、`chart-empty = 0` |
| **像素内容** | **每个图表区域非空白**（本项才是硬标准） |

**已知缺口**：`indicator`（v1 的 `text`）——v1 的 `/chart/view/getData` 对该类型返回 `data.data = null`，
拿不到数值，v3 的 indicator 渲染器又依赖内部状态，因此仍空白。
可选解法：改为"程序聚合取数 + 富文本渲染大数字"（视觉与 v1 一致，且不依赖 indicator 渲染器）。


### 十八、地图必须换算 areaId（全国 = 156，不是 9 位码）

**现象**：阿勒泰地图能显示（省级），GDP / 双碳的地图全空白。

**根因**：v3 的 geo 文件按 `/map/{国家码}/{areaId}.json` 取：
- 省级：`/map/156/156650000.json`（新疆）→ **存在，24 个区域**
- 级联写 v1 的全国码 `/map/156/156100000.json` → **404**
- 全国：`/map/156/156.json` → **存在，35 个区域**

`worldTree` 确认中国节点 `id="156", level="country"`。而渲染入口有硬门槛：
`const { areaId } = drawOption; if (!areaId) return` —— 取不到 geo 就画不出来（`getGeoJson` 失败会退化成空 FeatureCollection，静默空白）。

**映射规则（必须按此换算）**：

| v1 areaCode | v3 areaId | level |
|---|---|---|
| `156100000`（全国） | **`156`** | country |
| `156650000`（省） | 原值 | province |
| 9 位市/区码 | 原值 | city |

### 十九、图表字段必须按 v1「实际使用字段」绑定，不能用"第一个维度/度量"

**现象**：双碳板左侧条形图 Y 轴标签是 `1,3,4,7,10,13…`（数字），折线图 X 轴出现 `3976.5582233…45896800` 这种怪值。

**根因**：我用 `xAxis = 第一个 groupType='d' 的字段`、`yAxis = 第一个 'q'`，结果绑上了 `dataease_uuid` 之类的系统字段。

**正确做法**：调 v1 `POST /chart/view/getData/{viewId}/{panelId}`，取 `data.sourceFields` —— 那才是该图表**真正使用**的字段：
```
sourceFields: [('peak_neutralization_index','q'), ('province','d'), ('dataease_uuid','d')]
→ 维度取 province（排除 dataease_uuid），度量取 peak_neutralization_index
```
`sourceFields` 为空时才退回"第一个维度/度量"。

修正后：双碳条形图标签变回「甘肃省 / 山东省 / 江苏省…」，折线 X 轴变回年份。


### 二十、指标卡（v1 的 `text`）的处理与已知问题

v1 的 `text` 类型是"一个大数字 + 名称"，迁移有三条路，实测结论如下：

| 方案 | 结果 |
|---|---|
| 直接用 v3 `indicator` | `/chartData/getData` **取数正常**（`data.data[0].value` 有值），但页面 **DOM 不渲染**（找不到 `[class*=indicator]` 元素），显示空白 |
| **转富文本 + 取数 + 补 `canvasViewInfo` 条目（已打通 ✅）** | 数值正确（阿勒泰 105.14 / 66.47 / 38.67 与 v1 一致）且**页面正常显示**。关键：富文本组件**也必须有 `canvasViewInfo` 条目**（`type:"rich-text"`, `render:"custom"`），漏写则组件不渲染——这是"数据在、页面没有"的真正根因 |
| 保留占位 | 显示 `—` |

**取数要点**：`/chartData/getData` 的 `sceneId` 必须是**v3 的 dvId**（传 v1 panelId 会返回空数据）；
字段选择上，v1 多个指标图表的 `sourceFields` 可能完全相同、`yAxis` 又是 null，只能**按标题关键词挑字段**
（疆外→external / 疆内→internal / 总→total），并排除 `id`、`num` 这类非指标字段。

**数据建模限制**：GDP 板的三个指标在 v1 里用的是**计算字段**（`2020GDP` / `2021GDP）` / `increase`），
而 v3 数据集只有原始字段 `province/num/gdp`，无法还原 —— 这类缺口必须先在 v3 数据集补计算字段。

**结论**：指标卡是当前唯一未完全打通的类型；其余类型（柱/条/折线/面积/饼/玫瑰/词云/表格/地图）均已正常。

### 二十一、已知未完成（下一步）

`table-info`（表格）、`pie-rose`（玫瑰饼图）、`word-cloud`（词云）三类在 v3 中仍有 loading 圈：
它们除 `xAxis/yAxis` 外还需要各自配置（表格表头/列宽、饼图维度度量映射、词云字段映射）。
柱/折线/横向条形/散点给 `xAxis/yAxis` 即可出数。

**实测样例**：`MIG-某节目相关数据分析`（59 组件 = 25 图 + 25 文本 + 9 图表），
图片全部显示、图表标题正确、白底卡片与浅色背景一致、柱/折线/条形/散点 6 张图出数。

## 实测修正（2026-11-27，真实环境验证后追加）

| 事项 | 实测结论 |
|---|---|
| v3 API Key | accessKey 16 位 / secretKey **32 位** → AES-**256**-CBC + JWT HS256，实测可用 |
| 响应信封 | 统一 `{code, msg, data}`，脚本已自动解包 |
| `saveCanvas` | 实测写入成功（orgId 取目录树 orgRoot 节点 id=2）；重名报"资源名称已存在" |
| `updatePublishStatus` | **必须带** `id + name + status(1) + activeViewIds(图表id列表，可为空) + type`，缺一报"请求参数无效" |
| `deleteLogic` | **必须带** `id + busiFlag + rootOrgNode:false` |
| `findById` | 需带 `id + busiFlag + resourceTable:"core"`；未发布/越权时 403/500 |
| 目录树 | `tree` 返回 orgRoot 根节点；**未保存发布态的看板不在树里** → 查重要注意 |
| 小数格探针 | 写入 x=124.7 回读仍为 124.7 —— **像素级还原策略实测成立** |

## 认证（两种，优先 API Key）

### 方式一：API Key（推荐，属企业版功能）

三个请求头，每次请求现算：

| 头 | 值 |
|---|---|
| `accessKey` | 界面上创建的 Access Key |
| `signature` | `AES128CBC(accessKey\|uuid\|timestampMs, key=secretKey, iv=accessKey)`，Base64 |
| `x-de-ask-token` | JWT HS256，claims `{accessKey, signature}`，密钥 `secretKey` |

与 v1 的差异只有第三个头。官方示例调用的就是 `/de2api/user/pager/1/10`，说明 **API Key 覆盖 `/de2api` 下的管理接口**，不只是数据查询；官方文档明确其权限为「账户的完全权限」。

约束：`accessKey` / `secretKey` 需为 16 字节；签名 30 分钟窗口，执行机必须校时。

> 这条路绕开了两个坑：v3 登录接口在企业版（路径未知）、长任务 token 会过期。

### 方式二：账号密码（需现场抓包）

企业版登录接口不在开源代码中，必须 F12 抓一次，把路径与 token 字段填入 `config.v3.login_path`。返回 token 后放请求头 `X-DE-TOKEN`（`sdk/common/.../AuthConstant.java:5`）。

| 项 | 值 |
|---|---|
| API 前缀 | `/de2api`（`core-frontend/.env.base:2`），现场需确认未被改写 |

## 可视化（看板 / 大屏）——接口全表

基础路径 `/dataVisualization`，定义在 `sdk/api/api-base/.../DataVisualizationApi.java`。「迁移用途」列标注了本 skill 会不会调：核心链路只用到前 7 个，其余为校验/查看/运维。

| 路径 | 方法 | 释义（@Operation 原文） | 迁移用途 |
|---|---|---|---|
| `/tree` | POST | 查询可视化资源树，`busiFlag: "dashboard"\|"dataV"` | **查重索引**（幂等依据） |
| `/findById` | POST | 查看详情，返回整个 VO（含 componentData/canvasStyleData） | **回读校验**、calibrate 探针 |
| `/saveCanvas` | POST | 落库（见下） | **新建看板** |
| `/updateCanvas` | POST | 覆盖更新已存在的看板 | **重跑覆盖**（幂等路径） |
| `/updatePublishStatus` | POST | 发布/取消发布 | **发布**（不调会空板） |
| `/nameCheck` | POST | 名称校验（重名检测） | 写入前预检 |
| `/deleteLogic` | POST | 逻辑删除（回收站可恢复） | **rollback 回滚** |
| `/move` | POST | 移动到指定目录 | 目录树重建 |
| `/copy` | POST | 复制资源 | 备选：先 copy 再改内容 |
| `/findDvType/{dvId}` | GET | 查看资源类型，返回 `dashboard`/`dataV` | 校验落位正确 |
| `/updateCheckVersion/{dvId}` | GET | 更新校验版本（草稿与已发布版本差异） | 排查"编辑丢失"类问题 |
| `/checkCanvasChange` | POST | 检查画布是否有未发布变更 | 排查 |
| `/appCanvasNameCheck` | POST | 应用名称检查（应用模板场景） | 不用 |
| `/updateBase` | POST | 更新基础信息（名称等元数据） | 改名（`MIG-` 前缀去除时） |
| `/recoverToPublished` | POST | 恢复到已发布版本 | 回滚辅助 |
| `/findNameById` | POST | 查名称 | 对账 |
| `/findCopyResource/{dvId}/{busiFlag}` | GET | 查询临时复制资源 | 不用 |
| `/interactiveTree` | POST | 查询业务资源树（权限视角） | 权限核对 |
| `/findRecent` | POST | 查询最近操作资源 | 不用 |
| `/decompression` | POST | 解析模板信息（OUTER_TEMPLATE 可直传 JSON） | 备选导入通道 |
| `/decompressionLocalFile` | POST | 解析模板**文件**——开源实现 `return null` | **不用，不逆向** |
| `/viewDetailList/{dvId}` | GET | 查看图表明细清单（含草稿图表与字段元数据） | **验收断言 3 的数据源** |
| `/export2AppCheck` | POST | 应用导出前检查 | 不用 |
| `/exportLog*`（App/Template/PDF/Img） | POST | 各类导出日志记录 | 不用 |

权限注解规律：写入类都带 `@DePermit("#p0.id+':manage'")`，即**需要目标目录的 manage 权限**——账号权限不足时表现为 403，先查账号角色。

### saveCanvas 请求体

`DataVisualizationBaseRequest extends DataVisualizationVO`，因此直接传 VO 字段：

```json
{
  "id": null,
  "name": "看板名",
  "pid": 0,
  "type": "dataV",
  "orgId": 1,
  "componentData": "<组件树 JSON 字符串>",
  "canvasStyleData": "<画布样式 JSON 字符串>",
  "canvasViewInfo": { "<图表id>": { ...ChartViewDTO } },
  "resourceTable": "core"
}
```

注意两个字段是**字符串**而非对象，需自行 `json.dumps` 后放入。`type` 固定填 `dataV`（本 skill 禁止 dashboard 目标，理由见 SKILL.md 硬规则 1）。

### 落库语义（决定为何不能直写 DB）

`DataVisualizationServer.saveCanvas` 的注释明确了四段逻辑：

1. 文件夹只存主表；仪表板/大屏主表只存权限与预览控制，内容进 snapshot 镜像表；
2. 存在未发布快照时，编辑加载 snapshot；
3. 发布时把 snapshot 全部复制回主表，并改状态为已发布；
4. 已发布后又编辑，状态变为「已保存未发布」。

所以正确序列是 `saveCanvas` → `updatePublishStatus`，跳过发布会让人看到空板。

## 数据源 `/datasource`——接口全表（`DatasourceApi.java`）

| 路径 | 方法 | 释义 | 迁移用途 |
|---|---|---|---|
| `/save` | POST | 保存（新建，**明文传入由 v3 加密**） | **新建数据源** |
| `/update` | POST | 更新 | 重跑覆盖 |
| `/validate` | POST | **校验**：传配置测试连通性 | 写入前必调 |
| `/validate/{datasourceId}` | GET | 校验已存在数据源 | 回读校验 |
| `/query/{keyWord}` | GET | 按关键字查询 | 查重 |
| `/checkRepeat` | POST | 校验重复（同名判定） | **幂等键** |
| `/types` | GET | 数据源类型列表（见 09-schema-v3 枚举） | 类型白名单 |
| `/get/{datasourceId}` | GET | 数据源详情 | 对账 |
| `/getSchema` | POST | 获取 schema 列表 | pg/oracle 等需要 |
| `/move` | POST | 移动 | 目录树 |
| `/reName` | POST | 重命名 | 改名 |
| `/createFolder` | POST | 新建文件夹 | 目录树重建 |
| `/perDelete/{datasourceId}` | POST | 查询是否有数据集在用此数据源 | 删除前的安全检查 |
| `/delete` | POST | 删除 | 回滚（慎用） |
| `/cronNextTimes` | POST | cron 下次执行时间 | 不用 |

## 数据集 `/datasetTree`——接口全表（`DatasetTreeApi.java`）

| 路径 | 方法 | 释义 | 迁移用途 |
|---|---|---|---|
| `/create` | POST | 创建（分组或表，按 nodeType/type） | **新建数据集** |
| `/save` | POST | 保存（编辑后落库） | 覆盖更新 |
| `/rename` | POST | 重命名 | 改名 |
| `/move` | POST | 移动 | 目录树 |
| `/tree` | POST | 资源树 | **查重索引** |
| `/get/{id}` | GET | 查看数据集全量信息（含字段） | **回读校验** |
| `/details/{id}` | POST | 查看详情 | 对账 |
| `/barInfo/{id}` | GET | 条栏信息（头部统计） | 不用 |
| `/dsDetails` | POST | 批量查数据集表 | 验收 |
| `/detailWithPerm` | POST | 带权限的表详情 | 验收 |
| `/getSqlParams` | POST | 取 SQL 变量 | 自定义 SQL 数据集 |
| `/perDelete/{id}` | POST | 删除前检查（引用检查） | 回滚安全检查 |
| `/delete` | POST | 删除 | 回滚（慎用） |
| `/exportDataset` | POST | 导出数据集 | 不用 |

字段级接口在 `/datasetField`（按表 id 查/存字段元数据，含计算字段）。

## 用户 / 组织 / 权限

开源区**只有** `SubstituteUserServer`（`/user`，代登录场景），**不是**用户管理接口。用户、组织、角色、行列权限均在企业版 xpack 模块。

处置方式：
1. Phase 0 索要一套企业版接口样本（抓包）。
2. 若拿不到，用户同步降级为「手工导入 CSV + 管理员批量建号」，脚本只负责生成 CSV。
3. 密码无法迁移（v1 无盐 MD5，v3 算法不同），统一初始密码 + 首登强制改密。

## 关键前端事实（判断渲染结果时用）

| 事实 | 证据 |
|---|---|
| 组件坐标是格索引，渲染为乘法 | `CanvasCore.vue:1050-1053` |
| 挂载时校验并改写坐标 | `CanvasCore.vue:908-945` |
| 组件类型注册在 `component-list.ts`（PascalCase） | `custom-component/component-list.ts` |
| 大屏与仪表板共用画布引擎，但入口编辑器不同 | `pages/panel/App.vue:7-10` |
| 组件树服务端不解析，仅存字符串 | `DataVisualizationInfo.componentData` 为 String |
