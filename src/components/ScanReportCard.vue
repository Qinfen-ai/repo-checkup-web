<template>
  <!-- 区块④：体检报告卡——任务 done 时渲染 report（R6 评分 + R2-R5 风险清单全量渲染）。
       getter report 只有任务 done 才非空 → 整卡显隐由此控制；字段与接口契约 3.7 一一对应 -->
  <section v-if="store.report" class="card">
    <h2>④ 体检报告</h2>
    <!-- 复看态提示条（加3：此报告来自历史落盘而非本轮体检） -->
    <p v-if="store.isViewingHistory" class="viewing-bar">
      历史报告复看中（非本轮体检）
      <button class="ghost" @click="store.exitHistoryView()">退出复看</button>
    </p>
    <div class="report">
      <!-- 顶部：仓库基本信息（R1 + R13 埋点：报告标注所基于的 commit） -->
      <p>
        <b>{{ store.report.repoUrl }}</b>
        · commit {{ shortSha }}（默认分支 {{ store.report.defaultBranch ?? '-' }}）
        · {{ store.report.fileCount ?? '?' }} 个文件
      </p>

      <!-- R6 接入就绪度评分：总分大数字 + 定性结论徽章（blocked 用警示色，符合琥珀色仅警示约定） -->
      <p class="score-line">
        <span class="total">{{ store.report.totalScore }}</span><span class="total-max">/100</span>
        <span class="verdict" :class="verdictClass">{{ verdictText }}</span>
      </p>
      <p class="summary">{{ store.report.summaryText }}</p>

      <!-- R2 完整度面板：生态 / 文档 / 启动脚本三件信号 -->
      <p class="completeness" v-if="completeness">
        生态 {{ completeness.ecosystem ?? '未识别' }} ·
        README {{ completeness.has_readme ? (completeness.readme_quality ? '完整' : '有但简略') : '缺失' }} ·
        依赖清单 {{ completeness.dependency_file ?? '缺失' }} ·
        启动脚本 {{ completeness.start_scripts?.length ? completeness.start_scripts.join(' / ') : '缺失' }}
      </p>

      <!-- 加2/加4：报告操作行——导出 Markdown（API-3 直链下载，两种报告都可导）+
           检查上游更新（API-4，仅 GitHub 报告有上游可比，local 报告隐藏按钮） -->
      <div class="report-actions">
        <a v-if="store.currentTaskId" class="ghost-link" :href="markdownUrl" download>导出 Markdown</a>
        <button v-if="isGithubReport" class="ghost" :disabled="store.updateChecking" @click="checkUpdate">
          {{ store.updateChecking ? '检查中…' : '检查上游更新' }}
        </button>
      </div>
      <!-- 加4：检查结果行（有新提交走琥珀警示色——琥珀仅警示约定） -->
      <p v-if="store.updateCheck" :class="['update-result', { stale: hasStaleUpdate }]">
        {{ updateCheckText }}
      </p>
    </div>

    <!-- R7 报告页可视化（D2 15-18h）：总分仪表盘 + 四维雷达图（ECharts，实例管理在组件、选项构建在 Hook） -->
    <ReportCharts />


    <!-- R2-R5 风险清单：按严重度排序的表格（红/琥珀/灰 tag）——需求说明书 R7 验收点 -->
    <h3 v-if="store.report.findings.length" class="risk-title">
      风险清单（{{ store.report.findings.length }} 条，按严重度排序）
    </h3>
    <table v-if="store.report.findings.length" class="risk-table">
      <thead>
        <tr>
          <th>级别</th><th>规则</th><th>位置</th><th>命中（脱敏）</th><th>建议</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(f, i) in store.report.findings" :key="i">
          <td>
            <span class="tag" :class="f.severity">{{ severityText(f.severity) }}</span>
          </td>
          <td class="mono">{{ f.ruleId }}</td>
          <td class="mono">{{ f.file }}{{ f.line ? ':' + f.line : '' }}</td>
          <td class="mono masked">{{ f.masked }}</td>
          <td class="fix">{{ f.fix }}</td>
        </tr>
      </tbody>
    </table>
    <p v-else class="no-risk">未检出风险项</p>

    <!-- R11 AI 接入建议（加分项，advising 阶段产物）：
         正常态=建议卡（紫色调与规则检测区分）；降级态=灰卡说明原因（用户要求写明额度不足）；
         null=未启用整块隐藏 -->
    <div v-if="aiAdvice" :class="['ai-card', { degraded: aiAdvice.available === false }]">
      <h3 class="ai-title">
        {{ aiAdvice.available === false ? 'AI 建议（当前不可用）' : 'AI 接入建议' }}
        <span v-if="aiAdvice.model" class="ai-model">{{ aiAdvice.model }}</span>
      </h3>
      <!-- 降级形态：原因文案 + 引导看风险清单 -->
      <p v-if="aiAdvice.available === false" class="ai-reason">{{ aiAdvice.reason }}</p>
      <!-- 正常形态：结论 + 建议列表 -->
      <template v-else>
        <p class="ai-summary">{{ aiAdvice.summary }}</p>
        <ul v-if="aiAdvice.adviceList?.length" class="ai-list">
          <li v-for="(a, i) in aiAdvice.adviceList" :key="i">{{ a }}</li>
        </ul>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
// 纯读组件（TS 版全量渲染）：
//   R6 接入 → totalScore / verdict / dimensions（经 ReportCharts 仪表盘+雷达图可视化）
//   R2-R5 接入 → findings 风险清单表（critical 红 / warn 琥珀 / info 灰）
//   R11 接入 → aiAdvice AI 建议卡片（null 整块隐藏 / available=false 灰卡降级）
import { computed } from 'vue'
import { useScanStore } from '@/store/scanStore'
import { reportMarkdownUrl } from '@/api/scanApi'
import { useUpdateCheck } from '@/composables/useUpdateCheck'
import type { AiAdvice, CompletenessPanel, Finding } from '@/types/scan'
import ReportCharts from '@/components/ReportCharts.vue'

const store = useScanStore()
const { checkUpdate } = useUpdateCheck()

/** R11 AI 建议包（降级形态与正常形态都非 null 才渲染） */
const aiAdvice = computed<AiAdvice | null>(() => store.report?.aiAdvice ?? null)

/** commit 短 SHA（R13 埋点展示；local 直扫时为 'local'） */
const shortSha = computed<string>(() =>
  store.report ? (store.report.commitSha === 'local' ? 'local' : store.report.commitSha.slice(0, 7)) : '',
)

/** R2 完整度面板（dev 本地直扫与正式链路同字段） */
const completeness = computed<CompletenessPanel | null>(() => store.report?.completeness ?? null)

/** 定性结论文案（需求说明书 R6 三档） */
const verdictText = computed<string>(() => {
  const v = store.report?.verdict
  return v === 'ready' ? '可直接接入' : v === 'fixable' ? '修复后可接入' : v === 'blocked' ? '不建议直接接入' : '-'
})

/** 定性结论样式类：blocked 走警示色（琥珀色仅用于警示的界面约定） */
const verdictClass = computed<string>(() => {
  const v = store.report?.verdict
  return v === 'ready' ? 'ok' : v === 'fixable' ? 'mid' : v === 'blocked' ? 'bad' : ''
})

/** 严重度中文文案 */
function severityText(sev: Finding['severity']): string {
  return sev === 'critical' ? '高危' : sev === 'warn' ? '中危' : '提示'
}

/** 加2：Markdown 导出直链（API-3，浏览器原生下载，不走 axios） */
const markdownUrl = computed<string>(() =>
  store.currentTaskId ? reportMarkdownUrl(store.currentTaskId) : '',
)

/** 加4：仅 GitHub 报告有上游可比（local 直扫报告无上游信息，按钮隐藏） */
const isGithubReport = computed<boolean>(() =>
  !!store.report?.repoUrl && !store.report.repoUrl.startsWith('local:'),
)

/** 加4：检查结果文案（available=false 时给人话原因） */
const updateCheckText = computed<string>(() => {
  const r = store.updateCheck
  if (!r) return ''
  if (!r.available) return `检查不可用：${r.reason ?? '原因未知'}`
  if (r.hasUpdate) {
    return `上游有 ${r.aheadBy} 个新提交（最新 ${r.latestSha?.slice(0, 7)}），报告已过期，建议重新体检`
  }
  return `上游无新提交，报告仍然最新（基准 ${r.baseSha?.slice(0, 7)}）`
})

/** 加4：结果行配色——有新提交走琥珀警示，其余常态灰绿 */
const hasStaleUpdate = computed<boolean>(() => {
  const r = store.updateCheck
  return !!r?.available && !!r.hasUpdate
})
</script>
