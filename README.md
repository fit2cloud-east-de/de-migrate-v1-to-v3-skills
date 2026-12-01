# DataEase v1 → v3 迁移 Skill

将 **DataEase 企业版 v1（1.18.x）** 数据大屏迁移到 **v3.3.x** 的通用能力包：脚本管线 + 验收门禁 + 可复用经验文档。  
面向实施与 AI Agent；**不含**客户环境凭据、批次产物，也**不打包** DataEase 开源整仓。

---

## 能力概览

| 能力 | 说明 |
|---|---|
| 主路径 | v1 应用导出 → DET2 转换 → v3 模板 → 建 **dataV** → 绑定数据集 → 标准化检查 |
| 旁路 | 应用导出不可用时（如多数据源）：v1 JSON（只读 API）重建 → v3 API 落板 → **同一套验收** |
| 验收 | 结构门禁 + v1 对账 + 浏览器自检 + 像素级肉眼清单（提示、可再编辑、样式、字号、图表、标题、图片等） |
| 原则 | **API 建板，CDP 只验收**；v1 只读；不直写数据库 |

**分流**：单数据源且 `export2AppCheck` 通过 → 优先 DET2 主路径；否则按原因走旁路或缺口清单（禁止硬导）。

### 标准阶段（实施 / Agent 必须遵守）

1. 凭据 · 连通 · 盘点  
2. **用户**（建议靠前，勿拖到全部大屏之后）  
3. 数据源 → 数据集 → 目录树 → 映射表  
4. **用户确认数据层**  
5. **血缘分析 + 逐板 `export2AppCheck` → 分成「单源 DET2 / 多源旁路 / 缺口」**（未分类不得批量建板）  
6. 按队列迁大屏  
7. 同一套验收门禁  

禁止：数据层一结束就全体导出转换建板，再最后才迁用户。

---

## 目录结构

```
de-migrate-v1-to-v3-skills/
├── README.md                 # 本说明（项目介绍）
├── SKILL.md                  # Agent 入口：硬规则、步骤、查证优先级
├── scripts/                  # 迁移 / 校验 / QA 脚本
│   └── config.example.json   # 配置模板（复制到工作区后填写）
├── references/               # 流程、踩坑、API、门禁、映射（通用）
├── fixtures/                 # 样例 JSON / 画布模板
└── docs/                     # 通用补充说明（现场文档请放工作区）
```

现场配置与运行产物请放在 **skill 外的工作区**（如 `env/`、`runs/`、`out/`），不要写回本包。

---

## 快速开始

1. 复制配置并填写 v1 / v3 地址与密钥：

```bash
cp scripts/config.example.json <工作区>/env/config.json
```

2. 按 `SKILL.md`「标准阶段顺序」执行：数据层确认 → **血缘+分流** → 再按队列迁屏 → 验收。

3. 每板验收：`de_verify_migrate.py` + `de_cdp_qa.py` + `references/18-acceptance-pixel-parity.md`。

常用命令示例：

```bash
python scripts/de_app_pipeline.py pilot --config <工作区>/env/config.json --name <关键词> --out <工作区>/runs/pilot-<名>
python scripts/de_verify_migrate.py --config <工作区>/env/config.json --board-id <id> --zip <v1.zip> --out <工作区>/runs/pilot-<名>/verify.json
```

---

## 文档导航

| 文档 | 用途 |
|---|---|
| [`SKILL.md`](SKILL.md) | 硬规则、开始步骤、排错、AI 查证优先级 |
| [`references/20-det2-app-playbook.md`](references/20-det2-app-playbook.md) | 完整流程手册 |
| [`references/17-app-det2-pipeline.md`](references/17-app-det2-pipeline.md) | 管线硬约束与 CLI |
| [`references/21-post-migrate-checks.md`](references/21-post-migrate-checks.md) | 标准化检查（M / P / C） |
| [`references/18-acceptance-pixel-parity.md`](references/18-acceptance-pixel-parity.md) | 像素级验收 |
| [`references/14-踩坑清单.md`](references/14-踩坑清单.md) | 踩坑与对策 |
| [`references/SOURCE-TREES.md`](references/SOURCE-TREES.md) | 源码由用户按需自备，不在本包内 |

排障顺序建议：本包手册/门禁 → v1 在线 API 文档 **`http://<v1>/deApi#/home`** → 只读调接口 → 再分析；源码放最后且仅当用户已提供。

---

## 范围与限制

- **迁入对象**：数据大屏（dataV）；不迁 dashboard 为默认路径。  
- **应用导出约束**（v1 产品能力）：须有数据集、非 excel/api 数据集、视图非 `dataFrom=template`、**单数据源**（单源多数据集可以）。  
- **多源板**：走 JSON API 旁路，验收标准不降。  
- **不包含**：客户 IP/账号/密钥、批次 DET2/截图、DataEase 源码树。

---

## 许可与交付

本目录作为可复用 **Skill / 实施包** 交付；现场密钥与任务产物与包分离管理。  
Agent 执行细节以 `SKILL.md` 为准。
