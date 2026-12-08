import { describe, expect, it } from 'vitest'
import { savePickedPhotos } from '../asset-collector/core/photo-save.uts'
import type { FileGateway } from '../asset-collector/core/platform.uts'

/**
 * 只实现 photo-save 用到的方法，其余按接口补空实现。
 * 这里模拟的是「磁盘上已经有文件」这个关键条件，撞名逻辑全靠它验证。
 */
function fakeDisk(initial?: string[]): FileGateway & {
  blobs: Map<string, Uint8Array>
  removed: string[]
  mkdirCalls: number
} {
  const blobs = new Map<string, Uint8Array>()
  const removed: string[] = []
  const disk = {
    blobs,
    removed,
    mkdirCalls: 0,
    async write(path: string, data: Uint8Array): Promise<void> {
      blobs.set(path, data)
    },
    async read(path: string): Promise<Uint8Array> {
      const data = blobs.get(path)
      if (data === undefined) {
        throw new Error('文件不存在：' + path)
      }
      return data
    },
    async exists(path: string): Promise<boolean> {
      return blobs.has(path)
    },
    async remove(path: string): Promise<void> {
      removed.push(path)
      blobs.delete(path)
    },
    async mkdir(_path: string): Promise<void> {
      disk.mkdirCalls += 1
    },
    async copy(from: string, to: string): Promise<void> {
      const data = blobs.get(from)
      if (data === undefined) {
        throw new Error('copy:fail 源文件不存在')
      }
      blobs.set(to, data)
    }
  }
  for (const name of initial ?? []) {
    blobs.set(name, new Uint8Array([0]))
  }
  return disk
}

const DIR: string = '/sandbox/photos'

describe('savePickedPhotos', () => {
  it('保存相册多选的每一张，序号连续', async () => {
    const disk = fakeDisk(['/tmp/a.jpg', '/tmp/b.jpg', '/tmp/c.jpg'])
    const photos = await savePickedPhotos(
      disk,
      DIR,
      ['/tmp/a.jpg', '/tmp/b.jpg', '/tmp/c.jpg'],
      '3101010001',
      'ZC-001',
      2,
      [],
      false
    )
    expect(photos.map(p => p.fileName)).toEqual([
      '3101010001_01.jpg',
      '3101010001_02.jpg',
      '3101010001_03.jpg'
    ])
    expect(photos[0].importRow).toBe(2)
    expect(disk.blobs.has(DIR + '/3101010001_03.jpg')).toBe(true)
  })

  it('磁盘上已有同名文件时跳号，不覆盖别人的照片', async () => {
    // 上次记录没写成功留下的孤儿文件，或者重复导入同一批资产后的旧照片
    const disk = fakeDisk(['/tmp/new.jpg', DIR + '/3101010001_01.jpg', DIR + '/3101010001_02.jpg'])
    const before = disk.blobs.get(DIR + '/3101010001_01.jpg')
    const photos = await savePickedPhotos(disk, DIR, ['/tmp/new.jpg'], '3101010001', '', 2, [], false)
    expect(photos[0].fileName).toBe('3101010001_03.jpg')
    expect(disk.blobs.get(DIR + '/3101010001_01.jpg')).toBe(before)
  })

  it('一张都不覆盖时序号按本行已有名字往后排', async () => {
    const disk = fakeDisk(['/tmp/new.jpg'])
    const photos = await savePickedPhotos(
      disk,
      DIR,
      ['/tmp/new.jpg'],
      '3101010009',
      'ZC-003',
      4,
      ['3101010009_ZC-003_01.jpg'],
      true
    )
    expect(photos[0].fileName).toBe('3101010009_ZC-003_02.jpg')
  })

  it('相册选到 png 时保留原后缀', async () => {
    const disk = fakeDisk(['/tmp/a.png'])
    const photos = await savePickedPhotos(disk, DIR, ['/tmp/a.png'], '3101010001', '', 2, [], false)
    expect(photos[0].fileName).toBe('3101010001_01.png')
  })

  it('中途失败只回滚本批写进去的文件，不碰已有照片', async () => {
    const disk = fakeDisk(['/tmp/a.jpg', '/tmp/b.jpg', DIR + '/3101010001_01.jpg'])
    let writes: number = 0
    const original = disk.write
    disk.write = async (path: string, data: Uint8Array): Promise<void> => {
      writes += 1
      if (writes === 2) {
        throw new Error('writeFile:fail No space left on device')
      }
      return original(path, data)
    }
    let caught: unknown = null
    try {
      await savePickedPhotos(disk, DIR, ['/tmp/a.jpg', '/tmp/b.jpg'], '3101010001', '', 2, [], false)
    } catch (error) {
      caught = error
    }
    expect(String(caught)).toContain('No space left on device')
    // 本批第一张（_02）要清掉，老照片 _01 必须还在
    expect(disk.blobs.has(DIR + '/3101010001_01.jpg')).toBe(true)
    expect(disk.blobs.has(DIR + '/3101010001_02.jpg')).toBe(false)
    expect(disk.removed).toEqual([DIR + '/3101010001_02.jpg'])
  })

  it('读临时文件就失败时一张都不写', async () => {
    const disk = fakeDisk(['/tmp/a.jpg'])
    let caught: unknown = null
    try {
      await savePickedPhotos(disk, DIR, ['/tmp/missing.jpg'], '3101010001', '', 2, [], false)
    } catch (error) {
      caught = error
    }
    expect(String(caught)).toContain('文件不存在')
    expect(disk.blobs.size).toBe(1)
    expect(disk.removed).toEqual([])
  })

  it('返回的 bytes 就是写进去的那份，导出直接用', async () => {
    const disk = fakeDisk()
    const source = new Uint8Array([7, 8, 9])
    disk.blobs.set('/tmp/a.jpg', source)
    const photos = await savePickedPhotos(disk, DIR, ['/tmp/a.jpg'], '3101010001', '', 2, [], false)
    expect(Array.from(photos[0].bytes)).toEqual([7, 8, 9])
    expect(Array.from(disk.blobs.get(DIR + '/3101010001_01.jpg') as Uint8Array)).toEqual([7, 8, 9])
  })
})
