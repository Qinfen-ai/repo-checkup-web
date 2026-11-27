<template>
  <!-- 应用壳：只做布局与组件编排，不含任何业务逻辑。
       业务分别在：types/（契约类型）、api/（接口层）、store/（Pinia 数据容器）、
       composables/（Hooks 业务逻辑）、components/（纯展示）——见 main.ts 顶部分层说明 -->
  <main class="page">
    <!-- 页头 -->
    <header class="hero">
      <h1>Git 仓库接入体检</h1>
      <p>输入 GitHub 仓库地址 → 自动检测完整度 / Windows 脚本 / 硬编码路径 / 密钥风险 → 出接入就绪度评分</p>
    </header>

    <!-- ① 服务自检（运维用）：链路指示灯 -->
    <HealthCheckCard />
    <!-- ② URL 输入 + 发起体检：经 hook 写 store -->
    <ScanFormCard />
    <!-- ③ 状态机四态 + 进度条 + 错误码：读 store -->
    <TaskProgressCard />
    <!-- ④ done 时的报告面板：读 store（复看态也走这里渲染落盘报告） -->
    <ScanReportCard />
    <!-- ⑤ 历史记录（加3）：复看点击 → store.viewHistoryTask → ④ 重渲染 -->
    <HistoryPanelCard @view ="onHistoryView" />
  </main>
</template>

<script setup lang="ts">
// TS 版纯编排壳：仅导入组件与极薄的"事件转 store"接线（复看事件桥接，无业务逻辑）
import { onMounted } from 'vue'
import HealthCheckCard from '@/components/HealthCheckCard.vue'
import ScanFormCard from '@/components/ScanFormCard.vue'
import TaskProgressCard from '@/components/TaskProgressCard.vue'
import ScanReportCard from '@/components/ScanReportCard.vue'
import HistoryPanelCard from '@/components/HistoryPanelCard.vue'
import { useScanStore } from '@/store/scanStore'
import { useErrorCodes } from '@/composables/useErrorCodes'
import type { TaskPackage } from '@/types/scan'

const store = useScanStore()
const { load: loadErrorCodes } = useErrorCodes()

// 页面挂载时拉取错误码对照表（后端 errcodes 唯一源；失败静默——码表为空时失败卡有降级提示）
onMounted(() => {
  loadErrorCodes()
})

/** 历史面板"复看"事件 → 注入落盘任务包（报告卡随即渲染历史报告） */
function onHistoryView(task: TaskPackage): void {
  store.viewHistoryTask(task)
}
</script>
