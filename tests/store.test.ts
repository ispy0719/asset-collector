import { describe, expect, it } from 'vitest'
import {
  addChange,
  addPhoto,
  archiveActive,
  createEmptyState,
  removeRecord,
  setCollectorId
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
