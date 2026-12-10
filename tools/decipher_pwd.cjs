// 调用 DevEco decipher-util.js 解出签名口令，结果写入文件（不经过 stdout）。
// DevEco 的 ohos-logger.js 依赖本机缺失的 @ohos/hvigor，这里用最小 stub 满足加载，
// 解密算法本身不依赖 logger 行为（正常路径不会触发 printErrorExit）。
const fs = require('fs');
const Module = require('module');
const origLoad = Module._load;
const stubLogger = {
  printErrorExit(code, args) { throw new Error('stub printErrorExit: ' + code + ' ' + JSON.stringify(args)); },
  printError() {}, info() {}, warn() {}, debug() {}, error() {},
};
class HvigorLogger {
  constructor() {}
  static getInstance() { return stubLogger; }
  static getLogger() { return stubLogger; }
  getLogger() { return stubLogger; }
}
class HvigorOhosPluginAdaptor {}
Module._load = function (request, parent, isMain) {
  if (request === '@ohos/hvigor') {
    return { HvigorLogger, HvigorOhosPluginAdaptor, levels: {}, getLogger: () => new HvigorLogger() };
  }
  if (request === '@ohos/hvigor-logger') {
    return { HvigorLogger, HvigorOhosPluginAdaptor, levels: {}, getLogger: () => new HvigorLogger() };
  }
  if (request === 'log4js') {
    return { levels: {}, getLogger: () => ({ info() {}, error() {}, warn() {}, debug() {} }) };
  }
  return origLoad.apply(this, arguments);
};

const utilPath = 'D:/Program Files/Huawei/DevEco Studio/tools/hvigor/hvigor-ohos-plugin/src/utils/decipher-util.js';
const materialDir = process.argv[2];
const encrypted = process.argv[3];
const label = process.argv[4];
const outFile = process.argv[5];
let DecipherUtil;
try {
  DecipherUtil = require(utilPath).DecipherUtil;
  const pwd = DecipherUtil.decryptPwd(materialDir, encrypted, label);
  fs.writeFileSync(outFile, pwd, 'utf8');
} catch (e) {
  fs.writeFileSync(outFile, 'ERROR: ' + (e && e.message ? e.message : String(e)));
}
process.exit(0);
