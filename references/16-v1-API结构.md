# DataEase v1 (1.18.27) API 结构完整说明

> 用途：**v1 侧一切读取都走 HTTP API，不再用 CDP 点界面**。
> 所有路径均从 `参考资料（只读区）/dataease-1.18.27/core/backend/.../controller/` 源码核验。
> 前缀统一 `/api`（注意：v1 是 `/api`，v3 是 `/de2api`）。

---

## 0. 认证

v1 有两条通道：

| 通道 | 用法 | 适用 |
|---|---|---|
| **Cookie `Authorization`** | 浏览器登录后 Cookie 里带 JWT，请求头 `authorization: <jwt>` | 已在浏览器会话内时最省事 |
| **API Key（accessKey/signature）** | `accessKey` + `signature`（AES）+ 可选的 `x-de-ask-token` | 纯脚本调用，算法同 v3 |

**AK/SK 算法（与 v3 完全相同）**：

```
signature = Base64( AES-CBC-PKCS5( "<ak>|<uuid>|<毫秒时间戳>", key=sk, iv=ak ) )
```

- AES key = `secretKey`（32 字节 → AES-256）
- IV = `accessKey`（16 字节）
- sha 不需要，纯 AES + Base64
- 请求头带 `accessKey: <ak>`、`signature: <sig>`
- v1 大部分接口**不校验** `x-de-ask-token`，但带上无副作用

**实现**：直接复用 `scripts/de_apikey.py` 的 `build_headers()`，把 base_url 换成 v1 即可。

**v1 token 的生命周期**：登录后 JWT 在 Cookie `Authorization` 里，`de-login-login-exp` 记录过期时间。

---

## 1. 数据源

源码：`controller/datasource/DatasourceController.java`，`@RequestMapping("datasource")`

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/datasource/list` | **全部数据源**（最常用） |
| GET | `/api/datasource/list/{type}` | 按类型过滤 |
| POST | `/api/datasource/get/{id}` | **单个详情**（含 configuration 明文） |
| POST | `/api/datasource/getTables/{id}` | **该源下所有表** |
| POST | `/api/datasource/getSchema` | 获取 schema |
| GET | `/api/datasource/types` | 支持的类型列表 |
| POST | `/api/datasource/validate` | 校验连接 |
| GET | `/api/datasource/validate/{datasourceId}` | 校验已存的数据源 |
| POST | `/api/datasource/add` | 新建 |
| POST | `/api/datasource/update` | 更新 |
| POST | `/api/datasource/delete/{id}` | 删除（**v1 只读原则下禁止调用**） |
| POST | `/api/datasource/checkApiDatasource` | API 类型数据源探测 |

### 返回结构（`DatasourceDTO`）

```json
{
  "id": "f0728785-cc9a-4c9f-94ca-5bb106534916",
  "name": "demo",
  "type": "mysql",
  "typeAlias": "Mysql",
  "configuration": "{...字符串，内含 host/port/dataBase/username/password...}",
  "status": "Success",
  "createTime": 1664354632783,
  "createBy": "admin"
}
```

**关键提醒**：
- v1 的 `id` 是 **36 位 UUID 字符串**，v3 是 **19 位雪花 Long**。转换时必须做映射，不能直接搬。
- `configuration` 是 JSON **字符串**（不是对象），解析后结构同 v3 的 `Configuration`（本 skill 的 `references/15` 第一节）。
- **v1 数据源 host 常写 docker 服务名**（如 `mysql`），实际是 `<v1_host>:3306`，见 `references/14-踩坑清单.md` 第八条。

---

## 2. 数据集

### 2.1 分组树

源码：`controller/dataset/DataSetGroupController.java`，`@RequestMapping("dataset/group")`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/dataset/group/tree` | **完整树**（含分组与数据集节点） |
| POST | `/api/dataset/group/treeNode` | 树节点（轻量） |
| POST | `/api/dataset/group/getScene/{id}` | 单个分组详情 |
| POST | `/api/dataset/group/save` | 新建（**禁止**） |
| POST | `/api/dataset/group/delete/{id}` | 删除（**禁止**） |

`tree` 的请求体：
```json
{ "keywords": "", "busiFlag": "" }
```
返回是嵌套结构，每个节点含 `id / name / type / pid / leaf / nodeType`。

### 2.2 数据集本体

源码：`controller/dataset/DataSetTableController.java`，`@RequestMapping("dataset/table")`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/dataset/table/list` | 列表（按条件） |
| POST | `/api/dataset/table/listAndGroup` | 列表含分组 |
| POST | `/api/dataset/table/get/{id}` | **单个数据集完整定义**（最常用） |
| POST | `/api/dataset/table/getWithPermission/{id}` | 带权限的详情 |
| POST | `/api/dataset/table/getFields` | **字段列表** |
| POST | `/api/dataset/table/getFieldsFromDE` | 从引擎取字段 |
| POST | `/api/dataset/table/getPreviewData/{page}/{pageSize}` | 预览数据 |
| POST | `/api/dataset/table/dbPreview` | 直连表预览 |
| POST | `/api/dataset/table/sqlPreview` | SQL 预览 |
| POST | `/api/dataset/table/batchAdd` | 批量建（**禁止**） |
| POST | `/api/dataset/table/update` | 更新（**禁止**） |
| POST | `/api/dataset/table/delete/{id}` | 删除（**禁止**） |

**取一块面板用到的全部数据集定义**（推荐组合）：

```python
# 1) 拿树，得到所有 dataset 节点 id
POST /api/dataset/group/tree   {"keywords":"","busiFlag":""}
# 2) 逐个拿完整定义
POST /api/dataset/table/get/{id}
# 3) 拿字段
POST /api/dataset/table/getFields   {"id": "<datasetId>"}
```

### 2.3 数据集结构（`DataSetTableDTO`）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | String(UUID) | 数据集 id |
| `name` | String | 名称（v1 命名规则 `<数据源名>_<表名>`，见 `references/14` 第九条） |
| `sceneId` | String | 所属分组 id |
| `dataSourceId` | String | 数据源 id（**UUID**） |
| `type` | String | `db`（直连表）/ `sql`（自定义 SQL） |
| `mode` | Integer | `0` 直连 / `1` 抽取 |
| `info` | String(JSON) | `{"table":"表名"}` 或 `{"sql":"select ..."}` |
| `sqlVariableDetails` | String | SQL 变量定义 |
| `syncStatus` / `lastUpdateTime` | | 同步相关 |
| `createBy` / `createTime` | | |

### 2.4 关联（同源多表）

源码：`controller/dataset/DataSetTableUnionController.java`，`@RequestMapping("dataset/union")`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/dataset/union/listByTableId/{tableId}` | **该数据集的所有关联** |
| POST | `/api/dataset/union/save` | 新建关联（**禁止**） |
| POST | `/api/dataset/union/delete` | 删除（**禁止**） |

返回 `List<DataSetTableUnionDTO>`，每个含 `tableId` / `unionTableId` / `unionType` / `unionFields`。

### 2.5 字段

源码：`controller/dataset/DataSetTableFieldController.java`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/dataset/tableField/list/{tableId}` | 字段列表 |
| POST | `/api/dataset/tableField/get/{id}` | 单字段 |

字段结构关键键：`id`、`tableId`、`originName`、`name`、`groupType`（`d`维度/`q`指标）、`type`、`deType`、`extField`、`checked`。

**v1 与 v3 字段的差异**：v1 用 `tableId`，v3 用 `datasetTableId`；v1 的 `id` 是 UUID，v3 是雪花 Long。

---

## 3. 面板（大屏）

源码：`controller/panel/PanelGroupController.java`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/panel/group/tree` | **大屏树（含分组）**，拿列表用这个 |
| GET | `/api/panel/group/list` | 扁平列表 |
| POST | `/api/panel/group/defaultTree` | 默认树 |
| GET | `/api/panel/group/findOne/{id}` | 单个面板元信息 |

**分工原则（用户明确要求）**：
- **大屏列表/元信息 → API**（上面的 tree / list / findOne）
- **大屏详细内容（组件坐标、样式、图表配置）→ CDP**，因为 `componentData`/`canvasStyleData` 不在初始 store，必须打开面板页让前端灌入后才读得到（见 `references/14` 第十二条）

---

## 4. 血缘

> **实施闸门**：数据源/数据集迁完并经用户确认后，须调血缘 + 逐板 `export2AppCheck`，把大屏分成单源 DET2 / 多源旁路 / 缺口，**再**导出建板（见 `SKILL.md` 标准阶段顺序）。

**血缘接口存在，与 v3 同构。**（曾误判为"v1 没有"——因为在 `controller/` 目录下搜不到，实际这些接口不在那个包。）

源码/接口文档：`http://<v1>/deApi#/系统管理/系统：血缘关系/*`

| 方法 | 路径 | 参数 | 说明 |
|---|---|---|---|
| GET | `/api/relation/panel/{panelId}` | path: panelId（UUID） | 面板的血缘 |
| GET | `/api/relation/dataset/{datasetId}` | path: datasetId（UUID） | 数据集的血缘 |
| GET | `/api/relation/datasource/{datasourceId}` | path: datasourceId（UUID） | 数据源的血缘 |

**认证**：请求头 `authorization: <Cookie 里的 Authorization>`（**不带会 401**）。

**返回结构**（三层 ResultHolder）：
```json
{ "success": true, "message": null, "data": [ ...关系对象... ] }
```

### ⚠️ 实测：这台 v1 的血缘数据是空的

```
GET /api/relation/panel/5c803f89-...      -> 200 {"success":true,"data":[]}
GET /api/relation/datasource/f0728785-... -> 200 {"success":true,"data":[]}
```

官方示例面板/数据源**没有登记血缘关系**，返回空数组。所以：

- **血缘接口要调**（成本低，能拿到就直接用）
- **但不能只依赖它**，拿不到时回退到下面的 SQL 反推

### 4.1 回退方案：从 `chart_view` 反推

v1 的元数据库 `dataease` 里：

```sql
-- 图表挂在哪个数据集上
SELECT id, title, scene_id, table_id FROM chart_view WHERE id = '<viewId>';
-- 数据集被多少图表引用
SELECT COUNT(*) FROM chart_view WHERE table_id = '<datasetId>';
-- 数据源被多少数据集引用
SELECT COUNT(*) FROM dataset_table WHERE data_source_id = '<datasourceId>';
```

**已在用**：`pymysql.connect(host="<v1_host>", port=3306, user="root", password="...", database="dataease")`

### 4.2 从面板 componentData 反推

面板里每个 `user-view` 组件的 `propValue.id` / `propValue.viewId` 就是 `chart_view.id`，再查 `chart_view.table_id` 得到数据集。

### 4.3 v3 侧的血缘（迁移后校验）

```
GET /de2api/relation/panel/{panelId}
GET /de2api/relation/dataset/{datasetId}
GET /de2api/relation/datasource/{datasourceId}
```
**实测**：官方示例面板同样返回空数组。v3 侧也以 `chart_view` 反推为准。

### 4.4 取血缘的推荐顺序

1. 先调 `/api/relation/*`（快、官方）
2. 返回空 → 查 `chart_view` 表兜底
3. 两者都拿不到 → 从面板 `componentData` 里的 viewId 逐个反查

---

## 4.5 查看 v1 全部接口的方法（后续遇到未知接口用这招）

v1 有完整的 OpenAPI 文档，但**直接 `curl` 会被前端路由拦截返回 HTML**，必须：

```
1. 浏览器打开 **`http://<v1>/deApi#/home`**（skill 缺接口说明时优先来这里）
2. 需要机器可读 spec 时，页面内 fetch：
   /swagger-resources                              -> 分组列表
   /v3/api-docs?group=<分组名>                      -> 该组全部接口定义
```


**分组**（1.18.27 实测 6 组）：
`仪表板管理`、`数据源管理`、`数据集管理`、`登录管理`、`系统管理`、`视图管理`

血缘在**系统管理**组，用户管理也在该组。抓下来的 spec 存 `out/probe/v1_swagger_sys.json`。

---

## 5. 用户迁移

源码：`controller/sys/SysUserController.java`，`@RequestMapping("/api/user")`

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/user/transAccount` | **账号 → userId**（迁移前必查） |
| POST | `/api/user/userGrid/{goPage}/{pageSize}` | 分页列表 |
| POST | `/api/user/userLists` | 全部用户（不分页） |
| POST | `/api/user/create` | 新建（v3 侧用，v1 侧禁止） |
| POST | `/api/user/update` | 更新 |
| POST | `/api/user/delete/{userId}` | 删除（**禁止**） |
| POST | `/api/user/updateStatus` | 启用/禁用 |
| POST | `/api/user/updatePwd` | 改密 |
| POST | `/api/user/personInfo` | 当前用户信息 |

### ⚠️ root 用户保护（用户明确强调）

**绝对禁止对 v1 的 root/admin 账号执行任何写操作**。具体：

| 禁止动作 | 原因 |
|---|---|
| `POST /api/user/delete/{userId}` | 删掉 root 会导致整个 v1 无法登录 |
| `POST /api/user/updateStatus`（对 root） | 禁用 root 等于锁死 |
| `POST /api/user/adminUpdatePwd`（对 root） | 改了密码，后续所有脚本的凭据全部失效 |
| `POST /api/user/update`（改 root 的账号/角色） | 同上 |

**迁移用户时的正确姿势**：
1. 从 v1 读（`userLists`）→ 拿到 `id/account/name/email/roleItems`
2. 在 **v3** 建（`POST /de2api/user/create`）
3. **v1 侧全程只读**
4. 迁移前**先确认 v3 的 admin 仍可登录**，再动其他账号
5. 如果必须改 v1 用户（极少数场景），**先备份 `sys_user` 表**，并保留一个可登录的 root

**v1 用户 id 是数字**（如 `1`），v3 也是数字但体系独立，不能直接搬。

---

## 6. v1 → v3 的 id 映射要点

| 对象 | v1 格式 | v3 格式 | 转换 |
|---|---|---|---|
| 数据源 | UUID (36) | 雪花 Long (19) | 需建映射表 |
| 数据集 | UUID (36) | 雪花 Long (19) | 需建映射表 |
| 字段 | UUID (36) | 雪花 Long (19) | 需建映射表 |
| 面板 | UUID (36) | 雪花 Long (19) | 需建映射表 |
| 用户 | 数字 | 数字（独立序列） | 需建映射表 |

**建议**：迁移时维护一份 `out/probe/id_map.json`，结构：
```json
{
  "datasource": { "<v1_uuid>": "<v3_long>" },
  "dataset":    { "<v1_uuid>": "<v3_long>" },
  "field":      { "<v1_uuid>": "<v3_long>" },
  "panel":      { "<v1_uuid>": "<v3_long>" },
  "user":       { "<v1_num>": "<v3_num>" }
}
```
所有跨端引用（图表绑字段、看板挂数据集）都靠这张表翻译。

---

## 7. 只读红线（v1 侧禁止调用的接口）

以下接口**任何情况下都不许调**，包括"用户授权"：

```
/api/datasource/add, /update, /delete/*
/api/dataset/table/batchAdd, /update, /alter, /delete/*
/api/dataset/group/save, /delete/*
/api/dataset/union/save, /delete
/api/panel/group/save, /update, /move, /deleteCircle/*
/api/user/create, /update, /delete/*, /updateStatus, /updatePwd, /adminUpdatePwd
/api/engine/save
```

**只许读**：所有 `GET` 类 + `POST` 里语义为 list/tree/get/query/preview 的接口。

---

## 8. 一次拿全 v1 数据的推荐脚本流

```python
# 0) 登录拿 Cookie 里的 Authorization（或直接用 AK/SK）
# 1) 数据源
GET  /api/datasource/list                      -> 全部数据源
POST /api/datasource/get/{id}                  -> 每个源的 configuration 明文
POST /api/datasource/getTables/{id}            -> 每个源的表清单

# 2) 数据集
POST /api/dataset/group/tree  {}               -> 分组 + 数据集节点
POST /api/dataset/table/get/{id}               -> 每个数据集的 type/mode/info
POST /api/dataset/table/getFields {id}         -> 每个数据集的字段
POST /api/dataset/union/listByTableId/{tableId}-> 关联关系

# 3) 面板列表（详情走 CDP）
POST /api/panel/group/tree                     -> 面板清单 + 所属分组

# 4) 血缘（v1 无接口，查库）
SELECT id,title,table_id FROM chart_view       -> 图表↔数据集

# 5) 用户
POST /api/user/userLists                       -> 全部用户（只读）
```

**这套流程全程 API，不碰 CDP**。只有"打开某块大屏读组件坐标与样式"才用 CDP。

---

## 9. 现场盘点记录模板（填入工作区）

| 项 | 值（示例占位） |
|---|---|
| v1 base | `http://<v1_host>`（注意实际端口，未必是 9080） |
| v1 MySQL | `<host>:3306/<db>`（凭据只存工作区 env） |
| v1 版本 | 如 `1.18.x` |
| 面板总数 | 盘点后填写 |
| 数据集总数 | 盘点后填写 |
| 数据源 | 盘点后填写 |
