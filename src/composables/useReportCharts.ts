// Hook（图表逻辑层）：ECharts 选项构建器——"函数逻辑封装在 Hooks"的落点。
// 组件（ReportCharts.vue）只负责图表实例的生命周期与挂载，选项怎么算全在这里。
// 图表配色遵循界面约定：青绿主色 #0F766E / #14B8A6；警示（blocked 低分）用琥珀/红点缀。

import type { EChartsOption } from 'echarts'
import type { Report } from '@/types/scan'

/** 按总分与定性结论挑仪表盘配色（blocked 用暖警示色，其余青绿） */
function scoreColor(total: number, verdict: string | null): string {
  if (verdict === 'blocked' || total < 50) return '#DC2626'
  if (total < 80) return '#D97706'
  return '#0F766E'
}

/**
 * 总分仪表盘（R7 可视化核心①）：0-100 半环 + 分值 + 定性文案。
 * 输入来自 store.report（done 态才有值，调用方保证判空）。
 */
export function buildGaugeOption(report: Report): EChartsOption {
  const total = report.totalScore ?? 0
  const color = scoreColor(total, report.verdict)
  const verdictText =
    report.verdict === 'ready'
      ? '可接入'
      : report.verdict === 'fixable'
        ? '修复后可接入'
        : report.verdict === 'blocked'
          ? '不建议接入'
          : '-'
  return {
    series: [
      {
        type: 'gauge',
        startAngle: 200,
        endAngle: -20,
        min: 0,
        max: 100,
        progress: { show: true, width: 14, itemStyle: { color } },
        axisLine: { lineStyle: { width: 14, color: [[1, '#E2E8F0']] } },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        pointer: { show: false }, // 用进度弧代替指针，观感更干净
        anchor: { show: false },
        detail: {
          valueAnimation: true,
          fontSize: 34,
          fontWeight: 700,
          color,
          formatter: () => `${total}`,
          offsetCenter: [0, '5%'],
        },
        title: {
          show: true,
          offsetCenter: [0, '38%'],
          fontSize: 13,
          color: '#475569',
          formatter: () => `接入就绪度 · ${verdictText}`,
        },
        data: [{ value: total }],
      },
    ],
  }
}

/**
 * 四维雷达图（R7 可视化核心②）：密钥/完整度/路径/Win脚本。
 * 每维按 score/max 归一到百分制，indicator 上限统一 100——四维视觉可比。
 */
export function buildRadarOption(report: Report): EChartsOption {
  const dims = report.dimensions ?? []
  return {
    radar: {
      indicator: dims.map((d) => ({ name: `${d.name} ${d.score}/${d.max}`, max: 100 })),
      radius: '62%',
      splitArea: { areaStyle: { color: ['#F0FDFA', '#FFFFFF'] } },
      axisLine: { lineStyle: { color: '#CCFBF1' } },
      splitLine: { lineStyle: { color: '#99F6E4' } },
      axisName: { color: '#134E4A', fontSize: 11.5 },
    },
    series: [
      {
        type: 'radar',
        areaStyle: { color: 'rgba(20, 184, 166, 0.22)' }, // 青绿半透明填充
        lineStyle: { color: '#0F766E', width: 2 },
        itemStyle: { color: '#0F766E' },
        data: [
          {
            value: dims.map((d) => (d.score != null && d.max > 0 ? Math.round((d.score / d.max) * 100) : 0)),
          },
        ],
      },
    ],
  }
}
