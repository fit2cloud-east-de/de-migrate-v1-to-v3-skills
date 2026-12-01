# 已知坑与处置

按发生概率从高到低。每条都给「现象 → 根因 → 处置」。

> **应用模板主路径（DET2）新坑**以 `14-踩坑清单.md` §十四 与 `19-gap-analysis-and-lessons.md` 为准（render/antv、map.id、compareCalc、Picture.propValue、中文展示名等）。本文偏早期 CDP/API 建板经验，二者并存时优先 14/19。

## 1. 迁过去看板是空的（最高频）

**现象**：`saveCanvas` 返回成功，打开页面一片空白或图表转圈。
**根因**：只落库未发布。v3 的看板主表只作权限与预览控制，内容在 snapshot 镜像表，发布时才复制回主表。
**处置**：严格执行 `saveCanvas` → `updatePublishStatus` 两步。缺第二步必空。

## 2. 组件不渲染，没有任何报错

**现象**：版式框架在，某些组件位置空白。
**根因**：`component` 字符串未命中 v3 注册表（v1 是 `user-view`，v3 是 `UserView`）。
**处置**：白名单校验前置，`pending` / `none` 一律不写或写占位组件。

## 3. 组件位置被改，且是整块位移

**现象**：右侧或底部的组件整体左移/上移，与邻居错位。
**根因**：`checkItemPosition` 在挂载时改写坐标（越界回推、负数拉正、小于一格撑大）。
**处置**：`plan` 阶段本地模拟，输出 `position_risk.csv`，人工确认后再执行。

## 4. 数据中心数据源全红

**现象**：v3 数据源列表里状态为失败，测试连接报错。
**根因**：配置密文被直接搬运。v1 用固定密钥，v3 用每实例随机密钥，密文不可通用。
**处置**：v1 解密成明文 → 调 v3 创建接口 → 由 v3 重新加密。明文不落盘、不进日志。

## 5. 图表有壳无数据

**现象**：图表标题在，内容空，无报错。
**根因**：`tableId` 指向不存在的数据集，或字段 id 未重写。
**处置**：`tableId` / 字段 id 全部走映射表重写；验收第 3、4 条断言必查。

## 6. 富文本 / 文本组件内容丢失

**现象**：文本框还在，内容为空或变成默认文案。
**根因**：`propValue` 结构不同，或组件类型其实是 `pending` 状态被误放行。
**处置**：Phase 1 实测后固化映射；文本类组件优先改用 v3 富文本。

## 7. 字符编码与名称问题

**现象**：看板名乱码、报名称非法、或超出长度。
**根因**：v3 名称有长度限制与非法字符校验（`nameCheck`）。
**处置**：转换时统一做「去首尾空格 → 替换 `/ \ : * ? " < > |` → 截断到限制长度」，并在报告里记录改名清单。

## 8. 自定义 SQL 数据集执行报错

**现象**：数据集建成，预览报语法错误。
**根因**：函数方言差异（日期函数、字符串拼接、`LIMIT` 语法）。
**处置**：逐条试跑，失败进清单。不要自动改写 SQL，改写风险高于人工修。

## 9. 用户能登录但看不到任何资源

**现象**：账号建好了，登录进去空间是空的。
**根因**：资源落在错误的 `org_id`，或未建立权限行。
**处置**：所有资源写入时显式传 `orgId`；权限行由接口生成，不手工补。

## 10. 密码迁移后无法登录

**现象**：账号在，密码不对。
**根因**：v1 是无盐 MD5，v3 算法不同，哈希不可复用。
**处置**：统一初始密码 + 首次登录强制改密；交付时提供改密指引，不要试图搬哈希。

## 11. 重跑后出现重复看板

**现象**：第二次执行多出一套同名看板。
**根因**：无幂等键。
**处置**：写入前按 `(pid, name)` 查重，存在则 `updateCanvas` 覆盖；`state.db` 记录 `v1_id → v3_id`。

## 12. 越跑越慢、上下文爆掉

**现象**：模型开始读大 JSON，回复变慢或截断。
**根因**：有人把 `panel_view.content`（gzip）或 16MB 的 `component_data` 直接喂给上下文。
**处置**：一律经脚本解析成摘要。模型只读 `migration_plan.json`、`position_risk.csv`、`verify.json`。

## 13. 抽数接口鉴权失败

**现象**：写接口正常，取图表数据 401。
**根因**：v1 用 `Authorization`，v3 用 `X-DE-TOKEN`，两套头不能混用。
**处置**：会话对象按端区分，不要共用 header 字典。

## 13.1 API Key 报 `expired signature`

**现象**：签名是刚算的，服务端却说签名过期。
**根因**：签名里带毫秒时间戳，两端容差 30 分钟（`ApiKeyHandler.java:83-86`）。执行机时钟漂移、容器时区错误、或 NTP 未同步都会触发。
**处置**：执行前 `date` 对一下服务器时间；容器内确认不是 UTC 时钟漂移。这条在跨时区实施时几乎必踩。

## 13.2 API Key 报 `invalid signature`

**现象**：accessKey/secretKey 都对，仍校验失败。
**根因**：AES 要求 key 与 iv 都是 16 字节。Access Key 长度不是 16 时加密直接失败或产出错数据。
**处置**：创建 API Key 时确认长度为 16；脚本已在加密前做长度校验并给出明确报错。

## 14. 资源落到了错误的组织

**现象**：后台能查到数据，前端空间里看不到。
**根因**：v1 资源表根本没有 `org_id` 字段，只有 `create_by`；v3 的归属由 `org_id` 与 `per_busi_resource` 资源树共同表达。v1 侧没有可映射的源，只能显式指定目标组织。
**处置**：写入时显式传 `orgId`；多组织客户需先出 `部门 → 组织` 对照表（策略 B），未命中的落默认组织并在报告里列全。权限行由接口生成，不手工补。

## 15. 看板能取数，但数据集元数据查不到（v1 真实环境实测）

**现象**：`POST /chart/view/getData/{vid}/{panelId}` 正常返回数据与 `sourceFields`，但 `/dataset/table/get/{id}` 恒返回 null、`/dataset/table/listAndGroup` 的 48 张表里没有看板引用的 34 个 tableId。
**根因**：v1 的 dataset_table 元数据路径按创建者/租户过滤，而图表取数走物理库。demo 看板的数据集可能由其他用户创建或被逻辑删除，admin 也看不到。
**处置**：
1. 先统计“看板图表 tableId 命中现有数据集列表”的比例——为 0 说明这批看板的数据集不可见，别硬迁；
2. 可选退路：`getData` 返回的 `sourceFields` 带完整字段元数据（originName / dataeaseName / deType / columnIndex / extField），可用它重建数据集，但**物理表名与数据源绑定仍缺失**，须从 `dataset_table.info` 或客户 DBA 处获得；
3. 换用有可见数据集的看板做试点，比硬猜表名可靠。

## 16. 数据源迁移成功但状态 Error

**现象**：`/datasource/save` 返回 id，但 `status=Error`。
**根因**：v1 的 `host` 常是容器网络名（如 `mysql`）或内网地址，v3 服务器不可达。
**处置**：`config.options.ds_host_map` 配置主机映射（实测 `mysql` → v3 的 `mysql-de` 后状态变 Success）；迁移后必须逐个校验 status，不能以“创建成功”结案。另注意：`mysql-de` 实测是 v3 自己的库（表清单全是 v3 系统表），并非 v1 业务库。

## 18. 纯 API 写大屏 JSON 的三层隐藏约定（真实环境实测，2026-11-27）

**现象**：`saveCanvas/updateCanvas` 返回成功，但用户打开大屏报「内容加载失败，请重新打开」，服务端无任何报错。
**根因**（三层，每层都可能单独触发）：
1. **canvasStyleData 缺 `component` / `dashboard` 两节**——预览适配代码无条件嵌套访问（canvasUtils.ts:511-522），undefined 直接 TypeError；
2. **服务端按紧凑 JSON 匹配图表**：findById 组装 canvasViewInfo 时过滤条件是 `componentData.indexOf("\"id\":\"" + chartId)`（canvasUtils.ts:253 附近）——Python `json.dumps` 默认 `"id": "x"`（冒号带空格）**匹配失败，图表关联全部静默丢失**；
3. **UserView 组件无 canvasViewInfo 条目**——渲染时 `canvasViewInfo[组件id]` 取 undefined 即崩；且 saveCanvas 会重生成组件 id，纯 API 写入的条目键会孤儿化。

**处置**：放弃纯 API 写画布，改 **CDP/Playwright + 截图验证**路线（SKILL.md 硬规则 0）。若必须 API 写，五条全要满足：component/dashboard 节齐、`separators=(',',':')` 紧凑序列化、组件 id=雪花数值、每个 UserView 有 canvasViewInfo 条目、写后用 `preflight` 子命令校验。

## 19. 上屏前自检（已固化：`preflight` 子命令）

`python scripts/de_migrate.py preflight --config config.json`：按 v3 预览页的硬性要求逐块检查已迁看板（findById 回读），输出具名问题清单。校验项：component/dashboard 节、紧凑 JSON 格式、组件 id 完整性、UserView 与 canvasViewInfo 键一致性、孤儿条目。**看板层任何写入后必须跑一次，0 问题才算完**。

## 20. 环境暗坑：mysql-de ≠ v1 业务库；v1 数据源可能已被删

- `mysql`（v1 容器名）映射到 v3 的 `mysql-de` 后，getTables 返回的全是 v3 系统表（core_*/per_*/xpack_*）——**两者是不同 MySQL 实例**，v1 业务表不在里面；
- v1 侧数据源可能已被删除（`getPreviewData` 报 "Data source is deleted"）——该数据集无数据可出，跳过并在清单具名；
- Excel 替代方案（v1 出数 → xlsx → v3 上传）已实测可用，作为一切不可达源的兜底。

## 22. 大屏新建是「新标签页」跳转，不是弹窗（实测）

**现象**：在列表页点「左上新建图标 → 空白新建」后，原页面**零请求、零报错、URL 不变、无弹窗**，等 15 秒仍然如此，极易误判为"按钮失效"。
**真相**：v3 用 `window.open` 打开新标签页，编辑器路由是 `#/dvCanvas?opt=create&pid=<目录id>`。原页面上等不到任何变化。
**正确做法**：

```python
with ctx.expect_page(timeout=25000) as pi:      # 必须监听 popup
    page.mouse.click(251, 82); page.wait_for_timeout(1800)
    page.mouse.click(309, 125)                   # 「空白新建」菜单项
editor = pi.value
editor.wait_for_load_state("commit"); editor.wait_for_timeout(11000)
```

**补充事实**：
- 左侧大屏树默认**折叠**（只显示 orgRoot），不能因为"只看到默认组织"就判断目录没建成，要展开或用 API `tree` 交叉验证；
- 直接 `goto #/dvCanvas?opt=create&pid=...` 进入编辑器**不稳定**（会偶发跳回工作台），稳定入口是列表页点击 + 捕获新标签页；
- 编辑器内元素坐标（1680×1000 视口实测）：标题 `span.name-area` (49,8,300,24)、尺寸 W `input` (1478,169)、H `(1594,169)`、保存按钮 (1496,16,80,32) 中心 (1536,32)。

### 22.1 关掉「新标签页」：改系统参数 defaultOpen（推荐，实测有效）

大屏是否新开标签页由系统参数控制，迁移前先把它改成 1，之后 CDP 全程单页面、无需 `expect_page`：

```
GET  /de2api/sysParameter/basic/query      -> 返回全部参数数组（24 条）
POST /de2api/sysParameter/basic/save       -> 传回**完整数组**，仅把 basic.defaultOpen 的 pval 改为 "1"
GET  /de2api/sysParameter/basic/query      -> 复查 defaultOpen=1，且其它值未变
```

要点：**必须传完整数组**，只传一条会覆盖掉其它参数；保存接口不需要整包加密（与 `/datasource/save` 不同）。

### 22.2 编辑器内三个已验证可用的操作

| 操作 | 正确做法 | 错误做法（实测无效） |
|---|---|---|
| 改名称 | `#dv-canvas-name` **双击** → 原生 input 自动 focus → `Control+A` → `type()` → **`Tab` 失焦**触发 `@change` | 单击；回车（`@change` 不触发）；中途点击别处（焦点丢失） |
| 加组件 | 点工具栏「文本/图表」展开面板 → 面板项 class 为 **`drag-component`**，必须**拖拽**到画布（`mouse.move/down/移动/up`） | 单击面板项（无反应） |
| 保存可用性 | 画布**有组件后**保存按钮才 enabled | 空画布时保存按钮 disabled（`is_enabled()=False`） |

**保存流程的三层门槛（全部实测，缺一步都表现为"保存没反应"）**：

| # | 门槛 | 表现 | 正确做法 |
|---|---|---|---|
| 1 | 画布无组件时保存按钮 **disabled** | `is_enabled()=False` | 先拖入至少一个组件 |
| 2 | 新建板 `dataState='prepare'` → 点保存弹**「新建数据大屏」对话框**（名称预填 + 所属文件夹） | 不发 `saveCanvas`，只刷新 tree | 点弹窗内「确认」，此时才真正保存 |
| 3 | `saveResource` 要求 **`styleChangeTimes > 0`** 才保存 | 拖组件不算样式变化 → 静默跳过 | 改画布尺寸/背景，或点「发布」（`withPublish` 绕过该检查） |

保存成功后 URL 变为 `#/dvCanvas?dvId=<id>`，但板 **status=0 未发布**：`findById(core)` 返回 403「该资源未发布」，`dataVisualization/tree` 不含它——**平台列表看不到**。必须 `POST /dataVisualization/updatePublishStatus {id, name, status:1, type:"dataV", activeViewIds:[]}` 发布后，才会出现在树与列表中。

> 这一条解释了最常见的用户疑问：「为什么迁移完了平台里没有大屏」——不是没保存，而是**没发布**。

## 24. 大屏"看起来不像"的六个原因（v1 vs v3 观感差异）

用户反馈"图片、样式完全不是一个样，除了大框架"时，逐项对照：

| 现象 | 根因 | 修法 |
|---|---|---|
| 背景全黑/全不同 | 硬编码了背景色 | 用 v1 `panelStyle.panel.color` + `themeId:"10001"`（亮色）+ `backgroundType:"color"` |
| 图片全空白 | ① `/static-resource/xxx` 被网关鉴权 **401**；② 组件 `propValue` 必须是对象 `{url:...}`，传字符串读不到 | 用 **data URI 内嵌**（v1 本就是 base64），形如 `{"url":"data:image/png;base64,…"}` |
| 文字样式全丢 | 只搬了文本内容，没搬样式 | 把 v1 `style.fontSize/color/fontWeight/textAlign/lineHeight` 注入 HTML 内联；无 `<p>` 时包一层 `<p style>` |
| 没有"卡片感" | 图表没有白底与边框 | 组件 style 加 `backgroundColor:#ffffff`、`borderWidth:1`、`borderColor:#dbe4ef`、`borderRadius:4` |
| 每张图顶部都是"用户视图" | 用了组件名当标题 | 用 v1 `chart/view/get` 的 `title` |
| **文字标题显示不全/被裁一半** | ① v1 `lineHeight` 为空串，注入 `line-height:` 空值 → 行高塌陷；② v3 富文本容器**裁切**超出高度的内容（v1 允许溢出），而 v1 高度常只够一行 | ① 样式注入**跳过空值**；② 容器高度 `max(原高×3, 60px)`，**top 不动、只向下扩展**（上移会压住卡片边框，反而更像被遮） |
| 图表空态（loading 圈 / 空态图） | `state` 不是 `ready`，或字段缺 `datasetGroupId` | 组件 `state="ready"`；字段补 `datasetGroupId/checked/columnIndex` |

## 25. 模板板不能当普通旧板删掉（脚本幂等陷阱）

按"同目录同名先 deleteLogic"清理旧板时，若**字段模板取自同名板**，清理会把模板一起删掉，下一轮 `findById` 直接失败。
处置：模板三件套（39 键样式 / 36~37 字段组件 / 65 字段视图条目）**必须落盘缓存**（`out/template/field_templates.json`），脚本优先读缓存，缺失才回落到实时读板。

## 26. 生产环境不可重装导致试错成本高

**现象**：一次写错就想重来，但客户不允许重置环境。
**根因**：生产环境唯一手段是逻辑删除，而逻辑删除只覆盖看板层，数据源与数据集删了会留下引用残骸。
**处置**：
1. 全部写入带 `MIG-` 前缀，与客户既有资源物理隔开；
2. 小批量灰度：1 个 → 5 个 → 全量，每批 `verify` 通过才放大；
3. 执行前确认客户已做数据库备份，这是唯一能回到已知良好状态的手段；
4. 数据源与数据集的写入**只允许一次成功**，所以字段校验必须在本地做完，不靠线上试。
