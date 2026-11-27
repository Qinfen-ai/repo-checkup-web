// Hook：错误码对照表拉取——"函数逻辑封装在 Hooks"的落点。
// 数据源是后端 errcodes 注册表（唯一事实源），前端经 GET /api/error-codes 获取，
// 消灭前后端双轨码表（2026-11-27 用户决策）。
// 消费方：App.vue 挂载时调 load() 一次；TaskProgressCard 失败态读 store.errorCodes 渲染码表。
import { useScanStore } from '@/store/scanStore'
import { getErrorCodes } from '@/api/scanApi'

export function useErrorCodes() {
  const store = useScanStore()

  /**
   * 【业务动作】拉取错误码对照表（页面挂载时调用一次）。
   * 失败静默：码表保持空数组，失败态卡片显示"码表加载失败"降级提示——
   * 码表不可用绝不影响体检主链路（与 AI 建议降级同一思路）。
   */
  async function load(): Promise<void> {
    try {
      store.setErrorCodes(await getErrorCodes())
    } catch {
      store.setErrorCodes([]) // 后端不可达：留空，卡片侧有降级文案兜底
    }
  }

  return { load }
}
