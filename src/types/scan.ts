// 契约类型层：与《实现流程与技术方案》3.7 REST 接口契约一一对应。
// 后端字段改名必须同步改这里——TS 编译器会揪出所有漏改的引用点（这就是 TS 的价值）。

/** 任务四态（API-2 契约）：排队 → 运行 → 完成 / 失败 */
export type TaskStatus = 'queued' | 'running' | 'done' | 'failed'

/** 运行阶段（running 时后端推进的 stage 值；done 后为 'done'，未开始为空串） */
export type TaskStage = '' | 'fetching' | 'scanning' | 'scoring' | 'advising' | 'done'

/** 错误包（契约错误码表 E00–E05；NET 为前端网络层自造码） */
export interface ErrorPayload {
  code: string
  message: string
}

/** 一条检测结果（R2–R5 检测器产物；当前后端为空数组，接入后填充） */
export interface Finding {
  ruleId: string
  severity: 'critical' | 'warn' | 'info'
  file: string
  line: number
  masked: string
  context?: string
  fix?: string
}

/** 四维得分项（R6 评分引擎产物；当前后端为空数组） */
export interface Dimension {
  key: string
  name: string
  score: number | null
  max: number
}

/** R2 完整度面板（后端 check_completeness 产出） */
export interface CompletenessPanel {
  has_readme: boolean
  readme_quality: boolean
  readme_file: string | null
  has_dependency_file: boolean
  dependency_file: string | null
  ecosystem: string | null
  start_scripts: string[]
}

/** R11 AI 建议包（advising 阶段产物；降级时 available=false） */
export interface AiAdvice {
  available?: boolean // false = 降级占位卡（额度不足/限流）
  reason?: string // 降级原因文案（仅 available=false 时有）
  summary?: string // AI 总体结论（50 字内）
  adviceList?: string[] // 具体建议（上限 6 条）
  model?: string // 使用的模型名
}

/** 体检报告（API-2 done 态的 report 字段；与后端 Report 一一同构） */
export interface Report {
  repoUrl: string
  commitSha: string // R13 埋点：报告标注所基于的 commit
  defaultBranch?: string
  fileCount?: number
  totalScore: number | null // R6 待实现时为 null
  verdict: string | null // ready | fixable | blocked（R6 待实现）
  dimensions: Dimension[]
  findings: Finding[]
  completeness?: CompletenessPanel // R2 面板（正式链路与 dev 直扫同字段）
  summaryText: string
  aiAdvice: AiAdvice | null // R11：成功=建议包；降级=占位；null=未启用
}

/** API-2 任务包（前端状态机的唯一数据源） */
export interface TaskPackage {
  taskId: string
  status: TaskStatus
  stage: TaskStage
  progress: number // 0–100
  message: string // 阶段文案直接渲染，前端零拼接
  report: Report | null // 仅 status === 'done' 时非空
  error: ErrorPayload | null // 仅 status === 'failed' 时非空
  createdAt?: number
  finishedAtTs?: number
}

/** API-1 创建任务的响应（202 秒回） */
export interface ScanCreateResponse {
  taskId: string
  status: string // 'queued'
}

/** API-6 健康检查响应 */
export interface HealthResponse {
  status: string // 'UP'
  time: string
}

/** API-7 历史报告摘要（加3：后端落盘报告索引的条目） */
export interface HistoryItem {
  taskId: string
  repoUrl: string | null
  totalScore: number | null
  verdict: string | null // ready | fixable | blocked
  findingsCount: number
  finishedAt: number // epoch 秒（落盘时间）
}

/** API-7 响应 */
export interface HistoryResponse {
  items: HistoryItem[]
}

/** 错误码对照表条目（API /api/error-codes 返回；后端 errcodes 注册表唯一源，前端不自建表） */
export interface ErrorCodeItem {
  code: string // 完整码（如 E03-DNS）
  group: string // 类别（输入错误 / 仓库问题 / 网络层 / 服务端）
  label: string // 一句话含义
}

/** 错误码表响应 */
export interface ErrorCodesResponse {
  items: ErrorCodeItem[]
}

/** API-4 检查更新响应（加4：上游分支相对报告基准 commit 的领先情况） */
export interface UpdateCheckResult {
  available: boolean // false = 无法检查（限流/网络/local 报告），reason 说明原因
  hasUpdate?: boolean // true = 上游有新提交
  aheadBy?: number // 上游领先提交数
  latestSha?: string // 上游最新 commit
  baseSha?: string // 报告基准 commit（比对基准）
  reason?: string // available=false 时的人话原因
}
