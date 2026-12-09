import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'
import { transformWithEsbuild } from 'vite'

/**
 * uni-app x 把业务逻辑写在 `.uts` 文件里（本质是 TypeScript 方言），
 * 但它不是 Vite 认识的扩展名，所以这里把 `.uts` 当成 TypeScript 处理，
 * 让核心逻辑可以直接用 Vitest 做单元测试，而不必依赖 HBuilderX 真机运行。
 */
function utsAsTypeScript() {
  return {
    name: 'uts-as-typescript',
    enforce: 'pre' as const,
    async transform(code: string, id: string) {
      const cleanId = id.split('?')[0] ?? id
      if (!cleanId.endsWith('.uts')) return null
      const result = await transformWithEsbuild(code, cleanId, {
        loader: 'ts',
        sourcemap: true
      })
      return { code: result.code, map: result.map }
    }
  }
}

export default defineConfig({
  plugins: [utsAsTypeScript()],
  cacheDir: 'node_modules/.vite-test-cache',
  resolve: {
    // 原生模块的类在 Node 下不存在，加载时会直接报 Failed to load url，
    // 连带把 import 它们的 core 模块测试全拖死。测试环境用空实现顶替。
    alias: {
      'android.util.Log': fileURLToPath(new URL('./tests/stubs/android-log.ts', import.meta.url)),
      'android.content.Intent': fileURLToPath(
        new URL('./tests/stubs/android-intent.ts', import.meta.url)
      )
    },
    extensions: ['.mjs', '.js', '.mts', '.ts', '.jsx', '.tsx', '.json', '.uts']
  },
  test: {
    include: ['tests/**/*.test.ts'],
    environment: 'node',
    // 补上 UTSJSONObject 的 getString/getNumber/…：Node 的普通对象没有这些方法，
    // 不补则 session/importer 的反序列化测试在第一行就抛 TypeError。
    setupFiles: ['./tests/setup/uts-json.ts'],
    reporters: ['default'],
    // Windows 上多个 worker 并发写 vitest 的 SSR 缓存会触发 EPERM，串行执行即可避免。
    fileParallelism: false
  }
})
