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

  // 回归：真实台账 1616 行 / 1254 有效编号 / 6 个重复组。
  // 旧实现用 seen.indexOf + 嵌套循环做重复统计，约 400 万次字符串比较，
  // 在鸿蒙 ArkTS 上让主线程阻塞 6 秒触发 AppFreeze 强杀。此测试锁定
  // 大数据下的正确统计结果，O(n) 重写后必须保持一致。
  it('counts a real-size ledger (1616 rows) correctly and quickly', () => {
    const assets = [] as any[]
    // 1200 个唯一编号 + 6 个编号各重复 2 次 = 1212 行有编号，另 404 行空编号
    for (let i = 0; i < 1200; i++) {
      assets.push({ importRow: i + 1, code: 'C' + i.toString(), fields: {} })
    }
    for (let i = 0; i < 6; i++) {
      assets.push({ importRow: 1300 + i * 2, code: 'DUP' + i.toString(), fields: {} })
      assets.push({ importRow: 1301 + i * 2, code: 'DUP' + i.toString(), fields: {} })
    }
    for (let i = 0; i < 404; i++) {
      assets.push({ importRow: 1400 + i, code: '', fields: {} })
    }
    const big: AppState = { ...state, assets, records: [], changes: [] }
    const started = Date.now()
    const summary = buildHomeSummary(big, '2026-12-08')
    expect(summary.validCodes).toBe(1212)
    expect(summary.emptyCodes).toBe(404)
    expect(summary.duplicateGroups).toBe(6)
    // O(n) 实现应在毫秒级完成；留 1 秒兜底避免 CI 抖动误报
    expect(Date.now() - started).toBeLessThan(1000)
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

  // 1616 行台账 + 部分采集/改动：验证 O(n) 聚合在真实规模下计数正确、不超时。
  it('aggregates 1616 assets with records and changes correctly', () => {
    const assets = Array.from({ length: 1616 }, (_, i) => ({
      importRow: i + 1,
      code: 'CODE' + (i + 1),
      fields: { 财政编号: 'CODE' + (i + 1), 资产编号: 'ZC-' + (i + 1) }
    }))
    const records = [
      { importRow: 10, status: '已采集',
        photos: [{ importRow: 10, fileName: 'a.jpg', takenAt: 'x' }, { importRow: 10, fileName: 'b.jpg', takenAt: 'y' }],
        collectedAt: '2026-12-09T10:00:00+08:00', remark: '' },
      { importRow: 20, status: '已采集', photos: [], collectedAt: '2026-12-09T09:00:00+08:00', remark: '' }
    ]
    const changes = [
      { importRow: 10, field: '备注', before: '', after: 'x', changedAt: 't', collectorId: 'xx' },
      { importRow: 10, field: '资产名称', before: 'a', after: 'b', changedAt: 't', collectorId: 'xx' },
      { importRow: 30, field: '备注', before: '', after: 'y', changedAt: 't', collectorId: 'xx' }
    ]
    const big: AppState = { ...state, assets, records, changes }
    const rows = buildRecordRows(big)
    expect(rows).toHaveLength(1616)
    const r10 = rows.filter(r => r.importRow === 10)[0]
    expect(r10.photoCount).toBe(2)
    expect(r10.changeCount).toBe(2)
    expect(r10.collectedAt).toBe('2026-12-09T10:00:00+08:00')
    const r20 = rows.filter(r => r.importRow === 20)[0]
    expect(r20.photoCount).toBe(0)
    const r30 = rows.filter(r => r.importRow === 30)[0]
    expect(r30.changeCount).toBe(1)
  })
})

describe('buildFieldRows', () => {
  const rows = buildFieldRows(state.assets[0])

  it('renders all 22 standard columns in source order, plus 采集时间/采集备注', () => {
    expect(rows).toHaveLength(24)
    expect(rows[0].name).toBe('归属')
    expect(rows[4].name).toBe('财政编号')
    expect(rows[21].name).toBe('待报')
    // 中间列也要断言：只比首尾的话，「13 只读 + 9 可编辑」的分组顺序同样能过，
    // 但真实 A–V 表头在 rows[5] 是「资产名称」、rows[13] 是「使用年限（月）」。
    expect(rows[5].name).toBe('资产名称')
    expect(rows[13].name).toBe('使用年限（月）')
    expect(rows.slice(0, 22).map(r => r.name)).toEqual(CANONICAL_COLUMNS)
    // 采集时间/备注无论源表有没有都固定追加在最后
    expect(rows[22].name).toBe('采集时间')
    expect(rows[23].name).toBe('采集备注')
  })

  it('only renders columns present in the real header', () => {
    const cols = ['财政编号', '资产名称', '存放地点', '自定义列']
    const custom = buildFieldRows(state.assets[0], cols)
    expect(custom.map(r => r.name)).toEqual(cols.concat(['采集时间', '采集备注']))
    expect(custom[3].editable).toBe(false)
    expect(custom.some(r => r.name === '二维码')).toBe(false)
  })

  it('hides the reserved 二维码 column only while it is empty', () => {
    const cols = ['财政编号', '二维码', '资产名称']
    // 旧台账的预留列整列为空：不渲染，避免详情页多出一行「—」
    const empty = buildFieldRows(state.assets[0], cols)
    expect(empty.map(r => r.name)).toEqual(['财政编号', '资产名称', '采集时间', '采集备注'])

    // 一旦该列有值，仍按只读字段展示
    const filled = buildFieldRows(
      { importRow: 9, code: '3101010001', fields: { 财政编号: '3101010001', 二维码: 'QR-9', 资产名称: '台式机' } },
      cols
    )
    expect(filled.map(r => r.name)).toEqual(['财政编号', '二维码', '资产名称', '采集时间', '采集备注'])
    expect(filled[1].editable).toBe(false)
  })

  it('hides the photo/qr columns produced by the merge tool', () => {
    const cols = ['财政编号', '照片', '资产二维码', '照片文件名', '采集时间', '采集备注', '资产名称']
    const hidden = buildFieldRows(state.assets[0], cols)
    expect(hidden.map(r => r.name)).toEqual(['财政编号', '资产名称', '采集时间', '采集备注'])
  })

  it('hides stale 采集状态/人员代号 columns copied from an exported file', () => {
    const cols = ['财政编号', '采集状态', '人员代号', '资产名称']
    const hidden = buildFieldRows(state.assets[0], cols)
    expect(hidden.map(r => r.name)).toEqual(['财政编号', '资产名称', '采集时间', '采集备注'])
  })

  it('pulls 采集时间 from the record, read-only and muted', () => {
    const withRecord = buildFieldRows(state.assets[0], undefined, state.records[0])
    const timeRow = withRecord.filter(r => r.name === '采集时间')[0]
    // 具体时区随运行环境变化，只断言本地时间格式（到秒）
    expect(timeRow.value).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/)
    expect(timeRow.editable).toBe(false)
    expect(timeRow.muted).toBe(true)

    const empty = withRecord.filter(r => r.name === '采集时间')[0]
    const noRecord = buildFieldRows(state.assets[0])
    expect(noRecord.filter(r => r.name === '采集时间')[0].value).toBe('')
    expect(empty.name).toBe('采集时间')
  })

  it('makes 采集备注 editable and muted, empty without a record', () => {
    const remarkRow = rows.filter(r => r.name === '采集备注')[0]
    expect(remarkRow.editable).toBe(true)
    expect(remarkRow.multiline).toBe(true)
    expect(remarkRow.muted).toBe(true)
    expect(remarkRow.value).toBe('')

    const withRecord = buildFieldRows(state.assets[0], undefined, state.records[0])
    expect(withRecord.filter(r => r.name === '采集备注')[0].value).toBe(state.records[0].remark)
  })

  it('marks normal asset fields as not muted', () => {
    expect(rows[0].muted).toBe(false)
    expect(rows.filter(r => r.name === '存放地点')[0].muted).toBe(false)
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
