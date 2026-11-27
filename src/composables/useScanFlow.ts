// Hook（TS 版）：体检流程编排逻辑——"函数逻辑封装在 Hooks"的落点。
// 与 store 的分工：store 只存数据（scanStore），本 hook 负责 API 调用与 3 秒轮询定时器。
// 消费方：ScanFormCard（唯一写入口组件），进度/报告组件只读 store。
import { useScanStore } from '@/store/scanStore'
import { createLocalScan, createScan, getScan } from '@/api/scanApi'
import type { ErrorPayload } from '@/types/scan'

/** 轮询间隔：接口契约 3.7 约定前端 3 秒轮询 API-2 */
const POLL_INTERVAL_MS = 3000
/** 秒级计时间隔：本地秒表每秒跳动（不受 3 秒轮询粒度限制，用户需求） */
const ELAPSED_TICK_MS = 1000

export function useScanFlow() {
  const store = useScanStore()
  /** 本地秒表句柄与起点（闭包私有；store 只收 elapsedSec 数据，不碰定时器） */
  let elapsedTimer: ReturnType<typeof setInterval> | null = null
  let startedAt = 0

  /** 【本地秒表】开钟：任务发起即计时，每秒用 Date.now()-起点 重算（防漂移）写 store。 */
  function startElapsedClock(): void {
    stopElapsedClock()
    startedAt = Date.now()
    store.setElapsed(0)
    elapsedTimer = setInterval(
      () => store.setElapsed(Math.floor((Date.now() - startedAt) / 1000)),
      ELAPSED_TICK_MS,
    )
  }

  /** 【本地秒表】停钟：定格为当前真实耗时（终态：done/failed 都保留最终用时）。 */
  function stopElapsedClock(): void {
    if (elapsedTimer) {
      clearInterval(elapsedTimer)
      elapsedTimer = null
    }
    if (startedAt) {
      store.setElapsed(Math.floor((Date.now() - startedAt) / 1000))
    }
  }

  /** 【本地秒表】丢弃：未真正等过（瞬间失败）不展示 0 秒，置 null 隐藏 ⏱。 */
  function discardElapsedClock(): void {
    if (elapsedTimer) {
      clearInterval(elapsedTimer)
      elapsedTimer = null
    }
    startedAt = 0
    store.setElapsed(null)
  }

  /**
   * 【业务入口】开始一次体检：按模式分流——
   *   github 模式 → API-1 建任务（克隆链路）；
   *   local 模式  → DEV 后门 /api/scan-local（跳过 R1，直扫本地目录）。
   * 两者共用同一套 API-2 轮询与报告渲染。失败时直接置 failed 态。
   */
  async function startScan(): Promise<void> {
    if (store.isPolling) return // 防重复触发（按钮已禁用，双保险）
    store.task = null
    store.isPolling = true
    try {
      const created = store.mode === 'local'
        ? await createLocalScan(store.localDir)   // DEV：本地直扫
        : await createScan(store.url)              // API-1：秒回 taskId
      // 乐观任务包：让进度卡片立即有东西可渲染
      store.setTask({
        taskId: created.taskId,
        status: 'queued',
        stage: '',
        progress: 0,
        message: '任务已创建，等待后端调度…',
        report: null,
        error: null,
      })
      startPolling(created.taskId)
      startElapsedClock() // 任务发起即开秒表（本地钟，每秒跳动）
    } catch (e) {
      // e.response.data = 后端 400 的 { code: 'E00', message }；非 HTTP 错误（网络断）无 response
      const payload = extractErrorPayload(e)
      store.stopPolling()
      discardElapsedClock() // 瞬间失败没等过，不展示 0 秒
      store.failTask(payload)
      // 👇 新增这一行：把错误继续抛给外面的 UI，让输入框下面能显示红字 👇
      throw e 
    }
  }

  /** 启动 3 秒轮询：反复调 API-2 拉任务包写回 store，终态时停表。 */
  function startPolling(taskId: string): void {
    store.stopPolling() // 防重复定时器（先清旧的再设新的）
    store.isPolling = true
    const timer = setInterval(async () => {
      try {
        const task = await getScan(taskId) // API-2
        store.setTask(task)
        if (task.status === 'done' || task.status === 'failed') {
          store.stopPolling() // 终态：停表（isPolling 复位 → 按钮恢复）
          stopElapsedClock() // 终态：秒表定格为最终耗时（done 后仍可读"总用时"）
        }
      } catch {
        // 404（任务过期）或网络失败：轮询无法继续，停表置错态
        store.stopPolling()
        discardElapsedClock() // 任务丢失，计时无意义，隐藏 ⏱
        store.failTask({ code: 'NET', message: '轮询中断：任务过期或后端不可达' }, taskId)
      }
    }, POLL_INTERVAL_MS)
    store.setTimer(timer)
  }

  /** 重置当前任务（停表 + 清空 + 秒表归零），便于连续测试不同仓库。 */
  function reset(): void {
    discardElapsedClock()
    store.resetTask()
  }

  return { startScan, reset }
}

/** 从 axios 异常中提取契约错误包（{code,message}），拿不到时给出通用网络错误。 */
function extractErrorPayload(e: unknown): ErrorPayload {
  const err = e as { response?: { data?: ErrorPayload } }
  return err?.response?.data ?? { code: 'NET', message: '请求失败，请检查后端是否在线' }
}
