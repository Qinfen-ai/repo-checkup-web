<template>
  <!-- 区块②：体检输入卡（唯一写入口组件）。
       模式切换：github 正式链路（API-1 克隆）| local DEV 本地直扫（当日 github.com 不可用时的联调后门）。
       只收集输入 + 触发 hook 的 startScan——"触发者"与"展示者"经 Pinia 解耦 -->
  <section class="card">
    <h2>② 仓库体检输入</h2>

    <!-- 模式切换（数据放 store.mode，切换无请求纯数据操作） -->
    <div class="mode-row">
      <button
        :class="{ mode: true, active: store.mode === 'github' }"
        :disabled="store.isPolling"
        @click="store.mode = 'github'"
      >GitHub URL</button>
      <button
        :class="{ mode: true, active: store.mode === 'local' }"
        :disabled="store.isPolling"
        @click="store.mode = 'local'"
      >本地目录（DEV）</button>
    </div>

    <!-- github 模式：URL 输入 -->
    <template v-if="store.mode === 'github'">
      <input v-model="store.url" class="url-input" placeholder="https://github.com/owner/repo" />
      <button :disabled="store.isPolling" @click="startScan">
        {{ store.isPolling ? '体检中…' : '开始体检' }}
      </button>
    </template>

    <!-- local 模式：本地目录输入（DEV 后门，评审走 github 模式） -->
    <template v-else>
      <input v-model="store.localDir" class="url-input" placeholder="本地测试目录路径" />
      <button :disabled="store.isPolling" @click="startScan">
        {{ store.isPolling ? '体检中…' : '本地直扫' }}
      </button>
    </template>

    <!-- 清空当前任务与轮询，便于连续换仓库测试 -->
    <button class="ghost"  @click="reset">重置</button>
    <p class="tip">提交后由卡片③④展示进度与结果。</p>
  </section>
</template>

<script setup lang="ts">
// 数据（url/localDir/mode/isPolling）读 store；业务动作（发起扫描/重置）调 useScanFlow hook
import { useScanStore } from '@/store/scanStore'
import { useScanFlow } from '@/composables/useScanFlow'
import { ref } from 'vue'

const store = useScanStore()
const { startScan, reset } = useScanFlow()



</script>
