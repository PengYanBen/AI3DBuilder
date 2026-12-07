# P0 修复独立审计报告

**审计日期**: 2026-12-08  
**审计范围**: Phase 3 Task 7 Step 3-4.2.2 — P0 缺陷修复（recovery_pending.py、_submit_override ManifestRecoveryError 处理、reconcile() 恢复标记处理）  
**审计约束**: 只审计，不修改代码，不提交 Git  

---

## 审计总结

| 维度 | 结论 |
|------|------|
| P0 修复核心逻辑 | ✅ 正确 — ManifestRecoveryError 时不回滚 History + 创建恢复标记文件 |
| Recovery Pending 实现 | ⚠️ 有 3 个设计缺陷（非原子写入、写入失败未处理、同 asset_key 覆盖） |
| Reconcile 恢复机制 | ⚠️ 有 4 个设计缺陷（恢复标记无条件删除、except Exception: pass 吞异常、recovered 计数位置、Manifest 文件不存在时标记仍被删除） |
| 测试质量 | ✅ 良好 — 40 个测试真实性强、断言充分、状态验证完整 |
| 覆盖率缺口 | ⚠️ 6 个未覆盖场景（标记文件损坏、Reconcile commit 失败、标记创建失败、并发 P0、标记文件丢失、恢复后标记残留） |

**P0 缺陷已确认修复**。修复方案的核心逻辑（ManifestRecoveryError 时不回滚 History + 创建恢复标记文件 + Reconcile 同步 SQLite assets）是正确的。但恢复标记文件的生命周期管理存在 4 个 P1 级别的设计缺陷，可能导致恢复信息静默丢失。

---

## Task 1: Recovery Pending 实现审查

### 1.1 代码结构

文件: `tools/python/recovery_pending.py` (119 行)

4 个函数:
- `create_recovery_pending()` — 创建恢复标记文件
- `get_recovery_pending()` — 读取单个恢复标记文件
- `delete_recovery_pending()` — 删除恢复标记文件
- `get_all_recovery_pending()` — 读取所有恢复标记文件

### 1.2 发现的问题

#### 问题 RP-1: 恢复标记文件写入不具备原子性 [P1]

**位置**: `recovery_pending.py:52-53`

```python
with open(recovery_file, "w", encoding="utf-8") as f:
    json.dump(recovery_info, f, indent=2, ensure_ascii=False)
```

**根因**: 直接 `open(w) + json.dump`，没有临时文件 + rename 模式。如果进程在 `json.dump` 过程中崩溃（如 OOM、SIGKILL），文件可能被截断或部分写入，导致 JSON 损坏。

**对比**: History JSON 的 `_save_history` 使用临时文件 + rename 的原子写入模式，但 recovery_pending.py 没有采用相同策略。

**影响**: 损坏的恢复标记文件会被 `get_recovery_pending` 的 `except (json.JSONDecodeError, IOError): return None` 静默处理为"不存在"，导致恢复信息丢失。

**严重性**: P1 — 恢复信息丢失意味着 SQLite assets 表的不一致状态无法被检测和修复。

#### 问题 RP-2: 恢复标记文件创建失败未处理 [P2]

**位置**: `recovery_pending.py:38-53`，调用方 `classification_ui_service.py:524-532`

**根因**: `create_recovery_pending` 中 `os.makedirs` 或 `open` 失败时，异常会传播到 `_submit_override` 的 `except ManifestRecoveryError` 块。此时已经在处理 ManifestRecoveryError，新的异常会替换原始的 ManifestRecoveryError，丢失原始错误上下文。

**影响**: 如果磁盘空间不足或目录权限问题导致恢复标记文件创建失败，调用方会收到一个不相关的异常（如 `OSError`），而不是包含完整故障链信息的 `ManifestRecoveryError`。

**严重性**: P2 — 磁盘空间不足是罕见场景，但会导致故障诊断困难。

#### 问题 RP-3: 同一 asset_key 的恢复标记文件会被覆盖 [P2]

**位置**: `recovery_pending.py:40`

```python
recovery_file = os.path.join(recovery_dir, f"{asset_key}.json")
```

**根因**: 文件名是 `{asset_key}.json`，如果同一 asset 多次触发 P0 故障，新标记会覆盖旧标记，丢失之前的恢复信息。

**影响**: 第一次 P0 的恢复信息（old_classification、error 等）丢失。但 Reconcile 从 Manifest 读取最新分类来同步 SQLite，所以最终结果仍然正确——只是丢失了中间诊断信息。

**严重性**: P2 — 不影响数据一致性，但影响故障诊断能力。

### 1.3 没有问题的部分

- `get_recovery_pending` 和 `get_all_recovery_pending` 的 `except (json.JSONDecodeError, IOError)` 处理是合理的防御性编程
- `delete_recovery_pending` 的实现简单正确
- 恢复标记文件路径 `{data_dir}/tmp/classification_recovery/{asset_key}.json` 是合理的

---

## Task 2: History 语义审查

### 2.1 P0 故障后的 History 语义

**位置**: `classification_ui_service.py:516-533`

P0 故障（ManifestRecoveryError）时的处理逻辑:

```python
if isinstance(exc, ManifestRecoveryError):
    # Manifest 恢复失败：Manifest 已是新值，SQLite assets 未同步
    # 不回滚 History（保留 Decision + Candidate），创建恢复标记文件
    from recovery_pending import create_recovery_pending
    ...
    create_recovery_pending(...)
    raise
```

**语义正确性**: ✅ 正确

- Manifest 已是新值（save_manifest 成功，恢复失败）
- History 保留 Decision + Candidate（不回滚）
- Manifest 新值 ↔ History Decision 一致（Decision 的 resulting_classification 与 Manifest 分类相同）
- SQLite assets 是旧值（_upsert_db_entry 失败）
- 恢复标记文件记录了未完成操作

这是正确的语义选择：Manifest 和 History 保持一致，SQLite assets 的不一致通过恢复标记文件显式记录。

### 2.2 非 P0 异常的 History 语义

**位置**: `classification_ui_service.py:534-537`

```python
# 其他异常：回滚 Decision 和 Candidate
self._rollback_decision(asset_key, decision.decision_id)
self._rollback_candidate(asset_key, candidate.candidate_id)
raise
```

**语义正确性**: ✅ 正确

非 ManifestRecoveryError 的异常（如普通 `sqlite3.OperationalError`，即 Manifest 恢复成功的情况）时回滚 History。此时 Manifest 已恢复到旧值，History 也回滚，两者一致。

### 2.3 _get_classification_detail 的恢复状态检查

**位置**: `classification_ui_service.py:277-299`

```python
recovery_info = get_recovery_pending(
    os.path.join(self.project_root, "data"), asset_key
)
result = {
    "asset_id": asset_id,
    "current": ...,
    "candidates": ...,
    "decisions": ...,
    "events": ...,
}
if recovery_info:
    result["recovery_pending"] = True
    result["recovery_info"] = {
        "old_classification": recovery_info.get("old_classification"),
        "new_classification": recovery_info.get("new_classification"),
        "error": recovery_info.get("error"),
        "created_at": recovery_info.get("created_at"),
    }
```

**问题 HS-1: recovery_pending 字段缺失 vs False [P3]**

**根因**: 当没有恢复标记文件时，`result` 字典中不包含 `recovery_pending` 键。当有恢复标记文件时，`result["recovery_pending"] = True`。

**影响**: UI 层如果使用 `result.get("recovery_pending")` 检查，`None`（键不存在）和 `True` 的行为是正确的（None 是 falsy）。但如果 UI 层使用 `"recovery_pending" in result` 检查，行为也是正确的。所以这不是一个 bug，只是 API 不一致——有时有这个键，有时没有。

**严重性**: P3 — 不影响正确性，但 API 一致性最佳实践建议始终包含该键（True/False）。

### 2.4 P0 状态下的 UI 显示风险

**位置**: `classification_ui_service.py:283-290`

P0 故障后，`_get_classification_detail` 返回:
- `current.category = "architecture"`（来自 Manifest 新值）
- `decisions` 有 1 条记录（architecture）
- `recovery_pending = True`
- `recovery_info` 包含 old/new classification

**风险**: 如果 UI 层不检查 `recovery_pending` 字段，用户会看到分类已成功更新为 architecture，而不知道 SQLite assets 表仍未同步。这可能导致用户认为操作已完成，而搜索/过滤功能（依赖 SQLite）仍返回旧分类的结果。

**严重性**: P2 — UI 显示问题，需要 UI 层配合检查 `recovery_pending` 字段。

---

## Task 3: Reconcile 恢复机制审查

### 3.1 代码结构

**位置**: `classification_history_repository.py:736-779`

Reconcile 的恢复标记处理流程:
1. 获取所有恢复标记文件 (`get_all_recovery_pending`)
2. 对每个标记文件:
   a. 检查 Manifest 文件是否存在
   b. 如果存在，读取 Manifest 的 classification
   c. 更新 SQLite assets 表
   d. `recovered += 1`
3. 无论恢复是否成功，删除恢复标记文件

### 3.2 发现的问题

#### 问题 RC-1: 恢复标记文件无条件删除 [P1]

**位置**: `classification_history_repository.py:774-777`

```python
# 删除恢复标记文件（无论恢复是否成功）
asset_key = recovery_info.get("asset_key", "")
if asset_key:
    delete_recovery_pending(data_dir, asset_key)
```

**根因**: 删除操作在 `try/except Exception: pass` 块之外，无论恢复是否成功都会执行。如果 SQLite UPDATE 失败（被 `except Exception: pass` 吞掉），恢复标记文件仍然被删除，导致恢复信息丢失。

**影响**: 
- SQLite assets 表仍为旧值（恢复失败）
- 恢复标记文件已删除（无法检测不一致）
- 系统进入静默不一致状态：Manifest=新值，SQLite assets=旧值，无任何信号

**这是最严重的设计缺陷**。恢复标记文件是 P0 不一致状态的唯一信号，无条件删除会导致信号丢失。

**严重性**: P1 — 静默数据不一致，无法检测和修复。

#### 问题 RC-2: except Exception: pass 吞掉所有异常 [P1]

**位置**: `classification_history_repository.py:772-773` 和 `778-779`

两层 `except Exception: pass`:
- 内层（772-773）: 吞掉单个恢复标记处理中的所有异常
- 外层（778-779）: 吞掉 `get_all_recovery_pending` 和 `delete_recovery_pending` 的所有异常

**根因**: 过度宽泛的异常捕获，没有区分可恢复和不可恢复的异常。

**影响**: 
- `DatabaseConnection` 导入失败 → 静默跳过
- SQL 语法错误 → 静默跳过
- Manifest 文件读取失败 → 静默跳过
- 恢复标记文件删除失败 → 静默跳过

**严重性**: P1 — 任何恢复过程中的错误都会被静默吞掉，无法诊断。

#### 问题 RC-3: recovered 计数位置 [P3]

**位置**: `classification_history_repository.py:771`

```python
with conn_manager as conn:
    conn.execute(
        "UPDATE assets SET ...",
        ...
    )
recovered += 1  # 在 with 块之外
```

**根因**: `recovered += 1` 在 `with conn_manager as conn:` 块之外。如果 `__exit__` 的 commit 成功，`recovered` 正确递增。如果 `__exit__` 的 commit 失败，异常被 `except Exception: pass` 吞掉，`recovered` 不会递增。

**实际影响**: 计数位置实际上是正确的——只有在 commit 成功时才递增。但结合 RC-1（标记文件无条件删除），即使 `recovered` 不递增，标记文件仍然被删除。

**严重性**: P3 — 计数逻辑本身正确，但与 RC-1 配合导致问题。

#### 问题 RC-4: Manifest 文件不存在时标记仍被删除 [P1]

**位置**: `classification_history_repository.py:746-777`

```python
manifest_path = recovery_info.get("manifest_path", "")
if os.path.isfile(manifest_path):
    try:
        ...
        recovered += 1
    except Exception:
        pass
# 删除恢复标记文件（无论恢复是否成功）
asset_key = recovery_info.get("asset_key", "")
if asset_key:
    delete_recovery_pending(data_dir, asset_key)
```

**根因**: 如果 Manifest 文件在 P0 故障和 Reconcile 之间被删除（如手动清理、磁盘故障），`os.path.isfile(manifest_path)` 返回 False，恢复操作被跳过，但标记文件仍然被删除。

**影响**: Manifest 不存在 → 无法从 Manifest 读取分类 → SQLite assets 不更新 → 标记文件删除 → 恢复信息丢失。

**严重性**: P1 — Manifest 文件被删除是罕见场景，但会导致不可恢复的不一致。

#### 问题 RC-5: 重复导入 load_manifest [P4]

**位置**: `classification_history_repository.py:743` 和 `749`

```python
from manifest_writer import load_manifest  # 第 743 行
...
from manifest_writer import load_manifest  # 第 749 行（重复）
```

**根因**: `load_manifest` 在同一个代码块中被导入了两次。第二次导入是冗余的，不影响功能。

**严重性**: P4 — 代码冗余，无功能影响。

### 3.3 没有问题的部分

- Reconcile 从 Manifest（权威源）读取分类来更新 SQLite assets，而不是从恢复标记文件的 `new_classification` 字段 — 这是正确的设计
- 恢复标记文件处理在 Reconcile 的最后阶段执行，在 History JSON → SQLite 索引重建之后 — 顺序正确
- `get_all_recovery_pending` 对损坏文件有 `except (json.JSONDecodeError, IOError): pass` 处理 — 合理

---

## Task 4: 关键故障窗口分析（8 个场景）

### 场景 1: P0 故障 → 从不执行 Reconcile

**状态**:
- Manifest: 新值 (architecture)
- History JSON: 有 Decision (architecture)
- SQLite assets: 旧值 (other)
- 恢复标记文件: 存在

**分析**: 系统保持不一致状态。SQLite assets 表不匹配 Manifest。依赖 SQLite 的搜索/过滤功能返回错误结果。恢复标记文件存在，可以被检测到，但需要人工或定期 Reconcile 来修复。

**风险等级**: P1 — 数据不一致持续存在，但可检测（标记文件存在）

### 场景 2: P0 故障 → Reconcile → Manifest 文件已被删除

**状态**:
- P0 后 Manifest 文件被删除（磁盘故障、手动清理）
- Reconcile: `os.path.isfile(manifest_path)` 返回 False
- 恢复操作被跳过
- 恢复标记文件仍然被删除（RC-1 + RC-4）

**结果**: SQLite assets 仍为旧值，恢复标记文件已删除，无法检测不一致。

**风险等级**: P1 — 静默数据丢失，不可检测

### 场景 3: P0 故障 → Reconcile → SQLite UPDATE 失败

**状态**:
- Reconcile 读取 Manifest 成功
- `conn.execute("UPDATE assets SET ...")` 或 `__exit__` commit 失败
- `except Exception: pass` 吞掉异常
- 恢复标记文件仍然被删除（RC-1）

**结果**: SQLite assets 仍为旧值，恢复标记文件已删除，无法检测不一致。

**风险等级**: P1 — 静默数据丢失，不可检测

### 场景 4: P0 故障 → 同一 asset 再次 P0 故障（恢复标记覆盖）

**状态**:
- 第一次 P0: Manifest=architecture, 标记文件 old=other new=architecture
- 第二次 P0（同一 asset 的另一次 override）: Manifest=prop, 标记文件被覆盖 old=architecture new=prop
- Reconcile: 从 Manifest 读取 prop，同步 SQLite assets 到 prop

**结果**: 最终状态正确。第一次 P0 的恢复信息丢失，但不影响数据一致性——Manifest 是权威源，Reconcile 从 Manifest 读取最新值。

**风险等级**: P3 — 不影响数据一致性，仅丢失诊断信息（RP-3）

### 场景 5: P0 故障 → 恢复标记文件损坏

**状态**:
- 恢复标记文件因非原子写入（RP-1）或外部因素损坏
- `get_recovery_pending` 返回 None（`except (json.JSONDecodeError, IOError): return None`）
- `_get_classification_detail` 不返回 `recovery_pending=True`
- Reconcile 的 `get_all_recovery_pending` 跳过损坏文件

**结果**: 系统不一致但无法检测。Manifest=新值，SQLite assets=旧值，无恢复标记信号。

**风险等级**: P2 — 不一致不可检测，但损坏场景罕见

### 场景 6: P0 故障 → 进程崩溃 during 恢复标记文件创建

**状态**:
- `create_recovery_pending` 中 `json.dump` 过程中进程崩溃
- 文件部分写入（非原子写入，RP-1）
- 重启后 `get_recovery_pending` 返回 None（JSON 损坏）

**结果**: 与场景 5 相同——不一致不可检测。

**风险等级**: P2 — 不一致不可检测，但崩溃时机精确命中 `json.dump` 的概率很低

### 场景 7: P0 故障 → Reconcile → DatabaseConnection commit 失败

**状态**:
- Reconcile 读取 Manifest 成功
- `conn.execute("UPDATE assets SET ...")` 成功
- `DatabaseConnection.__exit__` 中 commit 失败
- `__exit__` 抛出异常 → `except Exception: pass` 吞掉
- `recovered` 不递增（在 `with` 块之后）
- 恢复标记文件仍然被删除（RC-1）

**结果**: SQLite assets 仍为旧值（commit 失败导致 rollback），恢复标记文件已删除。

**风险等级**: P1 — 静默数据丢失，不可检测

### 场景 8: P0 故障 → 恢复标记文件创建失败（磁盘空间不足）

**状态**:
- `ManifestRecoveryError` 已抛出
- `create_recovery_pending` 中 `os.makedirs` 或 `open` 失败（磁盘空间不足）
- 新异常（`OSError`）替换 `ManifestRecoveryError`（RP-2）
- 调用方收到 `OSError` 而非 `ManifestRecoveryError`

**结果**: 
- Manifest=新值，SQLite assets=旧值（与 P0 相同）
- 没有恢复标记文件
- 调用方收到错误的异常类型，丢失原始故障链信息
- `_get_classification_detail` 不返回 `recovery_pending=True`（标记文件不存在）

**风险等级**: P2 — 不一致不可检测 + 诊断信息丢失，但磁盘空间不足场景罕见

### 场景总结

| 场景 | 风险等级 | 可检测 | 核心问题 |
|------|----------|--------|----------|
| 1. 从不 Reconcile | P1 | ✅ 可检测 | 需要定期 Reconcile |
| 2. Manifest 已删除 | P1 | ❌ 不可检测 | RC-1 + RC-4 |
| 3. SQLite UPDATE 失败 | P1 | ❌ 不可检测 | RC-1 |
| 4. 同 asset 多次 P0 | P3 | ✅ 可检测 | RP-3（仅丢失诊断信息） |
| 5. 标记文件损坏 | P2 | ❌ 不可检测 | RP-1 |
| 6. 进程崩溃 during 创建 | P2 | ❌ 不可检测 | RP-1 |
| 7. Reconcile commit 失败 | P1 | ❌ 不可检测 | RC-1 |
| 8. 标记创建失败 | P2 | ❌ 不可检测 | RP-2 |

**关键结论**: 8 个场景中有 5 个导致"不可检测的不一致"，其中 4 个（场景 2、3、7）的根因是 RC-1（恢复标记文件无条件删除）。**RC-1 是最需要修复的问题**。

---

## Task 5: 测试质量审计（40 个测试）

### 5.1 测试分布

| 文件 | 测试数 | 类型 |
|------|--------|------|
| test_p0_manifest_recovery_failure.py | 3 | P0 故障链验证 |
| test_p0_fix_regression.py | 10 | P0 修复回归验证 |
| test_normal_operation_consistency.py | 3 | 正常操作一致性 |
| test_exception_operation_consistency.py | 6 | 异常操作一致性 |
| test_reconcile_recovery_integration.py | 10 | Reconcile 集成 |
| test_consecutive_idempotent.py | 5 | 连续操作与幂等性 |
| test_restart_recovery.py | 3 | 重启恢复 |
| **总计** | **40** | |

### 5.2 测试真实性审计

#### 5.2.1 故障注入真实性 — ✅ 通过

- **P0 故障注入** (`_inject_p0_fault`): 使用 `MagicMock(side_effect=sqlite3.OperationalError)` 替换 `_upsert_db_entry`，使用 `selective_save` 函数模拟 `save_manifest` 恢复失败。注入方式精确模拟了 P0 故障链：第一次 `save_manifest` 成功（更新 Manifest），`_upsert_db_entry` 失败，第二次 `save_manifest`（恢复）失败。
- **SQLite trigger**: 使用真实 SQLite trigger (`CREATE TRIGGER ... BEFORE INSERT ... RAISE(ABORT)`) 让 Event INSERT 失败。这是最真实的故障注入方式。
- **Commit 失败**: monkey-patch `DatabaseConnection.__exit__`，在 `exc_type is None` 时抛出 `sqlite3.OperationalError`。精确模拟了 commit 失败场景。

#### 5.2.2 状态验证完整性 — ✅ 通过

所有测试不仅验证异常和返回值，还检查三层实际持久化状态:

- **Manifest**: 使用 `load_manifest` 读取文件内容，验证 `classification.category`
- **History JSON**: 直接读取 JSON 文件，验证 `candidates`、`decisions`、`events` 的数量和内容
- **SQLite**: 使用 `query_sqlite` 执行 SQL 查询，验证 `classification_candidates`、`classification_decisions`、`classification_events`、`assets` 表的内容
- **恢复标记文件**: 使用 `get_recovery_pending` 验证标记文件存在性和内容（`old_classification`、`new_classification`、`error`）

#### 5.2.3 断言强度 — ✅ 通过

- 断言消息包含期望值和实际值对比，便于调试
- 断言覆盖了数量、内容、顺序、一致性等多个维度
- 没有发现 `assert True` 或无意义的断言

#### 5.2.4 测试隔离 — ✅ 通过

- 每个测试使用 `tempfile.mkdtemp` 创建独立临时目录
- `finally` 块中 `cleanup_test_env` 清理临时目录
- 测试之间无共享状态（除了 `_request_counter` 全局变量，但只用于生成唯一 request_id）

### 5.3 覆盖率缺口审计

#### 缺口 1: 恢复标记文件损坏场景未测试 [P2]

没有测试验证恢复标记文件损坏时的系统行为。虽然 `get_recovery_pending` 有 `except (json.JSONDecodeError, IOError): return None` 处理，但没有端到端测试验证损坏标记文件不影响其他恢复操作。

#### 缺口 2: Reconcile commit 失败场景未测试 [P1]

没有测试验证 Reconcile 中 `DatabaseConnection.__exit__` commit 失败时的行为。这是场景 7 的核心问题——commit 失败后恢复标记文件是否被删除、SQLite assets 是否保持旧值。

#### 缺口 3: 恢复标记文件创建失败场景未测试 [P2]

没有测试验证 `create_recovery_pending` 中 `os.makedirs` 或 `open` 失败时的行为。这是场景 8 的核心问题——标记创建失败后异常是否替换原始 ManifestRecoveryError。

#### 缺口 4: 并发 P0 故障场景未测试 [P2]

没有测试验证两个不同 asset 同时触发 P0 故障时的行为。虽然 `create_recovery_pending` 使用 `os.makedirs(exist_ok=True)`，但并发写入不同 asset 的标记文件可能有竞争条件。

#### 缺口 5: Reconcile 中 Manifest 文件不存在场景未测试 [P1]

没有测试验证 Reconcile 处理恢复标记时 Manifest 文件已被删除的场景。这是场景 2 的核心问题——Manifest 不存在时标记文件是否被正确处理。

#### 缺口 6: 恢复标记文件在 Reconcile 后残留场景未测试 [P2]

没有测试验证 Reconcile 处理恢复标记失败后（`except Exception: pass`），标记文件是否仍然存在。如果 RC-1 被修复（只在成功时删除标记），需要测试验证失败时标记文件保留。

### 5.4 测试代码质量

#### 5.4.1 代码重复 — ⚠️ 中等

7 个测试文件中 `setup_test_env`、`cleanup_test_env`、`create_test_manifest`、`query_sqlite` 几乎完全相同。建议提取到共享 `conftest.py` 或工具模块中。

#### 5.4.2 _inject_p0_fault 函数一致性 — ✅ 通过

3 个文件（`test_p0_manifest_recovery_failure.py`、`test_p0_fix_regression.py`、`test_reconcile_recovery_integration.py`）中的 `_inject_p0_fault` 实现一致，故障注入逻辑正确。

#### 5.4.3 test_normal_operation_consistency.py 的 create_test_manifest 差异 — ⚠️ 注意

`test_normal_operation_consistency.py` 的 `create_test_manifest` 不创建 SQLite assets 初始记录（不调用 `repo._upsert_db_entry`），而其他 6 个测试文件的 `create_test_manifest` 都创建了。这意味着正常操作测试覆盖了 `_upsert_db_entry` 的 INSERT 路径，而其他测试覆盖了 UPDATE 路径。这是合理的覆盖分工，但差异没有文档说明。

### 5.5 测试质量总结

| 维度 | 评分 | 说明 |
|------|------|------|
| 真实性 | 9/10 | 故障注入真实，状态验证完整 |
| 断言强度 | 9/10 | 断言充分，消息清晰 |
| 隔离性 | 10/10 | 每个测试独立临时目录 |
| 覆盖率 | 7/10 | 6 个缺口场景未覆盖 |
| 代码质量 | 7/10 | 重复代码较多 |
| **综合** | **8.4/10** | 测试质量良好，覆盖率有提升空间 |

---

## 审计发现汇总

### P1 级别问题（需要修复）

| ID | 问题 | 位置 | 根因 |
|----|------|------|------|
| RC-1 | 恢复标记文件无条件删除 | `classification_history_repository.py:774-777` | 删除操作在 try/except 之外，无论恢复是否成功都执行 |
| RC-2 | except Exception: pass 吞掉所有异常 | `classification_history_repository.py:772-773, 778-779` | 过度宽泛的异常捕获 |
| RC-4 | Manifest 文件不存在时标记仍被删除 | `classification_history_repository.py:746-777` | 标记删除不依赖于恢复成功 |
| RP-1 | 恢复标记文件写入不具备原子性 | `recovery_pending.py:52-53` | 没有 temp file + rename 模式 |

### P2 级别问题（建议修复）

| ID | 问题 | 位置 | 根因 |
|----|------|------|------|
| RP-2 | 恢复标记文件创建失败未处理 | `recovery_pending.py:38-53` | 异常替换原始 ManifestRecoveryError |
| RP-3 | 同一 asset_key 的标记文件会被覆盖 | `recovery_pending.py:40` | 文件名固定为 `{asset_key}.json` |
| HS-2 | P0 状态下 UI 可能将未完成操作显示为成功 | `classification_ui_service.py:283-290` | 需 UI 层检查 recovery_pending 字段 |

### P3/P4 级别问题（可选修复）

| ID | 问题 | 位置 | 根因 |
|----|------|------|------|
| HS-1 | recovery_pending 字段缺失 vs False | `classification_ui_service.py:292-299` | API 一致性 |
| RC-3 | recovered 计数位置 | `classification_history_repository.py:771` | 计数逻辑正确但配合 RC-1 有问题 |
| RC-5 | 重复导入 load_manifest | `classification_history_repository.py:743, 749` | 代码冗余 |

### 测试覆盖率缺口

| 缺口 | 严重性 | 未覆盖场景 |
|------|--------|------------|
| 1 | P2 | 恢复标记文件损坏 |
| 2 | P1 | Reconcile commit 失败 |
| 3 | P2 | 恢复标记文件创建失败 |
| 4 | P2 | 并发 P0 故障 |
| 5 | P1 | Reconcile 中 Manifest 文件不存在 |
| 6 | P2 | 恢复标记文件在 Reconcile 后残留 |

---

## 修复建议优先级

### 第一优先级（P1 问题修复）

1. **RC-1**: 只在恢复成功时删除标记文件。将 `delete_recovery_pending` 移到 `try` 块内 `recovered += 1` 之后，确保只有成功恢复才删除标记。

2. **RC-2**: 将 `except Exception: pass` 替换为更精确的异常捕获（如 `except (sqlite3.Error, IOError) as e:`），并记录日志。

3. **RC-4**: Manifest 文件不存在时不删除标记文件（与 RC-1 的修复一致——只在成功时删除）。

4. **RP-1**: 使用临时文件 + rename 的原子写入模式（与 History JSON 的 `_save_history` 一致）。

### 第二优先级（P2 问题修复 + 测试补充）

5. **RP-2**: `create_recovery_pending` 失败时，捕获异常并记录日志，不让新异常替换原始 ManifestRecoveryError。

6. **测试缺口 2**: 添加 Reconcile commit 失败测试。
7. **测试缺口 5**: 添加 Manifest 文件不存在时的 Reconcile 测试。

### 第三优先级（P3 问题修复 + 测试补充）

8. **HS-1**: `_get_classification_detail` 始终返回 `recovery_pending` 键（True/False）。
9. **RC-5**: 删除重复的 `from manifest_writer import load_manifest`。
10. **测试缺口 1/3/4/6**: 补充边缘场景测试。

---

## 审计结论

P0 缺陷修复的核心逻辑是正确的：ManifestRecoveryError 时不回滚 History + 创建恢复标记文件 + Reconcile 同步 SQLite assets。40 个测试充分验证了核心修复路径。

但恢复标记文件的生命周期管理存在 4 个 P1 级别的设计缺陷（RC-1、RC-2、RC-4、RP-1），其中 **RC-1（恢复标记文件无条件删除）** 是最严重的问题——它导致 4 个故障窗口场景（场景 2、3、7 及 RC-4 本身）中的恢复信息静默丢失，使系统进入不可检测的不一致状态。

建议在合并 P0 修复之前，至少修复第一优先级的 4 个 P1 问题，并补充对应的测试用例。
