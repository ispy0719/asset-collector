import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { parseCsv } from '../asset-collector/core/csv.uts'
import { buildImport } from '../asset-collector/core/importer.uts'
import { buildExportPackages } from '../asset-collector/core/export-package.uts'
import type { PhotoFile } from '../asset-collector/core/export-package.uts'
import { nextPhotoName } from '../asset-collector/core/photos.uts'
import { commitEdits } from '../asset-collector/core/fields.uts'
import { addPhoto, createEmptyState, replaceAssetFields, setCollectorId } from '../asset-collector/core/store.uts'
import type { AppState } from '../asset-collector/core/store.uts'

/**
 * 端到端演练：真实资产表 → App 导出包（App 自己的压缩与 CSV 代码）
 * → 电脑端 Python 合并脚本 → 最终清单。
 *
 * 这条链路是整个方案里唯一跨语言接缝，跑通它才说明“手机导出、电脑合并”能落地。
 * 真实导入文件不存在时整组跳过。
 */
const ROOT = resolve(__dirname, '..')
const IMPORT_CSV = join(ROOT, 'out', 'import', '资产清单_导入.csv')
const MERGE = join(ROOT, 'tools', 'merge_offline.py')
const available = existsSync(IMPORT_CSV) && existsSync(MERGE)

const work = available ? mkdtempSync(join(tmpdir(), 'e2e-merge-')) : ''

afterAll(() => {
  if (work) rmSync(work, { recursive: true, force: true })
})

describe.skipIf(!available)('导出包到合并的端到端演练', () => {
  const table = parseCsv(readFileSync(IMPORT_CSV, 'utf8'))
  const summary = buildImport(table)

  // 取前三个编号非空的资产做“已采集”样本
  const sample = summary.assets.filter(asset => asset.code.length > 0).slice(0, 3)
  const photos: PhotoFile[] = sample.map((asset, index) => {
    const fileName = nextPhotoName(asset.code, asset.fields['资产编号'], asset.importRow, [], false, '.jpg')
    return { importRow: asset.importRow, fileName, bytes: new Uint8Array([0xff, 0xd8, index + 1, 0xd9]) }
  })

  let state: AppState = createEmptyState()
  state.assets = summary.assets
  state = setCollectorId(state, 'A')
  for (let i = 0; i < sample.length; i++) {
    state = addPhoto(state, sample[i].importRow, {
      importRow: sample[i].importRow,
      fileName: photos[i].fileName,
      takenAt: '2026-12-08 13:30:0' + i.toString()
    })
  }
  // 照资产页的真实调用链：commitEdits 生成完整字段集 + 变更记录，再 replaceAssetFields 落盘
  const target = sample[0]
  const edit = commitEdits(
    target.fields,
    [{ field: '存放地点', before: target.fields['存放地点'], after: '三楼库房' }],
    target.importRow,
    'A',
    '2026-12-08 13:31:00'
  )
  expect(edit.changes.length).toBe(1)
  state = replaceAssetFields(state, target.importRow, edit.fields, edit.changes)

  const packages = buildExportPackages(state, photos, '2026-12-08 13:30:00')
  const zipPath = join(work, packages[0].zipName)
  writeFileSync(zipPath, packages[0].zipBytes)

  const outDir = join(work, 'merge')
  const stdout = execFileSync('python', [MERGE, '--baseline', IMPORT_CSV, '--packages', zipPath, '--out', outDir], {
    cwd: ROOT,
    encoding: 'utf8'
  })

  const finalRows = parseCsv(readFileSync(join(outDir, '资产清单_最终.csv'), 'utf8'))
  const byRow = new Map<number, Record<string, string>>()
  for (const row of finalRows.rows) {
    byRow.set(Number(row[0]), Object.fromEntries(finalRows.headers.map((h, i) => [h, row[i] ?? ''])))
  }

  it('合并脚本能直接吃 App 导出的 ZIP', () => {
    expect(stdout).toContain('合并完成：1616 行')
    expect(stdout).toContain('冲突 0 条')
  })

  it('最终清单保持 23 列资产字段并追加采集字段', () => {
    expect(finalRows.headers.slice(0, 24)).toEqual(['导入行号', ...table.headers])
    expect(finalRows.headers).toContain('照片文件名')
    expect(finalRows.headers).toContain('采集状态')
    expect(finalRows.headers).toContain('人员代号')
    expect(finalRows.rows.length).toBe(1616)
  })

  it('已采集行数与照片对得上', () => {
    const collected = finalRows.rows.filter(row => row[finalRows.headers.indexOf('采集状态')] === '已采集')
    expect(collected.length).toBe(3)
    const photoFiles = readdirSync(join(outDir, '照片库', 'A'))
    expect(photoFiles.sort()).toEqual(photos.map(photo => photo.fileName).sort())
  })

  it('现场修改的值合并回最终清单', () => {
    const row = byRow.get(target.importRow)
    expect(row?.['存放地点']).toBe('三楼库房')
    expect(row?.['采集状态']).toBe('已采集')
  })

  it('未采集的行全部进漏采清单', () => {
    const missing = parseCsv(readFileSync(join(outDir, '漏采清单.csv'), 'utf8'))
    expect(missing.rows.length).toBe(1613)
  })

  it('基线行号与 App 的导入行号一致，没有整体错位', () => {
    expect(byRow.get(2)).toBeTruthy()
    expect(byRow.get(1617)).toBeTruthy()
    // 第 2 行应当就是导入文件的第一条资产
    expect(byRow.get(2)?.['资产编号']).toBe(summary.assets[0].fields['资产编号'])
  })
})
