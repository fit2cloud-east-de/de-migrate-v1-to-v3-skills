# 数据源与数据集 API 结构完整说明

> 用途：**不读源码也能一步到位**。所有结构均从 `dataease-3.3.1` 源码核验，并注明与之对应的 Java 类，便于日后版本升级时快速比对。
> 接口前缀统一为 `/de2api`。认证见 `scripts/de_apikey.py`（AK/SK）。

---

# 第一部分：数据源

## 1.1 类型枚举（共 22 种）

源码：`sdk/extensions/extensions-datasource/.../vo/DatasourceConfiguration.java` 内部枚举 `DatasourceType`

| type 值 | 显示名 | catalog | 标识符包裹 | flag |
|---|---|---|---|---|
| `folder` | folder | folder | - | 25 |
| `API` | API | API | `` ` `` | 15 |
| `Excel` | Excel | LOCALFILE | `` ` `` | 16 |
| `ExcelRemote` | ExcelRemote | LOCALFILE | `` ` `` | 29 |
| `mysql` | Mysql | OLTP | `` ` `` | 27 |
| `mariadb` | Mariadb | OLTP | `` ` `` | 6 |
| `TiDB` | TiDB | OLTP | `` ` `` | 3 |
| `oracle` | ORACLE | OLTP | `"` | 1 |
| `pg` | PostgreSQL | OLTP | `"` | 9 |
| `kingbase` | Kingbase | OLTP | `"` | 31 |
| `gaussdb` | GaussDB | OLTP | `"` | 32 |
| `redshift` | AWS Redshift | OLTP | `"` | 13 |
| `db2` | Db2 | OLTP | `"` | 12 |
| `impala` | Apache Impala | OLAP | `` ` `` | 5 |
| `StarRocks` | StarRocks | OLAP | `` ` `` | 7 |
| `es` | Elasticsearch | OLAP | `"` | 14 |
| `doris` | Apache Doris | OLAP | `` ` `` | 26 |
| `ck` | Clickhouse | OLAP | `` ` `` | 11 |
| `h2` | H2 | OLAP | `"` | 30 |
| `sqlServer` | Sqlserver | DL | `[` `]` | 2 |
| `mongo` | MongoDB | DL | `` ` `` | 10 |

**`catalog` 的用途**：前端类型选择弹窗按它分 Tab（OLTP / OLAP / 数据湖 / API数据 / 文件）。
**`prefix/suffix` 的用途**：后端拼 SQL 时给库表名加引号，跨源查询时尤其重要。

## 1.2 配置字段全集

源码：`sdk/extensions/extensions-datasource/.../vo/Configuration.java`
所有类型都继承它（`Es` 除外，见 1.4）。`DatasourceDTO.configuration` 就是这份结构的 **JSON 字符串**。

### 连接核心（最常用）

| 字段 | 类型 | 说明 |
|---|---|---|
| `type` | String | 即上表 `type` 值 |
| `name` | String | 数据源名称 |
| `catalog` | String | 分类，通常与枚举一致 |
| `host` | String | 主机名/IP（`urlType=hostName` 时生效） |
| `port` | Integer | **整数**，不是字符串 |
| `dataBase` | String | 数据库名（注意大写 B） |
| `schema` | String | schema（Oracle/PG 系常用） |
| `username` | String | 用户名 |
| `password` | String | 密码 |
| `jdbcUrl` | String | 完整 JDBC（`urlType=jdbcUrl` 时生效） |
| `urlType` | String | **`hostName`**（默认）或 **`jdbcUrl`**，决定用 host/port 还是用 jdbcUrl |
| `extraParams` | String | JDBC 额外参数（如 `useSSL=false&...`） |
| `driver` | String | 驱动类名 |
| `customDriver` | String | 默认 `"default"` |
| `authMethod` | String | 默认 `"passwd"` |
| `connectionType` | String | 连接方式 |
| `charset` / `targetCharset` | String | 字符集 |
| `version` | String | 版本 |
| `url` | String | 部分类型（Es）使用 |

### 连接池（有默认值，一般不用传）

`initialPoolSize=5`、`minPoolSize=5`、`maxPoolSize=100`、`queryTimeout=30`

### SSH 隧道（`useSSH=false` 时全部忽略）

`useSSH`、`sshHost`、`sshPort`、`lPort`、`sshUserName`、`sshType`（`password`/`key`，默认 password）、`sshPassword`、`sshKey`、`sshKeyPassword`

**注意**：`useSSH=true` 时 `getLHost()` 返回 `127.0.0.1`，JDBC 里用 `lPort` 而不是 `port`。

### 其他

`keywordPrefix`/`keywordSuffix`/`aliasPrefix`/`aliasSuffix`（默认空串）、`catalogDesc`、`illegalParameters`、`showTableSqls`

## 1.3 各类型构造示例

### MySQL（最典型）

```json
{
  "type": "mysql",
  "name": "my-mysql",
  "catalog": "OLTP",
  "urlType": "hostName",
  "host": "<v1_or_db_host>",
  "port": 3306,
  "dataBase": "dataease",
  "username": "<user>",
  "password": "<password>",
  "extraParams": "characterEncoding=UTF-8&connectTimeout=5000&useSSL=false&allowPublicKeyRetrieval=true&zeroDateTimeBehavior=convertToNull&allowLocalInfile=false",
  "driver": "org.mariadb.jdbc.Driver"
}
```

生成的 JDBC（源码 `Mysql.java`）：
```
jdbc:mariadb://HOST:PORT/DATABASE?EXTRA_PARAMS
```
**注意 MySQL 用的是 mariadb 驱动**，不是 `com.mysql.jdbc.Driver`。

### PostgreSQL / Oracle / Db2 / Kingbase / GaussDB

同 MySQL 结构，差别只在 `type`、默认 `port`（pg 5432 / oracle 1521 / db2 50000）、标识符用 `"` 而非反引号。

### SQL Server

`type: "sqlServer"`，标识符 `[` `]`，默认端口 1433，`dataBase` 必填。

### MongoDB

`type: "mongo"`，结构同 MySQL（继承同一基类），JDBC 走特殊驱动。

### Elasticsearch（**字段不同**）

源码：`core-backend/.../datasource/type/Es.java` —— **不继承 Configuration**，字段只有：

```json
{ "type": "es", "url": "http://host:9200", "username": "elastic", "password": "***", "version": "7", "uri": "" }
```

### Excel（本地/远程文件）

源码：`sdk/api/api-base/.../ds/vo/ExcelConfiguration.java`

**完整字段**（比一般数据源简单得多，也没有 `type/host/port`）：

```json
{
  "url": "",
  "maxFileSizeMb": 500,
  "transferTimeoutSeconds": 300,
  "sheets": [ /* List<ExcelSheetData> */ ],
  "userName": "",
  "passwd": "",
  "domain": ""
}
```

- `Excel`（本地）：核心是 `sheets`，由后端解析上传文件后填充，前端不需要自己造
- `ExcelRemote`（远程）：主要用 `url` + `userName` + `passwd` + `domain`（SFTP/HTTP 拉取）
- **Excel 不是连库，是把文件解析结果塞进 `configuration.sheets`**，所以它没有 JDBC 那套字段

### API 数据源

`DatasourceDTO` 里单独有 `apiConfigurationStr` 字段（与 `configuration` 并列，不是嵌在里面）。
API 类型需要先 `POST /datasource/syncApiDs` 拉取接口返回的字段结构，再保存。

## 1.4 加密请求（**最容易踩的坑**）

源码：`core-backend/.../config/ConfigurationTransport.java` + `ConfigurationRequestAdvice.java`

### 哪些接口必须加密

源码里硬编码的白名单（`ConfigurationTransport.PATHS`）：

```
/sensitive/reveal
/datasource/checkRepeat, /datasource/save, /datasource/update, /datasource/validate
/datasource/getSchema, /datasource/checkApiDatasource
/datasource/loadRemoteFile, /datasource/multidimensionalTables
/engine/save, /engine/validate
/sync/datasource/{save,update,validate,getSchema,fields}
/sync/task/{add,update,target/keyPolicy}
```

对这几个路径**直接发明文 JSON 会返回**：
```
{"code":0,"data":"加密配置请求无效或已过期，请重试"}
```

### 加密三步

**第 1 步：签发（2 分钟内有效，绑定 用户 + path）**

```
GET /de2api/configurationKey?path=/datasource/save
→ { "version": 1, "requestId": "<uuid>", "publicKey": "<RSA 公钥 Base64, X.509>" }
```

**第 2 步：构造信封**

1. 随机生成 **32 字节 AES key** 和 **12 字节 IV**
2. 用 RSA 公钥加密 AES key：
   `RSA/ECB/OAEPPadding`，参数 `OAEPParameterSpec("SHA-256","MGF1",MGF1ParameterSpec.SHA256,PSource.PSpecified.DEFAULT)`
3. 用 AES key 加密明文 body：`AES/GCM/NoPadding`，`GCMParameterSpec(128, iv)`
4. **AAD 必须严格等于**：
   ```
   "dataease:configuration:v1\n" + path + "\n" + requestId
   ```
   （`\n` 是换行符，path 是 `/datasource/save` 这种，不含 `/de2api` 前缀）
5. 三段均 Base64

**第 3 步：发送信封**

```json
{
  "version": 1,
  "requestId": "<第 1 步的 requestId>",
  "encryptedKey": "<RSA 密文 Base64>",
  "iv": "<12 字节 IV Base64>",
  "ciphertext": "<AES-GCM 密文 Base64>"
}
```

### 校验规则（服务端会拒的情况）

| 条件 | 说明 |
|---|---|
| `version != 1` | 只认 1 |
| `requestId` 不存在 | 2 分钟过期，或已被消费（`consume=true` 的接口只能用一次） |
| `requestId` 的 owner ≠ 当前用户 | 签发时绑定 `uid:oid`，**换用户/换组织即失效** |
| `path` 不匹配 | 签发时绑定了 path，A 路径的票不能用于 B 路径 |
| `encryptedKey` 长度 ≠ RSA 模长 | 位数不符直接拒 |
| `iv` 长度 ≠ 12 | 严格 12 字节 |
| `ciphertext` < 16 字节 | GCM tag 至少 16 字节 |
| AES key 解出长度 ≠ 32 | 只支持 AES-256 |

**结论**：这类接口**强烈建议走界面 CDP**。手工实现加密虽可行，但每次请求都要先 issue 一次票，且票与用户/路径/2 分钟强绑定，脚本里任何重试逻辑都容易踩过期。

## 1.5 数据源接口清单

| 方法 | 路径 | 加密 | 说明 |
|---|---|---|---|
| GET | `/datasource/query/{keyWord}` | ❌ | 搜索 |
| POST | `/datasource/save` | ✅ | 新建 |
| POST | `/datasource/update` | ✅ | 更新 |
| POST | `/datasource/validate` | ✅ | 校验连接 |
| POST | `/datasource/checkRepeat` | ✅ | 查重名 |
| POST | `/datasource/getSchema` | ✅ | 获取 schema |
| POST | `/datasource/tree` | ❌ | 树 |
| POST | `/datasource/getTables` | ❌ | 表清单 |
| POST | `/datasource/getTableField` | ❌ | 字段 |
| GET | `/datasource/get/{id}` | ❌ | 详情（返回的 configuration 是脱敏的） |
| GET | `/datasource/getSimpleDs/{id}` | ❌ | 简版 |
| POST | `/datasource/move` `/reName` `/createFolder` | ❌ | 移动/改名/建文件夹 |
| GET | `/configurationKey?path=` | ❌ | **签发加密票** |

---

# 第二部分：数据集

## 2.1 创建接口

```
POST /de2api/datasetTree/create
入参：DatasetGroupInfoDTO（源码：sdk/api/api-base/.../dataset/union/DatasetGroupInfoDTO.java）
权限注解：@DePermit({"#p0.pid + ':manage'"})   ← pid 决定需要的权限点
```

## 2.2 顶层结构

```
DatasetGroupInfoDTO extends DatasetNodeDTO
```

**继承来的（DatasetNodeDTO）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | **Long** | 新建时传 null |
| `name` | String | 数据集名 |
| `pid` | **Long** | 父节点 id，根为 `0` |
| `level` | Integer | 层级 |
| `nodeType` | String | 数据集固定 `"dataset"` |
| `type` | String | 见 2.3 |
| `mode` | Integer | 见 2.3 |
| `info` | String | 见 2.3 |
| `orgRoot` | Boolean | 是否组织根 |
| `createBy`/`updateBy` | String | |
| `createTime`/`lastUpdateTime` | **Long** | 毫秒 |
| `unionSql` | String | 关联后的完整 SQL |
| `qrtzInstance`/`syncStatus` | String | 同步相关 |

**自身的**

| 字段 | 类型 | 说明 |
|---|---|---|
| `union` | **List\<UnionDTO\>** | 关联数据集定义，**数组** |
| `allFields` | List\<DatasetTableFieldDTO\> | 全部字段 |
| `sortFields` | List\<DeSortField\> | 自定义排序 |
| `data` | Map\<String, List\> | |
| `sql` | String | |
| `total` | Long | |
| `creator`/`updater` | String | |
| `isCross` | Boolean | **是否跨源** |

## 2.3 四种数据集类型

**`mode` 与 `type` 的取值**（v1 元数据实测，v3 一致）：

| 字段 | 值 | 含义 |
|---|---|---|
| `mode` | `0` | **直连**（实时查源库，最常见） |
| `mode` | `1` | 抽取（定时同步到本地引擎） |
| `type` | `db` | 直连表 |
| `type` | `sql` | 自定义 SQL |

> `mode` 在 v3 源码里没有显式枚举常量，是从 v1 的 `core_dataset_group` 实测反推（27 个数据集全部 `mode=0`）。若日后要做抽取型数据集，需另行验证。

### 类型 A：直连表（"拖拽出来的默认类型"）

**特征**：`type="db"`、`mode=0`、`info={"table":"表名"}`、`isCross=false`
**UnionDTO.currentDs.info** 是 `{"table":"x","sql":""}` 的 JSON 字符串。

```json
{
  "nodeType": "dataset", "name": "demo_alt_4a", "pid": 0, "orgRoot": false,
  "union": [{
    "currentDs": {
      "id": 1796024106984871,                  // Long
      "tableName": "demo_alt_4a",
      "datasourceId": 1324792297346437120,     // Long
      "type": "db",
      "info": "{\"table\":\"demo_alt_4a\",\"sql\":\"\"}"
    },
    "currentDsField": [], "currentDsFields": [ ...字段... ],
    "childrenDs": [], "unionToParent": null, "allChildCount": 0
  }],
  "allFields": [ ...同一份字段... ], "isCross": false
}
```

### 类型 B：SQL 数据集（自定义 SQL）

**特征**：`type="sql"`、`info={"sql":"select ..."}`、`isCross=false`
`currentDs.tableName` 为空或自拟的别名，SQL 放 `info.sql`。

```json
{
  "nodeType": "dataset", "name": "demo_gdp_district_top10", "pid": 0,
  "union": [{
    "currentDs": {
      "id": 1796024106984872,
      "tableName": "",
      "datasourceId": 1324792297346437120,
      "type": "sql",
      "info": "{\"table\":\"\",\"sql\":\"select a.province,a.num,b.gdp from demo_gdp_district_top100 a left join (...)\"}"
    },
    "currentDsField": [], "currentDsFields": [ ...字段... ],
    "childrenDs": [], "unionToParent": null, "allChildCount": 0
  }],
  "allFields": [...], "isCross": false
}
```

**两个关键点（都实测踩过）**：
1. **`info.sql` 必须是 Base64 编码的字符串**。传明文 SQL 会报
   `500 {"code":40001,"msg":"Illegal base64 character 20"}`（20 就是空格的 ASCII）。
   ```python
   info = json.dumps({"table": "", "sql": base64.b64encode(sql.encode()).decode()}, ensure_ascii=False)
   ```
2. **字段必须手动列出**（后端不会从 SQL 自动推导），`originName`/`name` 用 SQL 里的别名。

### 类型 C：同源多表关联（union）

**特征**：`union` 数组长度 > 1，每个元素是一张表；`unionToParent` 描述它和父表的关联关系。
`isCross=false`（同一数据源）。

```json
{
  "union": [
    { "currentDs": {"id": 1, "tableName": "demo_hntv_age", "datasourceId": 100, "type": "db", "info": "..."},
      "currentDsFields": [...], "childrenDs": [], "unionToParent": null },
    { "currentDs": {"id": 2, "tableName": "demo_hntv_region", "datasourceId": 100, "type": "db", "info": "..."},
      "currentDsFields": [...], "childrenDs": [],
      "unionToParent": {
        "unionType": "left",                       // 见下方取值表
        "unionFields": [                            // 关联条件，List<UnionItemDTO>
          { "parentField": { ...DatasetTableFieldDTO... },
            "currentField": { ...DatasetTableFieldDTO... } }
        ],
        "parentDs": { ...父表的 DatasetTableDTO... }
      } }
  ]
}
```

#### `unionType` 合法值（源码 `DatasetSQLManage.convertUnionTypeToSQL`）

| 传值 | 生成的 JOIN | 语义 |
|---|---|---|
| `1:1` 或 `inner` | `INNER JOIN` | 一对一 |
| **`1:N` 或 `left`** | `LEFT JOIN` | 一对多（**前端默认，最常用**） |
| `N:1` 或 `right` | `RIGHT JOIN` | 多对一 |
| `N:N` 或 `full` | `FULL JOIN` | 多对多 |

**注意**：传其他值不会报错，但会 fallback 到 `INNER JOIN`——这是个静默错误，关联结果不对但没有任何提示。前端新建关联时默认 `unionType: 'left'`。

**`UnionParamDTO` 完整字段**（源码 `union/UnionParamDTO.java`）：
`unionType`、`unionFields`(List\<UnionItemDTO\>)、`parentDs`、`currentDs`、`parentSQLObj`、`currentSQLObj`

**`UnionItemDTO`**：只有两个字段 `parentField`、`currentField`，都是 `DatasetTableFieldDTO`。

**`UnionDTO.childrenDs`**：支持多层嵌套关联（子表再挂子表），结构递归。

### 类型 D：跨源数据集

**特征**：`isCross=true`，`union` 里不同元素的 `datasourceId` 不同。

**与同源关联的唯一结构差异就是 `isCross` 置 true**，其余结构完全一样。

**行为差异**（源码 `DatasetSQLManage`）：
- `isCross=true` 时表名会带库/源前缀（`TableUtils.getTableAndAlias` 按 `isCross` 分支拼）
- 跨源查询走 Calcite 引擎（`CalciteProvider`），要求每个源都支持
- 跨源时字段类型可能被降级，需要额外校验

## 2.4 字段结构（DatasetTableFieldDTO）

源码：`sdk/extensions/extensions-datasource/.../dto/DatasetTableFieldDTO.java`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | **Long** | ✅ | 字段 id，传字符串会报反序列化失败 |
| `datasourceId` | **Long** | ✅ | 数据源 id |
| `datasetTableId` | **Long** | ✅ | **必须等于 `currentDs.id`** |
| `datasetGroupId` | Long | | 一般 null |
| `chartId` | Long | | 一般 null |
| `originName` | String | ✅ | 物理列名 |
| `name` | String | ✅ | 展示名（通常同 originName） |
| `groupType` | String | ✅ | **`d`=维度 / `q`=指标** |
| `type` | String | ✅ | `VARCHAR`/`DOUBLE`/`BIGINT`/`DATETIME`… |
| `deType` | Integer | ✅ | 见下表 |
| `deExtractType` | Integer | ✅ | 通常等于 deType |
| `extField` | Integer | ✅ | 0 |
| `checked` | Boolean | ✅ | true |
| `dbFieldName`/`description`/`dataeaseName` | String | | |
| `precision`/`scale` | Integer | | |
| `columnIndex`/`lastSyncTime` | Integer/Long | | |
| `dateFormat`/`dateFormatType` | String | | |
| `groupList`/`otherGroup`/`params` | List/String/List | | |
| `desensitized`/`orderChecked` | Boolean | | |

### 类型码映射（实测有效）

| MySQL 类型 | `type` | `deType`/`deExtractType` | `groupType` |
|---|---|---|---|
| varchar / char / text / longtext | `VARCHAR` | 0 | `d` |
| date / datetime / timestamp / time | `DATE` | 1 | `d` |
| int / tinyint / smallint / mediumint / bigint | `BIGINT` | 2 | `q` |
| double / float / decimal | `DOUBLE` | 3 | `q` |

**`groupType` 判错的后果**：图表拖指标时会找不到字段，或维度里出现数字列。

## 2.5 常见报错对照

| 报错 | 原因 | 修法 |
|---|---|---|
| `Cannot deserialize value of type java.lang.Long from String` | id 类字段传了字符串 | 全部改数字 |
| `Cannot deserialize UnionParamDTO from Array` | `union` 或 `unionToParent` 层级搞混 | `union` 是数组，`unionToParent` 是对象 |
| `Cannot deserialize ArrayList<UnionDTO> from Object` | 同上 | 同上 |
| `Validation failed for CoreDatasetGroup` | 用了 `save` 接口且缺 group 字段 | 改用 `create` |
| `Unknown column 't_a_0.xxx'` | 字段名不是表真实列名 | 按 `information_schema` 校准 |
| `没有执行此操作的权限 70001` | 极少数是 payload 被判定非法 | 先查字段类型，再查 pid 权限点 |

## 2.6 验证方式（**别只信接口**）

- `POST /de2api/datasetTree/tree` **不返回**通过 API 新建的数据集（实测 28 个建完后 tree 仍是旧数据）
- 必须打开 `/#/data/dataset` **刷新页面** 看左侧树
- 单条校验可用 `GET /de2api/datasetTree/get/{id}`，但注意该路径部分环境返回 405

---

# 附：现场参数记录模板（填入工作区，勿写回 skill）

| 项 | 值 |
|---|---|
| v3 base | `http://<v3_host>:<port>` |
| v3 数据源 id | `<datasource_id>`（Long） |
| v1 MySQL | `<host>:3306/<db>`（账号密码仅存工作区 env） |
| 已建数据集清单 | 工作区 `runs/...` |

---

# 第三部分：目录树还原与核对（做完数据源/数据集后必做）

## 3.1 为什么必须做

v1 的组织方式是 **分组嵌套**（如 `【官方示例】/ 阿勒泰地区旅游数据 / 各数据集`），
而 API 批量建的数据集默认 **全部落在根节点（pid=0）**。
建完不整理，用户打开 v3 会看到几十个数据集平铺，和 v1 完全对不上。

## 3.2 v1 的目录树怎么读

```python
# 不要用 /api/dataset/group/tree（1.18.27 里 404）
# 正确：POST /dataset/table/listAndGroup（注意没有 /api 前缀）
POST /dataset/table/listAndGroup   body: {}
headers: { "authorization": "<Cookie 里的 Authorization>" }
```

返回里 `type` 区分节点：`group`（分组）/ `db`（直连表数据集）/ `sql`（SQL 数据集）。

**每个数据集属于哪个分组**，两种拿法：
- 接口返回里的 `sceneId` 字段
- 或直接查库：`SELECT name, scene_id FROM dataset_table`，再用 `dataset_group` 翻译成组名

## 3.3 v3 的目录树怎么建/移动

| 动作 | 接口 | payload |
|---|---|---|
| 建分组 | `POST /de2api/datasetTree/create` | `{"nodeType":"folder","name":"组名","pid":<父id>,"orgRoot":false}` |
| 移动 | `POST /de2api/datasetTree/move` | `{"id":<节点id>,"pid":<目标组id>}` |
| 读树（不可靠，见下） | `POST /de2api/datasetTree/tree` | `{}` |

**`nodeType` 必须是 `"folder"`**（试过 `group`/`datasetFolder` 都不对）。

## 3.4 三个实测踩过的坑

**坑 1：v3 自带的 `【官方示例】` 是系统分组，动不了**
- 在它下面建子分组 → `403 没有执行此操作的权限`（`@DePermit({"#p0.pid+':manage'"})` 校验不过）
- 在根下建同名分组 → `500 资源名称已存在`

**处置**：把 v1 的二级分组建在**根下**，与系统 `【官方示例】` 平级。
这是 v3 侧不可避免的结构差异，**必须写进交付报告**，别假装做到了"完全一致"。

**坑 2（已纠正）：`datasetTree/tree` 必须传 `busiFlag`**
**传 `{}` 只返回系统节点（3 分组 / 1 数据集），传 `{"busiFlag":"dataset"}` 返回全量（8 分组 / 29 数据集）。**

```python
POST /de2api/datasetTree/tree   body: {"busiFlag":"dataset"}   ✅ 全量
POST /de2api/datasetTree/tree   body: {}                        ❌ 只有系统节点
```

我一度误判为"社区版 `per_busi_resource` 缺权限行导致过滤"——那只是表象，**真正的开关就是 `busiFlag`**。
（源码里 `tree` 确实有 `CommunityUtils.buildNotExistsCondition` 过滤，但传对 `busiFlag` 后节点能正常返回。）

> 结论修正：**`tree` 传对参数就能拿到全量树**，不必依赖页面。

**坑 3：Vue 3 没有 `__vue__`，拿不到组件 data**
v1（Vue 2）可以 `el.__vue__.$props.node.data.id` 直接拿 id；
**v3 是 Vue 3，DOM 上没有 `__vue__`**。拿 id 的办法：
- 点击节点，从网络请求 `/de2api/datasetTree/get/{id}` 里读 id（一次一个，适合少量）
- 或建的时候就自己记下 id（`create` 的返回里有），存成映射表

## 3.5 核对清单（做完必跑）

按顺序逐条核对，**每条都要出具体数字，不能只报"一致"**：

| # | 核对项 | 怎么查 | 通过标准 |
|---|---|---|---|
| 1 | v1 分组数 vs v3 分组数 | v1 查 `dataset_group`；v3 看页面树 | 数量相同（或差异有明确原因） |
| 2 | 每个分组的名称 | 逐组比对字符串 | 完全一致 |
| 3 | 每个分组下数据集数量 | 按组统计两边 | 逐组相等 |
| 4 | 每个分组下数据集名称 | 逐组列名单比对 | 逐条一致 |
| 5 | 有没有数据集漏建 | v1 名单 - v3 名单 | 差集为空 |
| 6 | 有没有数据集多建 | v3 名单 - v1 名单 | 差集为空 |
| 7 | 数据集类型对不对 | v1 的 `type`（db/sql）vs v3 页面 | 一致 |
| 8 | 字段数对不对 | v1 `getFields` vs v3 预览 | 一致 |
| 9 | 维度/指标分组对不对 | v3 数据集详情里看字段的 `groupType` | 文本类=d、数值类=q |
| 10 | 能否出数 | `POST /de2api/datasetData/previewData` | 有数据行返回 |

**输出格式**（交付报告里必须有这一段）：

```
目录树核对
├─ v1 分组：5（【官方示例】+ 4 个主题组）
├─ v3 分组：5（4 个主题组在根下 + 系统【官方示例】）
├─ 结构差异：v1 是两层（【官方示例】/主题组/数据集）；v3 因系统组权限限制，主题组与【官方示例】平级
├─ 数据集：v1 27 个 / v3 28 个
│   ├─ 漏建：无
│   └─ 多建：demo_domestic_epidemic（v1 属阿勒泰组，v3 已建但未归类）
└─ 字段与维度：逐数据集一致（脚本核对，见下）
```

## 3.6 核对脚本骨架

```python
# 1) v1 侧：拿分组 -> 数据集映射
POST /dataset/table/listAndGroup                       # 全量树
SELECT name, scene_id FROM dataset_table               # 数据集归属
SELECT id, name FROM dataset_group                     # 组名翻译

# 2) v3 侧：拿页面树（CDP，不能用 tree 接口）
打开 /#/data/dataset → 读 span.label-tooltip 文本    # 有 28 个就说明都在
# 分组名同样从页面读

# 3) 比对
for group, v1_names in v1_map.items():
    v3_names = v3_page_map.get(group, [])
    miss = set(map(normalize, v1_names)) - set(v3_names)
    extra = set(v3_names) - set(map(normalize, v1_names))
    assert not miss, f"{group} 漏建: {miss}"
    assert not extra, f"{group} 多建: {extra}"
```

`normalize` 的作用：v1 数据集名带数据源前缀（`demo_demo_hntv_age`），v3 建的是纯表名（`demo_hntv_age`），比对前要剥掉一层 `demo_`。

## 3.7 补三个卡住过的细节（2026-11-30 实测）

**卡点 A：分组建成功后，拿不到它的 id**
- `create` 返回里有 id，**但脚本一旦没接住就再也拿不回来了**
- `datasetTree/tree` 传 `{}` 不返回 API 建的节点（**要传 `{"busiFlag":"dataset"}`**，见坑 2）
- 点击分组节点**不会**发 `datasetTree/get/{id}`（只有点数据集才发）
- Vue 3 生产构建**剥离了** `__vue__` / `__vueParentComponent`，DOM 上读不到组件 data

**✅ 破局办法：树节点的 DOM 上有 `data-key` 属性，值就是节点 id！**

```javascript
// 往上找 3~5 层父元素，取 data-key
let n = el, key = null;
for (let i = 0; i < 5 && n; i++) {
  if (n.getAttribute && n.getAttribute('data-key')) { key = n.getAttribute('data-key'); break; }
  n = n.parentElement;
}
```

实测：目录节点 DOM 上可取到 `data-key=<snowflake_id>`，主题分组同理。
**这是拿任意节点 id 的通用办法，不必依赖 create 的返回**。

**但仍然建议建的时候就落盘**（少一趟 CDP；产物写入工作区，勿进 skill）。
```python
fid = create_folder(name)          # 立刻
folders[name] = fid                # 立刻记
json.dump(folders, open("<工作区>/out/probe/v3_folder_ids.json","w"), ensure_ascii=False)
```

**卡点 B：数据集 id 怎么补拿**
- v1（Vue 2）：`el.__vue__.$props.node.data.id` 直接可得
- v3（Vue 3）：**只能靠点击触发请求**，监听 `datasetTree/get/{id}` 拿 id
  ```python
  pg.on("request", lambda r: last.update(id=r.url.rsplit("/",1)[-1])
        if "datasetTree/get/" in r.url else None)
  # 逐个 click 28 个 span.label-tooltip，28 次点击约 40 秒
  ```
- **更好的做法**：`create` 时就记 id，建完立刻写工作区 `id_map.json`

**卡点 C：分组名重复时的报错**
- 根下建同名 → `500 {"code":40001,"msg":"资源名称已存在"}`
- 脚本要能识别 `已存在` 并不当成失败（复用即可），但**必须能从某处拿到它的 id**，否则等于白建

## 3.8 正确的执行顺序（避免上述所有坑）

```
1. 建数据集时 → 每个 create 的返回 id 立刻写进 out/probe/id_map.json（{"数据集名": "id"}）
2. 建分组时   → 每个 create 的返回 id 立刻写进 out/probe/folder_ids.json（{"组名": "id"}）
3. 移动       → 直接读两份 json，调 move，不依赖任何 tree 接口
4. 核对       → 打开 /#/data/dataset 刷新，数页面上的 label 数量与分组归属
```

**一句话**：**所有 id 在创建那一刻就落盘，永不再依赖"以后再查"**。

---

# 第四部分：v3 血缘关系

## 4.1 三个接口（都是 POST，body 为空）

| 方法 | 路径 | 返回 |
|---|---|---|
| POST | `/de2api/relation/datasource/{datasourceId}` | `{current, list:[数据集，每个带 subRelation:[大屏]}]` |
| POST | `/de2api/relation/dataset/{datasetId}` | `{current, dsList:[数据源], dvList:[大屏]}` |
| POST | `/de2api/relation/dv/{dvId}` | `{current, list:[数据源→数据集]}` |

**认证**：`X-DE-TOKEN`（页面 token）或 AK/SK 均可。
**注意 v3 用 `dv` 不是 `panel`**（v1 才是 `panel`）。

## 4.2 返回结构（实测）

**datasource**（数据源 → 数据集 → 大屏，三层）
```json
{
  "current": {"id":"985188400292302848","name":"Demo","type":"datasource"},
  "list": [
    {"id":"985189703189925888","name":"茶饮原料费用","type":"dataset",
     "subRelation":[
       {"id":"985192741891870720","name":"连锁茶饮销售看板","type":"dashboard"}
     ]}
  ]
}
```

**dataset**（数据集 → 上游数据源 + 下游大屏）
```json
{
  "current": {"id":"<dataset_id>","name":"<dataset_name>","type":"dataset"},
  "dsList": [{"id":"<datasource_id>","name":"<datasource_name>","type":"datasource"}],
  "dvList": []
}
```
`dvList` 为空 = **没被任何大屏引用**。

**dv**（大屏 → 数据源 → 数据集）
```json
{
  "current": {"id":"985192741891870720","name":"连锁茶饮销售看板","type":"dashboard"},
  "list": [
    {"id":"985188400292302848","name":"Demo","type":"datasource",
     "subRelation":[
       {"id":"985189053949415424","name":"茶饮订单明细","type":"dataset"},
       {"id":"985189703189925888","name":"茶饮原料费用","type":"dataset"}
     ]}
  ]
}
```
**只有 dashboard 类型才有 `list`**；`dataV`（数据大屏）实测只返回 `current`，`list` 缺失。

## 4.3 三种实用场景

**场景 1：删数据集前判断是否被引用**
```python
rel = relation_dataset(ds_id)
if rel["downstream"]:      # dvList 非空
    print("被这些大屏引用，不要删:", rel["downstream"])
```
配合 `perDelete/{id}`（返回 `true` = 被占用）双保险。

**场景 2：核对"哪些数据集真的被看板用到了"**
```python
rel = relation_datasource(v1_mysql_id)
for x in rel["datasets"]:
    print(x["name"], "->", x["dashboards"] or "未被使用")
```

**场景 3：判断并行安全**
同一数据集被多块板引用 → 改这个数据集会影响多块板 → 不能并行。
`datasource` 接口一次返回全部映射，最适合做这个判断。

## 4.4 v1 与 v3 血缘的差异

| 项 | v1 | v3 |
|---|---|---|
| 方法 | **GET** | **POST** |
| 路径 | `/api/relation/{panel\|dataset\|datasource}/{id}` | `/de2api/relation/{dv\|dataset\|datasource}/{id}` |
| 面板术语 | `panel` | **`dv`**（dataV/dashboard 统称） |
| 返回 wrapper | `{success, message, data}` | `{code, msg, data}` |
| 返回结构 | `{current, list}` 为主 | datasource/dv 是 `{current,list}`；dataset 是 `{current,dsList,dvList}` |

**v1 实测返回空数组**（官方示例未登记血缘）；v3 的实测有数据（`v1-demo-mysql` 下 27 个数据集全部能查到）。

**脚本**：可用 API Key 调用上述三个接口；现场探针脚本放工作区 `scratch/`（skill 不附带环境绑定脚本）

---

# 第五部分：v3 大屏列表（纯 API）

## 5.1 接口

```
POST /de2api/dataVisualization/tree
body: {"busiFlag":"dataV","resourceTable":"core"}
```

**两个参数都不能省**：
- 传 `{}` → `500 {"code":40001}`（参数校验失败）
- 传全 → 200，返回大屏树

## 5.2 返回结构（实测）

```json
[
  {
    "id": "0", "name": "root", "leaf": false,
    "children": [
      {"id":"1324785487734509568","name":"MIG-阿勒泰地区旅游数据","leaf":true,"ext":111},
      {"id":"2","name":"默认组织","leaf":false,"orgRoot":true}
    ]
  }
]
```

- `leaf: true` = 大屏本体
- `leaf: false` + `orgRoot: true` = 组织节点
- `ext: 111` = 该节点有权限行（`ext: 1` 则没有）

## 5.3 与 v1 的对照

| 项 | v1 | v3 |
|---|---|---|
| 路径 | `/api/panel/group/tree` | `/de2api/dataVisualization/tree` |
| body | `{}` 或 `{keywords, busiFlag}` | **必须** `{"busiFlag":"dataV","resourceTable":"core"}` |
| 术语 | `panel` | `dataV`（`resourceTable` 指定 `core`/`snapshot`） |

## 5.4 分工确认（用户要求）

| 对象 | 手段 |
|---|---|
| **大屏列表 / 元信息** | **纯 API**（本接口） |
| **大屏详情（组件坐标/样式/图表配置）** | **CDP**（`componentData` 需前端灌入） |

`resourceTable` 字段：`core` 是权威表，`snapshot` 是快照表。**列表用 `core`**。

---

# 第六部分：v3 数据源树与删除

## 6.1 数据源树

```
POST /de2api/datasource/tree
body: {"busiFlag":"datasource"}       ← 必须带
```

传 `{}` 只返回系统节点；传 `busiFlag` 返回真实数据源。

**返回**（实测）：
```json
[{"id":"0","name":"root","leaf":false,"children":[
   {"id":"1324792297346437120","name":"v1-demo-mysql","leaf":true,"type":"mysql","extraFlag":27},
   {"id":"985188400292302848","name":"Demo","leaf":true,"type":"mysql","extraFlag":27},
   {"id":"4","name":"默认组织","leaf":false,"orgRoot":true}
]}]
```

- `leaf:true` = 数据源本体，`type` 字段直接给出类型（`mysql`/`pg`/...）
- `extraFlag: 27` = mysql 的 flag（见 1.1 类型表的 flag 列）

## 6.2 删除数据源

```
POST /de2api/datasource/delete
body: {"id":"<datasource_id>","rootOrgNode":false}
→ {"code":0,"msg":null,"data":null}
```

**注意**：
- `id` 传字符串即可（X-DE-TOKEN 通道）
- 不需要 `busiFlag`
- **删数据源会连带影响它下面的数据集** —— 删之前先确认该数据源下没有要保留的数据集（用 `relation/datasource/{id}` 查）

## 6.3 三类 tree 的参数对照（容易搞混）

| 对象 | 路径 | 必需的 body |
|---|---|---|
| **数据集** | `/de2api/datasetTree/tree` | `{"busiFlag":"dataset"}` |
| **数据源** | `/de2api/datasource/tree` | `{"busiFlag":"datasource"}` |
| **大屏** | `/de2api/dataVisualization/tree` | `{"busiFlag":"dataV","resourceTable":"core"}` |

**共同规律**：**都必须带 `busiFlag`**，值分别是 `dataset` / `datasource` / `dataV`。
不传（或传 `{}`）时行为不一致：数据集树返回系统节点、数据源树返回系统节点、大屏树直接 500。
**统一记住：先传 busiFlag，再谈其他。**

## 6.4 删除的通用形态

数据源和数据集/分组的删除接口**参数完全一致**：

```json
{"id": "<字符串id>", "rootOrgNode": false}
```

只是路径不同：
- 数据集/分组：`POST /de2api/datasetTree/delete`
- 数据源：`POST /de2api/datasource/delete`

**删除顺序**（有依赖时）：
```
大屏 → 数据集 → 数据源
```
反着删会因为外键/引用关系失败。

## 5.5 删除大屏

```
POST /de2api/dataVisualization/deleteLogic
body: {"id":"<dv_id>","busiFlag":"dataV","rootOrgNode":false}
→ {"code":0,"msg":null,"data":null}
```

**三个参数都要带**（和其他删除接口不同，这个需要 `busiFlag`）。

**是逻辑删除**（`deleteLogic`），不是物理删除 —— 数据还在库裡，只是标记删除，`tree` 不再返回。

## 5.6 大屏相关的接口全景

| 操作 | 接口 | body |
|---|---|---|
| 列表 | `POST /dataVisualization/tree` | `{"busiFlag":"dataV","resourceTable":"core"}` |
| 删除 | `POST /dataVisualization/deleteLogic` | `{"id":"...","busiFlag":"dataV","rootOrgNode":false}` |
| 详情 | CDP 打开编辑器读 `componentData` | — |
| 制作 | CDP 拖拽 | — |

## 5.7 全对象删除接口对照（参数不完全统一，注意）

| 对象 | 路径 | body |
|---|---|---|
| 数据集 / 分组 | `/de2api/datasetTree/delete` | `{"id":"...","rootOrgNode":false}` |
| 数据源 | `/de2api/datasource/delete` | `{"id":"...","rootOrgNode":false}` |
| **大屏** | `/de2api/dataVisualization/deleteLogic` | `{"id":"...","busiFlag":"dataV","rootOrgNode":false}` |

**大屏多一个 `busiFlag`**，且路径带 `deleteLogic`（逻辑删除）。这是三处唯一的差异，容易漏。
