import { spawnSync } from 'node:child_process'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { buildExportPackages } from '../asset-collector/core/export-package.uts'
import type { PhotoFile } from '../asset-collector/core/export-package.uts'
import type { AppState } from '../asset-collector/core/store.uts'
import { CANONICAL_COLUMNS } from '../asset-collector/core/importer.uts'

const NOW = '20261208_1200'

const utf8 = (text: string): Uint8Array => new TextEncoder().encode(text)

function stateWith(rows: number, photos = rows): AppState {
  const assets = []
  const records = []
  for (let i = 0; i < rows; i++) {
    const importRow = 2 + i
    const code = (3101010000 + i).toString()
    assets.push({
      importRow,
      code,
      fields: { 财政编号: code, 资产编号: 'ZC-' + importRow.toString(), 存放地点: '三楼' }
    })
    if (i < photos) {
      records.push({
        importRow,
        status: '已采集' as const,
        photos: [{ importRow, fileName: code + '_01.jpg', takenAt: '2026-12-08T10:00:00+08:00' }],
        collectedAt: '2026-12-08T10:00:00+08:00',
        remark: ''
      })
    }
  }
  return {
    schemaVersion: 1,
    assets,
    records,
    changes: [],
    settings: { collectorId: 'A', photoQuality: 'normal', continuousScan: false },
    archivedAt: null,
    columns: CANONICAL_COLUMNS
  }
}

function photosFor(state: AppState): PhotoFile[] {
  return state.records.map(record => ({
    importRow: record.importRow,
    fileName: record.photos[0].fileName,
    bytes: utf8('jpeg-' + record.importRow.toString())
  }))
}

const CSV_NAMES = [
  '资产清单_更新.csv',
  '变更记录.csv',
  '对应关系.csv',
  '异常清单.csv',
  '清单外资产.csv'
]

describe('buildExportPackages', () => {
  it('names the folder and zip from the collector and timestamp', () => {
    const state = stateWith(2)
    const [pkg] = buildExportPackages(state, photosFor(state), NOW)
    expect(pkg.folderName).toBe('export_A_20261208_1200')
    expect(pkg.zipName).toBe('资产采集_A_20261208_1200.zip')
  })

  it('includes the five csv files and the photos', () => {
    const state = stateWith(2)
    const [pkg] = buildExportPackages(state, photosFor(state), NOW)
    const names = pkg.entries.map(e => e.name)
    for (const csv of CSV_NAMES) {
      expect(names).toContain(csv)
    }
    expect(names).toContain('photos/3101010000_01.jpg')
    expect(names).toContain('photos/3101010001_01.jpg')
  })

  it('never emits duplicate entry names', () => {
    const state = stateWith(3)
    const [pkg] = buildExportPackages(state, photosFor(state), NOW)
    const names = pkg.entries.map(e => e.name)
    expect(new Set(names).size).toBe(names.length)
  })

  it('still exports all five csv files when nothing is collected', () => {
    const state = stateWith(3, 0)
    const [pkg] = buildExportPackages(state, [], NOW)
    for (const csv of CSV_NAMES) {
      expect(pkg.entries.map(e => e.name)).toContain(csv)
    }
    expect(pkg.entries.some(e => e.name.startsWith('photos/'))).toBe(false)
  })

  it('builds a zip that python can open', () => {
    const state = stateWith(2)
    const [pkg] = buildExportPackages(state, photosFor(state), NOW)
    mkdirSync('tests/.tmp', { recursive: true })
    const path = 'tests/.tmp/package.zip'
    writeFileSync(path, Buffer.from(pkg.zipBytes))
    const result = spawnSync(
      'python',
      ['-c', 'import sys,zipfile;z=zipfile.ZipFile(sys.argv[1]);print(z.testzip(), len(z.namelist()))', path],
      { encoding: 'utf8' }
    )
    rmSync(path, { force: true })
    expect(result.stdout.trim()).toBe('None 7')
  })

  it('keeps one package while the collected count is within the limit', () => {
    const state = stateWith(500)
    const pkgs = buildExportPackages(state, photosFor(state), NOW, 500)
    expect(pkgs).toHaveLength(1)
  })

  it('splits into batches once the limit is exceeded', () => {
    const state = stateWith(501)
    const pkgs = buildExportPackages(state, photosFor(state), NOW, 500)
    expect(pkgs).toHaveLength(2)
    expect(pkgs[0].folderName).toBe('export_A_20261208_1200_p01')
    expect(pkgs[1].folderName).toBe('export_A_20261208_1200_p02')
    expect(pkgs[0].zipName).toBe('资产采集_A_20261208_1200_p01.zip')
  })

  it('puts only its own rows and photos into each split package', () => {
    const state = stateWith(501)
    const pkgs = buildExportPackages(state, photosFor(state), NOW, 500)
    const countRows = (csv: Uint8Array): number =>
      new TextDecoder().decode(csv).replace(/^\uFEFF/, '').split('\r\n').filter(l => l.length > 0).length - 1

    const firstCsv = pkgs[0].entries.find(e => e.name === '资产清单_更新.csv')
    const secondCsv = pkgs[1].entries.find(e => e.name === '资产清单_更新.csv')
    expect(countRows(firstCsv!.data)).toBe(500)
    expect(countRows(secondCsv!.data)).toBe(1)

    expect(pkgs[0].entries.filter(e => e.name.startsWith('photos/'))).toHaveLength(500)
    expect(pkgs[1].entries.filter(e => e.name.startsWith('photos/'))).toHaveLength(1)
  })

  it('rejects an empty collector id', () => {
    const state = stateWith(1)
    state.settings.collectorId = ''
    expect(() => buildExportPackages(state, [], NOW)).toThrowError(/人员代号/)
  })

  it('rejects a collector id with a path separator', () => {
    const state = stateWith(1)
    state.settings.collectorId = 'A/B'
    expect(() => buildExportPackages(state, [], NOW)).toThrowError(/人员代号/)
  })

  it('drops characters the filename cannot hold from the timestamp', () => {
    const state = stateWith(1)
    const [pkg] = buildExportPackages(state, [], '2026-12-08 12:00')
    expect(pkg.folderName).toBe('export_A_202612081200')
  })
})
