# Phase 3 Task 7 Step 3-4.2.1 — Final Recovery Test Corrections

## 概述

本步骤在 Step 3-4.2 已提交的基础上（commit 106dd09），修复代码审查中发现的 4 个验证缺口。不重新设计现有架构，只修补测试和少量代码。

## 修改清单

### Task 1 — Reconcile Recovery Fault Injection

**文件**: `tests/phase3_task7_step3_4_2/test_task1_reconcile_deletes_stale.py`

**新增测试**: `test_reconcile_repairs_after_sqlite_deletion_failure`

**验证场景**:
1. 创建 JSON + SQLite 一致状态（Candidate + Event）
2. 从 JSON 删除 Candidate 和 Event（模拟 JSON 已更新但 SQLite 删除失败）
3. SQLite 中残留 stale 记录
4. 执行 `reconcile()`
5. 验证 stale 记录被清理
6. 验证无关资产不受影响

### Task 2 — Test Actual Production Transaction Methods

**文件**: `tests/phase3_task7_step3_4_2/test_task2_sqlite_transaction.py`

**修改测试**:
- `test_candidate_event_partial_failure_no_residue`: 改用 SQLite trigger（`CREATE TRIGGER fail_event_insert BEFORE INSERT ON classification_events`）替代替换生产 `_upsert_candidate_and_event_to_db` 方法
- `test_decision_event_partial_failure_no_residue`: 同上，改用 SQLite trigger

**新增测试**:
- `test_candidate_commit_failure_state`: Monkey-patch `DatabaseConnection.__exit__` 让 commit 时抛异常，验证 SQLite 无残留 + JSON 回滚
- `test_decision_commit_failure_state`: 同上，验证 Decision 的 commit 失败行为

### Task 3 — Handle Manifest update() Returning None

**文件**: `tools/python/classification_ui_service.py` (line 492-510)

**代码修改**: `_submit_override()` 方法中，捕获 `manifest_repo.crud.update()` 返回值。如果返回 None（Manifest 不存在），执行 History 回滚（`_rollback_decision` + `_rollback_candidate`），抛出 ValueError。

```python
# 检查 update() 是否返回 None（Manifest 不存在）
if update_result is None:
    self._rollback_decision(asset_key, decision.decision_id)
    self._rollback_candidate(asset_key, candidate.candidate_id)
    raise ValueError(
        f"Manifest not found for asset_id={asset_id}, "
        f"override cannot be applied"
    )
```

**新增测试文件**: `tests/phase3_task7_step3_4_2/test_task3_service_update_none.py`

**测试**: `test_submit_override_update_returns_none_rolls_back_and_raises`
- Monkey-patch `manifest_repo.crud.update` 返回 None
- 验证抛出 ValueError（包含 "Manifest not found"）
- 验证 History JSON 中 Candidate 和 Decision 已回滚
- 验证 Manifest 未被修改

### Task 4 — Correct the Manifest Recovery Test

**文件**: `tests/phase3_task7_step3_4_2/test_task3_manifest_recovery.py`

**修改测试**: `test_sqlite_failure_no_old_record_raises_original`

**问题**: 原测试创建了 manifest 文件，`old_record` 不为 None，与测试名 "no_old_record" 矛盾。

**修正**: 改为 monkey-patch `repo.read()` 返回 record（模拟 SQLite 索引存在），但不创建 manifest 文件（`old_record` 真正为 None）。验证：
- 抛出原始 `sqlite3.OperationalError`（不是 `ManifestRecoveryError`）
- `old_record` 为 None 时不尝试恢复

## 测试结果

```
Step 3-4.2: 22 passed in 3.85s
Step 3-4.1: 21 passed in 13.37s
总计: 43 passed, 0 failed
```

## 验收标准达成

| 验收标准 | 状态 |
|----------|------|
| Reconcile 修复 SQLite 删除失败后的 stale 记录 | ✅ |
| 生产事务方法通过数据库级故障注入 | ✅ |
| Commit 失败行为已验证 | ✅ |
| Service 不在 update() 返回 None 时报告成功 | ✅ |
| 测试名准确描述测试场景 | ✅ |
| 所有 Step 3-4.1 和 3-4.2 测试保持通过 | ✅ |
