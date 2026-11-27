<template>
  <!-- 加3：历史报告面板（R7"一次会话可复看"）——数据真源在后端落盘（API-7 索引）。
       纯展示组件：请求逻辑在 useScanHistory hook；点击"复看"把任务包交给报告卡渲染 -->
  <section class="card">
    <div class="history-head" @click="toggle">
      <h2>⑤ 历史体检记录（24 小时内）</h2>
      <span class="fold">{{ expanded ? '收起 ▲' : '展开 ▼' }}</span>
    </div>

    <template v-if="expanded">
      <p class="tip">
        报告在后端持久保存 24 小时，换浏览器/刷新页面不丢失；点击条目复看完整报告。
      </p>
      <p v-if="loading" class="result">加载中…</p>
      <p v-else-if="viewError" class="err">{{ viewError }}</p>
      <table v-else-if="items.length" class="history-table">
        <thead>
          <tr><th>仓库</th><th>总分</th><th>结论</th><th>风险数</th><th>时间</th><th></th></tr>
        </thead>
        <tbody>
          <tr v-for="it in items" :key="it.taskId">
            <td class="mono">{{ shortUrl(it.repoUrl) }}</td>
            <td><b :class="scoreClass(it.totalScore)">{{ it.totalScore ?? '-' }}</b></td>
            <td><span class="tag" :class="it.verdict ?? ''">{{ verdictText(it.verdict) }}</span></td>
            <td>{{ it.findingsCount }}</td>
            <td>{{ fmtTime(it.finishedAt) }}</td>
            <td><button class="ghost" @click.stop="onView(it.taskId)">复看</button></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="result">暂无历史记录——完成一次体检后此处自动出现。</p>
    </template>
  </section>
</template>

<script setup lang="ts">
// 历史面板：hook 拿数据（items/loading/expanded），复看结果通过 emit 交给父级（App.vue 协调报告卡渲染）
import { useScanHistory } from '@/composables/useScanHistory'
import type { TaskPackage } from '@/types/scan'
import { watch } from 'vue'

// 复看成功后把完整任务包抛给 App.vue（类型具体化：修 2026-11-27 用户截图①的 TS2322）
const emit = defineEmits<{ view: [task: TaskPackage] }>()

const { items, loading, expanded, viewError, toggle, view, refresh } = useScanHistory()

watch(expanded, (v) => { if (v) void refresh() })

/** 复看点击：hook 内拉 API-2（内存→落盘回落），成功后 emit 给父级渲染报告 */
async function onView(taskId: string): Promise<void> {
  const task = await view(taskId)
  if (task) emit('view', task)
}

/** 仓库短显示（长 URL 截断展示，local: 前缀直显） */
function shortUrl(url: string | null): string {
  if (!url) return '-'
  if (url.startsWith('local:')) return url.slice(6)
  return url.replace('https://github.com/', '')
}

/** 分数配色（与报告卡口径一致） */
function scoreClass(total: number | null): string {
  if (total == null) return ''
  if (total < 50) return 'score-bad'
  if (total < 80) return 'score-mid'
  return 'score-ok'
}

/** 定性文案（R6 三档） */
function verdictText(verdict: string | null): string {
  return verdict === 'ready' ? '可接入' : verdict === 'fixable' ? '修复后可接入'
    : verdict === 'blocked' ? '不建议接入' : '-'
}

/** epoch 秒 → 本地时间短格式 */
function fmtTime(epoch: number): string {
  const d = new Date(epoch * 1000)
  const mm = (d.getMonth() + 1).toString().padStart(2, '0')
  const dd = d.getDate().toString().padStart(2, '0')
  const hh = d.getHours().toString().padStart(2, '0')
  const mi = d.getMinutes().toString().padStart(2, '0')
  return `${mm}-${dd} ${hh}:${mi}`
}
</script>
