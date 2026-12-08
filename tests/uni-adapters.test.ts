import { afterEach, describe, expect, it } from 'vitest'
import { CANCEL_PREFIX, isShareCancelled } from '../asset-collector/core/platform.uts'

/**
 * 适配层是唯一碰 uni.* 的地方，Node 里没有 uni，就放一个假的上去。
 * 这里的断言全部对照官方错误码表，不靠记忆：
 * - 1310600 取消分享 → 必须识别为可重试的取消
 * - 1310606 file 文件不存在 → 必须当失败上报
 */
type ShareOptions = {
  type?: string
  filePaths?: string[]
  summary?: string
  success?: () => void
  fail?: (fail: { errMsg?: string; errCode?: number }) => void
}

type OpenDocOptions = {
  filePath?: string
  showMenu?: boolean
  success?: () => void
  fail?: (fail: { errMsg?: string; errCode?: number }) => void
}

type ClipboardOptions = {
  data?: string
  success?: () => void
  fail?: (fail: { errMsg?: string; errCode?: number }) => void
}

type FakeUni = {
  shareWithSystem: (options: ShareOptions) => void
  openDocument?: (options: OpenDocOptions) => void
  setClipboardData?: (options: ClipboardOptions) => void
  getFileSystemManager: () => {
    readFile: (options: { filePath: string; success?: (res: { data: string | ArrayBuffer }) => void }) => void
    writeFile: (options: { filePath: string; data: ArrayBuffer; success?: () => void }) => void
    access: (options: { path: string; success?: () => void; fail?: () => void }) => void
    unlink: (options: { filePath: string; success?: () => void }) => void
    mkdir: (options: { dirPath: string; recursive: boolean; success?: () => void }) => void
    copyFile?: (options: {
      srcPath: string
      destPath: string
      success?: () => void
      fail?: (fail: { errMsg?: string; errCode?: number }) => void
    }) => void
  }
}

function installUni(fake: Partial<FakeUni>): void {
  ;(globalThis as Record<string, unknown>).uni = fake
}

function removeUni(): void {
  delete (globalThis as Record<string, unknown>).uni
}

afterEach(removeUni)

async function importAdapters() {
  // 每次拿到的都是同一模块实例，但 uni 是运行时读的，所以先装假 uni 再 import 也成立
  return await import('../asset-collector/platform/uni-adapters.uts')
}

describe('uni 适配层：分享取消', () => {
  it('把 1310600 转成可识别的取消，而不是普通失败', async () => {
    installUni({
      shareWithSystem: (options: ShareOptions) => {
        options.fail?.({ errCode: 1310600, errMsg: 'cancel' })
      }
    })
    const { createShareGateway } = await importAdapters()
    let caught: unknown = null
    try {
      await createShareGateway().shareFile('/sandbox/a.zip', '资产采集离线包')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(true)
    expect(String(caught)).toContain(CANCEL_PREFIX)
  })

  it('文件不存在（1310606）按失败上报', async () => {
    installUni({
      shareWithSystem: (options: ShareOptions) => {
        options.fail?.({ errCode: 1310606, errMsg: 'file 文件不存在' })
      }
    })
    const { createShareGateway } = await importAdapters()
    let caught: unknown = null
    try {
      await createShareGateway().shareFile('/sandbox/a.zip', '资产采集离线包')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(false)
    expect(String(caught)).toContain('file 文件不存在')
  })

  it('分享成功时 resolve，并传 file 类型与本地路径', async () => {
    let seen: ShareOptions | null = null
    installUni({
      shareWithSystem: (options: ShareOptions) => {
        seen = options
        options.success?.()
      }
    })
    const { createShareGateway } = await importAdapters()
    await expect(createShareGateway().shareFile('/sandbox/a.zip', '标题')).resolves.toBeUndefined()
    expect(seen?.type).toBe('file')
    expect(seen?.filePaths).toEqual(['/sandbox/a.zip'])
  })
})

describe('uni 适配层：文件读写', () => {
  it('readFile 返回 ArrayBuffer 时转成字节数组', async () => {
    const bytes = new Uint8Array([9, 8, 7])
    installUni({
      getFileSystemManager: () => ({
        readFile: (options) => options.success?.({ data: bytes.buffer as ArrayBuffer }),
        writeFile: () => {},
        access: () => {},
        unlink: () => {},
        mkdir: () => {}
      })
    })
    const { createFileGateway } = await importAdapters()
    const data = await createFileGateway().read('/sandbox/a.bin')
    expect(Array.from(data)).toEqual([9, 8, 7])
  })

  it('write 传 ArrayBuffer 而不是类型化视图', async () => {
    let payload: ArrayBuffer | null = null
    installUni({
      getFileSystemManager: () => ({
        readFile: () => {},
        writeFile: (options) => {
          payload = options.data
          options.success?.()
        },
        access: () => {},
        unlink: () => {},
        mkdir: () => {}
      })
    })
    const { createFileGateway } = await importAdapters()
    await createFileGateway().write('/sandbox/a.bin', new Uint8Array([1, 2, 3]))
    expect(payload).toBeInstanceOf(ArrayBuffer)
    expect(Array.from(new Uint8Array(payload as unknown as ArrayBuffer))).toEqual([1, 2, 3])
  })

  it('access 失败时返回 false，不抛错', async () => {
    installUni({
      getFileSystemManager: () => ({
        readFile: () => {},
        writeFile: () => {},
        access: (options) => options.fail?.(),
        unlink: () => {},
        mkdir: () => {}
      })
    })
    const { createFileGateway } = await importAdapters()
    await expect(createFileGateway().exists('/sandbox/none')).resolves.toBe(false)
  })
})

describe('uni 适配层：拍照与相册', () => {
  it('用 camera 作为来源，只取第一张', async () => {
    let seen: Record<string, unknown> | null = null
    installUni({
      chooseImage: (options: Record<string, unknown>) => {
        seen = options
        ;(options.success as (res: { tempFilePaths: string[] }) => void)({ tempFilePaths: ['/tmp/a.jpg'] })
      }
    } as Partial<FakeUni>)
    const { createCameraGateway } = await importAdapters()
    await expect(createCameraGateway('high').pick('camera', 9)).resolves.toEqual(['/tmp/a.jpg'])
    expect(seen?.sourceType).toEqual(['camera'])
    expect(seen?.sizeType).toEqual(['original'])
    expect(seen?.count).toBe(1)
  })

  it('相册多选把 wanted 传下去，并按上限截断平台多给的结果', async () => {
    let seen: Record<string, unknown> | null = null
    installUni({
      chooseImage: (options: Record<string, unknown>) => {
        seen = options
        ;(options.success as (res: { tempFilePaths: string[] }) => void)({
          tempFilePaths: ['/tmp/a.jpg', '/tmp/b.png', '/tmp/c.jpg']
        })
      }
    } as Partial<FakeUni>)
    const { createCameraGateway } = await importAdapters()
    await expect(createCameraGateway('normal').pick('album', 2)).resolves.toEqual(['/tmp/a.jpg', '/tmp/b.png'])
    expect(seen?.sourceType).toEqual(['album'])
    expect(seen?.count).toBe(2)
    expect(seen?.sizeType).toEqual(['compressed'])
  })

  it('一张都没拿到时报错，不会静默返回空数组', async () => {
    installUni({
      chooseImage: (options: Record<string, unknown>) => {
        ;(options.success as (res: { tempFilePaths: string[] }) => void)({ tempFilePaths: [] })
      }
    } as Partial<FakeUni>)
    const { createCameraGateway } = await importAdapters()
    await expect(createCameraGateway('normal').pick('album', 3)).rejects.toThrow()
  })
})

describe('uni 适配层：目录', () => {
  it('mkdir 带 recursive，一次建好整条路径', async () => {
    let seen: Record<string, unknown> | null = null
    installUni({
      getFileSystemManager: () => ({
        readFile: () => {},
        writeFile: () => {},
        access: () => {},
        unlink: () => {},
        mkdir: (options) => {
          seen = options
          options.success?.()
        }
      })
    })
    const { createFileGateway } = await importAdapters()
    await createFileGateway().mkdir('/sandbox/photos')
    expect(seen?.dirPath).toBe('/sandbox/photos')
    expect(seen?.recursive).toBe(true)
  })

  it('copy 把选择文件返回的临时路径搬进沙箱（Android 给的可能是 content:// 或私有路径）', async () => {
    let seen: Record<string, unknown> | null = null
    installUni({
      getFileSystemManager: () => ({
        readFile: () => {},
        writeFile: () => {},
        access: () => {},
        unlink: () => {},
        mkdir: () => {},
        copyFile: (options) => {
          seen = options
          options.success?.()
        }
      })
    })
    const { createFileGateway } = await importAdapters()
    await expect(
      createFileGateway().copy('/tmp/台账.xlsx', '/sandbox/import_1.xlsx')
    ).resolves.toBeUndefined()
    expect(seen?.srcPath).toBe('/tmp/台账.xlsx')
    expect(seen?.destPath).toBe('/sandbox/import_1.xlsx')
  })
})

describe('uni 适配层：多通道发送', () => {
  it('shareText 走文本分享，把标题和 ZIP 路径都带出去', async () => {
    let seen: ShareOptions | null = null
    installUni({
      shareWithSystem: (options: ShareOptions) => {
        seen = options
        options.success?.()
      }
    })
    const { createShareGateway } = await importAdapters()
    await expect(createShareGateway().shareText('ZIP 已保存到 /sandbox/a.zip', '资产采集离线包')).resolves.toBeUndefined()
    expect(seen?.type).toBe('text')
    expect(seen?.summary).toContain('资产采集离线包')
    expect(seen?.summary).toContain('/sandbox/a.zip')
  })

  it('openWithSystem 只用系统文档查看器打开，不传 showMenu', async () => {
    let seen: OpenDocOptions | null = null
    installUni({
      openDocument: (options: OpenDocOptions) => {
        seen = options
        options.success?.()
      }
    })
    const { createShareGateway } = await importAdapters()
    await expect(createShareGateway().openWithSystem('/sandbox/a.zip')).resolves.toBeUndefined()
    expect(seen?.filePath).toBe('/sandbox/a.zip')
    // showMenu 在 uni 的类型声明里只对小程序平台有效，App 端传了会编译失败
    // （No parameter with name 'showMenu' found），所以这里断言它不出现。
    expect(seen?.showMenu).toBeUndefined()
  })

  it('openWithSystem 打不开 ZIP 时回退到系统分享（鸿蒙上 openDocument 不支持 zip）', async () => {
    let shared: ShareOptions | null = null
    installUni({
      openDocument: (options: OpenDocOptions) => {
        options.fail?.({ errCode: -1, errMsg: '打不开这个类型' })
      },
      shareWithSystem: (options: ShareOptions) => {
        shared = options
        options.success?.()
      }
    })
    const { createShareGateway } = await importAdapters()
    await expect(createShareGateway().openWithSystem('/sandbox/a.zip')).resolves.toBeUndefined()
    expect(shared?.type).toBe('file')
    expect(shared?.filePaths).toEqual(['/sandbox/a.zip'])
  })

  it('openWithSystem 两路都失败才按错误上报，不静默吞掉', async () => {
    installUni({
      openDocument: (options: OpenDocOptions) => {
        options.fail?.({ errCode: -1, errMsg: '打不开这个类型' })
      },
      shareWithSystem: (options: ShareOptions) => {
        options.fail?.({ errCode: 1310606, errMsg: 'file 文件不存在' })
      }
    })
    const { createShareGateway } = await importAdapters()
    let caught: unknown = null
    try {
      await createShareGateway().openWithSystem('/sandbox/a.zip')
    } catch (error) {
      caught = error
    }
    expect(String(caught)).toContain('文件不存在')
    // 1310606 是真实失败，不能被当成「取消」放过
    expect(isShareCancelled(caught)).toBe(false)
  })

  it('openWithSystem 回退分享时用户取消也算取消', async () => {
    installUni({
      openDocument: (options: OpenDocOptions) => {
        options.fail?.({ errCode: -1, errMsg: '打不开这个类型' })
      },
      shareWithSystem: (options: ShareOptions) => {
        options.fail?.({ errCode: 1310600, errMsg: 'cancel' })
      }
    })
    const { createShareGateway } = await importAdapters()
    let caught: unknown = null
    try {
      await createShareGateway().openWithSystem('/sandbox/a.zip')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(true)
  })

  it('copyPath 把 ZIP 完整路径写进剪贴板', async () => {
    let seen: ClipboardOptions | null = null
    installUni({
      setClipboardData: (options: ClipboardOptions) => {
        seen = options
        options.success?.()
      }
    })
    const { createShareGateway } = await importAdapters()
    await expect(createShareGateway().copyPath('/sandbox/a.zip')).resolves.toBeUndefined()
    expect(seen?.data).toBe('/sandbox/a.zip')
  })

  it('copyPath 的失败判定与分享一致：1310600 是取消而不是失败', async () => {
    installUni({
      setClipboardData: (options: ClipboardOptions) => {
        options.fail?.({ errCode: 1310600, errMsg: 'cancel' })
      }
    })
    const { createShareGateway } = await importAdapters()
    let caught: unknown = null
    try {
      await createShareGateway().copyPath('/sandbox/a.zip')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(true)
  })
})
