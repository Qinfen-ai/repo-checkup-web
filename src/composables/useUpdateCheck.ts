// Hook（加4 / API-4）：上游更新检查——"函数逻辑封装在 Hooks"的落点。
// 与 store 的分工：store 只存 updateCheck/updateChecking 数据，本 hook 负责 API 调用与状态推进。
// 消费方：ScanReportCard（"检查上游更新"按钮）；导出（API-3）是 <a> 直链下载，无需 hook。
import { useScanStore } from '@/store/scanStore'
import { getUpdateCheck } from '@/api/scanApi'

export function useUpdateCheck() {
  const store = useScanStore()

  /**
   * 【业务动作】对当前展示中的报告（本轮或历史复看）发起上游更新检查。
   * 目标 taskId 取自 store.currentTaskId（与报告渲染源同源）；无报告/检查中直接忽略。
   * 失败（网络断/后端 404）也归一成 available=false 的结果——前端永远有文案可渲染。
   */
  async function checkUpdate(): Promise<void> {
    const taskId = store.currentTaskId
    if (!taskId || store.updateChecking) return
    store.setUpdateCheck(null) // 清上次结果（切换报告/重复检查都从干净态开始）
    store.setUpdateChecking(true)
    try {
      store.setUpdateCheck(await getUpdateCheck(taskId))
    } catch {
      store.setUpdateCheck({ available: false, reason: '检查失败：后端不可达或网络错误' })
    } finally {
      store.setUpdateChecking(false)
    }
  }

  return { checkUpdate }
}
