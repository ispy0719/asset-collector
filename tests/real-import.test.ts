import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { parseCsv } from '../asset-collector/core/csv.uts'
import { buildImport } from '../asset-collector/core/importer.uts'

/**
 * 用真实资产表生成的导入文件回归一次 App 端导入路径。
 * 文件由 `python tools/make_import_csv.py` 产出；不存在时整组跳过，
 * 保证干净检出的仓库不会因此失败。
 */
const REAL = resolve(__dirname, '../out/import/资产清单_导入.csv')
const available = existsSync(REAL)

describe.skipIf(!available)('真实导入文件', () => {
  const table = available ? parseCsv(readFileSync(REAL, 'utf8')) : { headers: [], rows: [] }

  it('表头跟随源文件真实列：二维码可有可无，财政编号必须在', () => {
    expect(table.headers.length).toBeGreaterThanOrEqual(22)
    expect(table.headers[0]).toBe('归属')
    expect(table.headers).toContain('财政编号')
    expect(table.headers[table.headers.length - 1]).toBe('待报')
  })

  it('1616 行全部导入，没有因为引号或换行错行', () => {
    const summary = buildImport(table)
    expect(summary.totalRows).toBe(1616)
    expect(summary.assets.length).toBe(1616)
    // 每一行的列数都必须等于真实表头列数，缺列会让回写原表整体错位
    const broken = summary.assets.filter(asset => Object.keys(asset.fields).length !== summary.columns.length)
    expect(broken).toEqual([])
  })

  it('空编号与重复编号数量与标签脚本一致', () => {
    const summary = buildImport(table)
    expect(summary.emptyCodes).toBe(362)
    expect(summary.duplicateGroups).toBe(6)
    expect(summary.validCodes).toBe(1254)
    const duplicates = summary.anomalies.filter(item => item.kind === 'duplicate_code')
    expect(duplicates.length).toBe(13)
  })

  it('第一行与最后一行行号按 Excel 习惯从 2 开始', () => {
    const summary = buildImport(table)
    expect(summary.assets[0].importRow).toBe(2)
    expect(summary.assets[summary.assets.length - 1].importRow).toBe(1617)
  })

  it('导入列模型与源文件表头一致，不会凭空补出二维码列', () => {
    const summary = buildImport(table)
    const expected = table.headers.filter((h, i, all) => h.length > 0 && all.indexOf(h) === i)
    expect(summary.columns).toEqual(expected)
    expect(summary.columns).toContain('财政编号')
    if (table.headers.indexOf('二维码') < 0) {
      expect(summary.columns).not.toContain('二维码')
    }
  })
})
