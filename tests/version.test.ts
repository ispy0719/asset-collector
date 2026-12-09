import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { APP_VERSION } from '../asset-collector/core/version.uts'

const manifest = JSON.parse(
  readFileSync(fileURLToPath(new URL('../asset-collector/manifest.json', import.meta.url)), 'utf-8')
) as { versionName: string; versionCode: string }

describe('app version', () => {
  // 断言写死字面量的话，每升一次版本就要改两处，忘了就红；改成和 manifest 对齐，
  // 真正要防的是「设置页『关于』显示 0.1.0」那类三处版本不同步。
  it('matches the manifest version', () => {
    expect(APP_VERSION).toBe(manifest.versionName)
  })

  it('uses a three-part numeric version', () => {
    expect(APP_VERSION).toMatch(/^\d+\.\d+\.\d+$/)
  })

  it('keeps the manifest versionCode numeric', () => {
    expect(manifest.versionCode).toMatch(/^\d+$/)
  })
})
