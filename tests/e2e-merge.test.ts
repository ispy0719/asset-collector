import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { parseCsv } from '../asset-collector/core/csv.uts'
import type { CsvTable } from '../asset-collector/core/types.uts'
import { buildImport } from '../asset-collector/core/importer.uts'
import type { ImportedAsset, ImportSummary } from '../asset-collector/core/importer.uts'
import { buildExportPackages } from '../asset-collector/core/export-package.uts'
import { buildUpdatedCsv } from '../asset-collector/core/csv-export.uts'
import type { PhotoFile } from '../asset-collector/core/export-package.uts'
import { nextPhotoName } from '../asset-collector/core/photos.uts'
import { commitEdits } from '../asset-collector/core/fields.uts'
import { addPhoto, createEmptyState, replaceAssetFields, setCollectorId, setColumns } from '../asset-collector/core/store.uts'
import type { AppState } from '../asset-collector/core/store.uts'

/**
 * 端到端演练：资产表 → App 导出包（App 自己的压缩与 CSV 代码）
 * → 电脑端 Python 合并脚本 → 最终清单。
 *
 * 这条链路是整个方案里唯一跨语言接缝，跑通它才说明“手机导出、电脑合并”能落地。
 *
 * 分两套：
 * 1. 合成基线 `tests/fixtures/assets-source.csv`（4 行，含空编号与一组重号）——入库文件，
 *    干净检出就能跑，断言按文件实际行数推算，写死数字只留给真实台账那套。
 * 2. 真实台账 `out/import/资产清单_导入.csv`——由 make_import_csv.py 产出，未生成时整组跳过，
 *    保留原来的 1616 行 / 1613 条漏采数字，防止真实数据回归。
 * 3. 22 列无二维码原始台账 `tests/fixtures/assets-source-22col.csv`——恒跑，
 *    钉住用户「原始文件必须支持上传」这个 bug，验证合并也按真实表头输出。
 */
const ROOT = resolve(__dirname, '..')
const MERGE = join(ROOT, 'tools', 'merge_offline.py')
const FIXTURE_CSV = join(ROOT, 'tests', 'fixtures', 'assets-source.csv')
const FIXTURE_22_CSV = join(ROOT, 'tests', 'fixtures', 'assets-source-22col.csv')
const REAL_CSV = join(ROOT, 'out', 'import', '资产清单_导入.csv')
const realAvailable = existsSync(REAL_CSV)

type Scenario = {
  table: CsvTable
  summary: ImportSummary
  sample: ImportedAsset[]
  photos: PhotoFile[]
  target: ImportedAsset
  outDir: string
  stdout: string
  finalRows: CsvTable
  byRow: Map<number, Record<string, string>>
  /** App 端「资产清单_更新.csv」的原文，用来钉住「导出表头 = 真实表头」。 */
  updatedCsv: string
}

const workDirs: string[] = []

afterAll(() => {
  for (const dir of workDirs) {
    rmSync(dir, { recursive: true, force: true })
  }
})

function runScenario(baselinePath: string): Scenario {
  const work = mkdtempSync(join(tmpdir(), 'e2e-merge-'))
  workDirs.push(work)

  const table = parseCsv(readFileSync(baselinePath, 'utf8'))
  const summary = buildImport(table)

  // 取前三个编号非空的资产做“已采集”样本
  const sample = summary.assets.filter(asset => asset.code.length > 0).slice(0, 3)
  if (sample.length === 0) {
    throw new Error('基线里没有可用的财政编号，端到端演练无从开始：' + baselinePath)
  }

  // 重号要按基线实际情况判断，重号资产的照片名会追加资产编号，否则同名会覆盖
  const codeCounts = new Map<string, number>()
  for (const asset of summary.assets) {
    if (asset.code.length > 0) {
      codeCounts.set(asset.code, (codeCounts.get(asset.code) ?? 0) + 1)
    }
  }
  const photos: PhotoFile[] = []
  for (const asset of sample) {
    const duplicateCode = (codeCounts.get(asset.code) ?? 0) > 1
    const fileName = nextPhotoName(
      asset.code,
      asset.fields['资产编号'],
      asset.importRow,
      photos.map(photo => photo.fileName),
      duplicateCode,
      '.jpg'
    )
    photos.push({ importRow: asset.importRow, fileName, bytes: new Uint8Array([0xff, 0xd8, photos.length + 1, 0xd9]) })
  }

  let state: AppState = createEmptyState()
  state.assets = summary.assets
  // 必须显式带上真实表头：漏掉这一步 state.columns 会停在 22 列默认值，
  // 23 列的用例实际上跑的是 22 列 state，导出退回写死也不会有测试发现。
  state = setColumns(state, summary.columns)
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
  const stdout = execFileSync('python', [MERGE, '--baseline', baselinePath, '--packages', zipPath, '--out', outDir], {
    cwd: ROOT,
    encoding: 'utf8'
  })

  const updatedCsv = buildUpdatedCsv(state)
  const finalRows = parseCsv(readFileSync(join(outDir, '资产清单_最终.csv'), 'utf8'))
  const byRow = new Map<number, Record<string, string>>()
  for (const row of finalRows.rows) {
    byRow.set(Number(row[0]), Object.fromEntries(finalRows.headers.map((h, i) => [h, row[i] ?? ''])))
  }

  return { table, summary, sample, photos, target, outDir, stdout, finalRows, byRow, updatedCsv }
}

/**
 * 两套基线共用同一组断言：期望值全部从基线文件推算，
 * 只有传入 pin 时才额外钉住具体数字（真实台账用）。
 */
function chainSuite(name: string, baselinePath: string, skip: boolean, pin?: { rows: number; missing: number }): void {
  describe.skipIf(skip)(name, () => {
    // 数据准备放 beforeAll：describe.skipIf 只标记用例跳过，回调体仍会在收集阶段执行，
    // 把 readFileSync 写在回调体顶层会让干净检出直接抛异常，而不是跳过。
    let s: Scenario

    beforeAll(() => {
      s = runScenario(baselinePath)
    })

    it('合并脚本能直接吃 App 导出的 ZIP', () => {
      expect(s.stdout).toContain(`合并完成：${s.table.rows.length} 行`)
      expect(s.stdout).toContain('冲突 0 条')
    })

    it('最终清单保持源表真实表头并追加采集字段', () => {
      expect(s.finalRows.headers.slice(0, s.table.headers.length + 1)).toEqual(['导入行号', ...s.table.headers])
      expect(s.finalRows.headers).toContain('照片文件名')
      expect(s.finalRows.headers).toContain('采集状态')
      expect(s.finalRows.headers).toContain('人员代号')
      expect(s.finalRows.rows.length).toBe(s.table.rows.length)
      if (pin) expect(s.finalRows.rows.length).toBe(pin.rows)
    })

    it('App 导出的「资产清单_更新.csv」表头就是源表真实表头', () => {
      const header = s.updatedCsv.replace(/^\uFEFF/, '').split('\r\n')[0].split(',')
      expect(header).toEqual([
        '导入行号',
        ...s.summary.columns,
        '照片文件名',
        '采集状态',
        '采集时间',
        '采集备注',
        '人员代号'
      ])
      // 源表没有「二维码」时绝不能凭空补列，否则回写原表会整行错位
      if (!s.table.headers.includes('二维码')) {
        expect(header).not.toContain('二维码')
      }
    })

    it('已采集行数与照片对得上', () => {
      const statusIndex = s.finalRows.headers.indexOf('采集状态')
      const collected = s.finalRows.rows.filter(row => row[statusIndex] === '已采集')
      expect(collected.length).toBe(s.sample.length)
      const photoFiles = readdirSync(join(s.outDir, '照片库', 'A'))
      expect(photoFiles.sort()).toEqual(s.photos.map(photo => photo.fileName).sort())
      // 重号资产的照片名必须互不相同，否则合并时会被覆盖成一张
      expect(new Set(s.photos.map(photo => photo.fileName)).size).toBe(s.photos.length)
    })

    it('现场修改的值合并回最终清单', () => {
      const row = s.byRow.get(s.target.importRow)
      expect(row?.['存放地点']).toBe('三楼库房')
      expect(row?.['采集状态']).toBe('已采集')
    })

    it('未采集的行全部进漏采清单', () => {
      const missing = parseCsv(readFileSync(join(s.outDir, '漏采清单.csv'), 'utf8'))
      expect(missing.rows.length).toBe(s.table.rows.length - s.sample.length)
      if (pin) expect(missing.rows.length).toBe(pin.missing)
    })

    it('基线行号与 App 的导入行号一致，没有整体错位', () => {
      expect(s.byRow.get(2)).toBeTruthy()
      expect(s.byRow.get(s.table.rows.length + 1)).toBeTruthy()
      // 第 2 行应当就是导入文件的第一条资产
      expect(s.byRow.get(2)?.['资产编号']).toBe(s.summary.assets[0].fields['资产编号'])
    })
  })
}

chainSuite('导出包到合并的端到端演练（合成基线 23 列）', FIXTURE_CSV, false)
chainSuite('导出包到合并的端到端演练（22 列无二维码原始台账）', FIXTURE_22_CSV, false)
chainSuite('导出包到合并的端到端演练（真实台账 1616 行）', REAL_CSV, !realAvailable, { rows: 1616, missing: 1613 })
