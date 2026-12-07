# Phase 3 Task 7 Step 3-4.1 — 测试矩阵

## 测试分类说明

| 类型 | 说明 |
|------|------|
| UNIT_TEST | 单元测试，验证单个函数/方法的行为 |
| INTEGRATION_TEST | 集成测试，验证多个组件协作的正确性 |
| STATIC_INSPECTION | 静态代码审查，人工或工具检查代码逻辑 |
| GODOT_HEADLESS | Godot 无头模式测试 |
| GODOT_GUI | Godot GUI 模式测试，需要人工或自动化 UI 操作 |
| FAULT_INJECTION | 故障注入测试，模拟异常场景验证恢复机制 |
| CONCURRENCY_TEST | 并发测试，多进程/多线程同时操作验证并发保护 |

---

## P0-1: History 回滚和 SQLite 不一致

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | test_rollback_candidate_syncs_sqlite | INTEGRATION_TEST | ✅ PASS | 回滚 Candidate 后 SQLite 中的 candidate 和 event 记录也被删除 |
| 2 | test_rollback_decision_syncs_sqlite | INTEGRATION_TEST | ✅ PASS | 回滚 Decision 后 SQLite 中的 decision 和 event 记录也被删除 |
| 3 | test_rollback_json_failure_raises | FAULT_INJECTION | ✅ PASS | JSON 回滚失败时不静默吞掉异常，抛出错误 |
| 4 | test_sqlite_delete_failure_does_not_block_json_rollback | FAULT_INJECTION | ✅ PASS | SQLite 删除失败时不阻止 JSON 回滚完成 |
| 5 | test_reconcile_restores_sqlite_from_json | INTEGRATION_TEST | ✅ PASS | reconcile 后 SQLite 与 JSON 一致 |
| 6 | test_rollback_then_reconcile_consistency | INTEGRATION_TEST | ✅ PASS | 回滚后 reconcile 保持 JSON 和 SQLite 一致 |

**执行命令**: `python tests/phase3_task7_step3_4_1/test_p0_1_rollback_sqlite_sync.py`

---

## P0-2: Manifest 更新后的部分成功问题

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | test_sqlite_failure_restores_manifest | FAULT_INJECTION | ✅ PASS | SQLite 更新失败时 Manifest JSON 恢复到旧值 |
| 2 | test_manifest_save_failure_no_sqlite_update | FAULT_INJECTION | ✅ PASS | Manifest JSON 保存失败时不更新 SQLite |
| 3 | test_normal_update_both_succeed | INTEGRATION_TEST | ✅ PASS | 正常更新时 Manifest 和 SQLite 都成功 |
| 4 | test_sqlite_failure_manifest_unchanged_content | FAULT_INJECTION | ✅ PASS | SQLite 失败后 Manifest 内容与旧值完全一致 |
| 5 | test_reconcile_after_partial_failure | INTEGRATION_TEST | ✅ PASS | 部分失败后 reconcile 恢复 SQLite 与 Manifest 一致 |

**执行命令**: `python tests/phase3_task7_step3_4_1/test_p0_2_manifest_partial_success.py`

---

## P0-3: History 写入的异常处理

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | test_add_candidate_sqlite_failure_rolls_back_json | FAULT_INJECTION | ✅ PASS | add_candidate SQLite 失败时 JSON 回滚 |
| 2 | test_add_decision_sqlite_failure_rolls_back_json | FAULT_INJECTION | ✅ PASS | add_decision SQLite 失败时 JSON 回滚 |
| 3 | test_add_candidate_sqlite_failure_raises_error | FAULT_INJECTION | ✅ PASS | add_candidate SQLite 失败时抛出 ClassificationHistoryError |
| 4 | test_add_decision_sqlite_failure_raises_error | FAULT_INJECTION | ✅ PASS | add_decision SQLite 失败时抛出 ClassificationHistoryError |
| 5 | test_normal_write_both_succeed | INTEGRATION_TEST | ✅ PASS | 正常写入时 JSON 和 SQLite 都有记录 |
| 6 | test_sqlite_failure_json_sqlite_consistency | FAULT_INJECTION | ✅ PASS | SQLite 失败后 JSON 与 SQLite 一致性（都没有记录） |

**执行命令**: `python tests/phase3_task7_step3_4_1/test_p0_3_history_write_exception.py`

---

## P1-1: ClassificationEditor 提交竞态

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | show_editor 递增 _submit_generation | STATIC_INSPECTION | ✅ PASS | show_editor() 每次切换资产时递增 _submit_generation |
| 2 | _on_submit_pressed 捕获 submit_asset_id | STATIC_INSPECTION | ✅ PASS | 提交时同时捕获提交时的 asset_id |
| 3 | _on_override_result 双重检查 | STATIC_INSPECTION | ✅ PASS | 同时检查 submit_gen 和 submit_asset_id |
| 4 | A 提交后切换 B，A 返回不污染 B | GODOT_GUI | ⏳ NOT TESTED | 需要在 Godot 编辑器中手动验证 |
| 5 | B 加载完成后 A 返回 | GODOT_GUI | ⏳ NOT TESTED | 需要在 Godot 编辑器中手动验证 |
| 6 | 连续切换多个资产 | GODOT_GUI | ⏳ NOT TESTED | 需要在 Godot 编辑器中手动验证 |
| 7 | A 提交失败但 B 已打开 | GODOT_GUI | ⏳ NOT TESTED | 需要在 Godot 编辑器中手动验证 |

**静态检查命令**: 代码审查 `addons/ai3d_builder/browser/classification_editor.gd`

---

## P1-2: 真实并发测试

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | test_concurrent_submit_only_one_succeeds | CONCURRENCY_TEST | ✅ PASS | 两个并发请求只有一个成功，另一个返回 CONFLICT |
| 2 | test_no_two_valid_override_decisions | CONCURRENCY_TEST | ✅ PASS | 不允许产生两个有效覆盖决策 |
| 3 | test_manifest_final_classification_matches_success | CONCURRENCY_TEST | ✅ PASS | Manifest 最终分类与成功请求一致 |
| 4 | test_history_sqlite_consistency_after_concurrency | CONCURRENCY_TEST | ✅ PASS | 并发后 History 与 SQLite 一致 |

**执行命令**: `python tests/phase3_task7_step3_4_1/test_p1_2_concurrency.py`

---

## P1-3: Request ID 和文件创建

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | _generate_request_id 使用微秒时间戳 | STATIC_INSPECTION | ✅ PASS | request_id 使用微秒级时间戳提高唯一性 |
| 2 | _write_request_file 使用原子写入 | STATIC_INSPECTION | ✅ PASS | 先写 .tmp 文件再 rename，避免 TOCTOU 竞态 |
| 3 | _cleanup_stale_request_files 清理旧文件 | STATIC_INSPECTION | ✅ PASS | 启动时清理超过 24 小时的旧请求文件 |
| 4 | 失败请求文件保留用于诊断 | STATIC_INSPECTION | ✅ PASS | exit_code != 0 时保留请求文件 |
| 5 | request_id 跨进程唯一性 | GODOT_HEADLESS | ⏳ NOT TESTED | 需要 Godot 无头模式验证 |
| 6 | 原子写入在并发场景下的正确性 | GODOT_HEADLESS | ⏳ NOT TESTED | 需要 Godot 无头模式验证 |

**静态检查命令**: 代码审查 `addons/ai3d_builder/browser/asset_repository_bridge.gd`

---

## P2: Annotation 写入边界

| # | 测试名称 | 类型 | 状态 | 验证内容 |
|---|----------|------|------|----------|
| 1 | _save_manifest 使用原子写入 | STATIC_INSPECTION | ✅ PASS | 先写 .tmp 再 rename，防止部分写入导致 JSON 损坏 |
| 2 | set_annotation 只修改 annotations 字段 | STATIC_INSPECTION | ✅ PASS | 不修改分类相关字段 |
| 3 | set_annotation 设计边界文档说明 | STATIC_INSPECTION | ✅ PASS | 添加了并发风险和未来评估说明 |
| 4 | AnnotationEditor 不直接修改分类 | STATIC_INSPECTION | ✅ PASS | 只调用 set_annotation，不调用 update_classification |
| 5 | 原子写入在并发场景下的正确性 | GODOT_GUI | ⏳ NOT TESTED | 需要 Godot 编辑器中验证 |

**静态检查命令**: 代码审查 `addons/ai3d_builder/browser/asset_repository_bridge.gd` 和 `annotation_editor.gd`

---

## 测试汇总

| 类型 | 总数 | 通过 | 未测试 | 失败 |
|------|------|------|--------|------|
| UNIT_TEST | 0 | 0 | 0 | 0 |
| INTEGRATION_TEST | 8 | 8 | 0 | 0 |
| STATIC_INSPECTION | 10 | 10 | 0 | 0 |
| GODOT_HEADLESS | 2 | 0 | 2 | 0 |
| GODOT_GUI | 6 | 0 | 6 | 0 |
| FAULT_INJECTION | 9 | 9 | 0 | 0 |
| CONCURRENCY_TEST | 4 | 4 | 0 | 0 |
| **总计** | **39** | **31** | **8** | **0** |

**自动化测试通过率**: 31/31 = 100%  
**未测试项**: 8 项 GODOT_HEADLESS/GODOT_GUI 测试，需在 Step 5 中执行

---

## 测试环境

- Python: `C:/Users/11581/.local/bin/python3.14.exe`
- 项目根目录: `D:\godotLearn\AI3DEnvironmentBuilder`
- 测试目录: `tests/phase3_task7_step3_4_1/`
- 临时测试环境: 使用 `tempfile.mkdtemp()` 创建独立隔离环境
- 并发测试: 使用 `subprocess.Popen` 启动两个独立 Python 子进程
