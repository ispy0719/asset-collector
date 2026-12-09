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
import { CANONICAL_COLUMNS } from '../asset-collector/core/importer.uts'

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
    expect(deserializeState('not json at all').assets).toEqual([])
  })

  it('treats the v1 state.json as unreadable instead of partially restoring it', () => {
    // v1 是 `JSON.stringify(state)` 直存、没有任何版本字段，安卓侧
    // `as AppState` 会抛 ClassCastException（真机上就是「导入成功、重启后清单空白」）。
    // 与其猜着还原半份数据，不如明确丢掉，让用户重新导入一次清单。
    const v1 = JSON.stringify({
      assets: [{ importRow: 2, code: 'x', fields: { 归属: '本级', 财政编号: 'x' } }]
    })
    const restored = deserializeState(v1)
    expect(restored.assets).toEqual([])
    expect(restored.columns).toEqual(createEmptyState().columns)
  })

  it('keeps the real column model across a save/load round-trip', () => {
    const state = createEmptyState()
    state.columns = ['归属', '财政编号', '资产名称', '二维码']
    const restored = deserializeState(serializeState(state))
    expect(restored.columns).toEqual(['归属', '财政编号', '资产名称', '二维码'])
  })

  it('keeps a 23-column model that includes 二维码', () => {
    // 真实台账模板可能比默认 22 列多「二维码」一列；列模型丢了会让详情页
    // 少一列、导出的「资产清单_更新.csv」也跟着少一列。
    const state = createEmptyState()
    state.columns = CANONICAL_COLUMNS.concat(['二维码'])
    const restored = deserializeState(serializeState(state))
    expect(restored.columns).toHaveLength(23)
    expect(restored.columns).toContain('二维码')
  })

  it('falls back to the default 22-column model when there is nothing to derive from', () => {
    const restored = deserializeState('{}')
    expect(restored.columns).toEqual(createEmptyState().columns)
    expect(restored.columns).not.toContain('二维码')
  })
})
