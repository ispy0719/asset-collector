import { describe, expect, it } from 'vitest'
import { nextPhotoName, photoExtension, sanitizeFilePart } from '../asset-collector/core/photos.uts'

describe('sanitizeFilePart', () => {
  it('removes windows-illegal characters', () => {
    expect(sanitizeFilePart('A/B:C*D?E"F<G>H|I')).toBe('ABCDEFGHI')
  })

  it('removes backslashes and control characters', () => {
    expect(sanitizeFilePart('A\\B\nC\tD')).toBe('ABCD')
  })

  it('keeps chinese characters, digits, dashes and underscores', () => {
    expect(sanitizeFilePart('资产-01_测试')).toBe('资产-01_测试')
  })

  it('falls back to asset when everything is stripped', () => {
    expect(sanitizeFilePart('///')).toBe('asset')
    expect(sanitizeFilePart('')).toBe('asset')
  })

  it('collapses surrounding spaces', () => {
    expect(sanitizeFilePart(' 310101 ')).toBe('310101')
  })
})

describe('photoExtension', () => {
  it('keeps the suffix the picker gave us', () => {
    expect(photoExtension('/tmp/a.jpg')).toBe('.jpg')
    expect(photoExtension('/tmp/a.PNG')).toBe('.png')
    expect(photoExtension('/tmp/a.webp')).toBe('.webp')
  })

  it('falls back to jpg when the temp file has no suffix', () => {
    // 鸿蒙的相机临时文件形如 1796739882846-0-ledger，没有后缀
    expect(photoExtension('/data/storage/el2/base/temp/1796739882846-0')).toBe('.jpg')
    expect(photoExtension('/tmp/a')).toBe('.jpg')
  })

  it('does not take the dot of a directory name as a suffix', () => {
    expect(photoExtension('/tmp/v1.2/photo')).toBe('.jpg')
  })

  it('drops unknown suffixes instead of writing a misleading one', () => {
    expect(photoExtension('/tmp/a.exe')).toBe('.jpg')
    expect(photoExtension('/tmp/a.heic')).toBe('.heic')
  })

  it('ignores a query string after the path', () => {
    expect(photoExtension('/tmp/a.png?x=1')).toBe('.png')
  })
})

describe('nextPhotoName', () => {
  it('starts at 01 for a unique code', () => {
    expect(nextPhotoName('3101010001', 'ZC-001', 2, [], false, '.jpg')).toBe('3101010001_01.jpg')
  })

  it('increments after an existing photo', () => {
    expect(
      nextPhotoName('3101010001', 'ZC-001', 2, ['3101010001_01.jpg'], false, '.jpg')
    ).toBe('3101010001_02.jpg')
  })

  it('never reuses a sequence that already exists', () => {
    expect(
      nextPhotoName(
        '3101010001',
        'ZC-001',
        2,
        ['3101010001_01.jpg', '3101010001_02.jpg', '3101010001_04.jpg'],
        false,
        '.jpg'
      )
    ).toBe('3101010001_05.jpg')
  })

  it('uses the asset code for a duplicate fiscal code', () => {
    expect(
      nextPhotoName('3101010009', 'ZC-003', 4, [], true, '.jpg')
    ).toBe('3101010009_ZC-003_01.jpg')
  })

  it('falls back to the import row for a duplicate without an asset code', () => {
    expect(nextPhotoName('3101010009', '', 81, [], true, '.jpg')).toBe('3101010009_r81_01.jpg')
  })

  it('keeps duplicate sequences independent per asset code', () => {
    expect(
      nextPhotoName('3101010009', 'ZC-004', 5, ['3101010009_ZC-003_01.jpg'], true, '.jpg')
    ).toBe('3101010009_ZC-004_01.jpg')
  })

  it('defaults the extension to .jpg', () => {
    expect(nextPhotoName('3101010001', 'ZC-001', 2, [], false, '')).toBe('3101010001_01.jpg')
  })

  it('sanitizes every file part', () => {
    expect(nextPhotoName('31/01', 'ZC:001', 2, [], true, '.jpg')).toBe('3101_ZC001_01.jpg')
  })
})
