import { spawnSync } from 'node:child_process'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { createStoreZip, crc32, utf8Decode, utf8Encode } from '../asset-collector/core/zip-store.uts'
import type { ZipEntry } from '../asset-collector/core/zip-store.uts'

const utf8 = (text: string): Uint8Array => new TextEncoder().encode(text)
const TMP = 'tests/.tmp'

function readZipWithPython(path: string): { ok: boolean; names: string[]; sizes: Record<string, number>; error: string } {
  const script = [
    'import json, zipfile, sys',
    'try:',
    '    z = zipfile.ZipFile(sys.argv[1])',
    '    bad = z.testzip()',
    '    names = z.namelist()',
    '    sizes = {n: len(z.read(n)) for n in names}',
    '    print(json.dumps({"ok": bad is None, "names": names, "sizes": sizes, "error": ""}))',
    'except Exception as e:',
    '    print(json.dumps({"ok": False, "names": [], "sizes": {}, "error": str(e)}))'
  ].join('\n')
  const result = spawnSync('python', ['-c', script, path], { encoding: 'utf8' })
  return JSON.parse(result.stdout.trim())
}

describe('crc32', () => {  it('matches the standard check value', () => {
    expect(crc32(utf8('123456789')) >>> 0).toBe(0xcbf43926)
  })

  it('returns 0 for empty input', () => {
    expect(crc32(new Uint8Array(0))).toBe(0)
  })
})

describe('createStoreZip', () => {
  it('writes local headers, central directory and EOCD', () => {
    const entries: ZipEntry[] = [
      { name: 'photos/a.jpg', data: utf8('jpeg-bytes') },
      { name: '对应关系.csv', data: utf8('财政编号\n3101010001\n') }
    ]
    const zip = createStoreZip(entries)
    const view = new DataView(zip.buffer, zip.byteOffset, zip.byteLength)
    expect(view.getUint32(0, true)).toBe(0x04034b50)
    expect(view.getUint32(zip.length - 22, true)).toBe(0x06054b50)
    const total = view.getUint16(zip.length - 22 + 10, true)
    expect(total).toBe(2)
  })

  it('is readable by python zipfile with correct entry contents', () => {
    mkdirSync(TMP, { recursive: true })
    const path = TMP + '/store.zip'
    const entries: ZipEntry[] = [
      { name: 'photos/a.jpg', data: utf8('jpeg-bytes') },
      { name: '对应关系.csv', data: utf8('财政编号\n3101010001\n') }
    ]
    writeFileSync(path, Buffer.from(createStoreZip(entries)))
    const parsed = readZipWithPython(path)
    rmSync(path, { force: true })

    expect(parsed.error).toBe('')
    expect(parsed.ok).toBe(true)
    expect(parsed.names).toEqual(['photos/a.jpg', '对应关系.csv'])
    expect(parsed.sizes['photos/a.jpg']).toBe(10)
    expect(parsed.sizes['对应关系.csv']).toBe(
      utf8('财政编号\n3101010001\n').length
    )
  })

  it('keeps binary bytes identical', () => {
    mkdirSync(TMP, { recursive: true })
    const path = TMP + '/binary.zip'
    const data = new Uint8Array([0, 1, 2, 255, 254, 13, 10, 34])
    writeFileSync(path, Buffer.from(createStoreZip([{ name: 'raw.bin', data } as ZipEntry])))
    const result = spawnSync(
      'python',
      ['-c', 'import sys,zipfile;print(list(zipfile.ZipFile(sys.argv[1]).read("raw.bin")))', path],
      { encoding: 'utf8' }
    )
    rmSync(path, { force: true })
    expect(result.stdout.trim()).toBe('[0, 1, 2, 255, 254, 13, 10, 34]')
  })

  it('rejects duplicate entry names', () => {
    expect(() =>
      createStoreZip([
        { name: 'a.csv', data: utf8('x') },
        { name: 'a.csv', data: utf8('y') }
      ])
    ).toThrowError(/a\.csv/)
  })

  it('rejects empty entry names', () => {
    expect(() => createStoreZip([{ name: '', data: utf8('x') }])).toThrowError()
  })

  it('handles an empty archive', () => {
    const zip = createStoreZip([])
    expect(zip.length).toBe(22)
  })
})

describe('utf8 codec', () => {
  it('round-trips chinese, ascii and emoji', () => {
    const text = '财政编号,3101010001,ü,测'
    expect(utf8Decode(utf8Encode(text))).toBe(text)
  })

  it('strips the bom that excel writes in front of csv files', () => {
    // TextDecoder 默认丢弃 BOM，这对导入是好事：留着的话第一个表头会变成
    // 「\uFEFF归属」，列名匹配就全错。旧的手写解码器会保留 BOM，已随实现换掉。
    expect(utf8Decode(new Uint8Array([0xef, 0xbb, 0xbf, 65]))).toBe('A')
  })

  it('matches the platform decoder', () => {
    const text = '资产清单_更新.csv\n第二行'
    expect(utf8Decode(utf8Encode(text))).toBe(new TextDecoder().decode(utf8Encode(text)))
  })
})
