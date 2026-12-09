import pathlib

p = pathlib.Path('core/xlsx.uts')
t = p.read_text(encoding='utf-8')

anchor = "export function parseXlsx(bytes: Uint8Array): CsvTable {"
if "let stage: string = ''" not in t:
    t = t.replace(
        anchor,
        "/** 当前解析阶段：真机上只报一句下标越界，靠它定位卡在哪一步。 */\n"
        "let stage: string = ''\n\n"
        "export function xlsxStage(): string {\n"
        "  return stage\n"
        "}\n\n" + anchor,
        1,
    )

pairs = [
    ("  const sharedXml: string | null = readEntryText(bytes, 'xl/sharedStrings.xml')",
     "  stage = 'sharedStrings（' + entries.length.toString() + ' 个条目）'\n\n  const sharedXml: string | null = readEntryText(bytes, 'xl/sharedStrings.xml')"),
    ("  const stylesXml: string | null = readEntryText(bytes, 'xl/styles.xml')",
     "  stage = 'styles'\n\n  const stylesXml: string | null = readEntryText(bytes, 'xl/styles.xml')"),
    ("  const workbookXml: string | null = readEntryText(bytes, 'xl/workbook.xml')",
     "  stage = 'workbook'\n\n  const workbookXml: string | null = readEntryText(bytes, 'xl/workbook.xml')"),
    ("  const workbookRels: string | null = readEntryText(bytes, 'xl/_rels/workbook.xml.rels')",
     "  stage = 'workbook.rels'\n\n  const workbookRels: string | null = readEntryText(bytes, 'xl/_rels/workbook.xml.rels')"),
    ("  const sheetParts: string[] = orderedSheetParts(workbookXml, workbookRels)",
     "  stage = '按 rels 排工作表'\n\n  const sheetParts: string[] = orderedSheetParts(workbookXml, workbookRels)"),
    ("  const sheetXml: string | null = readEntryText(bytes, sheetPath)",
     "  stage = '读工作表 ' + sheetPath\n\n  const sheetXml: string | null = readEntryText(bytes, sheetPath)"),
    ("  const shared: string[] = parseSharedStrings(sharedXml)",
     "  stage = '解析 sharedStrings'\n\n  const shared: string[] = parseSharedStrings(sharedXml)"),
    ("  const styles: CellStyle[] = parseStyles(stylesXml)",
     "  stage = '解析 styles'\n\n  const styles: CellStyle[] = parseStyles(stylesXml)"),
    ("  const date1904: boolean = isDate1904(workbookXml)",
     "  stage = '解析工作表单元格'\n\n  const date1904: boolean = isDate1904(workbookXml)"),
]

for old, new in pairs:
    if old in t:
        t = t.replace(old, new, 1)
    else:
        print('MISS:', old[:60])

p.write_text(t, encoding='utf-8')
print('stage 设置点:', t.count("stage = "))
