# Git 仓库接入体检工具（repo-checkup）

> 输入公开 GitHub 仓库地址 → 自动浅克隆 → 四维体检（完整度 / Windows 专用脚本 / 硬编码路径 / 密钥泄漏）→ 接入就绪度评分 + 可视化报告 + 风险清单 + AI 接入建议。

## 快速启动（Windows PowerShell）

**后端**（前置：Python 3.10+、git）：

```powershell
cd D:\pycharm\repo-checkup
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
# AI 建议模块（可选）：设置环境变量 AI_API_KEY（通义千问 key，缺失时自动降级为提示卡）
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**前端**（前置：Node 18+；PowerShell 请用 npm.cmd，避免 npm.ps1 执行策略拦截）：

```powershell
cd D:\VueProjects\repo-checkup-web
npm.cmd install
npm.cmd run dev        # http://localhost:5173
```

- API 文档（自动生成）：http://localhost:8000/docs
- 前端经 vite 代理转发 /api → 8000，联调零 CORS 负担

## 接口清单

| 编号 | 接口 | 用途 |
|---|---|---|
| API-1 | POST /api/scan | 建任务秒回 taskId（克隆在后台，错误码 E00-E05+六类细分） |
| API-2 | GET /api/scan/{taskId} | 四态轮询；done 携完整报告（内存→落盘回落，24h 可复看） |
| API-3 | GET /api/scan/{taskId}/export | 报告导出 Markdown 文件下载（加2：拼装在 exporter.render_markdown 纯函数，路径同接口契约 3.7） |
| API-4 | POST /api/scan/{taskId}/check-update | 检查上游更新（加4：GitHub compare 基准 SHA，local 报告返回不可用说明，路径同契约） |
| API-8 | GET /api/error-codes | 错误码对照表（后端 errcodes 注册表唯一源，前端拉取渲染失败态码表——消灭双轨） |
| API-7 | GET /api/history | 历史报告索引（前端历史面板数据源） |
| API-6 | GET /api/health | 健康检查（运维自检） |
| — | POST /api/scan-local | DEV ONLY：本地目录直扫（当日 github.com 通道超时的联调后门，评审走 API-1） |

## 评分权重表（公开可查）

| 维度 | 满分 | 计分方式 |
|---|---|---|
| 密钥安全 | 40 | critical 每条 -20；warn 每条 -5；**任一 critical 命中 → 一票否决，总分封顶 25** |
| 完整度 | 30 | README 12（有无 6 + 质量 6）/ 依赖清单 10 / 启动脚本 8 |
| 硬编码路径 | 20 | warn 每条 -2，扣完为止 |
| Windows 脚本 | 10 | info 每条 -3（提示性定位） |

**权重理由链**：安全是接入的先决条件（密钥泄漏 = 立即轮换级别事故），故 40 分最高且一票否决；完整度决定上手成本，30 分次之；路径影响可移植性 20 分；Windows 脚本仅提示性 10 分。

**定性三档**：≥80 可直接接入（ready）| 50-79 修复后可接入（fixable）| <50 或触发否决 不建议直接接入（blocked）。

**误报立场**：检测关键项"宁误报不漏报"——白名单目录（test/docs/examples 等）命中自动降级，每条命中携带上下文行供人工复核。

## 更新跟踪设计

- **怎么发现更新**：**已实物化为 API-4 检查更新**（按需调 GitHub compare API 比对基准 SHA，报告页“检查上游更新”按钮）；全量重算的增量扫描仍为设计说明；
- **怎么避免全量重算**：`git fetch` 后 `git diff --name-only oldSHA newSHA` 取变更文件清单，只重扫变更文件并重算受影响维度，未变更文件复用缓存结果（.repos/ 目录已是克隆缓存）；
- **报告标注 commit**：报告固定携带 `commitSha` 字段并在报告页展示（已实现）；
- **限流兜底**：匿名 API 60 次/小时 → ETag 条件请求（304 不计额度）+ 失败时返回旧报告并标注"数据截至 commit abc1234"。

## 测试

```powershell
.venv\Scripts\python.exe -m pytest tests -v    # 72 个用例：URL 解析/克隆错误六分类/检测器/评分/持久化/AI 降级/Markdown 导出/上游更新检查/错误码注册表
```

## 目录结构

```
repo-checkup-web/       # 前端（Vue3 + TS + Pinia/Hooks 分层）
  src/types/            # 契约类型层（与后端 JSON 一一同构）
  src/api/              # 接口层
  src/store/            # Pinia 纯数据容器
  src/composables/      # Hooks（扫描流程/历史/图表选项构建）
  src/components/       # 展示组件（template→script 顺序，样式集中 common.css）
  script/           # 后端（FastAPI + 纯函数检测器 + 规则驱动）
    main.py               # 路由与任务状态机（fetching→scanning→scoring→advising）
    fetcher.py            # R1 三道闸门（预检/浅克隆+超时熔断/SHA；抛错引用 errcodes 常量）
    errcodes.py           # 错误码注册表（唯一事实源：常量 + 码表 + lookup，供 /api/error-codes）
    scanners.py           # 检测器四件套（规则来自 rules.json）
    score.py              # 评分引擎（权重+一票否决+三档）
    advisor.py            # AI 建议（摘要喂 LLM+JSON 约定+双层降级）
    persistence.py        # 报告落盘（24h 复看）
    tests/                # 67 个 pytest

```
