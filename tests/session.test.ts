import { beforeEach, describe, expect, it } from 'vitest'
import {
  addOutsidePhoto,
  clearOutsidePhotos,
  deserializeState,
  getOutsidePhotos,
  getState,
  resetSession,
  serializeState,
  setState
} from '../asset-collector/core/session.uts'
import { createEmptyState, setCollectorId } from '../asset-collector/core/store.uts'

beforeEach(() => {
  resetSession()
})

describe('session state', () => {
  it('starts with an empty state', () => {
    expect(getState().assets).toEqual([])
  })

  it('replaces the whole state object', () => {
    const next = setCollectorId(createEmptyState(), 'B')
    setState(next)
    expect(getState().settings.collectorId).toBe('B')
  })

  it('resets to a fresh state', () => {
    setState(setCollectorId(createEmptyState(), 'B'))
    resetSession()
    expect(getState().settings.collectorId).toBe('')
  })
})

describe('outside photos', () => {
  const photo = { importRow: -1, fileName: '9999_01.jpg', bytes: new Uint8Array([1]) }

  it('accumulates photos without mutating the previous list', () => {
    const before = getOutsidePhotos()
    addOutsidePhoto(photo)
    expect(before).toHaveLength(0)
    expect(getOutsidePhotos()).toHaveLength(1)
  })

  it('clears on demand', () => {
    addOutsidePhoto(photo)
    clearOutsidePhotos()
    expect(getOutsidePhotos()).toHaveLength(0)
  })
})

describe('state persistence', () => {
  it('round-trips an imported state', () => {
    const state = setCollectorId(createEmptyState(), 'A-01')
    state.assets = [
      { importRow: 2, code: '3101010001', fields: { 财政编号: '3101010001', 资产名称: '台式机' } }
    ]
    state.records = [
      {
        importRow: 2,
        status: '已采集',
        photos: [{ importRow: 2, fileName: '3101010001_01.jpg', takenAt: '2026-12-08T10:00:00+08:00' }],
        collectedAt: '2026-12-08T10:00:00+08:00',
        remark: '备注,含逗号'
      }
    ]
    const restored = deserializeState(serializeState(state))
    expect(restored.assets).toHaveLength(1)
    expect(restored.assets[0].fields['资产名称']).toBe('台式机')
    expect(restored.records[0].remark).toBe('备注,含逗号')
    expect(restored.settings.collectorId).toBe('A-01')
  })

  it('falls back to an empty state for blank or partial text', () => {
    expect(deserializeState('').assets).toEqual([])
    expect(deserializeState('{}').assets).toEqual([])
    expect(deserializeState('{"assets":[{"importRow":2,"code":"x","fields":{}}]}').assets).toHaveLength(1)
  })

  it('keeps the real column model across a save/load round-trip', () => {
    const state = createEmptyState()
    state.columns = ['归属', '财政编号', '资产名称', '二维码']
    const restored = deserializeState(serializeState(state))
    expect(restored.columns).toEqual(['归属', '财政编号', '资产名称', '二维码'])
  })

  it('rebuilds the column model from the first asset when an old state.json has none', () => {
    // 旧版 state.json 没有 columns 字段，但清单可能是含「二维码」的 23 列旧模板。
    // 直接退回 22 列默认表头会让详情页和「资产清单_更新.csv」少一列。
    const legacy = JSON.stringify({
      assets: [{ importRow: 2, code: 'x', fields: { 归属: '本级', 财政编号: 'x', 二维码: 'QR1' } }]
    })
    const restored = deserializeState(legacy)
    expect(restored.columns).toEqual(['归属', '财政编号', '二维码'])
  })

  it('falls back to the default 22-column model when there is nothing to derive from', () => {
    const restored = deserializeState('{}')
    expect(restored.columns).toEqual(createEmptyState().columns)
    expect(restored.columns).not.toContain('二维码')
  })
})
