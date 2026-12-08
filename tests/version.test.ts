import { describe, expect, it } from 'vitest'
import { APP_VERSION } from '../asset-collector/core/version.uts'

describe('app version', () => {
  it('exposes a semantic version', () => {
    expect(APP_VERSION).toBe('0.1.0')
  })

  it('uses a three-part numeric version', () => {
    expect(APP_VERSION).toMatch(/^\d+\.\d+\.\d+$/)
  })
})
