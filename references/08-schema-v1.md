# v1 端数据模型全量参考（1.18.27）

> 源：`core/backend/src/main/resources/db/migration/V2__dataease_ddl.sql` 及后续 ALTER、`sdk/dataease-plugin-common/.../domain/*.java`、前端 `component-list.js` / `panel.js`。
> 用途：转换器实现时不再需要打开源码。所有 DDL 原样摘录。

## 一、数据源 `datasource`

```sql
CREATE TABLE IF NOT EXISTS `datasource` (
    `id`            varchar(50) NOT NULL DEFAULT '',
    `name`          varchar(50) NOT NULL,
    `desc`          varchar(50),
    `type`          varchar(50) NOT NULL,          -- mysql/oracle/... 见 v3 枚举对照
    `configuration` longtext   NOT NULL,          -- AES 密文，密钥见 07-evidence.md 第7条
    `create_time`   bigint(13) NOT NULL,
    `update_time`   bigint(13) NOT NULL,
    `create_by`     varchar(50),
    PRIMARY KEY (`id`)
);
```

`configuration` 解密后为连接参数 JSON（host / port / dataBase / username / password / jdbcUrl 等），结构与 v3 `Configuration` 同源，键名见 `09-schema-v3.md` 第四节。

## 二、数据集四表

```sql
CREATE TABLE IF NOT EXISTS `dataset_group` (
    `id` varchar(50) NOT NULL, `name` varchar(64) NOT NULL,
    `pid` varchar(50), `level` int(10),
    `type` varchar(50),                      -- group or scene
    `create_by` varchar(50), `create_time` bigint(13),
    PRIMARY KEY (`id`)
);

CREATE TABLE IF NOT EXISTS `dataset_table` (
    `id` varchar(50) NOT NULL, `name` varchar(64) NOT NULL,
    `scene_id` varchar(50) NOT NULL,         -- 所属数据集分组
    `data_source_id` varchar(50),
    `type` varchar(50),                       -- db,sql,excel,custom（后加 union、api）
    `mode` int(10) DEFAULT 0,                 -- 0-直连，1-定时同步
    `info` longtext,                          -- 表原始信息（SQL 文本 / 表名 / excel 路径）
    `create_by` varchar(50), `create_time` bigint(13),
    PRIMARY KEY (`id`)
);

CREATE TABLE IF NOT EXISTS `dataset_table_field` (
    `id` varchar(50) NOT NULL, `table_id` varchar(50) NOT NULL,
    `origin_name` varchar(255) NOT NULL, `name` varchar(255) NOT NULL,
    `dataease_name` varchar(255) NOT NULL,
    `type` varchar(50) NOT NULL,              -- 原始字段类型
    `size` int(11),
    `de_type` int(10) NOT NULL,               -- 0文本 1时间 2整型 3浮点 4布尔 5地理
    `de_extract_type` int(10) NOT NULL,
    `checked` tinyint(1) NOT NULL DEFAULT 1,
    `column_index` int(10) NOT NULL,
    `last_sync_time` bigint(13),
    PRIMARY KEY (`id`)
);
-- 后续 ALTER 增列：group_type（d维度/q指标）、ext_field（0普通 1自定义计算）、
-- date_format、date_format_type、accuracy、params、order_checked 等

CREATE TABLE IF NOT EXISTS `dataset_table_union` (
    `id` varchar(50) NOT NULL,
    `source_table_id` varchar(50), `source_table_field_id` varchar(50),
    `source_union_relation` varchar(50),      -- 1:1、1:N、N:1
    `target_table_id` varchar(50), `target_table_field_id` varchar(50),
    `target_union_relation` varchar(50),
    `create_by` varchar(50), `create_time` bigint(13),
    PRIMARY KEY (`id`)
);

CREATE TABLE IF NOT EXISTS `dataset_table_incremental_config` (  -- 增量同步（直连无此项）
    `id` varchar(50) NOT NULL, `table_id` varchar(50) NOT NULL,
    `incremental_delete` longtext, `incremental_add` longtext,
    PRIMARY KEY (`id`)
);
```

## 三、看板与图表

```sql
CREATE TABLE `panel_group` (
    `id` varchar(50) NOT NULL, `name` varchar(255), `pid` varchar(255),
    `level` int(10), `node_type` varchar(255),       -- folder or panel
    `create_by` varchar(255), `create_time` bigint(13),
    `panel_type` varchar(255) NOT NULL,              -- self / system（无大屏类型）
    `panel_style` longtext NOT NULL,                 -- canvasStyleData JSON
    `panel_data` longtext,                            -- 早期字段，1.18 内容主要在 panel_view
    -- 后续 ALTER：update_by/update_time/mobile_layout/watermark_open/panel_sort/status
    PRIMARY KEY (`id`)
);

CREATE TABLE `panel_view` (
    `id` varchar(50) NOT NULL,
    `panel_group_id` varchar(50),
    `content` blob,                -- gzip 压缩的 componentData JSON（见 07-evidence 第1、2条）
    `create_by` varchar(255), `create_time` bigint(13),
    `update_by` varchar(255), `update_time` bigint(13),
    PRIMARY KEY (`id`)
);
-- 域对象另有：position、chart_view_id、copy_from_panel、copy_from_view、copy_id
```

`chart_view` 全列清单（DDL + 历次 ALTER）见 `07-evidence.md` 第 10 条，此处不重复。

## 四、componentData 元素结构（前端 `component-list.js`）

```js
{
  id, component,           // 'user-view' | 'v-text' | ... 见 component-map.json
  label, propValue, icon,
  type,                    // view / media / text ...
  mobileStyle: BASE_MOBILE_STYLE,   // {style{width,height,left,top,borderRadius}, x,y,sizex,sizey,miniSizex,miniSizey,auxiliaryMatrix}
  hyperlinks: HYPERLINKS,
  style: { width, height, left, top, rotate, opacity, borderStyle, borderWidth, borderRadius },
  x, y, sizex, sizey,      // 移动端矩阵坐标
  auxiliaryMatrix: true, miniSizex: 1, miniSizey: 1
}
```

`COMMON_BACKGROUND`（组件背景）：`backgroundColorSelect / color / alpha / borderRadius / innerPadding / enable / backgroundType(innerImage|outerImage) / innerImage / innerImageColor / outerImage`。

## 五、canvasStyleData 全键（`panel.js` CANVAS_STYLE）

```
width(1600) height(900) scale(100) scaleWidth scaleHeight
selfAdaption(true) auxiliaryMatrix(true) openCommonStyle(true)
panel: { backgroundColorSelect, color, alpha, borderRadius,
         backgroundType, innerImage, innerImageColor, outerImage,
         gap('yes'|'no'), moduleId, themeId }
aidedDesign: { showGrid, matrixBase }
pdfPageLine: { showPageLine, proportion }
autoSizeAdaptor(true) refreshViewEnable(false) refreshViewLoading(true)
refreshUnit('minute') refreshTime(5) refreshBrowserEnable(false) refreshBrowserTime(5)
showPublicLinkButton(true) themeId('system_1') chartInfo{...}
```

## 六、用户与部门

```sql
CREATE TABLE `sys_user` (
    `user_id` bigint(20) NOT NULL AUTO_INCREMENT,
    `dept_id` bigint(20),           -- 部门，见组织映射三策略
    `username` varchar(255), `nick_name` varchar(255), `gender` varchar(2),
    `phone` varchar(255), `email` varchar(255),
    `password` varchar(255),        -- 无盐 MD5，不可迁移
    `is_admin` bit(1), `enabled` bigint(20),
    `create_by`,`update_by`,`pwd_reset_time`,`create_time`,`update_time`,`language`,
    PRIMARY KEY (`user_id`)
);
CREATE TABLE `sys_dept` ( `dept_id`,`pid`,`sub_count`,`name`,`dept_sort`,`create_by`,`update_by`,`create_time`,`update_time` );
```

角色与授权：`sys_role` / `sys_users_roles` / `sys_roles_menus`，资源授权在 `sys_auth` 系列（v1 专有，v3 是 `per_busi_resource` + relation，模型不同，走接口重建）。

## 七、迁移读取顺序（依赖链）

```
datasource ──► dataset_table(按 data_source_id) ──► dataset_table_field
                                            └─► dataset_table_union / incremental_config
sys_user（用户先建，归属用）
panel_group（目录树先行，folder 先于 panel）
panel_view（gzip 解压 → componentData） + chart_view（按 scene_id）
```
