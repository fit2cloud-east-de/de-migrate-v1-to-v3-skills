# fixtures 目录说明

这里放**脱敏后的样本**，用于校准 `references/component-map.json` 与验证坐标换算。样本不进版本库、不外发。

## 目录结构

```
fixtures/
├── v1/                       # v1 导出，每个看板一个 json
│   ├── small-panel.json      # 1-3 个组件，验证基础字段
│   ├── medium-panel.json     # 10-20 个组件，覆盖多数类型
│   └── complex-panel.json    # 含分组、Tab、重叠浮层
├── v3/
│   ├── blank-screen.json     # 空白大屏：1 图表 + 1 文本 + 1 图片
│   └── savecanvas-request.json   # 保存画布时的 request payload
└── README.md
```

## 脱敏要求

- 数据源配置里的密码必须替换掉，或整段 `configuration` 置空。
- 组件里的真实业务数据（SQL、字段名）可保留，但表名如含客户信息需替换。
- 不要放任何 `.env`、`config.json`、登录 token。

## 样本怎么拿

v1：管理端 → 仪表板 → 更多 → 导出；或在 `/doc.html` 里调 `POST /panel/group/exportDetails`。
v3：新建空白大屏，放 1 图表 + 1 文本 + 1 图片，保存；F12 → Network → 复制 `saveCanvas` 的 Request Payload 存为 `savecanvas-request.json`。

## 用途约束

- 样本只用于**离线解析**，脚本读取后只输出摘要，不把原始内容带进对话。
- `plan` 命令的 `--input` 指向 `fixtures/v1/` 即可批量生成计划。
- 每新增一类组件，就在 `medium-panel.json` 里补一个，避免反复做新样本。
