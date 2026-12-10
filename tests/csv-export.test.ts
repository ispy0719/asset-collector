import { describe, expect, it } from 'vitest'
import {
  buildAnomaliesCsv,
  buildChangesCsv,
  buildOutsideCsv,
  buildRelationsCsv,
  buildUpdatedCsv
} from '../asset-collector/core/csv-export.uts'
import { CANONICAL_COLUMNS, KNOWN_COLUMNS } from '../asset-collector/core/importer.uts'
import type { AppState } from '../asset-collector/core/store.uts'

const state: AppState = {
  schemaVersion: 1,
  assets: [
    {
      importRow: 2,
      code: '3101010001',
      fields: { 财政编号: '3101010001', 资产编号: 'ZC-001', 资产名称: '台式计算机', 存放地点: '三楼机房' }
    },
    {
      importRow: 3,
      code: '',
      fields: { 财政编号: '', 资产编号: 'ZC-002', 资产名称: '打印机', 存放地点: '二楼' }
    }
  ],
  records: [
    {
      importRow: 2,
      status: '已采集',
      photos: [
        { importRow: 2, fileName: '3101010001_01.jpg', takenAt: '2026-12-08T10:00:00+08:00' },
        { importRow: 2, fileName: '3101010001_02.jpg', takenAt: '2026-12-08T10:05:00+08:00' }
      ],
      collectedAt: '2026-12-08T10:00:00+08:00',
      remark: '备注,含逗号\n含换行'
    }
  ],
  changes: [
    {
      importRow: 2,
      field: '存放地点',
      before: '三楼机房',
      after: '四楼机房',
      changedAt: '2026-12-08T10:02:00+08:00',
      collectorId: 'A'
    }
  ],
  settings: { collectorId: 'A', photoQuality: 'normal', continuousScan: false },
  archivedAt: null,
  columns: CANONICAL_COLUMNS
}

function lines(csv: string): string[] {
  return csv.replace(/^\uFEFF/, '').split('\r\n')
}

// 导出表里的时间列是给人看的，一律本地时间 `2026-12-08 10:02`。
// 存储里的 ISO（带 Z 或 +08:00）直接落进 CSV 会差 8 小时，也会被 Excel 当文本。
describe('csv export basics', () => {
  it('starts every file with a UTF-8 BOM', () => {
    expect(buildUpdatedCsv(state).startsWith('\uFEFF')).toBe(true)
    expect(buildChangesCsv(state).startsWith('\uFEFF')).toBe(true)
    expect(buildRelationsCsv(state).startsWith('\uFEFF')).toBe(true)
    expect(
      buildAnomaliesCsv(
        { totalRows: 1, validCodes: 1, emptyCodes: 0, duplicateGroups: 0, anomalies: [], assets: [], columns: CANONICAL_COLUMNS },
        'A'
      ).startsWith('\uFEFF')
    ).toBe(true)
    expect(buildOutsideCsv([]).startsWith('\uFEFF')).toBe(true)
  })

  it('uses CRLF line endings', () => {
    const csv = buildUpdatedCsv(state)
    expect(csv).toContain('\r\n')
  })
})

describe('buildUpdatedCsv', () => {
  it('writes the row number, the real 22 columns and the collection columns', () => {
    const header = lines(buildUpdatedCsv(state))[0]
    expect(header).toBe(
      '导入行号,' +
        CANONICAL_COLUMNS.join(',') +
        ',照片文件名,采集状态,采集时间,采集备注,人员代号'
    )
  })

  it('does not invent a 二维码 column for a 22-column source', () => {
    const header = lines(buildUpdatedCsv(state))[0]
    expect(header).not.toContain('二维码')
    expect(header.split(',')[1]).toBe('归属')
  })

  it('keeps a real 二维码 column when the source has 23 columns', () => {
    const legacy = { ...state, columns: KNOWN_COLUMNS }
    const header = lines(buildUpdatedCsv(legacy))[0]
    expect(header.split(',')).toContain('二维码')
    expect(header.split(',')).toHaveLength(1 + 23 + 5)
  })

  it('does not repeat 导入行号 or collection columns when the source already has them', () => {
    // 用 29 列「资产总表」导入时 columns 自带这些列，追加后曾产出 35 列表头：
    // 表头两遍、数据一遍，汇总工具按位置读就会整行错位。
    const withTail = {
      ...state,
      columns: ['导入行号', '归属', '资产分类代码', '采集状态', '采集时间', '采集备注', '人员代号']
    }
    const csv = buildUpdatedCsv(withTail)
    const header = lines(csv)[0].split(',')
    expect(header).toEqual([
      '导入行号',
      '归属',
      '资产分类代码',
      '照片文件名',
      '采集状态',
      '采集时间',
      '采集备注',
      '人员代号'
    ])
    const rows = lines(csv).filter(line => line.length > 0)
    expect(rows[1].startsWith('2,')).toBe(true)
    expect(rows[1].endsWith(',A')).toBe(true)
  })

  it('keeps every asset row, including rows never collected', () => {
    const body = lines(buildUpdatedCsv(state)).filter(l => l.length > 0)
    expect(body).toHaveLength(3)
    expect(body[1].startsWith('2,')).toBe(true)
    expect(body[2].startsWith('3,')).toBe(true)
  })

  it('joins multiple photos with a semicolon', () => {
    expect(buildUpdatedCsv(state)).toContain('3101010001_01.jpg;3101010001_02.jpg')
  })

  it('marks an uncollected row as 未采集', () => {
    const rows = lines(buildUpdatedCsv(state))
    expect(rows[2]).toContain('未采集')
  })

  it('quotes a remark that contains a comma and a newline', () => {
    expect(buildUpdatedCsv(state)).toContain('"备注,含逗号\n含换行"')
  })

  it('writes the collector id only on collected rows', () => {
    const rows = lines(buildUpdatedCsv(state)).filter(l => l.length > 0).slice(1)
    expect(rows).toHaveLength(2)
    // 第一行已采集：保留人员代号
    expect(rows[0].endsWith(',A')).toBe(true)
    // 第二行没有采集记录：人员代号必须为空，否则汇总后未采集资产也会显示别人代号
    expect(rows[1].endsWith(',')).toBe(true)
    expect(rows[1].endsWith(',A')).toBe(false)
    expect(rows[1]).toContain('未采集')
  })

  it('leaves the collector id blank when a record exists but is not collected', () => {
    const notCollected = {
      ...state,
      records: [{ importRow: 3, status: '未采集', photos: [], collectedAt: '', remark: '' }]
    }
    const rows = lines(buildUpdatedCsv(notCollected)).filter(l => l.length > 0).slice(1)
    expect(rows[1].endsWith(',')).toBe(true)
    expect(rows[1].endsWith(',A')).toBe(false)
  })
})

describe('buildChangesCsv', () => {
  it('writes the change header with collector id', () => {
    const header = lines(buildChangesCsv(state))[0]
    expect(header).toBe('财政编号,资产编号,导入行号,字段名,修改前,修改后,修改时间,人员代号,备注')
  })

  it('writes one row per change with the asset codes', () => {
    const rows = lines(buildChangesCsv(state)).filter(l => l.length > 0)
    expect(rows).toHaveLength(2)
    expect(rows[1]).toBe('3101010001,ZC-001,2,存放地点,三楼机房,四楼机房,2026-12-08 10:02,A,')
  })
})

describe('buildRelationsCsv', () => {
  it('writes one row per photo', () => {
    const rows = lines(buildRelationsCsv(state)).filter(l => l.length > 0)
    expect(rows).toHaveLength(3)
  })

  it('records fiscal code, asset code and import row for each photo', () => {
    const first = lines(buildRelationsCsv(state))[1]
    expect(first.startsWith('3101010001,ZC-001,2,3101010001_01.jpg,3101010001,2026-12-08 10:00,')).toBe(true)
    expect(first.endsWith(',已采集,A,"备注,含逗号\n含换行"')).toBe(true)
  })
})

describe('buildAnomaliesCsv', () => {
  it('translates anomaly kinds into Chinese labels', () => {
    const csv = buildAnomaliesCsv(
      {
        totalRows: 3,
        validCodes: 2,
        emptyCodes: 1,
        duplicateGroups: 1,
        columns: CANONICAL_COLUMNS,
        anomalies: [
          { importRow: 3, kind: 'empty_code', code: '', assetCode: 'ZC-002', detail: '财政编号为空，无法扫码匹配' },
          { importRow: 4, kind: 'duplicate_code', code: '3101010009', assetCode: 'ZC-003', detail: '财政编号重复' }
        ],
        assets: []
      },
      'A'
    )
    const rows = lines(csv).filter(l => l.length > 0)
    expect(rows[0]).toBe('导入行号,异常类型,财政编号,资产编号,人员代号,说明')
    expect(rows[1]).toContain('财政编号为空')
    expect(rows[2]).toContain('财政编号重复')
    expect(rows[1]).toContain('ZC-002')
  })
})

describe('buildOutsideCsv', () => {
  it('writes outside assets with photos', () => {
    const csv = buildOutsideCsv([
      {
        code: '9999999999',
        photoNames: ['9999999999_01.jpg', '9999999999_02.jpg'],
        takenAt: '2026-12-08T11:00:00+08:00',
        collectorId: 'A'
      }
    ])
    const rows = lines(csv).filter(l => l.length > 0)
    expect(rows[0]).toBe('财政编号,照片文件名,扫码结果,拍摄时间,设备标识,人员代号,备注')
    expect(rows[1]).toBe(
      '9999999999,9999999999_01.jpg;9999999999_02.jpg,9999999999,2026-12-08 11:00,,A,清单外资产'
    )
  })
})
