# v3 端数据模型全量参考（3.3.1）

> 源：`sdk/common/src/main/java/io/dataease/dao/auto/entity/*.java`、`sdk/extensions/extensions-datasource/.../Configuration.java` 与 `DatasourceConfiguration.java`、前端 `component-list.ts`。
> 主键类型全部为**雪花 Long**（v1 是 UUID 字符串）——必须维护映射表。

## 一、数据源 `core_datasource`

| 列 | 说明 |
|---|---|
| `id` | 主键（Long） |
| `name` / `description` | 名称 / 描述 |
| `type` | 类型，见第三节枚举 |
| `pid` | 父级（folder 结构） |
| `edit_type` | 更新方式：0 替换 / 1 追加 |
| `configuration` | **明文传入 → v3 加密存储**（每实例随机密钥），16MB |
| `create_time` / `update_time` / `update_by` / `create_by` | 审计 |
| `status` | 数据源状态（16MB JSON） |
| `qrtz_instance` / `task_status` | 同步实例 / 任务状态 |
| `enable_data_fill` | 数据填报开关 |

### 配置明文结构（`Configuration.java`）

```
type, name, catalog, catalogDesc, extraParams,
keywordPrefix/keywordSuffix, aliasPrefix/aliasSuffix,
host, jdbcUrl, urlType, port, username, password,
dataBase, schema, customDriver(default), authMethod(passwd),
connectionType, charset, targetCharset, driver,
initialPoolSize(5), minPoolSize(5), ...
```

### 类型枚举（`DatasourceConfiguration.DatasourceType`，含引号风格）

| 枚举值 | 展示名 | 分类 | 标识引号 |
|---|---|---|---|
| `mysql` / `mariadb` / `TiDB` / `StarRocks` / `doris` | OLTP/OLAP | ` `` ` |
| `impala` / `ck` (Clickhouse) / `h2` | OLAP | ` `` ` |
| `oracle` / `pg` / `kingbase` / `gaussdb` / `redshift` / `db2` | OLTP | `" "` |
| `sqlServer` | DL | `[ ]` |
| `es` (Elasticsearch) / `mongo` | DL | ` `` ` |
| `API` | API | ` `` ` |
| `Excel` / `ExcelRemote` | LOCALFILE | ` `` ` |
| `folder` | 目录节点 | — |

v1 → v3 类型映射按此表核对；v1 有而此表没有的类型进损耗清单。

## 二、数据集三表

`core_dataset_group`：`id / name(128) / pid / level / node_type(folder|dataset) / type(sql,union) / mode(0直连,1同步) / info(关系树16MB) / create_by / create_time / qrtz_instance / sync_status / update_by / last_update_time / 关联sql`

`core_dataset_table`：`id / name(128) / table_name(128) / datasource_id / dataset_group_id(必填) / type(db,sql,union,excel,api) / info(16MB) / sql_variable_details(16MB)`

`core_dataset_table_field`：`id / datasource_id / dataset_table_id / dataset_group_id / chart_id / origin_name(必填) / name / description / dataease_name / field_short_name / group_list / other_group / group_type(d维度,q指标) / type(原始) / size / de_type(0文本,1时间,2整型,3浮点,4布尔,5地理,6二进制,7URL) / ext_field(0普通,1计算) / checked / column_index / last_sync_time / accuracy / date_format / date_format_type / params / order_checked`

与 v1 `dataset_table_field` 对照：**列名几乎同名**，v3 多 `chart_id / field_short_name / group_list / other_group / accuracy / params / order_checked`，v1 的 `de_extract_type` 无同名列（进损耗清单确认语义）。

## 三、可视化 `data_visualization_info`

| 列 | 说明 |
|---|---|
| `id` / `name` / `pid` / `org_id` / `level` | 主键 / 名称 / 父级 / **组织** / 层级 |
| `node_type` | folder / panel |
| `type` | **`dashboard` 或 `dataV`** |
| `canvas_style_data`（16MB）/ `component_data`（16MB） | 均为字符串 JSON，服务端不解析 |
| `mobile_layout` | 移动端布局（仅 dashboard 语义） |
| `status` | 发布状态（配合 snapshot 机制） |
| `self_watermark_status` / `sort` | 水印 / 排序 |
| `create_time` / `create_by` / `update_time` / `update_by` / `remark` | 审计 |

`core_chart_view` 全列见 `07-evidence.md` 第 10 条（v1 列名同名超集）。

## 四、componentData 元素结构（前端 `component-list.ts`，以 UserView 为例）

```js
{
  component: 'UserView', name, label,
  propValue: { textValue, urlList },
  icon: 'bar', innerType: 'bar',       // innerType 是图表子类型
  editing: false, canvasActive: false,
  actionSelection: ACTION_SELECTION,
  x: 1, y: 1, sizeX: 36, sizeY: 14,    // 格索引（可为小数）
  style: { adaptation, width, height },// 派生 px
  matrixStyle: {}
}
```

组件注册表全名单见 `component-map.json` 的 `v3_only` 与 `04-component-map.md`。

## 五、交互与快照表（发布机制的落点）

| 表 | 用途 |
|---|---|
| `snapshot_data_visualization_info` 等 `snapshot_*` | 草稿镜像；发布时复制回主表 |
| `visualization_linkage` / `visualization_linkage_field` | 联动 |
| `visualization_link_jump` / `_info` / `_target_view_info` | 跳转 |
| `visualization_outer_params` / `_info` / `_target_view_info` | 外部参数 |
| `visualization_subject` / `visualization_background` / `visualization_watermark` | 主题 / 背景 / 水印 |
| `per_busi_resource` | 组织维度的资源树（`orgId` / `orgRoot` / `rootPath`），权限落点 |
| `core_store` | 收藏 |

## 六、用户与组织（企业版，开源区缺失）

开源区仅有 `SubstituteUserServer`（代登录）。用户、组织、角色、行列权限均在 xpack 模块，**表结构不可见**——这是唯一必须靠现场样本/抓包补齐的空白。处置见 `00-env-checklist.md` 组织三策略与 `05-pitfalls.md` 第 10 条。

## 七、写入链路涉及的字段换算（速查）

| 对象 | v1 → v3 关键换算 |
|---|---|
| 主键 | UUID 字符串 → 雪花 Long，全程走映射表 |
| 数据源 | 解密 configuration → 按 `Configuration` 明文结构重建 → 调 `/datasource` 创建 |
| 数据集 | `scene_id` → `dataset_group_id`；`data_source_id` 重映射；`de_type` 语义同 |
| 看板 | `panel_style` → `canvasStyleData`；`panel_view.content`(gzip) → `componentData`；`type='dataV'` |
| 图表 | `chart_view` 列同名搬运；`table_id` / `scene_id` 重映射 |
| 坐标 | px → 格索引，公式见 `01-coordinate-model.md` 第三节 |
| 用户 | 账号可迁；密码不可迁；`dept_id` 走组织三策略 |
