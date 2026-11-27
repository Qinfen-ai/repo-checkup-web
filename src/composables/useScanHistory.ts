// Hook：历史记录（加3 / 需求 R7"一次会话可复看"的彻底解决）。
// 数据真源在后端落盘（API-7 索引 + API-2 落盘回落），localStorage 只存本地偏好：
//   "用户偏好哪些历史条目收藏在前端"——本版用 localStorage 记最近一次查看的 taskId，
//   刷新页面后自动拉最新历史（持久化在后端，换浏览器也不丢——2026-11-27 用户决策）。
import { ref } from 'vue'
import { getHistory } from '@/api/scanApi'
import { getScan } from '@/api/scanApi'
import type { HistoryItem, TaskPackage } from '@/types/scan'

/** localStorage 键名（仅本地偏好，无敏感数据） */
const LS_LAST_VIEWED = 'repo-checkup:last-viewed-task'

export function useScanHistory() {
  /** 历史列表（API-7 索引） */
  const items = ref<HistoryItem[]>([])
  /** 面板加载态 */
  const loading = ref(false)
  /** 展开状态（面板可折叠） */
  const expanded = ref(false)
  /** 复看中的完整任务包（点击历史条目 → API-2 落盘回落取回） */
  const viewingTask = ref<TaskPackage | null>(null)
  /** 复看失败提示（报告过期/后端不可达） */
  const viewError = ref('')

  /** 拉取历史索引（面板展开时调用；体检完成一次后也会刷新） */
  async function refresh(): Promise<void> {
    loading.value = true
    try {
      const res = await getHistory()
      items.value = res.items
      viewError.value = ''
    } catch {
      viewError.value = '历史加载失败（后端不可达或已重启）'
    } finally {
      loading.value = false
    }
  }

  /** 切换面板展开：首次展开时懒加载历史 */
  function toggle(): void {
    expanded.value = !expanded.value
    if (expanded.value  && !loading.value) {
      void refresh()
    }
  }

  /**
   * 复看一条历史报告：API-2 优先内存、回落落盘（24h 内可看）。
   * 失败（404 过期）→ 提示重体检；成功 → viewingTask 供报告卡渲染。
   * 同时把 taskId 记进 localStorage（仅"最近查看"偏好，不含报告内容）。
   */
  async function view(taskId: string): Promise<TaskPackage | null> {
    viewError.value = ''
    try {
      const task = await getScan(taskId)
      viewingTask.value = task
      localStorage.setItem(LS_LAST_VIEWED, taskId)
      return task
    } catch {
      viewingTask.value = null
      viewError.value = '该报告已过期（保留 24 小时），请重新体检'
      return null
    }
  }

  /** 清除复看态（关闭复看视图） */
  function clearViewing(): void {
    viewingTask.value = null
    viewError.value = ''
  }

  return { items, loading, expanded, viewingTask, viewError, refresh, toggle, view, clearViewing }
}
