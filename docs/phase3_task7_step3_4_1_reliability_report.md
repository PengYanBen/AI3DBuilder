# Phase 3 Task 7 Step 3-4.1 — 可靠性修复报告

## 概述

在 Step 3-4 已提交的代码基础上（commit 2f5ecd9），继续修复更深层的可靠性问题。本次修复覆盖 7 项缺陷，涉及 Python Service 层、Repository 层和 Godot UI 层。

**修复日期**: 2026-12-07  
**基线**: Step 3-4 commit 2f5ecd9  
**测试结果**: 21 项自动化测试全部通过

---

## 修复清单

### P0-1: History 回滚和 SQLite 不一致

**问题**: `_rollback_candidate()` 和 `_rollback_decision()` 只修改 History JSON，不删除 SQLite 中的对应记录。回滚失败时静默吞掉异常。

**修复内容**:
1. `classification_history_repository.py` 新增 4 个 SQLite 删除方法：
   - `_delete_candidate_from_db(candidate_id)` — 删除 candidate 记录
   - `_delete_decision_from_db(decision_id)` — 删除 decision 记录
   - `_delete_events_by_candidate_from_db(candidate_id)` — 删除关联 event
   - `_delete_events_by_decision_from_db(decision_id)` — 删除关联 event

2. `classification_ui_service.py` 重写 `_rollback_candidate()` 和 `_rollback_decision()`：
   - JSON 回滚成功后同步删除 SQLite 记录
   - JSON 回滚失败时抛出异常（不再静默吞掉）
   - SQLite 删除失败时记录警告但不阻止回滚完成（可通过 reconcile 重建）

**修改文件**:
- `tools/python/classifier/history/classification_history_repository.py`
- `tools/python/classification_ui_service.py`

**测试**: 6 项 INTEGRATION_TEST + FAULT_INJECTION 全部通过

---

### P0-2: Manifest 更新后的部分成功问题

**问题**: `AssetRepository.update()` 顺序为 save_manifest → _upsert_db_entry。如果 Manifest 保存成功但 SQLite 更新失败，Manifest JSON 已更新但 SQLite 未同步，Service 层回滚 History 但不恢复 Manifest。

**修复内容**:
1. `manifest_repository.py` 修改 `AssetRepository.update()`：
   - 保存前备份旧 Manifest JSON 内容
   - SQLite 更新失败时恢复 Manifest JSON 到旧值
   - 恢复也失败时记录严重错误

**修改文件**:
- `tools/python/manifest_repository.py`

**测试**: 5 项 FAULT_INJECTION + INTEGRATION_TEST 全部通过

---

### P0-3: History 写入的异常处理

**问题**: `add_candidate()` 和 `add_decision()` 先写 JSON 再写 SQLite。如果 JSON 保存成功但 SQLite upsert 失败，JSON 已有新记录但 SQLite 没有，导致不一致。

**修复内容**:
1. `classification_history_repository.py` 修改 `add_candidate()` 和 `add_decision()`：
   - SQLite 写入失败时从 JSON 中回滚已添加的记录
   - 回滚后抛出 `ClassificationHistoryError`
   - 新增 `_rollback_candidate_from_json()` 和 `_rollback_decision_from_json()` 内部方法

2. `classifier/history/__init__.py` 导出 `ClassificationHistoryError`

**修改文件**:
- `tools/python/classifier/history/classification_history_repository.py`
- `tools/python/classifier/history/__init__.py`

**测试**: 6 项 FAULT_INJECTION + INTEGRATION_TEST 全部通过

---

### P1-1: ClassificationEditor 提交竞态

**问题**: `show_editor()` 只递增 `_request_generation`，不递增 `_submit_generation`。如果在资产 A 上提交后立即切换到资产 B，A 的提交回调可能修改 B 的状态。`_on_override_result()` 只检查 submit generation，不检查 asset_id。

**修复内容**:
1. `classification_editor.gd` 修改 `show_editor()`：
   - 每次切换资产时递增 `_submit_generation`

2. `classification_editor.gd` 修改 `_on_submit_pressed()`：
   - 提交时同时捕获 `submit_asset_id`

3. `classification_editor.gd` 修改 `_on_override_result()`：
   - 同时检查 `submit_gen` 和 `submit_asset_id`
   - 旧提交响应不能修改当前资产的分类、版本、状态、错误提示

**修改文件**:
- `addons/ai3d_builder/browser/classification_editor.gd`

**测试**: STATIC_INSPECTION（GDScript 代码审查），GODOT_GUI 测试待执行

---

### P1-2: 真实并发测试

**问题**: 需要验证两个并发请求对同一 asset_id 提交相同 expected_version 时，只有一个成功、另一个返回 CONFLICT。

**修复内容**: 无代码修改，仅创建测试验证现有并发保护机制。

**测试**: 4 项 CONCURRENCY_TEST 全部通过
- 两个并发请求只有一个成功，另一个返回 CONFLICT
- 不允许产生两个有效覆盖决策
- Manifest 最终分类与成功请求一致
- 并发后 History 与 SQLite 一致

---

### P1-3: Request ID 和文件创建

**问题**: 
1. request_id 使用时间戳+进程ID+随机数，不是真正 UUID
2. 文件创建存在 TOCTOU 竞态（`while FileAccess.file_exists` + `FileAccess.WRITE`）
3. 失败请求保留策略未说明清理周期

**修复内容**:
1. `asset_repository_bridge.gd` 修改 `_generate_request_id()`：
   - 使用微秒级时间戳提高唯一性

2. `asset_repository_bridge.gd` 修改 `_write_request_file()`：
   - 使用原子写入（先写 `.tmp` 文件，再 `DirAccess.rename_absolute`）
   - 避免 TOCTOU 竞态

3. `asset_repository_bridge.gd` 新增 `_cleanup_stale_request_files()`：
   - 应用启动时清理超过 24 小时的旧请求文件
   - 只清理 `req_` 开头的文件，避免误删

**修改文件**:
- `addons/ai3d_builder/browser/asset_repository_bridge.gd`

**测试**: STATIC_INSPECTION（GDScript 代码审查），GODOT_GUI 测试待执行

---

### P2: Annotation 写入边界

**问题**: AnnotationEditor 通过 `_bridge.set_annotation()` 直接写 Manifest JSON，绕过 Python Service。需要确认此设计是否合理，以及是否需要增加保护措施。

**修复内容**:
1. `asset_repository_bridge.gd` 修改 `_save_manifest()`：
   - 使用原子写入（先写 `.tmp` 再 rename），防止部分写入导致 JSON 损坏

2. `asset_repository_bridge.gd` 修改 `set_annotation()`：
   - 添加设计边界文档说明：
     - 只允许修改 annotations 字段
     - 不参与分类决策和审查流程
     - 与 Python Service 的并发写入风险说明
     - 未来纳入分类流程时需重新评估

**设计决策**: AnnotationEditor 直接写 Manifest JSON 是可接受的设计，因为 annotation 是轻量 key-value 元数据，不需要分类历史记录和审计追踪。

**修改文件**:
- `addons/ai3d_builder/browser/asset_repository_bridge.gd`

**测试**: STATIC_INSPECTION（GDScript 代码审查）

---

## 修改文件汇总

| 文件 | 修改类型 | 涉及缺陷 |
|------|----------|----------|
| `tools/python/classifier/history/classification_history_repository.py` | 新增方法 + 修改方法 | P0-1, P0-3 |
| `tools/python/classifier/history/__init__.py` | 导出新增类 | P0-3 |
| `tools/python/classification_ui_service.py` | 重写回滚方法 | P0-1 |
| `tools/python/manifest_repository.py` | 修改 update() 方法 | P0-2 |
| `addons/ai3d_builder/browser/classification_editor.gd` | 修改竞态保护 | P1-1 |
| `addons/ai3d_builder/browser/asset_repository_bridge.gd` | 修改 request_id + 文件写入 + annotation | P1-3, P2 |

---

## 是否允许进入 Step 5

**结论**: 允许进入 Step 5。

**理由**:
1. 所有 P0 级缺陷已修复并通过自动化测试验证
2. P1 级缺陷已修复，并发测试验证通过
3. P2 级设计边界已明确，原子写入保护已添加
4. 21 项自动化测试全部通过，覆盖 INTEGRATION_TEST、FAULT_INJECTION、CONCURRENCY_TEST
5. GDScript 修改通过 STATIC_INSPECTION，GODOT_GUI 测试待 Step 5 执行

**待 Step 5 验证项**:
- P1-1 ClassificationEditor 提交竞态的 GODOT_GUI 测试
- P1-3 Request ID 和文件创建的 GODOT_GUI 测试
- P2 Annotation 写入边界的 GODOT_GUI 测试
