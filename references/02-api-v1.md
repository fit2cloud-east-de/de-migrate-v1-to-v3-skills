# v1 接口速查（DataEase 1.18.27）

## 实测修正（2026-11-27，真实环境验证后追加）

| 接口 | 实测结论 |
|---|---|
| `GET /panel/group/findOne/{panelId}` | 返回**解压后的完整看板**：`panelStyle`（canvasStyleData 字符串）+ `panelData`（componentData 字符串，已解压）+ `viewsInfo`。迁移输入直接用它，无需界面导出 |
| `POST /chart/view/get/{viewId}/{panelId}` | **必须 POST 且必须带 body**（`{id, sceneId}` 即可）；返回完整 ChartViewDTO，45 字段，v3 同名列 20 个全命中（含 customAttr/customStyle/xAxis/extStack/senior/drillFields/viewFields） |
| `POST /api/user/userGrid/{go}/{pageSize}` | 信封 `{success, message, data}`，data 内是 `listObject / itemCount / pageCount`（不是 items/totalItems） |
| user-view 组件与图表的关联 | 组件 `propValue.viewId` 指向 chart_view.id |
| v1 API Key（16/16） | 实测可用，AES-128 |

## 认证（两种，优先 API Key）

### 方式一：API Key（推荐）

请求头两个字段，无 session、无过期令牌，每次请求现算：

| 头 | 值 |
|---|---|
| `accessKey` | 界面上创建的 Access Key |
| `signature` | `AES128CBC(accessKey\|uuid\|timestampMs, key=secretKey, iv=accessKey)` 的 Base64 |

校验逻辑见 `auth/handler/ApiKeyHandler.java:63-89`：解密后按 `|` 拆分，第 1 段必须等于 accessKey，最后一段是毫秒时间戳，**容差 30 分钟**（超出报 `expired signature`）。

约束：`accessKey` 与 `secretKey` 都必须是 **16 字节**，否则 AES 初始化失败。签名依赖企业版 ukey 模块（`UkeyXpackService`），开源构建下不可用。

### 方式二：账号密码（需 RSA）

登录接口入参不是明文，**用户名和密码都要 RSA 加密**（`AuthServer.java:110-111`）：

```
1. GET  /api/auth/getPublicKey        # 匿名可访问，返回 Base64 X.509 公钥
2. RSA/ECB/PKCS1Padding 加密 username 与 password
3. POST /api/auth/login {username, password, loginType: 0}
4. 从返回体取 token，后续请求头 Authorization: <token>
```

公钥默认值在 `application.properties:67` 的 `rsa.public_key`，脚本会自动从接口取，不需要人工处理。默认公钥是 512 位，单段明文上限 53 字节——超长密码会报错，这是真实边界。

## 其他

| 项 | 值 |
|---|---|
| 令牌传递 | 请求头 `Authorization`（`auth/filter/JWTFilter.java:38`） |
| 接口文档 | **优先**打开 `http://<v1>/deApi#/home`（knife4j 亦常见 `/doc.html`）；skill 缺接口说明时先查这里，再只读调接口，最后才考虑用户自备源码 |

生产环境前端 `baseURL = './'`（`frontend/.env.production:6`），部分部署走 nginx 反代 `/de-api/`。**Phase 0 必须确认实际可用的 base path**，否则所有路径都会 404。

## 核心资源

| 资源 | 基础路径 | 常用子路径 |
|---|---|---|
| 数据源 | `/datasource` | 见下表 |
| 数据集分组 | `/dataset/group` | tree / save / delete |
| 数据集表 | `/dataset/table` | list / save / detail |
| 数据集字段 | `/dataset/field` | listByTableId / save |
| 图表 | `/chart/view` | findById / save / chart-data |
| 看板目录与画布 | `/panel/group` | 见下表 |
| 看板组件 | `/panel/view` | 组件与布局数据 |
| 导出看板 | `/panel/group/exportDetails`、`/innerExportDetails` | 导出整板 JSON，迁移的输入源 |
| 用户 | `/api/user` | 列表 / 保存 |

### v1 数据源接口全表（`DatasourceController`）

| 路径 | 方法 | 释义（@ApiOperation） | 迁移用途 |
|---|---|---|---|
| `/datasource/add` | POST | 新增数据源 | 不用（v3 才是落点） |
| `/datasource/update` | POST | 更新数据源 | 不用 |
| `/datasource/types` | GET | 数据源类型 | 类型白名单对照 |
| `/datasource/validate` | POST | **校验**（传配置测连通） | 迁移前预检 |
| `/datasource/validate/{id}` | GET | 校验指定数据源 | 迁移前预检 |
| `/datasource/list` | GET | 查询当前用户数据源 | **枚举** |
| `/datasource/list/{type}` | GET | 按类型查询 | 枚举 |
| `/datasource/get/{id}` | POST | 查询数据源详情（含密文 configuration） | **读取待解密配置** |
| `/datasource/getTables/{id}` | POST | 查数据源下属所有表 | db 数据集重建 |
| `/datasource/getSchema` | POST | 获取 schema | 同 v3 |
| `/datasource/delete/{id}` | POST | 删除数据源 | 不用（v1 只读） |
| `/datasource/checkApiDatasource` | POST | 校验 API 数据源 | API 类数据集 |

### v1 看板接口全表（`PanelGroupController`）

| 路径 | 释义 | 迁移用途 |
|---|---|---|
| `/panel/group/tree` | 目录树（POST） | **枚举看板清单** |
| `/panel/group/findOne/{id}` | 查看单个看板（GET） | **读取 canvasStyleData** |
| `/panel/group/save`、`/update`、`/move` | 保存/更新/移动 | 不用（v1 只读） |
| `/panel/group/exportDetails`、`/innerExportDetails` | 导出看板明细 | **迁移输入源** |
| `/panel/group/queryPanelViewTree` | 查看板视图树 | 图表清单枚举 |
| `/panel/group/queryPanelComponents/{id}` | 查看板组件 | 组件校验 |
| `/panel/group/deleteCircle/{id}` | 删除 | 不用 |
| `/panel/group/updatePanelStatus/{panelId}` | 更新发布状态 | 对照 v3 发布语义 |
| `/panel/group/autoCache`、`/findUserCache`、`/checkUserCache` | 缓存机制 | 不用 |

v1 的只读立场：本 skill 对 v1 **只调 GET / 读取类与导出类**，`/save` `/update` `/delete` 一律不碰。

## 迁移用得到的关键字段

| 表 / 接口 | 字段 | 说明 |
|---|---|---|
| `panel_group` | `panel_type` | 取值 `self` / `system`，**1.18 无大屏类型** |
| `panel_group` | `pid` / `level` / `node_type` | 目录树结构，迁移时按层重建 |
| `panel_view` | `content` | **gzip 压缩的 byte[]**，必须解压后解析，禁止直接读 |
| `chart_view` | `render` | 图表配置整块 JSON，v3 需拆成 x_axis / y_axis / ext_* |
| `chart_view` | `tableId` / `sceneId` | 指向数据集与看板，迁移须重写为新 id |
| 数据源 | `configuration` | AES 密文，密钥固定 `www.fit2cloud.co` / IV `1234567890123456`（`EncryptUtils.java:8-9`） |
| 用户 | `password` | 无盐 MD5（`SysUserService.java:98`），**不可迁移** |

## 数据源配置解密

密钥为 16 字节，即 AES-128-CBC，PKCS5 填充。**不要自己实现 AES**，用系统自带 openssl：

```bash
echo '<base64配置>' | base64 -d \
  | openssl enc -aes-128-cbc -d -K $(printf 'www.fit2cloud.co' | xxd -p) \
      -iv $(printf '1234567890123456' | xxd -p) 2>/dev/null | tr -d '\000'
```

脚本内已封装为 `decrypt_v1_config()`，优先用 openssl，未安装时回退 pycryptodome（若可用）。

解出明文后**只用于调 v3 创建接口**，不得落盘、不得进日志。v3 会用每实例随机密钥重新加密。
