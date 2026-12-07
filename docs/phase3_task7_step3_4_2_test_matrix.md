# Phase 3 Task 7 Step 3-4.2 — Test Matrix

## 测试矩阵

**日期**: 2026-12-07  
**状态**: PASS  

---

## 测试文件概览

| 测试文件 | 测试类别 | 测试数量 |
|----------|----------|----------|
| `test_task1_reconcile_deletes_stale.py` | INTEGRATION_TEST | 6 |
| `test_task2_sqlite_transaction.py` | FAULT_INJECTION | 7 |
| `test_task3_manifest_recovery.py` | FAULT_INJECTION | 5 |
| **合计** | | **18** |

---

## Task 1 — Reconcile 删除多余 SQLite 记录

| # | 测试名 | 类别 | 验证内容 | 结果 |
|---|--------|------|----------|------|
| 1 | `test_reconcile_deletes_stale_candidates` | INTEGRATION_TEST | JSON 删除 candidate 后 reconcile 清理 SQLite 中的多余 candidate 记录 | PASS |
| 2 | `test_reconcile_deletes_stale_decisions` | INTEGRATION_TEST | JSON 删除 decision 后 reconcile 清理 SQLite 中的多余 decision 记录 | PASS |
| 3 | `test_reconcile_deletes_stale_events` | INTEGRATION_TEST | JSON 删除 event 后 reconcile 清理 SQLite 中的多余 event 记录 | PASS |
| 4 | `test_reconcile_does_not_delete_unrelated_assets` | INTEGRATION_TEST | reconcile 不影响没有对应 JSON 文件的 asset_key 的 SQLite 记录 | PASS |
| 5 | `test_reconcile_idempotent` | INTEGRATION_TEST | 重复 reconcile 幂等（第二次不产生新的删除） | PASS |
| 6 | `test_reconcile_reports_deleted_count` | INTEGRATION_TEST | reconcile 返回值包含 deleted 计数 | PASS |

---

## Task 2 — Partial SQLite Write Failures（故障注入）

| # | 测试名 | 类别 | 验证内容 | 结果 |
|---|--------|------|----------|------|
| 1 | `test_candidate_and_event_atomic_success` | UNIT_TEST | Candidate + Event 在同一事务中正常写入（两者都存在） | PASS |
| 2 | `test_decision_and_event_atomic_success` | UNIT_TEST | Decision + Event 在同一事务中正常写入（两者都存在） | PASS |
| 3 | `test_candidate_event_partial_failure_no_residue` | FAULT_INJECTION | Candidate INSERT 成功但 Event INSERT 失败 → SQLite 无残留（事务回滚） | PASS |
| 4 | `test_decision_event_partial_failure_no_residue` | FAULT_INJECTION | Decision INSERT 成功但 Event INSERT 失败 → SQLite 无残留（事务回滚） | PASS |
| 5 | `test_json_rollback_failure_raises_recovery_error` | FAULT_INJECTION | JSON 回滚失败抛出 ClassificationHistoryRecoveryError（包含原始错误和恢复错误） | PASS |
| 6 | `test_decision_json_rollback_failure_raises_recovery_error` | FAULT_INJECTION | Decision 的 JSON 回滚失败抛出 ClassificationHistoryRecoveryError | PASS |
| 7 | `test_sqlite_failure_all_three_tables_consistent` | FAULT_INJECTION | SQLite 失败后 JSON 和三张 SQLite 表（candidates, decisions, events）一致 | PASS |

---

## Task 3 — Manifest Recovery Failure Handling（故障注入）

| # | 测试名 | 类别 | 验证内容 | 结果 |
|---|--------|------|----------|------|
| 1 | `test_sqlite_failure_manifest_recovery_success` | FAULT_INJECTION | SQLite 失败 + Manifest 恢复成功 → 抛出原始 SQLite 异常，Manifest 已恢复 | PASS |
| 2 | `test_sqlite_failure_manifest_recovery_failure_raises` | FAULT_INJECTION | SQLite 失败 + Manifest 恢复失败 → 抛出 ManifestRecoveryError | PASS |
| 3 | `test_manifest_recovery_error_contains_both_errors` | FAULT_INJECTION | ManifestRecoveryError 包含原始错误和恢复错误的诊断信息 | PASS |
| 4 | `test_update_returns_none_for_missing_asset` | UNIT_TEST | update() 对不存在的资产返回 None | PASS |
| 5 | `test_sqlite_failure_no_old_record_raises_original` | FAULT_INJECTION | SQLite 失败时恢复成功后抛出原始异常（不抛出 ManifestRecoveryError） | PASS |

---

## 回归测试（Step 3-4.1）

| 测试文件 | 测试数量 | 结果 |
|----------|----------|------|
| `test_p0_1_rollback_sqlite_sync.py` | 6 | PASS |
| `test_p0_2_manifest_partial_success.py` | 5 | PASS |
| `test_p0_3_history_write_exception.py` | 6 | PASS |
| `test_p1_2_concurrency.py` | 4 | PASS |
| **合计** | **21** | **PASS** |

---

## 故障注入方法说明

| 故障类型 | 注入方式 | 说明 |
|----------|----------|------|
| SQLite 完全失败 | `repo.db_path = "/nonexistent/path/db.sqlite"` | 让整个 SQLite 操作失败 |
| Event INSERT 失败 | 自定义 `_upsert_candidate_and_event_to_db` 方法 | 先执行 Candidate INSERT，再抛出异常模拟 Event INSERT 失败 |
| JSON 回滚失败 | `MagicMock(side_effect=IOError(...))` 替换 `_rollback_*_from_json` | 让 JSON 回滚方法抛出异常 |
| Manifest 恢复失败 | 选择性 `save_manifest` mock（第一次成功，第二次失败） | 让保存新值成功但恢复旧值失败 |
| SQLite upsert 失败 | `MagicMock(side_effect=sqlite3.OperationalError(...))` 替换 `_upsert_db_entry` | 让 SQLite upsert 操作抛出异常 |

---

## 最终状态

**PASS** — 所有 39 项测试（21 项回归 + 18 项新测试）全部通过。
