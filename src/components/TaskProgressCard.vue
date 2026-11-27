<template>
  <!-- 区块③：任务进度卡——本轮体检状态机四态 + 进度条 + 失败错误码（含码表说明，需求①④）。
       纯展示组件：不发任何请求、不定时器；计时数据来自 store.elapsedSec（本地秒表，useScanFlow 驱动） -->
  <section v-if="store.task" class="card">
    <h2>③ 任务进度</h2>

    <!-- 进度条宽度绑 getter progressPercent（仅本轮任务，复看不影响） -->
    <div class="bar">
      <div class="bar-fill" :style="{ width: store.progressPercent + '%' }" />
    </div>

    <!-- 需求④：状态行全中文（status 映射 + 阶段中文 + 百分比）；括号原文已去除
         （task 可空链：Volar 无法从 v-if 窄化 computed，用可选链清 TS18047） -->
    <p class="result">
      <b :class="statusClass">{{ statusText }}</b> · {{ stageText(task?.stage ?? '') }} · {{ task?.progress ?? 0 }}%
    </p>

    <!-- 阶段文案（后端 message 已是中文；失败态不渲染旧 message——避免残留"正在拉取…"误导，错误详情由下方 error.message 承担） -->
    <p v-if="!store.error" class="result">{{ task?.message }}</p>

    <!-- 需求计时：前端本地秒级计时器（useScanFlow 驱动 store.elapsedSec，每秒跳动）；
         后端 message 已不含计时文字（去重复）；终态定格为最终用时，瞬间失败不展示 -->
    <p v-if="store.elapsedSec !== null" class="elapsed">⏱ 已用时 {{ fmtElapsed(store.elapsedSec) }}</p>

    <!-- 失败态：错误码徽章（带类别小字，需求②）+ 后端友好文案 + 码表对照（需求①） -->
    <template v-if="store.error">
      <p class="err">
        <span class="code-badge">{{ store.error.code }}</span>
      </p>
      <p class="err">{{ store.error.message }}</p>
      <!-- 需求①：码表可展开——数据来自后端 /api/error-codes（errcodes 注册表唯一源，前端不自建表）；
           拉取失败/未拉到时显示降级提示，不影响主链路 -->
      <details class="code-details">
        <summary>错误码对照表（E00–E05 + 细分）</summary>
        <table v-if="store.errorCodes.length" class="code-table">
          <thead><tr><th>错误码</th><th>类别</th><th>含义</th></tr></thead>
          <tbody>
            <tr v-for="e in store.errorCodes" :key="e.code" :class="{ hit: e.code === store.error?.code }">
              <td class="mono">{{ e.code }}</td>
              <td>{{ e.group }}</td>
              <td>{{ e.label }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="tip">码表加载失败（后端不可达），错误码含义请参考接口契约文档。</p>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
// 纯读组件：阶段中文/计时格式化/码表查询来自 composables/errorCodes.ts（纯函数层）；
// 码表数据来自 store.errorCodes（useErrorCodes hook 从后端 /api/error-codes 拉取——后端唯一源）
import { computed } from 'vue'
import { useScanStore } from '@/store/scanStore'
import { fmtElapsed, stageText } from '@/composables/errorCodes'
import type { TaskPackage } from '@/types/scan'

const store = useScanStore()
/** 本轮任务包（复看任务不在此卡渲染——需求③隔离；模板内用可选链访问清 TS 可空报错） */
const task = computed<TaskPackage | null>(() => store.task)

/** status 中文映射（四态人话） */
const statusText = computed<string | null>(() => {
  const s = task.value?.status
  return s === 'queued' ? '排队中' : s === 'running' ? '进行中'
    : s === 'done' ? '已完成' : s === 'failed' ? '失败' : (s ?? '-')
})

/** 状态行配色：done 青绿 / failed 红 / 其余深灰 */
const statusClass = computed<string>(() => {
  const s = task.value?.status
  return s === 'done' ? 'st-done' : s === 'failed' ? 'st-failed' : 'st-run'
})

</script>
