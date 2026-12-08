import { describe, expect, it } from 'vitest'
import {
  buildCandidateRows,
  buildFieldRows,
  buildHomeSummary,
  buildPhotoTiles,
  buildRecordRows
} from '../asset-collector/core/view-models.uts'
import type { AppState } from '../asset-collector/core/store.uts'
import { CANONICAL_COLUMNS } from '../asset-collector/core/importer.uts'
import type { MatchResult } from '../asset-collector/core/matcher.uts'
import { CANONICAL_COLUMNS } from '../asset-collector/core/importer.uts'

const state: AppState = {
  schemaVersion: 1,
  assets: [
    { importRow: 2, code: '3101010001', fields: { 财政编号: '3101010001', 资产编号: 'ZC-001', 资产名称: '台式机', 存放地点: '三楼' } },
    { importRow: 3, code: '3101010009', fields: { 财政编号: '3101010009', 资产编号: 'ZC-003', 资产名称: '办公桌' } },
    { importRow: 4, code: '3101010009', fields: { 财政编号: '3101010009', 资产编号: 'ZC-004', 资产名称: '办公桌' } },
    { importRow: 5, code: '', fields: { 财政编号: '', 资产编号: 'ZC-005', 资产名称: '打印机' } }
  ],
  records: [
    {
      importRow: 2,
      status: '已采集',
      photos: [{ importRow: 2, fileName: '3101010001_01.jpg', takenAt: '2026-12-08T10:00:00+08:00' }],
      collectedAt: '2026-12-08T10:00:00+08:00',
      remark: ''
    },
    {
      importRow: 3,
      status: '已采集',
      photos: [
        { importRow: 3, fileName: 'a.jpg', takenAt: '2026-12-08T12:00:00+08:00' },
        { importRow: 3, fileName: 'b.jpg', takenAt: '2026-12-08T12:05:00+08:00' }
      ],
      collectedAt: '2026-12-08T12:00:00+08:00',
      remark: ''
    }
  ],
  changes: [
    { importRow: 5, field: '存放地点', before: '二楼', after: '四楼', changedAt: '2026-12-08T09:00:00+08:00', collectorId: 'A' }
  ],
  settings: { collectorId: 'A', photoQuality: 'normal', continuousScan: false },
  archivedAt: null,
  columns: CANONICAL_COLUMNS
}

describe('buildHomeSummary', () => {
  it('counts codes and anomalies for the active list', () => {
    const summary = buildHomeSummary(state, '2026-12-08')
    expect(summary.collectorId).toBe('A')
    expect(summary.imported).toBe(true)
    expect(summary.validCodes).toBe(3)
    expect(summary.emptyCodes).toBe(1)
    expect(summary.duplicateGroups).toBe(1)
  })

  it('counts photos and rows collected today', () => {
    const summary = buildHomeSummary(state, '2026-12-08')
    expect(summary.photoCount).toBe(3)
    expect(summary.todayCollected).toBe(2)
  })

  it('ignores archived lists', () => {
    const archived: AppState = { ...state, archivedAt: '2026-12-08T13:00:00+08:00' }
    const summary = buildHomeSummary(archived, '2026-12-08')
    expect(summary.imported).toBe(false)
    expect(summary.validCodes).toBe(0)
    expect(summary.photoCount).toBe(3)
  })

  it('reports not imported for an empty device', () => {
    const empty: AppState = { ...state, assets: [], records: [], changes: [] }
    expect(buildHomeSummary(empty, '2026-12-08').imported).toBe(false)
  })
})

describe('buildCandidateRows', () => {
  it('lists every duplicate candidate row', () => {
    const result: MatchResult = {
      kind: 'multiple',
      code: '3101010009',
      assets: [state.assets[1], state.assets[2]]
    }
    const rows = buildCandidateRows(result)
    expect(rows).toHaveLength(2)
    expect(rows.map(r => r.importRow)).toEqual([3, 4])
    expect(rows.map(r => r.assetCode)).toEqual(['ZC-003', 'ZC-004'])
  })

  it('exposes the fields needed to tell the rows apart', () => {
    const result: MatchResult = { kind: 'unique', code: '3101010001', assets: [state.assets[0]] }
    const [row] = buildCandidateRows(result)
    expect(row.name).toBe('台式机')
    expect(row.location).toBe('三楼')
    expect(row.cardCode).toBe('')
  })
})

describe('buildRecordRows', () => {  it('sorts by newest collection time first', () => {
    const rows = buildRecordRows(state)
    expect(rows[0].importRow).toBe(3)
    expect(rows[1].importRow).toBe(2)
  })

  it('keeps rows with changes but no photo as uncollected', () => {
    const rows = buildRecordRows(state)
    const changedOnly = rows.filter(r => r.importRow === 5)[0]
    expect(changedOnly.photoCount).toBe(0)
    expect(changedOnly.changeCount).toBe(1)
    expect(changedOnly.collectedAt).toBeNull()
  })

  it('counts photos and changes per row', () => {
    const rows = buildRecordRows(state)
    const second = rows.filter(r => r.importRow === 3)[0]
    expect(second.photoCount).toBe(2)
    expect(second.changeCount).toBe(0)
  })

  it('includes every imported row exactly once', () => {
    const rows = buildRecordRows(state)
    expect(rows).toHaveLength(4)
    const ids = rows.map(r => r.importRow)
    expect(new Set(ids).size).toBe(4)
  })

  it('carries the code used for display', () => {
    const rows = buildRecordRows(state)
    expect(rows.filter(r => r.importRow === 2)[0].code).toBe('3101010001')
    expect(rows.filter(r => r.importRow === 5)[0].code).toBe('')
  })
})

describe('buildFieldRows', () => {
  const rows = buildFieldRows(state.assets[0])

  it('renders all 22 standard columns in source order', () => {
    expect(rows).toHaveLength(22)
    expect(rows[0].name).toBe('归属')
    expect(rows[4].name).toBe('财政编号')
    expect(rows[21].name).toBe('待报')
    // 中间列也要断言：只比首尾的话，「13 只读 + 9 可编辑」的分组顺序同样能过，
    // 但真实 A–V 表头在 rows[5] 是「资产名称」、rows[13] 是「使用年限（月）」。
    expect(rows[5].name).toBe('资产名称')
    expect(rows[13].name).toBe('使用年限（月）')
    expect(rows.map(r => r.name)).toEqual(CANONICAL_COLUMNS)
  })

  it('only renders columns present in the real header', () => {
    const cols = ['财政编号', '资产名称', '存放地点', '自定义列']
    const custom = buildFieldRows(state.assets[0], cols)
    expect(custom.map(r => r.name)).toEqual(cols)
    expect(custom[3].editable).toBe(false)
    expect(custom.some(r => r.name === '二维码')).toBe(false)
  })

  it('marks the read-only and editable fields correctly', () => {
    expect(rows[4].editable).toBe(false)
    expect(rows.filter(r => r.name === '存放地点')[0].editable).toBe(true)
  })

  it('flags long text fields as multiline', () => {
    expect(rows.filter(r => r.name === '规格型号')[0].multiline).toBe(true)
    expect(rows.filter(r => r.name === '备注')[0].multiline).toBe(true)
    expect(rows.filter(r => r.name === '资产名称')[0].multiline).toBe(false)
  })

  it('fills missing fields with an empty string', () => {
    expect(rows.filter(r => r.name === '使用部门')[0].value).toBe('')
  })
})

describe('buildPhotoTiles', () => {
  const record = {
    importRow: 2,
    status: '已采集' as const,
    photos: [
      { importRow: 2, fileName: '3101010001_01.jpg', takenAt: '2026-12-08T10:00:00+08:00' },
      { importRow: 2, fileName: '3101010001_02.jpg', takenAt: '2026-12-08T10:05:00+08:00' }
    ],
    collectedAt: '2026-12-08T10:00:00+08:00',
    remark: ''
  }

  it('joins the sandbox path for every photo', () => {
    const tiles = buildPhotoTiles(record, '/data/storage/el2/base/files/photos', [])
    expect(tiles).toHaveLength(2)
    expect(tiles[0].path).toBe('/data/storage/el2/base/files/photos/3101010001_01.jpg')
    expect(tiles[1].takenAt).toBe('2026-12-08T10:05:00+08:00')
    expect(tiles[0].missing).toBe(false)
  })

  it('does not double the slash when the dir already ends with one', () => {
    const tiles = buildPhotoTiles(record, '/sandbox/photos/', [])
    expect(tiles[0].path).toBe('/sandbox/photos/3101010001_01.jpg')
  })

  it('marks the photos reported as missing', () => {
    const tiles = buildPhotoTiles(record, '/sandbox/photos', ['3101010001_02.jpg'])
    expect(tiles[0].missing).toBe(false)
    expect(tiles[1].missing).toBe(true)
  })

  it('returns nothing for a row without a record', () => {
    expect(buildPhotoTiles(null, '/sandbox/photos', [])).toEqual([])
  })
})
