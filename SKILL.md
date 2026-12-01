---
name: de-migrate-v1-to-v3
description: 把 DataEase v1（1.18.x）企业版看板以「应用导出 → DET2 模板 → 大屏 → 绑定数据集」迁到 v3.3.x；验收要求图片/相对位置/居中/样式/数据/提示/RGB/图例/标签/文字与 v1 一致。排障优先 skill 文档，缺则先查 v1 在线 API 文档 /deApi#/home；源码由用户按需自备。触发词：dataease 迁移、v1 迁 v3、应用模板迁移、DET2、1.18 升级 3.3。
---

# DataEase v1 → v3 迁移（应用模板主路径）

**主路径（单源可导出应用）**：v1 应用 zip → convert DET2 → v3 模板 → `new_inner_template` 建 **dataV** → bind → **标准化检查** → 截图验收。  

**旁路（多源 / 应用导出失败）**：v1 JSON（API 只读）重建 → v3 API 落板（允许多 `datasourceId`）→ **同一套验收门禁**。  
**禁止** CDP 拖拽建板。CDP **只**用于登录态与截图/编辑器验收（与主路径相同标准）。

## AI 查证优先级（客户环境必守）

skill **不打包** DataEase 源码。`dataease-1.18.x` / `3.x` 由用户按需放到**自己工作区的参考资料**下（见 `SOURCE-TREES.md`）。文档里的类名/路径锚点可保留查阅，但 **禁止一上来翻源码**。前一层够用就停：

| 顺序 | 去哪里 | 解决什么 |
|---|---|---|
| **1** | 本文件 + `references/14` `20` `21` `17` `18` + 映射/`fixtures` + `scripts/` | 流程、踩坑、门禁、已实现转换（**优先**） |
| **2** | **v1 在线 API 文档** `http://<v1_base>/deApi#/home`（亦见 `/doc.html`） | skill 里没有的接口/字段/分组——**先看这里**，再决定要不要实测 |
| **3** | **现场只读调 API**（用工作区 config） | v1：`export2AppCheck` / `findOne` / `chart/view/get` / 树；v3：`findById` / `getData` / 数据集详情 |
| **4** | 继续翻 skill 其它文档（`02`/`03`/`15`/`16`…）与现象分析 | 文档化不够时的归纳；结论回写 `14`/`20`/`21` |
| **5** | 用户自备源码（工作区参考资料） | **仅** 1–4 仍不够且用户已提供对应版本源码时 |

**禁止**：skill 里没有答案就去搜 `参考资料` / `dataease-*` / 外部仓库。  
**禁止**：把「skill 内无 dataease 源码目录」当成阻塞——改为打开 `/deApi#/home` 或只读调接口。

## 通用包 vs 工作区（交付约束）

| 位置 | 放什么 | 禁止 |
|---|---|---|
| **本 skill** | 通用规则、脚本、类型映射、门禁、可复用踩坑经验 | IP、账号密码、AK/SK、board_id、批次 DET2、截图、现场复盘原文 |
| **工作区**（与 skill 平级，客户侧自建同名目录亦可） | `env/config.json`、`runs/`、`out/`、`scratch/`、现场文档 | 不要回写进 skill 正文 |

本仓库工作区路径示例：`../工作区(临时数据、文档可以放这里)/`。  
客户现场：在 skill 外自建工作区，把 `scripts/config.example.json` 复制为 `工作区/env/config.json` 后填写。

CLI 示例中的 `config.json` / `runs/` **均指工作区路径**，不在 skill 包内。

## 文档分层

| 层级 | 路径 | 内容 |
|---|---|---|
| 入口 | 本文件 | 硬规则、开始步骤、排错索引 |
| 流程手册 | `references/20-det2-app-playbook.md` | Phase A–E + 易忽略点 |
| 管线/接口 | `references/17-app-det2-pipeline.md` | 硬约束、源码锚点、CLI |
| **标准检查** | `references/21-post-migrate-checks.md` | **M01–M25 机器门禁 + 肉眼摘要** |
| 验收细则 | `references/18-acceptance-pixel-parity.md` | A/B 像素级清单 |
| 踩坑短条 | `references/14-踩坑清单.md` | §十四 应用模板坑（已泛化，无现场密钥） |
| 类型映射 | `references/chart-type-map.json` / `11-chart-type-map.md` | line-stack→area-stack 等 |
| 源码说明 | `references/SOURCE-TREES.md` | skill **不内置**源码；用户自备到工作区参考资料 |
| 在线 API 文档 | v1：`/deApi#/home`（`/doc.html`） | skill 缺接口说明时优先打开 |
| **现场产物** | **工作区** `runs/` / `env/` / `out/` | 配置、批次、案例复盘 |

排错顺序：skill 门禁/手册 → **`/deApi#/home`** → 只读调 API → 其它文档/分析 →（最后）用户自备源码。

---

## 硬规则

0. **v1 只读**：禁止写/删/改密；用户迁移只读列表后在 v3 create。  
1. **写 v3 后重读再判定**（`findById` / reload）。  
2. **API 建板，CDP 只验收**（主路径与多源旁路均如此）。  
3. **只迁 dataV**，不迁 dashboard。  
4. **不直写 v3 库**。  
5. **ID/JSON**：UUID→雪花；`dynamicData` value 为对象；canvasStyle 套 39 键模板。  
6. **验收一视同仁**：无论主路径还是多源旁路，必须过 `21`（M + P + C）+ `18` 肉眼 + 用户确认——提示、可再编辑、样式、字号、图表、标题、图片/背景等不得降标。  
7. **名称前缀 `MIG-`**；目录树同名同层。  
8. **规范 vs 现场**：具体 IP、board_id、密码、单次批次 DET2 **只放工作区**；可复用规则回写 `references/`。  
9. **分流**：`export2AppCheck=true` → 主路径；`checkMes` 含多数据源/excel/api/template 等 → 旁路或缺口，禁止硬套 DET2。  
10. **查证**：先 skill；缺则 **`/deApi#/home`** → 只读调 API → 再分析；源码仅用户自备且排最后（见「AI 查证优先级」）。

---

## 「开始」

### 1. 凭据

```bash
cp scripts/config.example.json <工作区>/env/config.json   # 填写后勿外发、勿提交 skill
```

### 2. 连通 / 盘点

```bash
python scripts/de_migrate.py env --config <工作区>/env/config.json
python scripts/de_migrate.py inventory --config <工作区>/env/config.json
```

### 3. 试点（1 板）

```bash
python scripts/de_app_pipeline.py pilot --config <工作区>/env/config.json --name <关键词> --out <工作区>/runs/pilot-<名>
python scripts/de_verify_migrate.py --config <工作区>/env/config.json --board-id <id> --zip <对应.zip> --out <工作区>/runs/pilot-<名>/verify.json
```

### 4. 批量

```bash
python scripts/de_app_pipeline.py batch --config <工作区>/env/config.json \
  --zip-dir <v1_apps_batch目录> --out <工作区>/runs/batch-<日期> [--map dataset_map.json] [--exclude 可选]
python scripts/de_verify_migrate.py --config <工作区>/env/config.json --summary <工作区>/runs/batch-<日期>/batch_summary.json \
  --out <工作区>/runs/batch-<日期>/verify.json
```

`export2AppCheck` 失败 → 按 `checkMes` 分流：能旁路的走多源旁路，否则缺口清单，**不硬导 DET2**。

### 5. 多源旁路（应用导出不可用时）

```
v1: panel/group/findOne + chart/view/get + 数据源/数据集关系（只读 JSON）
  → 转换组件/视图/样式（复用主路径 normalize 经验）
  → v3 API：先备好多数据源与数据集 → saveCanvas / chart save 落板并绑轴
  → 验收：与主路径同一套 de_verify_migrate + de_cdp_qa + 18
```

细则见 `references/20-det2-app-playbook.md` §多源旁路。CDP 不建板。

### 6. 验收门禁（主路径 = 旁路，同一标准）

1. `de_verify_migrate`：`21` 中 M 门全 PASS（含提示色、标题字号、图片、padding、refreshTime 可编辑等）  
2. **`de_cdp_qa`**：P01–P06 对账 + C01–C05 浏览器自检（截图落工作区 `runs/.../qa/`）  
3. `18` A/B 肉眼：图表一致、图例/提示、标题样式、文字大小、图片/背景、不错位  
4. 用户确认与 v1 一致；实验室可用 `--scan-drafts` / `--cleanup-drafts --i-am-lab`（**禁止对客户正式 config 清理**）

---

## 标准化检查经验（曾踩 → 门禁）

| 现象 | 标准项 | 自动化 |
|---|---|---|
| 标题字号不对 | 富文本须 HTML `font-size`（不读 style.fontSize） | M04/M05 |
| 富文本被裁切 / 字面量 br | 还原 `<br>`/`&nbsp;`；**勿对 HTML 富文本估行长高** | M04 |
| 中间媒体卡叠乱 | de-rich-text 被 fit 撑高；须按 v1 回写 height | 见 14.18 |
| 悬浮图例/提示发白 | `legend.textStyle`→`legend.color`；补 tooltip 色/底 | M19/M20 |
| 折线往下冒 / 图被裁 / 白边 | **innerPadding 默认必须 0**（禁 12）；Picture 禁白底 select | M21 |
| 框标题丢失 | `text.fontSize` 转 int；`titleShow` 跟 `show` | M22 |
| 明细表空白/看不清 | v1 `tableColor`→`tableHeader`/`tableCell` | M23 |
| 地图/散点有框无视图 | convert 补 `innerType`；create 后 **orphan 修复** | M24 |
| 编辑换轴「请输入正确数值」 | `refreshTime` 须为 1–3600 整数（禁 null） | M25 |
| 画布发黑 | `backgroundColorSelect=true` + v1 底色 | M01 |
| 地图空白 | `map.id` + `render=antv`；bind 后再 normalize | M08/M09 |
| 有图无坐标轴 | 补全 `axisLine.lineStyle` | M11 |
| 百分比一长串小数 | formatter `auto`→`value` | M12 |
| 指标卡色/字号 | quota*/dimension* → indicator* | M13 |
| 指标卡 NPE | `compareCalc.type` | M14 |
| 图片不显示 | `propValue={url,flip}` | M06 |
| 卡框丢失 | `commonBackground.outerImage` | M07 |
| 排序与 v1 不一致 | **禁止**擅自改 sort；`none` 保持 `none`（含 year） | P03 |
| 百分比标签丢失 | v1 `{c}%` → v3 `labelFormatter.suffix=%` + `showQuota`；轴 `suffix=%` 同步 | P07 |
| 类型未注册 | 禁 line-stack/text/echarts | M09/M10 |
| 日期时钟丢失 | `de-show-date`→`DeTimeClock` + `formatInfo` | P01 |
| 地图提示空 | 地图需 `seriesTooltipFormatter`；非地图勿盲塞 | M20 |
| SVG 虚线变实 | 细长 SVG 用 `adaptation=equiratio` + 高 DPI | 14.31 |

完整表：`21-post-migrate-checks.md`。实现：`scripts/de_verify_migrate.py` + `de_app_pipeline` 内 normalize。

---

## 管线排错速查

| 症状 | 处置 |
|---|---|
| export2AppCheck 失败 | 缺口清单 |
| views=0 | UUID / dynamicData 双重 stringify |
| 「内容加载失败」 | 39 键 canvasStyle |
| 白板 / 无轴 / 无地图 | 跑 `de_verify_migrate` 看 M08–M11 |
| 有组件无数据（orphan） | create 须 `_repair_orphan_views`；查 M24 |
| 图往下冒 / 白边 | padding≠0 或 Picture 白底 → M21 |
| 「无权访问」 | 登录 + `#/preview?dvId=&dvType=dataV` |
| auto map=0 | zip 键 `datasetTablesInfo` |

---

## 模型协作

1. 改行为 / 排障前：严格按「AI 查证优先级」（skill → **`/deApi#/home`** → 只读调 API → 分析 → 用户自备源码）。  
2. 用脚本，不手拼大 payload。  
3. 每板交付：board_id、verify.json、preview、是否请用户验收——**产物写入工作区**。  
4. 新踩坑：能标准化的进 `14`/`20`/`21`（写成通用表述）；案例细节进工作区 `runs/cases/<名>/`。  
5. 全量前等用户「确认全量」。  
6. **交付客户前自检**：skill 内无 `config.json`、无 `runs/`/`out/`、无 `dataease-*` 源码树、脚本/文档无真实 IP/密码/AK。  
7. **客户环境**：skill 无源码目录是正常的；缺接口说明先开 v1 `/deApi#/home`，不要停工去翻参考资料。
