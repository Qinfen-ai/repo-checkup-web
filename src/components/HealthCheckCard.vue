<template>
  <!-- 区块①：后端联调/运维自检卡（接口 API-6）。
       用途说明（2026-11-27 用户反馈"看不出是干什么的"）：
       这是工具的"仪表盘指示灯"——一键检查前端页面 → vite 代理 → 后端服务整条链路是否在线。
       场景：页面没反应/体检一直失败时，先点它：显示"后端在线"=链路通，问题在仓库或网络；
       显示"连不上"=后端没启动或挂了，先到后端目录跑 uvicorn。 -->
  <section class="card">
    <h2>① 服务自检（运维用）</h2>
    <p class="tip">
      检查"前端 → 后端"链路是否在线。体检失败或页面无响应时先点它：
      <b>后端在线</b>=链路正常，问题在仓库/网络侧；<b>连不上</b>=后端未启动，请先启动后端服务。
    </p>
    <button :disabled="checking" @click="check">
      {{ checking ? '检测中…' : '后端连通性检测' }}
    </button>
    <p class="result">{{ healthText }}</p>
  </section>
</template>

<script setup lang="ts">
// 组件本身零业务：状态与请求逻辑全在 useHealthCheck hook 里（局部状态不进全局 store 的分层示范）
import { useHealthCheck } from '@/composables/useHealthCheck'

const { healthText, checking, check } = useHealthCheck()
</script>
