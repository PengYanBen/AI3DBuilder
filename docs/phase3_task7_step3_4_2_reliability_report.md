# Phase 3 Task 7 Step 3-4.2 — Recovery Completeness & Transaction Integrity

## 可靠性修复报告

**日期**: 2026-12-07  
**状态**: PASS  
**前置**: Step 3-4.1 已完成并提交（commit d657a21）

---

## 修改的源文件

| 文件 | 修改内容 |
|------|----------|
| `tools/python/classifier/history/classification_history_repository.py` | Task 1 + Task 2 |
| `tools/python/manifest_repository.py` | Task 3 |

---

## Task 1 — 修复 History SQLite Reconciliation

### 问题根因

`reconcile()` 方法（原 line 449-496）只做 upsert 操作，不删除 SQLite 中不存在于权威 History JSON 的多余记录。当 JSON 中删除了某个 candidate/decision/event 后，reconcile 后 SQLite 中仍然保留旧记录，导致 SQLite 索引与 JSON 权威源不一致。

### 恢复策略

1. **收集 JSON 中的所有 ID**：遍历所有 JSON 文件，收集每个 asset_key 对应的 candidate_id、decision_id、event_id 集合
2. **Upsert JSON 记录到 SQLite**：对每个 JSON 文件中的记录执行 upsert 操作
3. **删除多余 SQLite 记录**：对有对应 JSON 文件的 asset_key，删除 SQLite 中该 asset_key 下但 JSON 中不存在的记录（candidates、decisions、events 三张表）
4. **不影响无关资产**：只处理有对应 JSON 文件的 asset_key，不删除其他 asset_key 的 SQLite 记录

### 代码修改

- **新增 `_delete_stale_sqlite_records()` 方法**：接收 asset_keys、json_candidate_ids、json_decision_ids、json_event_ids 四个集合，删除 SQLite 中存在于指定 asset_keys 但不存在于 JSON 记录中的多余记录
- **重写 `reconcile()` 方法**：在原有 upsert 逻辑基础上，增加收集 JSON ID 集合和调用 `_delete_stale_sqlite_records()` 的逻辑，返回值从 `{"synced": N, "failed": N}` 改为 `{"synced": N, "deleted": N, "failed": N}`

---

## Task 2 — 修复 Partial SQLite Write Failures

### 问题根因

`add_candidate()` 中 `_upsert_candidate_to_db()` 和 `_upsert_event_to_db()` 是两个独立的 `DatabaseConnection` 上下文管理器调用，即两个独立的事务。如果 candidate upsert 成功但 event upsert 失败，SQLite 中有 candidate 但没有对应的 event，导致数据不一致。`add_decision()` 同样存在此问题。

此外，JSON 回滚失败时只抛出 `ClassificationHistoryError`，不包含原始 SQLite 错误信息，导致诊断困难。

### 恢复策略

1. **事务性写入**：将 Candidate + Event 的 SQLite 写入包在同一个 `DatabaseConnection` 事务中，要么两者都成功，要么两者都不写入
2. **双错误异常**：JSON 回滚失败时抛出 `ClassificationHistoryRecoveryError`，包含原始 SQLite 错误和 JSON 回滚错误
3. **不静默吞掉恢复异常**：确保恢复失败的信息不会丢失

### 代码修改

- **新增 `ClassificationHistoryRecoveryError` 异常类**：继承 `ClassificationHistoryError`，包含 `original_error` 和 `recovery_error` 两个属性
- **新增 `_upsert_candidate_and_event_to_db()` 方法**：在同一个 `DatabaseConnection` 事务中执行 Candidate + Event 的 upsert
- **新增 `_upsert_decision_and_event_to_db()` 方法**：在同一个 `DatabaseConnection` 事务中执行 Decision + Event 的 upsert
- **修改 `add_candidate()`**：使用 `_upsert_candidate_and_event_to_db()` 替代两个独立调用；SQLite 失败时 JSON 回滚也失败则抛出 `ClassificationHistoryRecoveryError`
- **修改 `add_decision()`**：使用 `_upsert_decision_and_event_to_db()` 替代两个独立调用；SQLite 失败时 JSON 回滚也失败则抛出 `ClassificationHistoryRecoveryError`

---

## Task 3 — 修复 Manifest Recovery Failure Handling

### 问题根因

`AssetRepository.update()` 中 SQLite 失败时尝试恢复 Manifest JSON，但恢复失败被 `pass` 静默忽略，只重新抛出原始 SQLite 异常。Service 层无法知道 Manifest 恢复也失败了，可能导致数据不一致且无法诊断。

### 恢复策略

1. **保留原始 SQLite 同步异常**
2. **显式捕获 Manifest 恢复失败**
3. **抛出包含两个错误的专用恢复异常 `ManifestRecoveryError`**
4. **永不静默忽略恢复失败**

### 代码修改

- **新增 `ManifestRecoveryError` 异常类**：包含 `original_error`、`recovery_error`、`asset_id` 三个属性
- **修改 `AssetRepository.update()`**：将 `except Exception: ... pass` 改为 `except Exception as sqlite_err: ... except Exception as recovery_err: raise ManifestRecoveryError(...)`

---

## 测试命令和实际结果

### 回归测试（Step 3-4.1）

```bash
python -m pytest tests/phase3_task7_step3_4_1/ -v
```

**结果**: 21 项全部通过 ✅

### 新测试（Step 3-4.2）

```bash
python -m pytest tests/phase3_task7_step3_4_2/ -v
```

**结果**: 18 项全部通过 ✅

### 完整回归测试

```bash
python -m pytest tests/phase3_task7_step3_4_1/ tests/phase3_task7_step3_4_2/ -v
```

**结果**: 39 项全部通过 ✅

---

## 剩余限制

1. **reconcile() 的删除范围**：只删除有对应 JSON 文件的 asset_key 下的多余 SQLite 记录，不删除没有 JSON 文件的 asset_key 的 SQLite 记录。这是设计决策——没有 JSON 文件的 asset_key 的 SQLite 记录可能是其他资产的数据，不应被清理。
2. **事务性写入的粒度**：Candidate + Event 和 Decision + Event 分别在同一事务中，但跨多个 add_candidate/add_decision 调用不是事务性的。这是设计决策——每个 add_candidate/add_decision 是独立的操作单元。
3. **ManifestRecoveryError 不自动修复**：抛出 `ManifestRecoveryError` 后，Manifest JSON 可能处于不一致状态（新值已写入但恢复失败）。调用者需要手动诊断和修复。这是设计决策——自动修复可能导致更严重的数据损坏。
