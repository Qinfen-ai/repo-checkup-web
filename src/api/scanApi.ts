// 接口层（TS 版）：与《实现流程与技术方案》3.7 的 API-1 / API-2 / API-6 一一对应。
// 职责边界：这里只做 HTTP 脱壳（AxiosResponse → data）并给出强类型返回；
// 请求失败的捕获、轮询、UI 状态切换等"逻辑"一律在 Hooks（composables）里做。
// 后端新增 API-3 导出 / API-4 检查更新 / API-5 规则清单时在本文件追加函数。
import request from './request'
import type {
  ErrorCodeItem,
  HealthResponse,
  HistoryResponse,
  ScanCreateResponse,
  TaskPackage,
  UpdateCheckResult,
} from '@/types/scan'

/**
 * API-6 健康检查（GET /api/health）
 * 用途：排期 D1 0-2h 联调验收载体——确认 vite 代理 → 后端链路通。
 */
export async function getHealth(): Promise<HealthResponse> {
  const { data } = await request.get<HealthResponse>('/api/health')
  return data
}

/**
 * 错误码对照表（GET /api/error-codes）——后端 errcodes 注册表唯一源，前端不自建表。
 * 用途：TaskProgressCard 失败态的"错误码对照表"（码/类别/含义三列 + 命中行高亮）。
 * 拉取时机：App.vue 挂载时一次（useErrorCodes hook）；失败时码表为空，失败态卡片显示降级提示。
 */
export async function getErrorCodes(): Promise<ErrorCodeItem[]> {
  const { data } = await request.get<{ items: ErrorCodeItem[] }>('/api/error-codes')
  return data.items
}

/**
 * API-1 创建体检任务（POST /api/scan）
 * 语义：秒回 taskId，重校验（存在性/大小/克隆）全在后端后台任务里做（难点 D6）。
 * 失败时后端回 400 { code: 'E00' }（axios 抛 AxiosError，由调用方 catch）。
 */
export async function createScan(url: string): Promise<ScanCreateResponse> {
  const { data } = await request.post<ScanCreateResponse>('/api/scan', { url })
  return data
}

/**
 * API-2 轮询任务包（GET /api/scan/{taskId}）
 * 四态：queued | running（stage/progress/message）| done（带 report）| failed（带 error）。
 * 404 = 任务不存在或已过期（保留 30 分钟）→ 前端引导重新体检。
 */
export async function getScan(taskId: string): Promise<TaskPackage> {
  const { data } = await request.get<TaskPackage>(`/api/scan/${taskId}`)
  return data
}

/**
 * API-7 历史报告索引（GET /api/history）——加3 新增。
 * 数据源：后端落盘报告（24h 保留），换浏览器/清缓存不丢（报告真源在后端）。
 * 返回：{ items: [{ taskId, repoUrl, totalScore, verdict, findingsCount, finishedAt }] }
 */
export async function getHistory(): Promise<HistoryResponse> {
  const { data } = await request.get<HistoryResponse>('/api/history')
  return data
}

/**
 * API-3 报告 Markdown 导出直链（GET /api/scan/{taskId}/export）——加2 新增，路径同接口契约 3.7。
 * 浏览器原生下载（Content-Disposition attachment），不走 axios 取 blob；
 * 返回可直接绑 <a :href download> 的相对 URL（vite 代理 /api → 后端 8000）。
 */
export function reportMarkdownUrl(taskId: string): string {
  return `/api/scan/${taskId}/export`
}

/**
 * API-4 检查上游更新（POST /api/scan/{taskId}/check-update）——加4 新增（R13 更新跟踪实物），路径同接口契约 3.7。
 * 返回 UpdateCheckResult：available=false 时带 reason；正常态带 hasUpdate/aheadBy/latestSha/baseSha。
 */
export async function getUpdateCheck(taskId: string): Promise<UpdateCheckResult> {
  const { data } = await request.post<UpdateCheckResult>(`/api/scan/${taskId}/check-update`)
  return data
}

/**
 * DEV ONLY：本地目录直扫（POST /api/scan-local）
 * 背景：2026-11-27 实测 github.com 克隆通道不可用（api.github.com 正常），
 * 为验证 R2-R6 的 API 链路加的后门：跳过 R1 网络拉取，直接扫本地目录。
 * 评审/正式场景走 createScan（API-1）；此函数与它共用 API-2 轮询与报告渲染。
 */
export async function createLocalScan(dir: string): Promise<ScanCreateResponse> {
  const { data } = await request.post<ScanCreateResponse>('/api/scan-local', { dir })
  return data
}
