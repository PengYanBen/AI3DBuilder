# Phase 3 Task 7 Step 3-4.2.2 — 一致性测试矩阵

## 概述

本文档记录跨模块集成测试与数据一致性审计的测试矩阵，覆盖 SQLite、Manifest、History 三层数据的一致性验证。

## 测试文件与测试用例

### 1. P0 故障链测试 (`test_p0_manifest_recovery_failure.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 1 | `test_p0_manifest_recovery_failure_history_preserved_with_recovery_marker` | P0 故障链：Manifest 恢复失败后 History 保留 + 恢复标记文件创建 | ✅ 通过 |
| 2 | `test_p0_reconcile_fixes_recovery_pending` | Reconcile 能修复 P0 导致的 SQLite assets 不一致 | ✅ 通过 |
| 3 | `test_p0_instance_rebuild_identifies_recovery_pending` | 实例重建后能识别 recovery_pending 状态 | ✅ 通过 |

### 2. 正常操作一致性测试 (`test_normal_operation_consistency.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 4 | `test_single_override_all_three_layers_consistent` | 单次 Override 后三层数据一致 | ✅ 通过 |
| 5 | `test_consecutive_overrides_history_order_correct` | 连续 Override 后 History 顺序正确 | ✅ 通过 |
| 6 | `test_service_return_matches_persisted_state` | Service 返回值与持久化状态匹配 | ✅ 通过 |

### 3. 异常操作一致性测试 (`test_exception_operation_consistency.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 7 | `test_sqlite_trigger_event_insert_failure_full_state` | SQLite trigger 故障 → 事务回滚，三者一致 | ✅ 通过 |
| 8 | `test_commit_failure_full_state` | commit 失败 → SQLite 无残留，JSON 回滚 | ✅ 通过 |
| 9 | `test_manifest_save_failure_no_sqlite_update` | Manifest save 失败 → SQLite 不更新 | ✅ 通过 |
| 10 | `test_history_sqlite_failure_json_rollback_full_state` | History SQLite 失败 → JSON 回滚 | ✅ 通过 |
| 11 | `test_recovery_after_failure_then_normal_operation` | 失败后移除故障，再次操作成功 | ✅ 通过 |
| 12 | `test_manifest_update_success_sqlite_failure_manifest_restored` | Manifest save 成功 + SQLite 失败 + Manifest 恢复成功 | ✅ 通过 |

### 4. Reconcile 与 Recovery 集成测试 (`test_reconcile_recovery_integration.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 13 | `test_reconcile_repairs_sqlite_from_json` | Reconcile 从 JSON 修复 SQLite | ✅ 通过 |
| 14 | `test_reconcile_cleans_stale_sqlite_records` | Reconcile 清理 SQLite 残留 | ✅ 通过 |
| 15 | `test_reconcile_idempotent` | Reconcile 幂等性 | ✅ 通过 |
| 16 | `test_reconcile_does_not_fix_manifest` | Reconcile 不修复 Manifest 文件 | ✅ 通过 |
| 17 | `test_reconcile_empty_history_dir` | Reconcile 处理空 History 目录 | ✅ 通过 |
| 18 | `test_reconcile_multiple_assets` | Reconcile 处理多个 asset | ✅ 通过 |
| 19 | `test_reconcile_partial_failure_does_not_affect_others` | Reconcile 部分失败不影响其他 asset | ✅ 通过 |
| 20 | `test_p0_failure_then_reconcile_then_normal_operation` | P0 故障后 Reconcile + 正常操作 | ✅ 通过 |
| 21 | `test_reconcile_then_instance_rebuild` | Reconcile 后实例重建验证数据一致 | ✅ 通过 |
| 22 | `test_reconcile_fixes_sqlite_delete_failure_residue` | Reconcile 修复 SQLite 删除失败残留 | ✅ 通过 |

### 5. 连续操作与幂等性测试 (`test_consecutive_idempotent.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 23 | `test_sequence_a_consecutive_overrides_order` | 连续 Override 操作顺序 | ✅ 通过 |
| 24 | `test_sequence_b_idempotent_request_id` | 幂等 request_id | ✅ 通过 |
| 25 | `test_sequence_c_exception_then_continue` | 异常后继续操作 | ✅ 通过 |
| 26 | `test_sequence_d_multiple_failures_then_success` | 多次失败后成功 | ✅ 通过 |
| 27 | `test_sequence_e_version_conflict` | 版本冲突 | ✅ 通过 |

### 6. 应用重启与持久化恢复测试 (`test_restart_recovery.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 28 | `test_normal_restart_data_integrity` | 正常重启数据完整性 | ✅ 通过 |
| 29 | `test_restart_then_continue_operation` | 重启后继续操作 | ✅ 通过 |
| 30 | `test_p0_failure_then_restart_then_operation` | P0 故障后重启 + Reconcile + 正常操作 | ✅ 通过 |

### 7. P0 修复回归测试 (`test_p0_fix_regression.py`)

| # | 测试名称 | 验证内容 | 状态 |
|---|----------|----------|------|
| 31 | `test_scenario_1_normal_override_three_layers_consistent` | 正常 Override 三层一致 | ✅ 通过 |
| 32 | `test_scenario_2_sqlite_failure_manifest_recovery_success` | SQLite 失败 + Manifest 恢复成功 | ✅ 通过 |
| 33 | `test_scenario_3_sqlite_failure_manifest_recovery_failure_records_pending` | SQLite 失败 + Manifest 恢复失败 → 记录未完成状态 | ✅ 通过 |
| 34 | `test_scenario_4_history_not_silently_lost` | History 不会静默丢失 | ✅ 通过 |
| 35 | `test_scenario_5_reconcile_identifies_and_handles_pending` | Reconcile 识别并处理未完成操作 | ✅ 通过 |
| 36 | `test_scenario_6_instance_rebuild_identifies_pending` | 实例重建后识别未完成操作 | ✅ 通过 |
| 37 | `test_scenario_7_recovery_completes_after_fault_removed` | 故障解除后恢复流程成功 | ✅ 通过 |
| 38 | `test_scenario_8_three_layers_consistent_after_recovery` | 恢复完成后三层一致 | ✅ 通过 |
| 39 | `test_scenario_9_next_override_after_recovery` | 恢复后可正常执行下一次 Override | ✅ 通过 |
| 40 | `test_scenario_10_repeated_reconcile_no_duplicates` | 重复 Reconcile 不产生重复记录 | ✅ 通过 |

## 测试统计

| 维度 | 数量 |
|------|------|
| 测试文件 | 7 |
| 测试用例总数 | 40 |
| 通过 | 40 |
| 失败 | 0 |
| 通过率 | 100% |

## 三层数据一致性覆盖矩阵

| 场景 | Manifest | History JSON | SQLite Candidate/Decision | SQLite assets | 恢复标记 |
|------|----------|-------------|--------------------------|---------------|----------|
| 正常 Override | ✅ 新值 | ✅ 有记录 | ✅ 有记录 | ✅ 新值 | N/A |
| SQLite 失败 + Manifest 恢复成功 | ✅ 旧值 | ✅ 回滚 | ✅ 回滚 | ✅ 旧值 | N/A |
| SQLite 失败 + Manifest 恢复失败 | ✅ 新值 | ✅ 保留 | ✅ 保留 | ⚠️ 旧值 | ✅ 存在 |
| Reconcile 修复恢复 | ✅ 新值 | ✅ 保留 | ✅ 重建 | ✅ 新值 | ✅ 已删除 |
| 实例重建识别恢复 | ✅ 新值 | ✅ 保留 | ✅ 保留 | ⚠️ 旧值 | ✅ 存在 |
| 重复 Reconcile | ✅ 不变 | ✅ 不变 | ✅ 不变 | ✅ 不变 | ✅ 不变 |
