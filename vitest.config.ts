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
    extensions: ['.mjs', '.js', '.mts', '.ts', '.jsx', '.tsx', '.json', '.uts']
  },
  test: {
    include: ['tests/**/*.test.ts'],
    environment: 'node',
    reporters: ['default'],
    // Windows 上多个 worker 并发写 vitest 的 SSR 缓存会触发 EPERM，串行执行即可避免。
    fileParallelism: false
  }
})
