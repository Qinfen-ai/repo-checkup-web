import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 前端构建配置：
// 1) 代理：本地 5173 的 /api 请求转发到后端 8000——组件里只写相对路径，联调零 CORS 负担
// 2) 别名：@ → src，业务文件互相 import 不用写一堆 ../
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    host: '127.0.0.1', // host 要放在 server 这一层
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000', // 必须带上 http://
        changeOrigin: true,
      },
    },
  },
})
