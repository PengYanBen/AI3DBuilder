# P1 Fix Follow-up Report

**修复日期**: 2026-12-08  
**修复范围**: Phase 3 Task 7 Step 3-4.2.2 — P1 Fix Follow-up（第二轮可靠性修复）  
**基线提交**: a87e2a2 (P1 Recovery Reliability — 4项P1缺陷修复+10项故障注入测试)

---

## 1. 每项缺陷根因

### Task 1: SQLite UPDATE 零行成功问题

**位置**: `classification_history_repository.py:766-781` (修复前)

**根因**: `conn.execute("UPDATE assets SET ... WHERE asset_id = ?")` 没有检查 `cursor.rowcount`。当 SQLite assets 表中不存在目标 asset_id 时，UPDATE 语句成功执行但影响 0 行，`recovered += 1` 仍然递增，标记文件被删除——系统误报恢复成功。

**修复前行为**: UPDATE rowcount == 0 → recovered += 1 → 标记删除 → 误报成功  
**修复后行为**: UPDATE rowcount == 0 → recovery_failed += 1 → 标记保留 → 正确报告失败

### Task 2: Recovery Pending 删除失败静默吞掉问题

**位置**: `classification_history_repository.py:787-789` (修复前)

**根因**: `except OSError: pass` 静默吞掉标记删除失败。恢复已成功（SQLite assets 已同步），但标记删除失败时，系统不报告清理失败，调用方无法知道标记仍然存在。下次 Reconcile 会重复执行恢复操作（虽然幂等，但浪费资源且无法诊断清理问题）。

**修复前行为**: 删除失败 → 静默吞掉 → 无任何报告  
**修复后行为**: 删除失败 → `recovery_cleanup_failed += 1` → 结构化报告清理失败

### Task 3: 损坏 Recovery Pending 文件被静默忽略问题

**位置**: `recovery_pending.py:88-89, 130-131` (修复前)

**根因**: `get_recovery_pending` 对 `JSONDecodeError/IOError` 返回 `None`（等同于"不存在"），`get_all_recovery_pending` 对损坏文件 `pass`（完全忽略）。损坏的标记文件被当成不存在，Reconcile 无法发现和报告损坏标记。

**修复前行为**: 标记损坏 → 返回 None / 忽略 → 等同于不存在  
**修复后行为**: 标记损坏 → 抛出 `RecoveryPendingCorruptedError` / 返回 `corrupted_list` → Reconcile 报告 `corrupted_markers`

### Task 4: Manifest 结构和身份验证

**位置**: `classification_history_repository.py:758-763` (修复前)

**根因**: `load_manifest` 仅解析 JSON，不验证结构。恢复代码直接使用 `record.get("classification", {})` 和 `record["asset_id"]`，没有验证：
- record 是否为字典
- asset_id 是否存在且与 Recovery Pending 中的一致
- classification 是否为字典
- 需要同步的字段是否具有合法类型

**修复前行为**: Manifest 结构错误 → 使用默认值伪造恢复 → 误报成功  
**修复后行为**: Manifest 结构错误 → recovery_failed += 1 → 标记保留 → 正确报告失败

---

## 2. 修改文件及关键位置

| 文件 | 修改类型 | 关键位置 | 说明 |
|------|----------|----------|------|
| `tools/python/recovery_pending.py` | 修改 | 第 14-24 行 | 新增 `RecoveryPendingCorruptedError` 异常类 |
| `tools/python/recovery_pending.py` | 修改 | 第 78-97 行 | `get_recovery_pending` 损坏时抛出异常而非返回 None |
| `tools/python/recovery_pending.py` | 修改 | 第 114-150 行 | `get_all_recovery_pending` 返回 `(valid_list, corrupted_list)` |
| `tools/python/classifier/history/classification_history_repository.py` | 修改 | 第 737-810 行 | reconcile() 恢复标记处理段重写 |
| `tools/python/classification_ui_service.py` | 修改 | 第 278-286 行 | `_get_classification_detail` 处理 `RecoveryPendingCorruptedError` |
| `tests/phase3_task7_step3_4_2_2/test_p1_followup.py` | 新增 | 全文 | 9 项故障注入测试 |

---

## 3. 修复前后的行为对比

### Task 1: rowcount 检查

| 场景 | 修复前 | 修复后 |
|------|--------|--------|
| UPDATE 影响 1 行 | recovered += 1 ✅ | recovered += 1 ✅ |
| UPDATE 影响 0 行 | recovered += 1 ❌ (误报成功) | recovery_failed += 1 ✅ (标记保留) |

### Task 2: 删除失败报告

| 场景 | 修复前 | 修复后 |
|------|--------|--------|
| 恢复成功 + 删除成功 | recovered += 1 ✅ | recovered += 1 ✅ |
| 恢复成功 + 删除失败 | recovered += 1, 静默吞掉 ❌ | recovered += 1, recovery_cleanup_failed += 1 ✅ |

### Task 3: 损坏标记发现

| 场景 | 修复前 | 修复后 |
|------|--------|--------|
| `get_recovery_pending` 文件损坏 | 返回 None (等同于不存在) ❌ | 抛出 `RecoveryPendingCorruptedError` ✅ |
| `get_all_recovery_pending` 文件损坏 | pass (完全忽略) ❌ | 返回 `corrupted_list` ✅ |
| Reconcile 损坏标记报告 | 无 ❌ | `corrupted_markers` 计数 ✅ |

### Task 4: Manifest 验证

| 场景 | 修复前 | 修复后 |
|------|--------|--------|
| Manifest 是字典 + asset_id 匹配 | 正常恢复 ✅ | 正常恢复 ✅ |
| Manifest 不是字典 | 使用默认值伪造恢复 ❌ | recovery_failed += 1 ✅ |
| asset_id 不匹配 | 使用错误 asset_id 恢复 ❌ | recovery_failed += 1 ✅ |
| classification 不是字典 | 使用默认值伪造恢复 ❌ | recovery_failed += 1 ✅ |

### Reconcile 返回值变化

| 字段 | 修复前 | 修复后 |
|------|--------|--------|
| `recovered` | ✅ | ✅ |
| `recovery_failed` | ✅ | ✅ |
| `recovery_cleanup_failed` | ❌ 不存在 | ✅ 新增 |
| `corrupted_markers` | ❌ 不存在 | ✅ 新增 |

---

## 4. T11-T17 故障注入细节

### T11: SQLite 中不存在目标 asset_id

**故障注入**: P0 故障后，从 SQLite assets 表中 DELETE 目标 asset 行  
**预期**: recovery_failed >= 1, recovered == 0, 标记保留  
**实际**: ✅ 通过

### T12: UPDATE rowcount 为 0

**故障注入**: P0 故障后，从 SQLite assets 表中 DELETE 目标 asset 行  
**预期**: rowcount == 0 → recovery_failed, 标记保留  
**实际**: ✅ 通过  
**注**: T11 和 T12 验证同一底层机制（rowcount == 0），但 T12 专注于 rowcount 检查逻辑本身

### T13: 删除 Recovery Pending 失败

**故障注入**: mock `delete_recovery_pending` 抛出 `OSError`  
**预期**: recovered >= 1 (SQLite 恢复成功), recovery_cleanup_failed >= 1 (清理失败), 标记文件仍存在  
**实际**: ✅ 通过

### T14: Recovery Pending JSON 损坏

**故障注入**: 手动写入损坏的 JSON 内容到标记文件  
**预期**: corrupted_markers >= 1, 损坏文件不被删除/修改  
**实际**: ✅ 通过

### T15: Manifest asset_id 不匹配

**故障注入**: 修改 Manifest 文件中的 asset_id 为不同值  
**预期**: recovery_failed >= 1, recovered == 0, 标记保留  
**实际**: ✅ 通过

### T15b: Manifest 不是字典

**故障注入**: 将 Manifest 文件内容改为 JSON 数组 `["not", "a", "dict"]`  
**预期**: recovery_failed >= 1, recovered == 0, 标记保留  
**实际**: ✅ 通过

### T15c: classification 不是字典

**故障注入**: 修改 Manifest 中 classification 为字符串 `"not a dict"`  
**预期**: recovery_failed >= 1, recovered == 0, 标记保留  
**实际**: ✅ 通过

### T16: History 损坏 + Manifest 正常（拆分原 test_2）

**故障注入**: 损坏 History JSON 文件，Manifest 保持正常  
**预期**: failed >= 1 (History 损坏), recovered >= 1 (Manifest 正常恢复成功), 标记删除  
**实际**: ✅ 通过

### T17: Manifest 缺失 + History 正常（拆分原 test_2）

**故障注入**: 删除 Manifest 文件，History 保持正常  
**预期**: recovery_failed >= 1, recovered == 0, 标记保留  
**实际**: ✅ 通过

---

## 5. 原 50 个测试回归结果

全部 50 个原有测试通过，无回归。

| 测试文件 | 测试数 | 结果 |
|----------|--------|------|
| test_consecutive_idempotent.py | 5 | ✅ 全部通过 |
| test_exception_operation_consistency.py | 6 | ✅ 全部通过 |
| test_normal_operation_consistency.py | 3 | ✅ 全部通过 |
| test_p0_fix_regression.py | 10 | ✅ 全部通过 |
| test_p0_manifest_recovery_failure.py | 3 | ✅ 全部通过 |
| test_p1_recovery_reliability.py | 10 | ✅ 全部通过 |
| test_reconcile_recovery_integration.py | 10 | ✅ 全部通过 |
| test_restart_recovery.py | 3 | ✅ 全部通过 |

---

## 6. 新增测试结果

| 测试文件 | 测试数 | 结果 |
|----------|--------|------|
| test_p1_followup.py | 9 | ✅ 全部通过 |

---

## 7. 总测试数量和执行时间

| 指标 | 数值 |
|------|------|
| 总测试数 | 59 |
| PASS | 59 |
| FAIL | 0 |
| 执行时间 | 16.32s |

---

## 8. 尚存风险

### P2 级别（未修复）

| ID | 问题 | 影响 |
|----|------|------|
| RP-2 | 恢复标记文件创建失败未处理 | 磁盘空间不足时异常替换原始 ManifestRecoveryError |
| RP-3 | 同一 asset_key 的标记文件会被覆盖 | 多次 P0 故障时丢失中间诊断信息 |
| HS-2 | P0 状态下 UI 可能将未完成操作显示为成功 | 需 UI 层检查 recovery_pending 字段 |

### 测试覆盖率缺口

| 缺口 | 状态 |
|------|------|
| 恢复标记文件损坏 | ✅ 已覆盖（T14） |
| Reconcile commit 失败 | ✅ 已覆盖（P1 test_1） |
| 恢复标记文件创建失败 | ⚠️ 未覆盖（RP-2 未修复） |
| 并发 P0 故障 | ⚠️ 未覆盖 |
| Reconcile 中 Manifest 文件不存在 | ✅ 已覆盖（T17/P1 test_3） |
| UPDATE rowcount == 0 | ✅ 已覆盖（T11/T12） |
| Manifest 结构验证 | ✅ 已覆盖（T15/T15b/T15c） |
| 标记删除失败报告 | ✅ 已覆盖（T13） |
| History 损坏 + Manifest 正常 | ✅ 已覆盖（T16） |

---

## 9. 是否建议进入 Task 8

**建议**: ✅ 可以进入 Task 8

**理由**:

1. **4 项 P1 级别缺陷已全部修复**:
   - Task 1: rowcount 检查防止零行成功误报
   - Task 2: 删除失败结构化报告（recovery_cleanup_failed）
   - Task 3: 损坏标记发现和报告（corrupted_markers + RecoveryPendingCorruptedError）
   - Task 4: Manifest 结构和身份验证（dict/asset_id/classification 类型检查）

2. **59 项测试全部通过，无回归**

3. **Reconcile 返回值现在包含完整的恢复状态信息**:
   - `recovered`: 成功恢复数
   - `recovery_failed`: 恢复失败数
   - `recovery_cleanup_failed`: 清理失败数
   - `corrupted_markers`: 损坏标记数

4. **恢复标记文件生命周期管理已完善**:
   - 只在恢复成功 + rowcount == 1 时才删除标记
   - 恢复失败时标记保留供后续重试
   - 损坏标记不被删除/覆盖，被报告为 corrupted_markers
   - 清理失败被报告为 recovery_cleanup_failed

5. **尚存的 P2 级别问题不影响核心数据一致性**
