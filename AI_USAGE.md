# AI_USAGE.md · AI 协作工程记录

> 本文档记录本项目中 AI 的使用方式、验证方法，以及 **AI 答错但被实测发现并修正** 的真实记录

## AI 工具与使用方式

- **AI 编码助手**：生成模块骨架（fetcher/scanners/score/advisor/persistence）、前端组件与 TS 类型、测试用例
- **开发者角色**：逐段审查 AI 产出 → 构造真实用例验证 → 发现偏差 → 修正并记录
- **验证方法**：pytest 参数化用例（72 个）+ Playwright 真浏览器端到端 + PowerShell 原生 HTTP 实测 + 关键词 grep 终扫（防批量编辑静默失败）

## AI 答错被实测发现的记录

### 记录 1：subprocess.run(timeout) 在 Windows 杀不掉进程树

- **任务**：R1 浅克隆 60 秒超时熔断
- **AI 原始方案**：`subprocess.run(["git", "clone", ...], capture_output=True, timeout=60)` —— 语义上正确，文档也支持
- **我的验证**：对 16MB 真实仓库发起体检，实测 git 进程跑了 **235 秒**没有被杀掉，任务卡死在 fetching 30%
- **根因**：Windows 上 `run()` 超时后只终止直接子进程 git.exe；git 派生的孙进程（git-remote-https）**持有 stdout/stderr 管道句柄**，`communicate()` 等不到 EOF 永久阻塞——熔断形同虚设
- **修正**：改用 `Popen` + 超时后 `taskkill /F /T /PID` 杀整棵进程树，再收尸读退出码；后续升级为 stderr 落临时文件 + `proc.poll()` 轮询 + `on_progress` 每秒回调（进度条推进；计时时已单轨归前端本地秒表，message 不再拼计时文字）
- **教训**：AI 给的 API 语义正确 ≠ 在 Windows 进程树模型下行为正确，涉及子进程/超时/句柄的代码必须实测

### 记录 2：AI 在 PowerShell 5.1 里用 curl.exe 传 JSON，引号被剥

- **任务**：命令行验证 API-1 的 400 错误体（E00）
- **AI 尝试**：`curl.exe -s -X POST ... -d '{"url":"not-a-url"}'`（bash 习惯写法）
- **实测结果**：PS 5.1 传给 curl.exe 的参数引号被剥，body 到达时损坏，返回 422 JSON decode error——两次尝试均失败
- **修正**：改用 `Invoke-RestMethod -Method Post -Body ...`，错误体在 `$_.ErrorDetails.Message` 中读出，成功拿到 `{"code":"E00","message":"URL 格式不正确"}`
- **教训**：跨 shell 的命令示例，AI 默认 bash 语义；Windows PS 5.1 下 JSON 传参要走原生 cmdlet

### 记录 3：advisor 读 findings 键名 KeyError（camelCase vs snake_case）

- **任务**：R11 AI 建议模块 prompt 构造
- **AI 原始代码**：`f['ruleId']`（按前端契约 camelCase 写）
- **实测结果**：本地直扫通道跑真实链路时抛 `KeyError: 'ruleId'`——后端 findings 来自 `vars(Finding)` dataclass，键名是 **snake_case（rule_id）**
- **为什么单测没抓住**：AI 写的单测样例手工用了 camelCase，与被测代码犯同一个错（测试与实现同源偏差）
- **修正**：`f.get('rule_id', f.get('ruleId'))` 双键名兼容 + 单测改为双形态样本回归
- **同族再犯（2026-11-27 实测第二例）**：主链路报告组装 `[vars(f)]` 直吐 snake_case 键，前端风险表按契约读 `f.ruleId` → “规则”列一直渲染空列（其余列同名单字段幸免），复看 44 条风险报告时实测发现；修复：序列化统一走 `_finding_dict`（rule_id→ruleId）+ 落盘旧数据读出归一化 + 导出与单测同步
- **教训**：单测数据要来自真实数据形态（vars(dataclass)），不能用"想象中的契约"造样本；同一坑跨模块再踩一次 → 契约一致性必须在接口层联测（前端渲染 + 导出双验证），单测挡不住跨语言边界

### 记录 4：首版路径正则漏掉"任意盘符"

- **任务**：R4 硬编码路径检测规则（rules.json 的 PATH_WIN_DISK）
- **AI 原始正则**：只覆盖 `C:\`/`C:/` 与固定目录词表（Program Files/Users/...）
- **实测结果**：参数化用例发现 `D:/data/cache` 不命中——需求说明书 R4 写的是"盘符+绝对路径模式"，任意盘符都算
- **修正**：正则放宽为 `[A-Za-z]:[\\\\/][^\\s\"':|<>]{2,}`（任意盘符 + 正/反斜杠双写法）
- **教训**：AI 对"绝对路径"的理解收窄成了常见目录，边界用例（D 盘、E 盘）暴露偏差

### 记录 5：multiedit 批量编辑报成功但静默未生效

- **任务**：文档批量替换（旧措辞清理）
- **现象**：工具返回"成功"，grep 复查发现 5 处替换**实际未写入**（其中一次还啃坏了 main.py 的 try/except 结构，靠 `ast.parse` 语法检查发现）
- **修正**：所有批量编辑后强制做关键词终扫 + 语法校验，失败的编辑改单点重做
- **教训**：AI 工具链自身的可靠性也要验证，"报告成功"不是"真的成功"

### 记录 6：克隆瓶颈误判为网络慢，实测是本机 index-pack；运行中进程的 config 漂移靠 mtime 定位

- **任务**：去掉进度卡重复计时 + 计时改每秒跳动（2026-11-27）
- **AI 初始判断**：16MB 仓拉不动 = "用户网络慢"，把注意力全放在网络与超时参数上
- **实测发现**：① git 进程链显示网络下载 17 秒即完成，卡死在本地 `git index-pack --fix-thin` 建包（火绒实时扫描 .repos 大量新对象是主嫌疑）——所谓"网络慢"实为本机建包慢；② E04 触发时刻与文案（"300 秒"）和磁盘 config（600）对不上，一度误判后端时钟变慢，最终靠 `config.py` 的 **LastWriteTime（15:23:50，晚于服务启动）** 定位：磁盘值在服务启动后被改，无 `--reload` 的进程不感知，仍在用旧值 300
- **修正与规矩**：① 计时单轨化——后端 message 不再拼计时文字，前端本地秒级计时器（useScanFlow 驱动 store.elapsedSec，每秒跳动，终态定格）成为唯一计时源；② 改 config.py 后必须重启无 --reload 的服务才生效，此纪律写入排障习惯
- **教训**："现象像网络问题"不等于"是网络问题"，用进程链实测定位瓶颈；配置类谜团先查文件 mtime（进程内存值 ≠ 磁盘当前值）

## AI 使用比例

- 后端代码：AI 生成骨架约占 70%，其中记录 1/3/4 三处错误均由实测发现修正
- 前端代码：AI 生成组件/类型骨架约占 60%，分层架构（Pinia 数据/Hooks 逻辑/样式集中）
- **结论**：AI 显著提速，但涉及 Windows 系统行为、跨 shell 传参、真实数据形态的代码，AI 错误率明显上升——这三类场景已固化为"必实测"纪律
