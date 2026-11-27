<template>
  <!-- 报告可视化区（R7 核心）：总分仪表盘 + 四维雷达图（D2 15-18h）。
       生命周期职责：图表实例创建/销毁/resize + 监听 store.report 变化重设选项；
       选项怎么算在 useReportCharts Hook（纯函数），组件零业务逻辑 -->
  <div v-if="store.report" class="charts">
    <div ref="gaugeRef" class="chart chart-gauge" />
    <div ref="radarRef" class="chart chart-radar" />
  </div>
</template>

<script setup lang="ts">
// 图表实例管理：echarts 全量引入（开发工具无体积压力）；vite 热重载时 dispose 防句柄泄漏
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { useScanStore } from '@/store/scanStore'
import { buildGaugeOption, buildRadarOption } from '@/composables/useReportCharts'

const store = useScanStore()
/** 两个图表容器的 DOM 引用（template 里 ref 与此同名绑定） */
const gaugeRef = ref<HTMLDivElement | null>(null)
const radarRef = ref<HTMLDivElement | null>(null)
/** 图表实例（非响应式内容，不需要 ref 包裹） */
let gaugeChart: echarts.ECharts | null = null
let radarChart: echarts.ECharts | null = null

/** 挂载时创建实例；report 变化（新一轮体检）时重设选项 */
onMounted(() => {
  gaugeChart = echarts.init(gaugeRef.value!)
  radarChart = echarts.init(radarRef.value!)
  applyOptions()
  window.addEventListener('resize', resizeCharts)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeCharts)
  gaugeChart?.dispose()
  radarChart?.dispose()
})

/** 监听报告数据变化——新一轮体检 done 后图表自动刷新 */
watch(() => store.report, applyOptions)

/** 把 Hook 构建的选项灌进两个图表实例（report 为空时跳过） */
function applyOptions(): void {
  if (!store.report) return
  gaugeChart?.setOption(buildGaugeOption(store.report), true)
  radarChart?.setOption(buildRadarOption(store.report), true)
}

/** 窗口尺寸变化时重排图表 */
function resizeCharts(): void {
  gaugeChart?.resize()
  radarChart?.resize()
}
</script>
