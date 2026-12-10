# Repeat Collection Owner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让汇总表人员代号跟随资产最近有效采集时间，并在总览展示重复采集统计与明细。

**Architecture:** 在 `merge()` 内按导入行号建立采集事件列表，包含采集时间、人员代号、包来源与导出时间戳；以事件排序结果覆盖普通字段冲突逻辑中的人员代号。总览从 `result["repeat_collections"]` 读取明细并输出紧凑表格。

**Tech Stack:** Python 3、unittest、openpyxl。

**Spec:** `docs/superpowers/specs/2026-12-10-repeat-collection-owner-design.md`

## Global Constraints

- 不新增工作表；重复采集明细只放总览页。
- 有效采集时间必须可解析，统一本地时间后比较。
- 未采集且采集时间为空的资产，人员代号必须继续清空。
- 变更记录与清单外资产表的人员代号保持操作留痕，不改归属规则。
- 所有声明完成前必须有测试结果与 diff 证据。

## Review Focus

- 包顺序与采集时间相反：人员代号必须跟随采集时间，而不是包顺序。
- 同一时间多个人员：全部列入明细，最终人员按导出包时间戳兜底。
- 老版本 UTC 时间与新版本地时间混用：排序前必须统一本地时间。
- 未采集行带旧人员代号：仍必须清空；不能因事件统计复活人员代号。
- 无有效采集时间：按导出包时间戳兜底；没有可用人员代号则为空。

---

### Task 1: 人员代号归属红测

**Files:**
- Modify: `tests/test_export_merge.py`

**Interfaces:**
- Consumes: `exporter.merge(packages)` 返回 `result["rows"][key]["人员代号"]`。
- Produces: 后续实现必须让测试断言通过。

- [ ] **Step 1: Write the failing tests**

新增 `RepeatCollectionCase`，至少覆盖：
1. 包顺序与采集时间相反，人员代号取采集时间最新者；
2. 同一资产两个不同采集时间，最终采集时间与人员代号一致；
3. 未采集旧包带人员代号仍被清空。

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_export_merge.RepeatCollectionCase -v`
Expected: FAIL，实际人员代号仍是后包值。

### Task 2: 总览重复采集明细红测

**Files:**
- Modify: `tests/test_export_merge.py`

**Interfaces:**
- Consumes: `exporter.merge()` 与 `exporter.write_excel()`。
- Produces: 明细字段与总览单元格断言。

- [ ] **Step 1: Write the failing test**

构造三条采集事件：xxk-mr 09:00、A1 11:00、xxk-mr 13:00；断言：
- `result["repeat_collections"]` 有 1 条；
- `采集次数` 为 3；
- 明细记录按时间升序；
- `最终采用人员代号` 为最新时间对应人员；
- 总览页出现「重复采集资产数」「重复采集次数合计」和明细表头。

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_export_merge.RepeatCollectionOverviewCase -v`
Expected: FAIL，字段或总览文本不存在。

### Task 3: 实现归属与统计

**Files:**
- Modify: `tools/export_merge_excel.py`

**Interfaces:**
- Consumes: `packages` 的 `rows`、`source`、`stamp`、`mtime`。
- Produces: `result["rows"][key]["人员代号"]` 与 `result["repeat_collections"]`。

- [ ] **Step 1: 实现采集事件收集**

在 `merge()` 中按导入行号收集有效采集事件，事件包含：采集时间（本地格式化）、解析后的 datetime、人员代号、包来源、导出时间戳、包序号。

- [ ] **Step 2: 实现人员代号裁决**

从 `compare_fields` 移除 `人员代号`；在字段冲突处理后，按最新有效采集时间设置人员代号；同时间按导出包时间戳、再按包序号兜底；无有效时间时沿用最新包非空人员代号或未采集清空。

- [ ] **Step 3: 生成重复采集明细**

统计不同有效采集时间数量 >= 2 的资产，输出明细字段到 `result["repeat_collections"]`。

- [ ] **Step 4: 总览写入指标与明细**

在 `write_overview()` 指标区增加两项，并在提示下追加重复采集明细表。

- [ ] **Step 5: 运行相关测试**

Run: `python -m unittest tests.test_export_merge.RepeatCollectionCase tests.test_export_merge.RepeatCollectionOverviewCase -v`
Expected: PASS。

### Task 4: 全量验证与产物

- [ ] **Step 1: 运行全部 Python 测试**

Run: `python -m unittest discover -s tests -p "test_*.py"`
Expected: `Ran 71+ tests`，OK。

- [ ] **Step 2: 重建汇总工具 exe**

使用项目已有 PyInstaller 命令重建 `out/资产盘点汇总工具.exe`。

- [ ] **Step 3: 自检 exe**

Run: `资产盘点汇总工具.exe --selftest <out.xlsx> <zip>`
Expected: 生成 xlsx 且无异常。

- [ ] **Step 4: 合并工作树改动到主工程目录并复核 diff。**
