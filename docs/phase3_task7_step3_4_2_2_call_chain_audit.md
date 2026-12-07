# Phase 3 Task 7 Step 3-4.2.2 — 完整数据调用链审计报告

## 一、审计范围

### 检查的模块

| 模块 | 文件路径 | 关键类/方法 |
|------|----------|-------------|
| UI 层 — Inspector | `addons/ai3d_builder/browser/classification_inspector.gd` | `ClassificationInspector` |
| UI 层 — Editor | `addons/ai3d_builder/browser/classification_editor.gd` | `ClassificationEditor` |
| UI 层 — Bridge | `addons/ai3d_builder/browser/asset_repository_bridge.gd` | `AssetRepositoryBridge` |
| Service 层 | `tools/python/classification_ui_service.py` | `ClassificationUIService` |
| Manifest Repository | `tools/python/manifest_repository.py` | `AssetRepository` (CRUD) |
| Manifest Writer | `tools/python/manifest_writer.py` | `save_manifest`, `load_manifest`, `validate_manifest_record` |
| History Repository | `tools/python/classifier/history/classification_history_repository.py` | `ClassificationHistoryRepository` |
| Database | `tools/python/database.py` | `DatabaseConnection`, `DatabaseMigration` |

### 检查的调用链

#### 调用链 A：查询分类详情 (get_classification_detail)

```
ClassificationInspector.show_classification(asset_id)
  → AssetRepositoryBridge.get_classification_detail_async(asset_id, callback)
    → WorkerThreadPool → _python_service_task(request_path, callback)
      → subprocess: python classification_ui_service.py --request-file ... --project-root ...
        → ClassificationUIService.handle_request(request)
          → _get_classification_detail(params)
            → _get_asset_key(asset_id)
              → manifest_repo.crud.read(asset_id)                    [Manifest JSON 读取]
              → _generate_asset_key(library_id, relative_path)
            → manifest_repo.crud.read(asset_id)                      [Manifest JSON 读取]
            → history_repo.get_candidates(asset_key)                 [History JSON 读取]
            → history_repo.get_decisions(asset_key)                  [History JSON 读取]
            → history_repo.get_events(asset_key)                     [History JSON 读取]
            → resolver.resolve(candidates, decisions)                [内存计算]
            → 回退：manifest.get("classification")                   [Manifest JSON]
```

**数据来源**: Manifest JSON + History JSON（两者都是文件读取，不涉及 SQLite）

#### 调用链 B：提交人工覆盖 (submit_override)

```
ClassificationEditor._on_submit_pressed()
  → AssetRepositoryBridge.submit_override_async(asset_id, ..., expected_version, callback)
    → WorkerThreadPool → _python_service_task(request_path, callback)
      → subprocess: python classification_ui_service.py --request-file ... --project-root ...
        → ClassificationUIService.handle_request(request)
          → _submit_override(params)
            → _get_asset_key(asset_id)                                [Manifest JSON 读取]
            → _AssetLock.acquire()                                    [文件锁]
            → manifest_repo.crud.read(asset_id)                       [Manifest JSON 读取]
            → request_id 幂等检查
            → _compute_current_version(asset_key, manifest)
              → history_repo.get_decisions(asset_key)                 [History JSON 读取]
              → 或 manifest.review.reviewed_at
            → 版本冲突检查
            → history_repo.add_candidate(candidate)
              → _save_history(asset_key, history)                     [History JSON 写入]
              → _upsert_candidate_and_event_to_db(candidate, event)   [SQLite 事务写入]
              → 失败时：_rollback_candidate_from_json                 [History JSON 回滚]
            → history_repo.add_decision(decision, source, asset_id)
              → _save_history(asset_key, history)                     [History JSON 写入]
              → _upsert_decision_and_event_to_db(decision, event)     [SQLite 事务写入]
              → 失败时：_rollback_decision_from_json                 [History JSON 回滚]
            → manifest_repo.crud.update(asset_id, manifest_updates)
              → save_manifest(record, manifest_path)                  [Manifest JSON 写入]
              → _upsert_db_entry(record, manifest_path)               [SQLite 写入]
              → SQLite 失败时：save_manifest(old_record, ...)         [Manifest JSON 恢复]
              → 恢复失败时：raise ManifestRecoveryError
            → 如果 update() 返回 None:
              → _rollback_decision(asset_key, decision_id)            [History JSON + SQLite 回滚]
              → _rollback_candidate(asset_key, candidate_id)          [History JSON + SQLite 回滚]
              → raise ValueError
            → 如果 update() 抛异常:
              → _rollback_decision(asset_key, decision_id)            [History JSON + SQLite 回滚]
              → _rollback_candidate(asset_key, candidate_id)          [History JSON + SQLite 回滚]
              → raise
            → _AssetLock.release()
```

#### 调用链 C：Reconcile

```
ClassificationHistoryRepository.reconcile()
  → 遍历 history_dir/*.json
  → 对每个 JSON 文件:
    → _upsert_candidate_to_db(candidate)    [独立 SQLite 事务]
    → _upsert_decision_to_db(decision)      [独立 SQLite 事务]
    → _upsert_event_to_db(event)            [独立 SQLite 事务]
  → _delete_stale_sqlite_records(...)       [独立 SQLite 事务]
```

---

## 二、检查项结果

### 检查项 1: UI 是否正确处理 Service 返回值

**结论**: ✅ 正确

`ClassificationEditor._on_override_result()` (classification_editor.gd:498-538) 正确处理了三种情况：
- `status == "ok"`: 更新 `_current_classification` 和 `_current_version`
- `error_code == "CONFLICT"`: 显示冲突警告，更新到最新数据
- 其他错误: 显示错误信息

`ClassificationInspector._on_classification_loaded()` (classification_inspector.gd:229-251) 正确处理了成功和失败。

### 检查项 2: Service 是否正确处理 Repository 的成功、失败和异常

**结论**: ⚠️ 存在风险

`_submit_override()` 中：
- `add_candidate` 失败：异常直接向上传递（没有回滚，因为还没有 Decision 或 Manifest 更改）✅
- `add_decision` 失败：回滚 Candidate ✅
- `manifest_repo.crud.update()` 抛异常：回滚 Decision + Candidate ✅
- `manifest_repo.crud.update()` 返回 None：回滚 Decision + Candidate ✅

**风险**: 如果 `update()` 中 `save_manifest` 成功但 `_upsert_db_entry` 失败且 Manifest 恢复也失败，`ManifestRecoveryError` 被抛出。`_submit_override` 回滚 History（Decision + Candidate），但 **Manifest 已经是新值且恢复失败**，不会被回滚。这导致 Manifest 和 History 不一致。

### 检查项 3: Repository 是否正确处理 SQLite 事务

**结论**: ✅ 正确

`ClassificationHistoryRepository`:
- `_upsert_candidate_and_event_to_db()`: Candidate + Event 在同一 `DatabaseConnection` 事务中 ✅
- `_upsert_decision_and_event_to_db()`: Decision + Event 在同一 `DatabaseConnection` 事务中 ✅
- `DatabaseConnection.__exit__`: `exc_type is None` 时 commit，否则 rollback ✅

`AssetRepository`:
- `_upsert_db_entry()`: 单个 `DatabaseConnection` 事务 ✅
- `update()`: `save_manifest` + `_upsert_db_entry` 不在同一事务中（无法实现跨文件系统+SQLite 事务），但有恢复机制 ✅

### 检查项 4: Manifest 写入失败时是否存在恢复机制

**结论**: ✅ 存在，但有边界情况

`AssetRepository.update()` (manifest_repository.py:96-148):
- `save_manifest` 成功但 `_upsert_db_entry` 失败时：
  - `old_record is not None`: 尝试 `save_manifest(old_record, ...)` 恢复 ✅
  - 恢复成功：抛出原始 SQLite 异常 ✅
  - 恢复失败：抛出 `ManifestRecoveryError` ✅
- `old_record is None`: 不尝试恢复，直接抛出原始异常 ✅

**边界情况**: `old_record is None` 时，`save_manifest` 已经执行（创建了新文件），但 SQLite 失败后不恢复。Manifest 文件存在（新值），SQLite 未同步。但此场景在正常流程中不应发生（`read()` 从文件读取，文件不存在则返回 None，`update()` 直接返回 None 不执行 `save_manifest`）。

### 检查项 5: History 写入失败时是否会造成状态不一致

**结论**: ✅ 不一致风险已处理

`ClassificationHistoryRepository.add_candidate()`:
- JSON 保存成功但 SQLite 失败：从 JSON 回滚 ✅
- JSON 回滚也失败：抛出 `ClassificationHistoryRecoveryError` ✅

`ClassificationHistoryRepository.add_decision()`:
- 同上 ✅

### 检查项 6: 是否存在数据库已经提交，但文件没有同步的情况

**结论**: ⚠️ 存在风险

**场景 1**: `manifest_repo.crud.update()` 中 `save_manifest` 成功但 `_upsert_db_entry` 失败。Manifest 文件已更新（新值），SQLite 未同步（旧值）。恢复机制会尝试恢复 Manifest 到旧值。

**场景 2**: `_submit_override` 中 History SQLite 写入成功，但 Manifest `save_manifest` 失败。SQLite 中有 Candidate/Decision，但 Manifest 未更新。`_submit_override` 会回滚 History（包括 SQLite 中的记录）。

**场景 3**: 进程崩溃。SQLite 已 commit，但 Manifest 文件未写入。重启后 SQLite 有记录但 Manifest 文件不存在或为旧值。可通过 reconcile 修复 SQLite，但 Manifest 不会被自动修复。

### 检查项 7: 是否存在文件已经更新，但数据库提交失败的情况

**结论**: ⚠️ 存在风险

**场景**: `manifest_repo.crud.update()` 中 `save_manifest(record, ...)` 成功，但 `_upsert_db_entry` 失败。

**当前处理**: 尝试 `save_manifest(old_record, ...)` 恢复 Manifest 到旧值。如果恢复成功，两者一致（都是旧值）。如果恢复失败，抛出 `ManifestRecoveryError`。

**残留风险**: `ManifestRecoveryError` 抛出后，`_submit_override` 回滚 History，但 Manifest 是新值（恢复失败）。Manifest 和 History 不一致。

### 检查项 8: 是否存在异常被捕获后没有正确向上层传递的情况

**结论**: ✅ 正确传递

- `_submit_override` 中所有异常都向上传递 ✅
- `handle_request` 中 `_ConflictError` 和 `_ValidationError` 被捕获并转换为错误响应 ✅
- 其他异常被 `except Exception` 捕获，转换为错误响应 ✅
- `_rollback_candidate` 和 `_rollback_decision` 中 JSON 回滚失败时抛出异常 ✅
- `_rollback_candidate` 和 `_rollback_decision` 中 SQLite 删除失败时只记录警告（不抛出异常）— 这是设计决策，因为 SQLite 是可重建索引

### 检查项 9: 是否存在返回成功，但底层数据实际没有成功持久化的情况

**结论**: ⚠️ 存在风险

**场景**: `manifest_repo.crud.update()` 成功返回 record，但 SQLite `_upsert_db_entry` 的 commit 在 `DatabaseConnection.__exit__` 中执行。如果 commit 成功但操作系统尚未将数据刷到磁盘（WAL 模式），此时断电可能导致 SQLite 数据丢失。

**影响**: Manifest 是新值，SQLite 是旧值。可通过 reconcile 修复。

**严重级别**: P3 — 这是 SQLite WAL 模式的通用问题，不是代码缺陷。

### 检查项 10: 是否存在多个模块分别维护状态，导致状态来源不一致的情况

**结论**: ⚠️ 存在结构性风险

**状态来源**:
1. **Manifest JSON**: `classification` 字段 — 由 `AssetRepository.update()` 写入
2. **History JSON**: `candidates`, `decisions`, `events` — 由 `ClassificationHistoryRepository.add_candidate/add_decision` 写入
3. **SQLite**: `assets`, `classification_candidates`, `classification_decisions`, `classification_events` 表 — 由各 Repository 的 `_upsert_*_to_db` 写入

**当前分类的来源优先级** (`_get_classification_detail`):
1. Resolver 从 History candidates + decisions 解析
2. 回退到 Manifest JSON 的 classification 字段

**风险**: Manifest 的 `classification` 字段和 History 的 decisions 可能不一致。例如：
- `_submit_override` 中 Manifest update 成功但 History 回滚失败 → Manifest 是新值，History 没有对应 Decision
- 进程崩溃 → Manifest 和 History 可能不一致

**缓解**: Resolver 优先使用 History，所以 UI 显示的分类通常来自 History。但 Manifest 的 classification 字段可能过时。

---

## 三、识别的跨模块数据一致性风险

### P0 — Manifest update() 恢复失败后 Manifest 与 History 不一致

**场景**: `_submit_override` 中 `manifest_repo.crud.update()` 执行流程：
1. `save_manifest(record, ...)` 成功 — Manifest 文件已更新为新值
2. `_upsert_db_entry(record, ...)` 失败 — SQLite 未同步
3. `save_manifest(old_record, ...)` 恢复也失败 — Manifest 仍为新值
4. 抛出 `ManifestRecoveryError`
5. `_submit_override` 捕获异常，回滚 History（Decision + Candidate）
6. History 已回滚（没有 Override Decision），但 Manifest 的 classification 已更新为新值

**结果**: Manifest 显示新分类，但 History 中没有对应的 Override Decision。Resolver 解析 History 时找不到 Decision，可能回退到 Manifest 的 classification（新值），造成"分类已更改但没有历史记录"的不一致状态。

**影响范围**: 所有依赖 History 进行审计追踪的功能。

**根本原因**: Manifest 和 History 是两个独立的持久化系统，没有跨模块事务。`_submit_override` 在 Manifest update 失败时只回滚 History，不回滚 Manifest（因为 Manifest 的恢复已经在 `update()` 内部尝试过了）。

**修复方向**: 在 `_submit_override` 中，如果 `manifest_repo.crud.update()` 抛出 `ManifestRecoveryError`，需要尝试将 Manifest 恢复到 `previous_classification`（在 step 8 已保存）。或者在 `ManifestRecoveryError` 中包含 `old_record`，让上层可以尝试恢复。

### P1 — 进程崩溃后 Manifest 与 History 不一致

**场景**: `_submit_override` 中：
1. `history_repo.add_candidate(candidate)` 成功 — History JSON + SQLite 已写入
2. `history_repo.add_decision(decision, ...)` 成功 — History JSON + SQLite 已写入
3. 进程崩溃（在 `manifest_repo.crud.update()` 之前或之中）

**结果**: History 中有 Candidate + Decision，但 Manifest 的 classification 字段未更新。Resolver 解析 History 得到新分类，但 Manifest 仍是旧值。

**影响范围**: UI 显示的分类（来自 Resolver/History）与 Manifest 的 classification 字段不一致。

**缓解**: 重启后 `reconcile()` 可以修复 SQLite，但不会修复 Manifest。需要手动修复或增加 Manifest 同步机制。

### P1 — Manifest update() 中 old_record 为 None 时 save_manifest 已执行

**场景**: `manifest_repo.crud.update()` 中 `read()` 返回 record（通过 monkey-patch 或异常状态），但 Manifest 文件不存在（`old_record = None`）。`save_manifest(record, ...)` 创建了新文件，但 `_upsert_db_entry` 失败。由于 `old_record is None`，不尝试恢复，直接抛出原始异常。

**结果**: Manifest 文件存在（新值），SQLite 未同步。

**影响范围**: Manifest 和 SQLite 不一致。

**缓解**: 此场景在正常流程中不应发生（`read()` 从文件读取，文件不存在则返回 None）。但如果有外部进程在 `read()` 和 `save_manifest()` 之间创建了文件，可能出现此问题。

### P2 — _rollback_candidate / _rollback_decision 中 SQLite 删除失败只记录警告

**场景**: `_submit_override` 中回滚 History 时，JSON 回滚成功，但 SQLite 删除失败。

**当前处理**: 只记录警告到 stderr，不抛出异常。

**结果**: SQLite 中残留记录，JSON 中已删除。可通过 `reconcile()` 修复。

**影响范围**: SQLite 搜索索引不一致，可能返回已删除的记录。

### P2 — _get_classification_detail 中分类来源可能不一致

**场景**: History 中有 decisions 但 candidates 为空（不应该发生），Resolver 无法解析，回退到 Manifest 的 classification 字段。

**结果**: UI 显示的分类来自 Manifest，而不是 History。如果 Manifest 和 History 不一致，UI 显示的值可能不正确。

**影响范围**: UI 显示的分类可能与实际 History 不一致。

### P2 — UI 层不验证 Service 返回数据与底层持久化状态的一致性

**场景**: Service 返回 `status == "ok"`，但底层数据可能不一致（例如 Manifest 是新值但 History 已回滚）。

**当前处理**: UI 只检查 `status` 字段，不验证底层数据。

**结果**: UI 显示成功，但实际数据可能有问题。

### P3 — reconcile() 中 _upsert_*_to_db 不是事务性的

**场景**: `reconcile()` 中，对每个 JSON 文件，分别调用 `_upsert_candidate_to_db`、`_upsert_decision_to_db`、`_sert_event_to_db`。每个调用是独立的 SQLite 事务。

**结果**: 如果某个 _upsert 失败，之前的 _upsert 已提交。但 reconcile 是幂等的，可以重新执行。

---

## 四、风险汇总

| 严重级别 | 数量 | 描述 |
|----------|------|------|
| P0 | 1 | Manifest update() 恢复失败后 Manifest 与 History 不一致 |
| P1 | 2 | 进程崩溃后 Manifest 与 History 不一致；old_record 为 None 时 save_manifest 已执行 |
| P2 | 3 | SQLite 删除失败只记录警告；分类来源可能不一致；UI 不验证底层一致性 |
| P3 | 1 | reconcile() 中 _upsert 不是事务性的 |

---

## 五、建议的测试计划

### Task 2 — 数据一致性测试

1. **正常操作一致性**: 创建 → 更新 → 查询，验证 SQLite/Manifest/History 三者一致
2. **SQLite trigger 故障注入**: Event INSERT 失败，验证事务回滚
3. **commit 失障注入**: DatabaseConnection.__exit__ commit 失败，验证无残留
4. **Manifest 写入失败**: save_manifest 失败，验证 Manifest 恢复
5. **History 写入失败**: add_candidate SQLite 失败，验证 JSON 回滚
6. **连续失败**: 多次操作依次失败，验证不积累错误状态
7. **部分成功**: Manifest 成功但 History 失败（或反之），验证恢复或明确报告

### Task 3 — Reconcile 与 Recovery 集成测试

1. SQLite 有记录但 Manifest 缺少对应记录
2. Manifest 有记录但 SQLite 缺少对应记录
3. SQLite 和 Manifest 中同一记录内容不一致
4. Reconcile 重复执行（幂等性）
5. Recovery 完成后再次执行 Reconcile
6. Reconcile 执行过程中发生异常

### Task 4 — 连续操作与幂等性测试

1. 连续更新 A→B→C，验证最终状态和 History 顺序
2. 连续 Undo/Redo（如果支持）
3. 重复执行 Reconcile
4. 异常后继续操作
5. 连续失败与恢复

### Task 5 — 应用重启与持久化恢复测试

1. 实例销毁与重新初始化
2. 重启后数据不重复、不丢失
3. 重启后可继续正常操作

### Task 6 — 自动化测试质量审计

1. 检查现有测试是否使用真实 SQLite
2. 检查测试是否验证持久化结果
3. 检查测试是否验证失败后的最终状态
4. 检查测试之间是否共享数据

---

## 六、关键代码位置索引

| 功能 | 文件 | 行号 | 方法 |
|------|------|------|------|
| Service 入口 | classification_ui_service.py | 88 | `handle_request` |
| 查询分类详情 | classification_ui_service.py | 180 | `_get_classification_detail` |
| 提交人工覆盖 | classification_ui_service.py | 327 | `_submit_override` |
| Manifest update 调用 | classification_ui_service.py | 492 | `_submit_override` 内 |
| update() 返回 None 处理 | classification_ui_service.py | 502 | `_submit_override` 内 |
| 回滚 Candidate | classification_ui_service.py | 633 | `_rollback_candidate` |
| 回滚 Decision | classification_ui_service.py | 680 | `_rollback_decision` |
| Manifest CRUD update | manifest_repository.py | 96 | `AssetRepository.update` |
| Manifest 恢复机制 | manifest_repository.py | 134-146 | `AssetRepository.update` 内 |
| Manifest save | manifest_writer.py | 183 | `save_manifest` |
| History add_candidate | classification_history_repository.py | 106 | `add_candidate` |
| History add_decision | classification_history_repository.py | 188 | `add_decision` |
| History SQLite 事务写入 | classification_history_repository.py | 398 | `_upsert_candidate_and_event_to_db` |
| History JSON 回滚 | classification_history_repository.py | 612 | `_rollback_candidate_from_json` |
| Reconcile | classification_history_repository.py | 661 | `reconcile` |
| SQLite 连接管理 | database.py | 137 | `DatabaseConnection` |
| UI Bridge | asset_repository_bridge.gd | 617 | `submit_override_async` |
| UI Editor | classification_editor.gd | 460 | `_on_submit_pressed` |
| UI Inspector | classification_inspector.gd | 214 | `show_classification` |
