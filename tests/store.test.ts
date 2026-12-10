import { describe, expect, it } from 'vitest'
import {
  addChange,
  addPhoto,
  archiveActive,
  countChangesFor,
  countSameCode,
  createEmptyState,
  findAsset,
  removePhoto,
  removeRecord,
  replaceAssetFields,
  setCollectorId,
  setRecordCollectedAt,
  setRecordRemark,
  setRecordRemarkWithChange
} from '../asset-collector/core/store.uts'
import type { AppState, FieldChange } from '../asset-collector/core/store.uts'

const change: FieldChange = {
  importRow: 2,
  field: '存放地点',
  before: '三楼机房',
  after: '四楼机房',
  changedAt: '2026-12-08T09:00:00+08:00',
  collectorId: 'A'
}

describe('createEmptyState', () => {
  it('starts empty with default settings', () => {
    const state = createEmptyState()
    expect(state.assets).toEqual([])
    expect(state.records).toEqual([])
    expect(state.changes).toEqual([])
    expect(state.settings.collectorId).toBe('')
    expect(state.settings.photoQuality).toBe('normal')
    expect(state.settings.continuousScan).toBe(false)
    expect(state.archivedAt).toBeNull()
    expect(state.schemaVersion).toBeGreaterThan(0)
  })
})

describe('setCollectorId', () => {
  it('accepts a code with letters, digits and dashes', () => {
    const state = setCollectorId(createEmptyState(), 'A-01')
    expect(state.settings.collectorId).toBe('A-01')
  })

  it('rejects empty and whitespace values', () => {
    expect(() => setCollectorId(createEmptyState(), '')).toThrowError()
    expect(() => setCollectorId(createEmptyState(), 'A 01')).toThrowError()
  })

  it('rejects path separators and overlong values', () => {
    expect(() => setCollectorId(createEmptyState(), 'A/01')).toThrowError()
    expect(() => setCollectorId(createEmptyState(), 'ABCDEFGHIJKLMNOPQRSTU')).toThrowError()
  })

  it('does not mutate the input state', () => {
    const base = createEmptyState()
    const next = setCollectorId(base, 'B')
    expect(base.settings.collectorId).toBe('')
    expect(next).not.toBe(base)
  })
})

describe('removePhoto', () => {
  function twoPhotos(): AppState {
    let state: AppState = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: '3101010001_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addPhoto(state, 2, {
      importRow: 2,
      fileName: '3101010001_02.jpg',
      takenAt: '2026-12-08T10:05:00+08:00'
    })
    return state
  }

  it('drops only the named photo and keeps the record collected', () => {
    const state = removePhoto(twoPhotos(), 2, '3101010001_01.jpg')
    expect(state.records[0].photos.map(p => p.fileName)).toEqual(['3101010001_02.jpg'])
    expect(state.records[0].status).toBe('已采集')
    expect(state.records[0].collectedAt).toBe('2026-12-08T10:00:00+08:00')
  })

  it('falls back to not-collected when the last photo goes away', () => {
    let state = removePhoto(twoPhotos(), 2, '3101010001_01.jpg')
    state = removePhoto(state, 2, '3101010001_02.jpg')
    expect(state.records[0].photos).toEqual([])
    expect(state.records[0].status).toBe('未采集')
    expect(state.records[0].collectedAt).toBeNull()
  })

  it('keeps the remark when the row becomes empty', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    const records = state.records.slice()
    state = {
      schemaVersion: state.schemaVersion,
      assets: state.assets,
      records: [{ importRow: 2, status: '已采集', photos: records[0].photos, collectedAt: null, remark: '待复核' }],
      changes: state.changes,
      settings: state.settings,
      archivedAt: state.archivedAt
    }
    state = removePhoto(state, 2, 'a_01.jpg')
    expect(state.records[0].remark).toBe('待复核')
  })

  it('does not touch other rows and ignores an unknown filename', () => {
    const state = twoPhotos()
    const other = addPhoto(state, 3, {
      importRow: 3,
      fileName: '3101010009_01.jpg',
      takenAt: '2026-12-08T11:00:00+08:00'
    })
    const afterUnknown = removePhoto(other, 2, 'nope.jpg')
    expect(afterUnknown.records[0].photos).toHaveLength(2)
    const afterOther = removePhoto(other, 3, '3101010009_01.jpg')
    expect(afterOther.records[0].photos).toHaveLength(2)
    expect(afterOther.records[1].photos).toHaveLength(0)
  })

  it('is a no-op for a row that has no record', () => {
    const state = removePhoto(createEmptyState(), 9, 'x.jpg')
    expect(state.records).toEqual([])
  })
})

describe('setRecordRemark', () => {
  it('keeps the remark on the collection record', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = setRecordRemark(state, 2, '机柜后面积灰')
    expect(state.records[0].remark).toBe('机柜后面积灰')
    // 备注不改变采集状态与照片
    expect(state.records[0].status).toBe('已采集')
    expect(state.records[0].photos).toHaveLength(1)
  })

  it('creates a not-collected record when only a remark was typed', () => {
    const state = setRecordRemark(createEmptyState(), 5, '待补充')
    expect(state.records).toHaveLength(1)
    expect(state.records[0].status).toBe('未采集')
    expect(state.records[0].collectedAt).toBeNull()
    expect(state.records[0].remark).toBe('待补充')
  })

  it('clears the remark without dropping the record', () => {
    let state = addPhoto(createEmptyState(), 2, { importRow: 2, fileName: 'a.jpg', takenAt: 't' })
    state = setRecordRemark(state, 2, 'x')
    state = setRecordRemark(state, 2, '')
    expect(state.records[0].remark).toBe('')
    expect(state.records[0].photos).toHaveLength(1)
  })

  it('does not create a record for an empty remark', () => {
    const state = setRecordRemark(createEmptyState(), 5, '')
    expect(state.records).toEqual([])
  })
})

describe('setRecordRemarkWithChange', () => {
  it('adds a 采集备注 change with the before and after values', () => {
    let state = addPhoto(createEmptyState(), 2, { importRow: 2, fileName: 'a.jpg', takenAt: 't0' })
    state = setRecordRemark(state, 2, '旧备注')
    const next = setRecordRemarkWithChange(
      state,
      2,
      '新备注',
      '2026-12-10T10:30:00+08:00',
      'A'
    )
    expect(next.records[0].remark).toBe('新备注')
    expect(next.changes).toHaveLength(1)
    expect(next.changes[0].field).toBe('采集备注')
    expect(next.changes[0].before).toBe('旧备注')
    expect(next.changes[0].after).toBe('新备注')
    expect(next.changes[0].collectorId).toBe('A')
  })

  it('does not add a change when the remark did not change', () => {
    const state = setRecordRemark(createEmptyState(), 2, '同一句')
    const next = setRecordRemarkWithChange(state, 2, '同一句', 't', 'A')
    expect(next).toBe(state)
    expect(next.changes).toEqual([])
  })

  it('counts the change so the row shows up under 有改动', () => {
    const state = setRecordRemarkWithChange(createEmptyState(), 5, '待补充', 't', 'A')
    expect(countChangesFor(state, 5)).toBe(1)
    expect(countChangesFor(state, 6)).toBe(0)
  })
})

describe('setRecordCollectedAt', () => {
  it('overwrites the time of an existing record', () => {
    const base = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    const state = setRecordCollectedAt(base, 2, '2026-12-10T09:30:00+08:00')
    expect(state.records[0].collectedAt).toBe('2026-12-10T09:30:00+08:00')
    expect(state.records[0].photos).toHaveLength(1)
  })

  it('is a no-op when the row has no record', () => {
    const state = setRecordCollectedAt(createEmptyState(), 2, '2026-12-10T09:30:00+08:00')
    expect(state.records).toEqual([])
  })
})

describe('addPhoto', () => {
  it('creates a collected record', () => {
    const state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: '3101010001_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    expect(state.records).toHaveLength(1)
    expect(state.records[0].status).toBe('已采集')
    expect(state.records[0].collectedAt).toBe('2026-12-08T10:00:00+08:00')
  })

  it('keeps both photos when adding a second one', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: '3101010001_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addPhoto(state, 2, {
      importRow: 2,
      fileName: '3101010001_02.jpg',
      takenAt: '2026-12-08T10:05:00+08:00'
    })
    expect(state.records).toHaveLength(1)
    expect(state.records[0].photos.map(p => p.fileName)).toEqual([
      '3101010001_01.jpg',
      '3101010001_02.jpg'
    ])
  })

  it('keeps the first collected time', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addPhoto(state, 2, {
      importRow: 2,
      fileName: 'a_02.jpg',
      takenAt: '2026-12-08T11:00:00+08:00'
    })
    expect(state.records[0].collectedAt).toBe('2026-12-08T10:00:00+08:00')
  })

  it('records photos for different rows separately', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addPhoto(state, 3, {
      importRow: 3,
      fileName: 'b_01.jpg',
      takenAt: '2026-12-08T10:10:00+08:00'
    })
    expect(state.records).toHaveLength(2)
  })
})

describe('addChange', () => {
  it('appends the change without mutating the input', () => {
    const base = createEmptyState()
    const next = addChange(base, change)
    expect(base.changes).toHaveLength(0)
    expect(next.changes).toHaveLength(1)
    expect(next.changes[0].field).toBe('存放地点')
  })
})

describe('removeRecord', () => {
  it('deletes photos but keeps the already recorded changes', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addChange(state, change)
    const next = removeRecord(state, 2)
    expect(next.records).toHaveLength(0)
    expect(next.changes).toHaveLength(1)
  })

  it('leaves other rows untouched', () => {
    let state = addPhoto(createEmptyState(), 2, {
      importRow: 2,
      fileName: 'a_01.jpg',
      takenAt: '2026-12-08T10:00:00+08:00'
    })
    state = addPhoto(state, 3, {
      importRow: 3,
      fileName: 'b_01.jpg',
      takenAt: '2026-12-08T10:10:00+08:00'
    })
    const next = removeRecord(state, 2)
    expect(next.records).toHaveLength(1)
    expect(next.records[0].importRow).toBe(3)
  })
})

describe('archiveActive', () => {
  it('marks the archive time and clears the active asset list', () => {
    const state: AppState = {
      ...createEmptyState(),
      assets: [{ importRow: 2, code: '3101010001', fields: { 财政编号: '3101010001' } }]
    }
    const next = archiveActive(state, '2026-12-08T12:00:00+08:00')
    expect(next.archivedAt).toBe('2026-12-08T12:00:00+08:00')
    expect(next.assets).toEqual([])
    expect(state.assets).toHaveLength(1)
  })
})

describe('replaceAssetFields', () => {
  const base: AppState = {
    ...createEmptyState(),
    assets: [
      { importRow: 2, code: '3101010001', fields: { 财政编号: '3101010001', 存放地点: '三楼' } },
      { importRow: 3, code: '3101010002', fields: { 财政编号: '3101010002', 存放地点: '二楼' } }
    ]
  }

  it('replaces only the targeted row', () => {
    const next = replaceAssetFields(base, 2, { 财政编号: '3101010001', 存放地点: '四楼' }, [])
    expect(next.assets[0].fields['存放地点']).toBe('四楼')
    expect(next.assets[1].fields['存放地点']).toBe('二楼')
    expect(base.assets[0].fields['存放地点']).toBe('三楼')
  })

  it('appends the supplied changes', () => {
    const next = replaceAssetFields(base, 2, { 存放地点: '四楼' }, [change])
    expect(next.changes).toHaveLength(1)
    expect(next.changes[0].field).toBe('存放地点')
  })

  it('keeps existing changes and records', () => {
    const withHistory = addChange(base, { ...change, field: '备注' })
    const next = replaceAssetFields(withHistory, 2, { 存放地点: '四楼' }, [change])
    expect(next.changes).toHaveLength(2)
  })
})

describe('findAsset and countSameCode', () => {
  it('finds a row by import row', () => {
    const state: AppState = {
      ...createEmptyState(),
      assets: [{ importRow: 7, code: 'x', fields: {} }]
    }
    expect(findAsset(state, 7)?.code).toBe('x')
    expect(findAsset(state, 8)).toBeNull()
  })

  it('counts how often a code appears', () => {
    const state: AppState = {
      ...createEmptyState(),
      assets: [
        { importRow: 2, code: 'A', fields: {} },
        { importRow: 3, code: 'A', fields: {} },
        { importRow: 4, code: 'B', fields: {} }
      ]
    }
    expect(countSameCode(state, 'A')).toBe(2)
    expect(countSameCode(state, 'B')).toBe(1)
    expect(countSameCode(state, '')).toBe(1)
  })
})
