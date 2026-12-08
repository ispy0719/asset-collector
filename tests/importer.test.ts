import { readFileSync } from 'node:fs'
import { beforeAll, describe, expect, it } from 'vitest'
import { parseCsv } from '../asset-collector/core/csv.uts'
import {
  buildImport,
  CANONICAL_COLUMNS,
  CORE_COLUMNS,
  KNOWN_COLUMNS,
  OPTIONAL_COLUMNS,
  REQUIRED_COLUMNS,
  resolveColumns
} from '../asset-collector/core/importer.uts'
import type { ImportSummary } from '../asset-collector/core/importer.uts'

let summary: ImportSummary

/** 用真实表头造临时 CSV；默认 22 列（无二维码），即用户原始台账。 */
function csvWith(rows: Record<string, string>[], columns: string[] = CANONICAL_COLUMNS): string {
  const quote = (value: string): string =>
    /[",\r\n]/.test(value) ? '"' + value.replace(/"/g, '""') + '"' : value
  const lines: string[] = [columns.join(',')]
  for (const row of rows) {
    lines.push(columns.map(column => quote(row[column] ?? '')).join(','))
  }
  return lines.join('\n')
}

beforeAll(() => {
  const text = readFileSync('tests/fixtures/assets-source.csv', 'utf8')
  summary = buildImport(parseCsv(text))
})

describe('column model', () => {
  it('标准列是 22 列，与用户原始台账一致、不含二维码', () => {
    expect(CANONICAL_COLUMNS).toHaveLength(22)
    expect(CANONICAL_COLUMNS[0]).toBe('归属')
    expect(CANONICAL_COLUMNS[4]).toBe('财政编号')
    expect(CANONICAL_COLUMNS[21]).toBe('待报')
    expect(CANONICAL_COLUMNS).not.toContain('二维码')
  })

  it('二维码只是旧模板的可选列', () => {
    expect(OPTIONAL_COLUMNS).toEqual(['二维码'])
    expect(KNOWN_COLUMNS).toHaveLength(23)
    expect(KNOWN_COLUMNS).toContain('二维码')
  })

  it('REQUIRED_COLUMNS 只是已知列全集别名，不再是导入必需校验', () => {
    expect(REQUIRED_COLUMNS).toEqual(KNOWN_COLUMNS)
    expect(CORE_COLUMNS).toEqual(['财政编号'])
  })

  it('resolveColumns 保留顺序并跳过空名与重复名', () => {
    expect(resolveColumns([' 归属 ', '', '财政编号', '归属', '待报'])).toEqual([
      '归属', '财政编号', '待报'
    ])
  })
})

describe('buildImport', () => {
  it('counts rows, valid codes and empty codes', () => {
    expect(summary.totalRows).toBe(4)
    expect(summary.validCodes).toBe(3)
    expect(summary.emptyCodes).toBe(1)
  })

  it('numbers import rows from the source Excel header at row 1', () => {
    expect(summary.assets[0].importRow).toBe(2)
    expect(summary.assets[3].importRow).toBe(5)
  })

  it('keeps every row, including the empty-code row', () => {
    expect(summary.assets).toHaveLength(4)
    expect(summary.assets[1].code).toBe('')
  })

  it('counts duplicate groups once', () => {
    expect(summary.duplicateGroups).toBe(1)
  })

  it('records one duplicate anomaly per affected row', () => {
    const dup = summary.anomalies.filter(a => a.kind === 'duplicate_code')
    expect(dup.map(a => a.importRow)).toEqual([4, 5])
    expect(dup.map(a => a.code)).toEqual(['3101010009', '3101010009'])
    expect(dup.map(a => a.assetCode)).toEqual(['ZC-003', 'ZC-004'])
  })

  it('records an anomaly for the empty code row', () => {
    const empty = summary.anomalies.filter(a => a.kind === 'empty_code')
    expect(empty).toHaveLength(1)
    expect(empty[0].importRow).toBe(3)
  })

  it('maps fields by header name instead of position', () => {
    expect(summary.assets[0].fields['资产名称']).toBe('台式计算机')
    expect(summary.assets[0].fields['存放地点']).toBe('三楼机房')
    expect(Object.keys(summary.assets[0].fields)).toHaveLength(23)
  })

  it('summary.columns 就是文件里的真实表头（23 列老模板含二维码）', () => {
    expect(summary.columns).toHaveLength(23)
    expect(summary.columns[5]).toBe('二维码')
  })

  it('trims only the matching code, not the stored value', () => {
    const table = parseCsv(csvWith([{ 财政编号: '  3101010001  ', 资产名称: '台式机' }]))
    const result = buildImport(table)
    expect(result.assets[0].code).toBe('3101010001')
    expect(result.assets[0].fields['财政编号']).toBe('  3101010001  ')
  })

  it('treats whitespace-only codes as empty', () => {
    const table = parseCsv(csvWith([{ 财政编号: '   ', 资产名称: '台式机' }]))
    const result = buildImport(table)
    expect(result.emptyCodes).toBe(1)
    expect(result.validCodes).toBe(0)
  })

  it('22 列、没有二维码列的原始台账可以直接导入', () => {
    const table = parseCsv(csvWith([{ 财政编号: '3101010001', 资产名称: '台式计算机' }]))
    const result = buildImport(table)
    expect(result.assets).toHaveLength(1)
    expect(result.columns).toEqual(CANONICAL_COLUMNS)
    expect(result.columns).not.toContain('二维码')
    expect(result.assets[0].fields['二维码']).toBeUndefined()
    expect(result.assets[0].fields['资产名称']).toBe('台式计算机')
  })

  it('summary.columns 原样带出源表自定义表头顺序', () => {
    const columns = ['财政编号', '二维码', '资产名称', '自定义列']
    const table = parseCsv(csvWith([{ 财政编号: '1', 资产名称: 'A', 自定义列: 'X' }], columns))
    const result = buildImport(table)
    expect(result.columns).toEqual(columns)
    expect(result.assets[0].fields['自定义列']).toBe('X')
  })

  it('缺二维码列不报错，只有缺财政编号才拒绝', () => {
    const ok = parseCsv(csvWith([{ 财政编号: '1' }]))
    expect(() => buildImport(ok)).not.toThrow()
    const bad = parseCsv('归属,资产名称\n信息科,台式机\n')
    expect(() => buildImport(bad)).toThrowError(/财政编号/)
  })

  it('throws when the file has no data rows', () => {
    const table = parseCsv(CANONICAL_COLUMNS.join(','))
    expect(() => buildImport(table)).toThrowError(/数据行/)
  })
})
