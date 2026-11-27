// Hook（TS 版）：后端连通性检查。
// 为什么不用 Pinia？健康检查只被 HealthCheckCard 一个组件使用，属组件局部状态——
// 分层原则：单组件用的状态用 hook，跨组件共享的数据才进 store。
import { ref } from 'vue'
import { getHealth } from '@/api/scanApi'

export function useHealthCheck() {
  /** 检测结果文案（直接渲染） */
  const healthText = ref('未检测')
  /** 按钮 loading 态（防重复点击） */
  const checking = ref(false)

  /** 触发一次 API-6 调用并更新文案（排期 D1 0-2h 的联调验收动作） */
  async function check(): Promise<void> {
    checking.value = true
    healthText.value = '检测中…'
    try {
      const health = await getHealth()
      healthText.value = `后端在线（${health.status} · ${health.time}）`
    } catch {
      // 走到这里 = 连 vite 代理或后端进程都没通（与仓库合法性无关，提示启动后端）
      healthText.value = '连不上后端：请先启动 uvicorn（端口 8000）'
    } finally {
      checking.value = false
    }
  }

  return { healthText, checking, check }
}
