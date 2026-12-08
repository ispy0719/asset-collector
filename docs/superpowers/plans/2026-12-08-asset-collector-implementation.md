# 财政资产采集器三端 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a three-platform offline asset collector that imports a 23-column CSV, scans fiscal asset QR codes, displays/edits asset fields, captures photos, exports a WeChat-forwardable ZIP, and merges multiple collectors' offline packages on a Windows PC.

**Architecture:** A uni-app x steam-mode project using Vue 3 composition API and JS/TS in `.uvue`/`.uts` files. Pure logic lives in focused `.uts` modules under `asset-collector/core/`; UI pages only bind to those modules. Photos and metadata stay in the app sandbox. Export produces one store-only ZIP shared through the system share sheet. A dependency-free Python script merges multiple packages by Excel original row number.

**Tech Stack:** uni-app x (HBuilderX 4.61+), Vue 3 composition API, JS/TS inside `.uts`, Vitest with a `.uts`-as-TS transform, Python 3 standard library (`csv`, `zipfile`, `unittest`).

**Spec:** `docs/superpowers/specs/2026-12-08-asset-inventory-harmony-app-design.md`

## Global Constraints

- Platforms: Android, iOS, HarmonyOS NEXT; HarmonyOS target API 14+.
- Offline only: no network, login, backend, or WeChat SDK.
- Import: CSV UTF-8 with BOM; 23 columns A–W; no direct `.xlsx` parsing.
- `导入行号` is the source Excel row number: header is row 1, data starts at row 2.
- QR content is the `财政编号` value, unchanged; trim only leading/trailing spaces.
- Read-only fields: `归属,资产分类代码,资产编号,卡片编号,财政编号,二维码,价值类型,原值（单价）,估值（单价）,入账日期,发票日期,使用年限（月）,数量,计量单位`.
- Editable fields: `资产名称,资产分类,使用状况,使用部门,管理部门,存放地点,规格型号,备注,待报`.
- A row is `已采集` only after at least one photo is saved.
- Same collector exports again: latest package wins. Different collectors: merge by `导入行号`.
- Same field, different final values: write conflict, never auto-overwrite.
- Photos: `{财政编号}_01.jpg`; duplicate fiscal code adds asset code or import row suffix.
- Export: one ZIP named `资产采集_{人员代号}_YYYYMMDD_HHMM.zip`; WeChat forwarding uses `uni.shareWithSystem({ type: 'file', filePaths: [...] })`.
- CSV outputs use UTF-8 BOM; multi-value photo cell uses `;`.
- No generated labels, no printing, no OCR, no system gallery writes.
- Windows build cannot produce iOS IPA without Apple credentials and macOS/cloud packaging.

## Review Focus

- CSV rows containing quoted commas, quoted newlines, CRLF, and UTF-8 BOM must still map exactly 23 fields without shifting rows.
- A duplicate `财政编号` must show all candidate rows and wait for a user choice; never pick the first row.
- Editing a field then reverting it must not create a conflict or a meaningless final change.
- Merging two collectors must distinguish “different fields edited” from “same field edited differently”, and must flag rows with no collection.
- WeChat sharing must receive one local ZIP path, survive a cancelled share without losing data, and split large exports instead of sending a folder.

---

## File Structure

```text
asset-collector/
  App.uvue
  main.uts
  pages.json
  manifest.json
  uni.scss
  core/
    version.uts
    types.uts
    csv.uts
    importer.uts
    store.uts
    matcher.uts
    fields.uts
    csv-export.uts
    photos.uts
    zip-store.uts
    export-package.uts
    view-models.uts
    platform.uts
  platform/
    uni-adapters.uts
  pages/
    index/index.uvue
    import/import.uvue
    scan/scan.uvue
    asset/asset.uvue
    records/records.uvue
    settings/settings.uvue
  components/
    AssetField.uvue
    CandidateCard.uvue
    SummaryBar.uvue
  static/
tools/
  merge_offline.py
tests/
  fixtures/
    assets-source.csv
    assets-quoted.csv
  version.test.ts
  routes.test.ts
  csv.test.ts
  importer.test.ts
  store.test.ts
  matcher.test.ts
  fields.test.ts
  csv-export.test.ts
  photos.test.ts
  zip-store.test.ts
  export-package.test.ts
  platform.test.ts
  view-models.test.ts
  records-view.test.ts
  merge_offline.test.py
package.json
vitest.config.ts
tsconfig.json
.gitignore
README.md
```

---

### Task 1: Repository, Test Harness, and `.uts` Loading

**Files:**
- Create: `package.json`, `vitest.config.ts`, `tsconfig.json`, `.gitignore`
- Create: `asset-collector/core/version.uts`
- Test: `tests/version.test.ts`

**Interfaces:**
- Consumes: nothing.
- Produces: `APP_VERSION: string`; Vitest can import `.uts` files as TypeScript.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest'
import { APP_VERSION } from '../asset-collector/core/version.uts'

describe('app version', () => {
  it('exposes a semantic version', () => {
    expect(APP_VERSION).toBe('0.1.0')
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm test -- tests/version.test.ts`
Expected: FAIL because `version.uts` or the test harness is missing.

- [ ] **Step 3: Create harness and version module**

`vitest.config.ts` must register `.uts` in `resolve.extensions` and transform `.uts` with `transformWithEsbuild(code, id, { loader: 'ts' })`. `package.json` scripts: `test` = `vitest run`, `test:py` = `python -m unittest discover -s tests -p "test_*.py"`, `test:all` = `npm test && npm run test:py`. `APP_VERSION` is `'0.1.0'`.

- [ ] **Step 4: Install and run test**

Run: `npm install` then `npm test -- tests/version.test.ts`
Expected: PASS.

- [ ] **Step 5: Initialize git and commit**

```bash
git init
git add package.json vitest.config.ts tsconfig.json .gitignore asset-collector/core/version.uts tests/version.test.ts
git commit -m "chore: scaffold uni-app x test harness"
```

---

### Task 2: App Shell, Routes, and Manifest Skeleton

**Files:**
- Create: `asset-collector/App.uvue`, `asset-collector/main.uts`, `asset-collector/pages.json`, `asset-collector/manifest.json`, `asset-collector/uni.scss`
- Create: `asset-collector/pages/index/index.uvue`, `pages/import/import.uvue`, `pages/scan/scan.uvue`, `pages/asset/asset.uvue`, `pages/records/records.uvue`, `pages/settings/settings.uvue`
- Test: `tests/routes.test.ts`

**Interfaces:**
- Consumes: `APP_VERSION`.
- Produces: six routes: `pages/index/index`, `pages/import/import`, `pages/scan/scan`, `pages/asset/asset`, `pages/records/records`, `pages/settings/settings`.

- [ ] **Step 1: Write the failing route test**

```ts
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'

it('declares all six app routes', () => {
  const pages = JSON.parse(readFileSync('asset-collector/pages.json', 'utf8'))
  expect(pages.pages.map((p: { path: string }) => p.path)).toEqual([
    'pages/index/index',
    'pages/import/import',
    'pages/scan/scan',
    'pages/asset/asset',
    'pages/records/records',
    'pages/settings/settings'
  ])
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm test -- tests/routes.test.ts`
Expected: FAIL because `pages.json` does not exist.

- [ ] **Step 3: Create the shell**

Create the six `.uvue` pages with a minimal `<template><view><text>...</text></view></template>` body. `main.uts` uses `createApp()` from Vue and mounts `App.uvue`. `manifest.json` sets name `财政资产采集`, version `0.1.0`, and camera/file/share permissions; exact platform keys follow the HBuilderX 4.61+ generated template.

- [ ] **Step 4: Run test to verify it passes**

Run: `npm test -- tests/routes.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector tests/routes.test.ts
git commit -m "feat: add uni-app x shell and routes"
```

---

### Task 3: RFC 4180 CSV Parser

**Files:**
- Create: `asset-collector/core/types.uts`, `asset-collector/core/csv.uts`
- Test: `tests/csv.test.ts`, `tests/fixtures/assets-quoted.csv`

**Interfaces:**
- Produces:

```ts
export type CsvTable = { headers: string[]; rows: string[][] }
export function stripBom(text: string): string
export function parseCsv(text: string): CsvTable
```

- [ ] **Step 1: Write the failing tests**

Assertions:
- BOM is removed from the first header.
- `a,"b,c",d` yields three cells.
- `"line1\nline2"` stays one cell with a newline.
- CRLF is accepted.
- Final blank line does not create a 23rd row.

```ts
expect(parseCsv('\uFEFFA,B\n1,2').headers).toEqual(['A', 'B'])
expect(parseCsv('A,B\n"x,y",2').rows[0]).toEqual(['x,y', '2'])
expect(parseCsv('A\n"x\ny"').rows[0][0]).toBe('x\ny')
expect(parseCsv('A\r\n1\r\n').rows).toHaveLength(1)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/csv.test.ts`
Expected: FAIL because `parseCsv` is not defined.

- [ ] **Step 3: Implement parser**

Implement a single-pass state machine with states `field`, `quoted`, `quoteInQuoted`, `afterQuote`. Preserve all characters except BOM, CR, and structural commas. Do not trim cell values.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/csv.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/types.uts asset-collector/core/csv.uts tests/csv.test.ts tests/fixtures/assets-quoted.csv
git commit -m "feat: add utf-8 csv parser"
```

---

### Task 4: 23-Column Importer and Anomaly Summary

**Files:**
- Create: `asset-collector/core/importer.uts`
- Test: `tests/importer.test.ts`, `tests/fixtures/assets-source.csv`

**Interfaces:**
- Consumes: `CsvTable`, `parseCsv`.
- Produces:

```ts
export const REQUIRED_COLUMNS: string[]
export type ImportAnomaly = { importRow: number; kind: 'empty_code' | 'duplicate_code'; code: string; assetCode: string; detail: string }
export type ImportedAsset = { importRow: number; fields: Record<string, string>; code: string }
export type ImportSummary = { totalRows: number; validCodes: number; emptyCodes: number; duplicateGroups: number; anomalies: ImportAnomaly[]; assets: ImportedAsset[] }
export function buildImport(table: CsvTable): ImportSummary
```

- [ ] **Step 1: Write the failing tests**

Use a fixture with 4 data rows: one valid, one empty `财政编号`, two sharing a duplicate code but different `资产编号`. Assert:
- `totalRows === 4`
- `validCodes === 3`
- `emptyCodes === 1`
- `duplicateGroups === 1`
- first data row has `importRow === 2`
- duplicate anomaly includes both import rows
- missing header throws an error containing `财政编号`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/importer.test.ts`
Expected: FAIL because `buildImport` is not defined.

- [ ] **Step 3: Implement importer**

Map by header name, not position. Preserve every field as a string. Calculate `importRow = 2 + rowIndex`. Treat whitespace-only codes as empty. Count duplicate groups, not duplicate occurrences. Keep all duplicate rows in `assets`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/importer.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/importer.uts tests/importer.test.ts tests/fixtures/assets-source.csv
git commit -m "feat: import 23-column asset csv"
```

---

### Task 5: Local State, Settings, and Archive

**Files:**
- Create: `asset-collector/core/store.uts`
- Test: `tests/store.test.ts`

**Interfaces:**
- Produces:

```ts
export type FieldChange = { importRow: number; field: string; before: string; after: string; changedAt: string; collectorId: string }
export type PhotoRef = { importRow: number; fileName: string; takenAt: string }
export type CollectionRecord = { importRow: number; status: '未采集' | '已采集'; photos: PhotoRef[]; collectedAt: string | null; remark: string }
export type Settings = { collectorId: string; photoQuality: 'normal' | 'high'; continuousScan: boolean }
export type AppState = { schemaVersion: number; assets: ImportedAsset[]; records: CollectionRecord[]; changes: FieldChange[]; settings: Settings; archivedAt: string | null }
export function createEmptyState(): AppState
export function setCollectorId(state: AppState, value: string): AppState
export function addChange(state: AppState, change: FieldChange): AppState
export function addPhoto(state: AppState, importRow: number, photo: PhotoRef): AppState
export function removeRecord(state: AppState, importRow: number): AppState
export function archiveActive(state: AppState, archivedAt: string): AppState
```

- [ ] **Step 1: Write the failing tests**

Assert collector ID accepts `A-01` and rejects `A 01`/empty; adding a photo changes status to `已采集`; adding a second photo keeps both; removing a record deletes photos but keeps existing changes; archive sets `archivedAt` and clears active assets.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/store.test.ts`
Expected: FAIL because store functions are missing.

- [ ] **Step 3: Implement pure state functions**

All functions return a new object and never mutate the input. Record status is derived from `photos.length > 0`. Archive keeps changes and records for history but clears `assets`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/store.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/store.uts tests/store.test.ts
git commit -m "feat: add local state model"
```

---

### Task 6: Fiscal Code Matching

**Files:**
- Create: `asset-collector/core/matcher.uts`
- Test: `tests/matcher.test.ts`

**Interfaces:**
- Consumes: `ImportedAsset`.
- Produces:

```ts
export type MatchResult = { kind: 'unique' | 'multiple' | 'none'; assets: ImportedAsset[]; code: string }
export function extractAssetCode(raw: string): string
export function matchByCode(assets: ImportedAsset[], rawCode: string): MatchResult
```

- [ ] **Step 1: Write the failing tests**

Assert `extractAssetCode(' 3101010001 ')` returns `3101010001`; case is preserved; empty string returns empty; one match is `unique`; two rows with the same code are `multiple` with both rows; unknown code is `none`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/matcher.test.ts`
Expected: FAIL because matcher is missing.

- [ ] **Step 3: Implement matcher**

Trim only leading/trailing spaces. Reject newline, control characters, path separators, and Windows-illegal filename characters by returning an empty code. Never fall back to the first duplicate.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/matcher.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/matcher.uts tests/matcher.test.ts
git commit -m "feat: match fiscal asset codes"
```

---

### Task 7: Field Rules and Change Commit

**Files:**
- Create: `asset-collector/core/fields.uts`
- Test: `tests/fields.test.ts`

**Interfaces:**
- Produces:

```ts
export const READ_ONLY_FIELDS: string[]
export const EDITABLE_FIELDS: string[]
export type PendingEdit = { field: string; before: string; after: string }
export type CommitResult = { fields: Record<string, string>; changes: FieldChange[] }
export function commitEdits(fields: Record<string, string>, edits: PendingEdit[], importRow: number, collectorId: string, at: string): CommitResult
export function isConflict(before: string, values: string[]): boolean
```

- [ ] **Step 1: Write the failing tests**

Assert read-only and editable lists match the spec exactly; an unchanged edit creates no change; two changed fields create two changes with correct before/after; a read-only field throws; `isConflict('A', ['A', 'B'])` is true and `isConflict('A', ['A', 'A'])` is false.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/fields.test.ts`
Expected: FAIL because field rules are missing.

- [ ] **Step 3: Implement rules**

Commit only fields whose value actually changed. Apply all changes to a copy of `fields`. Throw on read-only field names. Allow empty strings for editable fields.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/fields.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/fields.uts tests/fields.test.ts
git commit -m "feat: enforce editable fields and change records"
```

---

### Task 8: CSV Export Builders

**Files:**
- Create: `asset-collector/core/csv-export.uts`
- Test: `tests/csv-export.test.ts`

**Interfaces:**
- Consumes: `AppState`, `ImportedAsset`, `CollectionRecord`, `FieldChange`.
- Produces:

```ts
export function buildUpdatedCsv(state: AppState): string
export function buildChangesCsv(state: AppState): string
export function buildRelationsCsv(state: AppState): string
export function buildAnomaliesCsv(summary: ImportSummary): string
export function buildOutsideCsv(outside: { code: string; photoNames: string[]; takenAt: string; collectorId: string }[]): string
```

- [ ] **Step 1: Write the failing tests**

Assert each CSV starts with `\uFEFF`; updated header is `导入行号,` plus the 23 original headers, then `照片文件名,采集状态,采集时间,采集备注,人员代号`; multiple photos join with `;`; a remark containing a comma or newline is quoted; changes CSV contains `人员代号`; relations CSV contains `导入行号`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/csv-export.test.ts`
Expected: FAIL because export builders are missing.

- [ ] **Step 3: Implement RFC 4180 writer**

Quote a cell when it contains comma, quote, CR, or LF; escape quotes by doubling. Use `\r\n`. Build `照片文件名` from record photos in saved order. Include every asset row, including `未采集`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/csv-export.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/csv-export.uts tests/csv-export.test.ts
git commit -m "feat: build export csv files"
```

---

### Task 9: Photo Naming and Sequence

**Files:**
- Create: `asset-collector/core/photos.uts`
- Test: `tests/photos.test.ts`

**Interfaces:**
- Produces:

```ts
export function sanitizeFilePart(value: string): string
export function nextPhotoName(code: string, assetCode: string, importRow: number, existing: string[], duplicateCode: boolean, ext: string): string
```

- [ ] **Step 1: Write the failing tests**

Assert `sanitizeFilePart('A/B:C*D?E"F<G>H|I')` removes illegal characters; unique code produces `3101010001_01.jpg` then `_02.jpg`; duplicate code uses asset code when present, otherwise `r81`; extension defaults to `.jpg`; existing sequence is never reused.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/photos.test.ts`
Expected: FAIL because photo naming is missing.

- [ ] **Step 3: Implement naming**

Strip `\ / : * ? " < > |` and control characters, collapse empty results to `asset`, and append the next zero-padded two-digit sequence.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/photos.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/photos.uts tests/photos.test.ts
git commit -m "feat: generate safe photo names"
```

---

### Task 10: Store-Only ZIP Writer

**Files:**
- Create: `asset-collector/core/zip-store.uts`
- Test: `tests/zip-store.test.ts`

**Interfaces:**
- Produces:

```ts
export type ZipEntry = { name: string; data: Uint8Array }
export function crc32(data: Uint8Array): number
export function createStoreZip(entries: ZipEntry[]): Uint8Array
```

- [ ] **Step 1: Write the failing tests**

Assert CRC32 of `123456789` is `0xCBF43926`; a ZIP with `photos/a.jpg` and `对应关系.csv` can be opened by Python `zipfile`; stored bytes match input; duplicate entry names throw.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/zip-store.test.ts`
Expected: FAIL because ZIP writer is missing.

- [ ] **Step 3: Implement ZIP store format**

Write local file headers, central directory, and end-of-central-directory with method `0` (store). No compression is required because JPEG and CSV are already compact enough for this task.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/zip-store.test.ts`
Expected: PASS; Python `zipfile.ZipFile(...).testzip()` returns `None`.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/zip-store.uts tests/zip-store.test.ts
git commit -m "feat: add dependency-free zip writer"
```

---

### Task 11: Export Package Builder

**Files:**
- Create: `asset-collector/core/export-package.uts`
- Test: `tests/export-package.test.ts`

**Interfaces:**
- Consumes: CSV builders, `ZipEntry`, `createStoreZip`, `nextPhotoName`.
- Produces:

```ts
export type PhotoFile = { importRow: number; fileName: string; bytes: Uint8Array }
export type ExportPackage = { folderName: string; zipName: string; entries: ZipEntry[]; zipBytes: Uint8Array }
export function buildExportPackages(state: AppState, photos: PhotoFile[], now: string, maxRecords?: number): ExportPackage[]
```

- [ ] **Step 0: Decide split behavior**

`maxRecords` defaults to `500`. If the number of collected rows plus outside rows is within the limit, return one package. Otherwise split by collected import rows in ascending order; each package contains its own five CSVs and only the photos for its rows. `资产清单_更新.csv` in each package contains only that batch's rows.



- [ ] **Step 1: Write the failing tests**

Assert folder name is `export_A_20261208_1200`; zip name is `资产采集_A_20261208_1200.zip`; entries include five CSVs and `photos/...`; no duplicate names; a state with zero photos still exports all five CSVs. With 501 collected rows and `maxRecords = 500`, assert two packages are returned, the first has 500 rows, the second has 1, and each package contains only its own photos.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/export-package.test.ts`
Expected: FAIL because builder is missing.

- [ ] **Step 3: Implement package builder**

Use the collector ID and timestamp supplied by the caller. Put photos under `photos/`. Encode CSV strings as UTF-8 bytes. Reject collector IDs that are empty or contain path separators. When splitting, append `_p01`, `_p02` to folder and ZIP names so WeChat keeps every part distinct.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/export-package.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/export-package.uts tests/export-package.test.ts
git commit -m "feat: assemble offline export package"
```

---

### Task 12: Platform Adapters and WeChat Share

**Files:**
- Create: `asset-collector/core/platform.uts`, `asset-collector/platform/uni-adapters.uts`
- Test: `tests/platform.test.ts`

**Interfaces:**
- Produces:

```ts
export interface FileGateway { write(path: string, data: Uint8Array): Promise<void>; read(path: string): Promise<Uint8Array>; exists(path: string): Promise<boolean>; remove(path: string): Promise<void> }
export interface ShareGateway { shareFile(path: string, title: string): Promise<void> }
export interface CameraGateway { takePhoto(): Promise<string> }
export async function exportAndShare(pkgs: ExportPackage[], files: FileGateway, share: ShareGateway, baseDir: string): Promise<string[]>
```

- [ ] **Step 1: Write the failing tests**

Use fake gateways. Assert `exportAndShare` writes each ZIP once, calls `shareFile` for each ZIP path in order, returns all paths, and propagates a cancelled share as a recoverable error while leaving already-written ZIPs on disk.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/platform.test.ts`
Expected: FAIL because adapters are missing.

- [ ] **Step 3: Implement adapters**

`uni-adapters.uts` wraps `uni.getFileSystemManager()` and `uni.shareWithSystem({ type: 'file', filePaths: [path], summary: title })`. Do not call `uni.share` or any WeChat SDK. Build paths under `uni.env.USER_DATA_PATH`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/platform.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/platform.uts asset-collector/platform/uni-adapters.uts tests/platform.test.ts
git commit -m "feat: add file and share adapters"
```

---

### Task 13: View Models and Import/Scan/Asset Pages

**Files:**
- Create: `asset-collector/core/view-models.uts`, `asset-collector/components/AssetField.uvue`, `CandidateCard.uvue`, `SummaryBar.uvue`
- Modify: `pages/index/index.uvue`, `pages/import/import.uvue`, `pages/scan/scan.uvue`, `pages/asset/asset.uvue`
- Test: `tests/view-models.test.ts`

**Interfaces:**
- Produces:

```ts
export type HomeSummary = { collectorId: string; imported: boolean; validCodes: number; emptyCodes: number; duplicateGroups: number; todayCollected: number; photoCount: number }
export function buildHomeSummary(state: AppState, today: string): HomeSummary
export function buildCandidateRows(result: MatchResult): { importRow: number; assetCode: string; cardCode: string; name: string; department: string; location: string; model: string }[]
export function buildRecordRows(state: AppState): { importRow: number; code: string; assetCode: string; photoCount: number; changeCount: number; collectedAt: string | null }[]
```

- [ ] **Step 1: Write the failing tests**

Assert home counts ignore archived assets; candidate rows show all duplicate rows; record rows sort by newest `collectedAt` first and include rows with changes but no photo as `未采集`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/view-models.test.ts`
Expected: FAIL because view models are missing.

- [ ] **Step 3: Implement view models and pages**

Import page: `uni.chooseFile`, read text, `parseCsv`, `buildImport`, show summary, confirm. Scan page: `uni.scanCode({ onlyFromCamera: true, scanType: ['qrCode'] })`, call `matchByCode`, navigate to asset page or candidate list. Asset page: render 23 fields, editable fields, commit on blur, take photo, save. All text inside `<text>`; use flex layout.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/view-models.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/view-models.uts asset-collector/components asset-collector/pages tests/view-models.test.ts
git commit -m "feat: add import scan and asset pages"
```

---

### Task 14: Home, Records, Settings, and Export Button

**Files:**
- Modify: `pages/index/index.uvue`, `pages/records/records.uvue`, `pages/settings/settings.uvue`
- Create: `asset-collector/core/records-view.uts`
- Test: `tests/records-view.test.ts`

**Interfaces:**
- Produces:

```ts
export function filterRecords(rows: ReturnType<typeof buildRecordRows>, filter: 'all' | 'collected' | 'missing' | 'changed'): ReturnType<typeof buildRecordRows>
export function validateCollectorId(value: string): string | null
```

- [ ] **Step 1: Write the failing tests**

Assert filters: `collected` keeps only rows with photos; `missing` keeps `photoCount === 0`; `changed` keeps `changeCount > 0`; collector ID validator rejects empty, spaces, slash, and values longer than 20.

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- tests/records-view.test.ts`
Expected: FAIL because filters are missing.

- [ ] **Step 3: Implement pages**

Home shows collector ID, counts, and buttons. Records shows filter tabs and rows; delete asks for second confirmation. Settings edits collector ID, photo quality, continuous scan. Export button calls `buildExportPackages`, then `exportAndShare`; on share cancellation show toast and keep already-written ZIPs.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test -- tests/records-view.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add asset-collector/core/records-view.uts asset-collector/pages tests/records-view.test.ts
git commit -m "feat: add records settings and export ui"
```

---

### Task 15: Desktop Merge Script

**Files:**
- Create: `tools/merge_offline.py`
- Test: `tests/merge_offline.test.py`

**Interfaces:**
- CLI: `python tools/merge_offline.py --baseline baseline.csv --packages <dir1> <dir2> ... --out merge_out`
- Outputs: `资产清单_最终.csv`, `冲突清单.csv`, `漏采清单.csv`, `清单外资产_汇总.csv`, `照片库/`, `合并报告.txt`.

- [ ] **Step 1: Write the failing tests**

Use `unittest` and temporary directories. Cases:
- A edits `存放地点`, B edits `使用部门` → both merged.
- A and B set `存放地点` differently → one conflict row.
- A and B set the same value → no conflict.
- B has no record for a baseline row → `漏采清单.csv` contains it.
- A declares `清单外资产` → summary contains it.
- Same collector has two packages → latest wins.
- Photos from both collectors are copied under separate `照片库/A` and `照片库/B` folders without overwrite.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m unittest tests/merge_offline.test.py -v`
Expected: FAIL because script is missing.

- [ ] **Step 3: Implement merge script**

Use only `argparse`, `csv`, `pathlib`, `zipfile`, `shutil`, `datetime`. Index baseline by `导入行号`. Read each package's `资产清单_更新.csv` and `变更记录.csv`. Keep latest package per collector by mtime. Merge different fields; collect same-field different final values into conflicts. Mark baseline rows with no `已采集` record as missing. Copy photos into `照片库/{collector}/`. Write CSV with `utf-8-sig`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m unittest tests/merge_offline.test.py -v`
Expected: PASS; all outputs exist and conflict/ missing counts match fixture.

- [ ] **Step 5: Commit**

```bash
git add tools/merge_offline.py tests/merge_offline.test.py
git commit -m "feat: merge offline collector packages"
```

---

### Task 16: Build Verification and Operator Docs

**Files:**
- Modify: `README.md`
- Create: `docs/使用说明.md`, `docs/CSV模板说明.md`
- Test: manual checklist in `docs/使用说明.md`

**Interfaces:**
- Consumes: all previous tasks.
- Produces: operator instructions for Excel-to-CSV, collector ID, WeChat transfer, merge, and three-platform build.

- [ ] **Step 1: Write the operator checklist**

Checklist must include: Excel “另存为 CSV UTF-8”; do not rename headers; set unique collector ID; scan, edit, photo; export to WeChat file transfer assistant; download ZIP on PC; run merge script; inspect conflict/missing reports.

- [ ] **Step 2: Run all automated tests**

Run: `npm run test:all`
Expected: Vitest and Python unittest both PASS.

- [ ] **Step 3: Verify the merge script against the real baseline**

Run: `python tools/merge_offline.py --baseline baseline.csv --packages tests/fixtures/packages --out tests/fixtures/merge_out`
Expected: five CSVs plus `照片库/` and `合并报告.txt`; updated CSV row count equals the baseline data rows; no header shift.

- [ ] **Step 4: Record build blockers**

If HBuilderX/DevEco Studio/Android SDK are unavailable, record exact missing tool and command in `README.md`. Do not claim APK/HAP/IPA success without a build artifact.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/使用说明.md docs/CSV模板说明.md
git commit -m "docs: add operator and build instructions"
```

---

## Self-Review

- Spec coverage: import, 23-column display, editable fields, duplicate selection, photo naming, five CSV exports, multi-person merge, WeChat ZIP transfer, conflict/missing handling, and build limits each map to a task.
- Type consistency: `ImportedAsset.importRow`, `CollectionRecord.importRow`, `FieldChange.importRow`, and `PhotoRef.importRow` are the same key used by matcher, exporters, and merge script.
- Uncovered failure modes are pinned: CSV quoting in Task 3, duplicate selection in Task 6, edit revert in Task 7, merge conflict/missing in Task 15, WeChat retry in Task 12.
- UI builds remain blocked until HBuilderX and platform SDKs are installed; Task 16 requires recording that blocker rather than claiming success.
