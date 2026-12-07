# Phase 3 Task 7 Step 3-4.2.1 — Test Matrix

## 测试矩阵

### Step 3-4.2.1 新增/修改测试

| # | 测试名 | 文件 | 类别 | 状态 | 说明 |
|---|--------|------|------|------|------|
| 1 | `test_reconcile_repairs_after_sqlite_deletion_failure` | test_task1_reconcile_deletes_stale.py | FAULT_INJECTION | ✅ NEW | SQLite 删除失败后 reconcile 修复 stale 记录 |
| 2 | `test_candidate_event_partial_failure_no_residue` | test_task2_sqlite_transaction.py | FAULT_INJECTION | ✅ MODIFIED | 改用 SQLite trigger 替代替换生产方法 |
| 3 | `test_decision_event_partial_failure_no_residue` | test_task2_sqlite_transaction.py | FAULT_INJECTION | ✅ MODIFIED | 改用 SQLite trigger 替代替换生产方法 |
| 4 | `test_candidate_commit_failure_state` | test_task2_sqlite_transaction.py | FAULT_INJECTION | ✅ NEW | commit 失败后 SQLite 无残留 + JSON 回滚 |
| 5 | `test_decision_commit_failure_state` | test_task2_sqlite_transaction.py | FAULT_INJECTION | ✅ NEW | Decision commit 失败后 SQLite 无残留 + JSON 回滚 |
| 6 | `test_submit_override_update_returns_none_rolls_back_and_raises` | test_task3_service_update_none.py | REGRESSION | ✅ NEW | update() 返回 None 时回滚 + 抛 ValueError |
| 7 | `test_sqlite_failure_no_old_record_raises_original` | test_task3_manifest_recovery.py | FAULT_INJECTION | ✅ MODIFIED | 真正的 old_record=None 场景 |

### Step 3-4.2 原有测试（回归验证）

| # | 测试名 | 文件 | 状态 |
|---|--------|------|------|
| 8 | `test_reconcile_deletes_stale_candidates` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 9 | `test_reconcile_deletes_stale_decisions` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 10 | `test_reconcile_deletes_stale_events` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 11 | `test_reconcile_does_not_delete_unrelated_assets` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 12 | `test_reconcile_idempotent` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 13 | `test_reconcile_reports_deleted_count` | test_task1_reconcile_deletes_stale.py | ✅ PASS |
| 14 | `test_candidate_and_event_atomic_success` | test_task2_sqlite_transaction.py | ✅ PASS |
| 15 | `test_decision_and_event_atomic_success` | test_task2_sqlite_transaction.py | ✅ PASS |
| 16 | `test_json_rollback_failure_raises_recovery_error` | test_task2_sqlite_transaction.py | ✅ PASS |
| 17 | `test_decision_json_rollback_failure_raises_recovery_error` | test_task2_sqlite_transaction.py | ✅ PASS |
| 18 | `test_sqlite_failure_all_three_tables_consistent` | test_task2_sqlite_transaction.py | ✅ PASS |
| 19 | `test_sqlite_failure_manifest_recovery_success` | test_task3_manifest_recovery.py | ✅ PASS |
| 20 | `test_sqlite_failure_manifest_recovery_failure_raises` | test_task3_manifest_recovery.py | ✅ PASS |
| 21 | `test_manifest_recovery_error_contains_both_errors` | test_task3_manifest_recovery.py | ✅ PASS |
| 22 | `test_update_returns_none_for_missing_asset` | test_task3_manifest_recovery.py | ✅ PASS |

### Step 3-4.1 回归测试

| # | 测试名 | 文件 | 状态 |
|---|--------|------|------|
| 23 | `test_rollback_candidate_syncs_sqlite` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 24 | `test_rollback_decision_syncs_sqlite` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 25 | `test_rollback_json_failure_raises` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 26 | `test_sqlite_delete_failure_does_not_block_json_rollback` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 27 | `test_reconcile_restores_sqlite_from_json` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 28 | `test_rollback_then_reconcile_consistency` | test_p0_1_rollback_sqlite_sync.py | ✅ PASS |
| 29 | `test_sqlite_failure_restores_manifest` | test_p0_2_manifest_partial_success.py | ✅ PASS |
| 30 | `test_manifest_save_failure_no_sqlite_update` | test_p0_2_manifest_partial_success.py | ✅ PASS |
| 31 | `test_normal_update_both_succeed` | test_p0_2_manifest_partial_success.py | ✅ PASS |
| 32 | `test_sqlite_failure_manifest_unchanged_content` | test_p0_2_manifest_partial_success.py | ✅ PASS |
| 33 | `test_reconcile_after_partial_failure` | test_p0_2_manifest_partial_success.py | ✅ PASS |
| 34 | `test_add_candidate_sqlite_failure_rolls_back_json` | test_p0_3_history_write_exception.py | ✅ PASS |
| 35 | `test_add_decision_sqlite_failure_rolls_back_json` | test_p0_3_history_write_exception.py | ✅ PASS |
| 36 | `test_add_candidate_sqlite_failure_raises_error` | test_p0_3_history_write_exception.py | ✅ PASS |
| 37 | `test_add_decision_sqlite_failure_raises_error` | test_p0_3_history_write_exception.py | ✅ PASS |
| 38 | `test_normal_write_both_succeed` | test_p0_3_history_write_exception.py | ✅ PASS |
| 39 | `test_sqlite_failure_json_sqlite_consistency` | test_p0_3_history_write_exception.py | ✅ PASS |
| 40 | `test_concurrent_submit_only_one_succeeds` | test_p1_2_concurrency.py | ✅ PASS |
| 41 | `test_no_two_valid_override_decisions` | test_p1_2_concurrency.py | ✅ PASS |
| 42 | `test_manifest_final_classification_matches_success` | test_p1_2_concurrency.py | ✅ PASS |
| 43 | `test_history_sqlite_consistency_after_concurrency` | test_p1_2_concurrency.py | ✅ PASS |

## 汇总

| 类别 | 数量 |
|------|------|
| 新增测试 | 4 |
| 修改测试 | 3 |
| 回归测试通过 | 36 |
| **总计** | **43 passed, 0 failed** |

## 故障注入技术

| 技术 | 使用场景 |
|------|----------|
| SQLite trigger (`CREATE TRIGGER ... RAISE(ABORT)`) | Event INSERT 失败（测试3, 4） |
| Monkey-patch `DatabaseConnection.__exit__` | commit 失败（测试8, 9） |
| Monkey-patch `manifest_repo.crud.update` | update() 返回 None（测试6） |
| Monkey-patch `repo.read` + 不创建 manifest 文件 | old_record 为 None（测试7） |
| Monkey-patch `_upsert_db_entry` | SQLite 写入失败（测试1, 5, 7） |
