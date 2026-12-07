# Phase 3 Task 7 Step 3-4 测试矩阵

## 测试环境

- **Python**: `C:/Users/11581/.local/bin/python3.14.exe`
- **Godot**: `D:\Godot_v4.7.2-stable_win64.exe` (4.7.2.stable.officialB)
- **项目路径**: `D:\godotLearn\AI3DEnvironmentBuilder`
- **测试日期**: 2026-12-07

---

## P0-1: 并发版本检查

| # | 测试项 | 命令 | 测试数据 | 预期结果 | 实际结果 | 状态 |
|---|--------|------|----------|----------|----------|------|
| 1 | expected_version 为空时拒绝 | `service._submit_override({expected_version: ""})` | asset_id=真实, expected_version="" | 抛出 `_ValidationError` | `_ValidationError: expected_version is required` | ✅ |
| 2 | 不存在的 asset_id 拒绝 | `service._submit_override({asset_id: "nonexistent"})` | asset_id="nonexistent" | 抛出 `_ValidationError` | `_ValidationError: Asset not found` | ✅ |
| 3 | 版本不匹配返回 CONFLICT | `service._submit_override({expected_version: "fake"})` | expected_version="fake_version_12345" | 抛出 `_ConflictError`, details 包含 version 和 current | CONFLICT raised, details has version=True, current=True | ✅ |
| 4 | CONFLICT 响应包含 version | 同上 | 同上 | `e.details["version"]` 存在 | `e.details` has `version` key | ✅ |
| 5 | 使用正确 version override 成功 | `service._submit_override({expected_version: current_version})` | asset_id=真实, expected_version=当前版本 | 返回 candidate_id, decision_id, current | candidate_id=cand_..., decision_id=dec_..., current.version=新时间戳 | ✅ |
| 6 | 文件锁 acquire/release | `_AssetLock(path).acquire(); .release()` | 任意锁路径 | 无异常 | Lock acquired OK, Lock released OK | ✅ |

---

## P0-2: 分类写入一致性

| # | 测试项 | 命令 | 测试数据 | 预期结果 | 实际结果 | 状态 |
|---|--------|------|----------|----------|----------|------|
| 7 | request_id 去重（幂等返回） | 两次相同 request_id 的 submit_override | request_id="req_test_success_001" | 第二次返回 `idempotent: True` | idempotent=True, same current version | ✅ |
| 8 | last_override_request_id 写入 Manifest | 读取 Manifest JSON | asset_id=asset_04663f5c... | `classification.last_override_request_id` 存在 | last_override_request_id=req_test_success_001 | ✅ |
| 9 | Manifest 数据正确 | 读取 Manifest JSON | 同上 | category=prop, provenance=human, needs_review=False, review.status=reviewed | 所有字段正确 | ✅ |
| 10 | 回滚方法存在 | 代码审查 | — | `_rollback_candidate` 和 `_rollback_decision` 方法存在 | 方法已实现 | ✅ |

---

## P1-1: Inspector 异步竞态

| # | 测试项 | 验证方式 | 预期结果 | 状态 |
|---|--------|----------|----------|------|
| 11 | 请求代次变量存在 | 代码审查：`_request_generation` 变量 | 变量已声明，初始值=0 | ✅ |
| 12 | show_classification 递增代次 | 代码审查：`_request_generation += 1` | 每次 show_classification 调用时递增 | ✅ |
| 13 | 回调验证代次 | 代码审查：`_on_classification_loaded(generation, response)` 中 `if generation != _request_generation: return` | 旧响应被丢弃 | ✅ |
| 14 | 代次绑定到回调 | 代码审查：`.bind(current_generation)` | 代次通过 bind 传递 | ✅ |

---

## P1-2: Editor 异步竞态

| # | 测试项 | 验证方式 | 预期结果 | 状态 |
|---|--------|----------|----------|------|
| 15 | 请求代次变量存在 | 代码审查：`_request_generation` 和 `_submit_generation` | 两个变量已声明 | ✅ |
| 16 | show_editor 递增代次 | 代码审查：`_request_generation += 1` | 每次 show_editor 调用时递增 | ✅ |
| 17 | 分类详情回调验证代次 | 代码审查：`_on_classification_loaded(generation, response)` | 旧响应被丢弃 | ✅ |
| 18 | 提交回调验证代次 | 代码审查：`_on_override_result(submit_gen, response)` | 旧提交响应被丢弃 | ✅ |
| 19 | 切换资产时清空状态 | 代码审查：`show_editor` 中清空 `_current_classification`, `_current_version`, `_editing_tags`, `_notes_input.text`, `_conflict_label.visible` | 所有旧状态被清空 | ✅ |
| 20 | Taxonomy 不需要代次保护 | 代码审查：`_on_taxonomy_loaded` 无代次参数 | Taxonomy 是全局数据，独立缓存 | ✅ |

---

## P1-3: 移除旧版分类写入入口

| # | 测试项 | 验证方式 | 预期结果 | 状态 |
|---|--------|----------|----------|------|
| 21 | AnnotationEditor 无分类控件 | 代码审查：`annotation_editor.gd` | 无 `_category_edit`, `_subcategory_edit`, `_needs_review_check` | ✅ |
| 22 | AnnotationEditor 只保留 Tags 和 Notes | 代码审查：`_build_ui()` | 只有 Tags LineEdit, Notes TextEdit, Save Button | ✅ |
| 23 | `update_classification()` 废弃 | 代码审查：`asset_repository_bridge.gd` | 方法输出 `push_warning` 并返回 `false` | ✅ |
| 24 | `_on_save_pressed` 不调用 `update_classification()` | 代码审查：`annotation_editor.gd` | 只调用 `set_annotation()` | ✅ |

---

## P1-4: Bridge 请求协议

| # | 测试项 | 验证方式 | 预期结果 | 状态 |
|---|--------|----------|----------|------|
| 25 | stderr 不合并到 stdout | 代码审查：`OS.execute(_python_path, args, output, false)` | 第四参数为 `false` | ✅ |
| 26 | request_id 包含进程ID | 代码审查：`_generate_request_id()` | 格式为 `req_{timestamp}_{pid}_{random:06d}` | ✅ |
| 27 | 请求文件不覆盖已有文件 | 代码审查：`_write_request_file()` 中 `while FileAccess.file_exists(file_path)` 循环 | 存在则重新生成 request_id | ✅ |
| 28 | 失败请求保留 | 代码审查：`if exit_code == 0: _cleanup_request_file()` | 只有成功时才清理 | ✅ |
| 29 | REQUEST_TIMEOUT_MS 标记 | 代码审查：注释说明"无强制超时能力" | 注释已添加 | ✅ |
| 30 | 缓存命中使用 call_deferred | 代码审查：`get_taxonomy_async()` 中 `callback.call_deferred(...)` | 与未命中一致 | ✅ |
| 31 | Python 路径可配置 | 代码审查：`_python_path` 变量, `set_python_path()`, `_detect_python_path()` | 支持环境变量、项目设置、回退 | ✅ |

---

## P2: 服务错误和协议检查

| # | 测试项 | 命令 | 测试数据 | 预期结果 | 实际结果 | 状态 |
|---|--------|------|----------|----------|----------|------|
| 32 | 空 asset_id 被拒绝 | `service.handle_request({action: "get_classification_detail", params: {asset_id: ""}})` | asset_id="" | status=error, error_code=VALIDATION_ERROR | status=error, error_code=VALIDATION_ERROR | ✅ |
| 33 | 不存在的 asset_id 返回 error | `service.handle_request({action: "get_classification_detail", params: {asset_id: "nonexistent"}})` | asset_id="nonexistent" | status=error | status=error, error_code=VALIDATION_ERROR | ✅ |
| 34 | request_id 在正常响应中返回 | `service.handle_request({request_id: "req_3a", action: "get_taxonomy"})` | request_id="req_3a" | response.request_id="req_3a" | request_id present=True | ✅ |
| 35 | request_id 在错误响应中返回 | `service.handle_request({request_id: "req_3b", action: "unknown"})` | request_id="req_3b" | response.request_id="req_3b" | request_id present=True | ✅ |
| 36 | 无效 JSON 返回 PARSE_ERROR | subprocess: `python service.py --request-file <invalid_json>` | 文件内容=`{invalid json` | exit_code=2, error_code=PARSE_ERROR | exit_code=2, error_code=PARSE_ERROR | ✅ |
| 37 | main() 错误响应包含 request_id | 代码审查：`main()` 中 `FileNotFoundError` 和 `json.JSONDecodeError` 响应 | — | `"request_id": ""` 存在 | request_id="" 已添加 | ✅ |

---

## Godot 实际运行验收

| # | 测试项 | 验证方式 | 状态 |
|---|--------|----------|------|
| 38 | Godot 编辑器加载项目无错误 | `Godot --headless --check-only` 无脚本错误输出 | ✅ PASS |
| 39 | CLI 调用 get_classification_detail | subprocess 调用 Python 服务，stdout 返回有效 JSON | ✅ PASS |
| 40 | CLI 调用 submit_override 成功 | subprocess 调用，返回 candidate_id/decision_id/current | ✅ PASS |
| 41 | CLI 重复 request_id 幂等返回 | 相同 request_id 再次提交，返回 `idempotent: True` | ✅ PASS |
| 42 | CLI 版本冲突返回 CONFLICT | 使用过期 version 提交，返回 CONFLICT + version + current | ✅ PASS |
| 43 | CLI 空 expected_version 拒绝 | expected_version="" 返回 VALIDATION_ERROR | ✅ PASS |
| 44 | CLI stdout 只包含一份 JSON | `json.loads(result.stdout)` 成功解析 | ✅ PASS |
| 45 | CLI stderr 不包含 JSON | stderr 为空或不含 JSON response | ✅ PASS |
| 46 | Python 语法检查 | `py_compile.compile()` 无异常 | ✅ PASS |
| 47 | Manifest 数据正确持久化 | category/provenance/needs_review/review.status 全部正确 | ✅ PASS |
| 48 | AnnotationEditor 无分类控件 | 代码审查确认无 Category/Subcategory/Needs Review 控件 | ✅ PASS |
| 49 | update_classification 废弃 | 代码审查确认输出 push_warning 并返回 false | ✅ PASS |

---

## 总结

| 类别 | 测试项数 | 通过 | 待验证 | 失败 |
|------|----------|------|--------|------|
| P0-1 并发版本检查 | 6 | 6 | 0 | 0 |
| P0-2 写入一致性 | 4 | 4 | 0 | 0 |
| P1-1 Inspector 竞态 | 4 | 4 | 0 | 0 |
| P1-2 Editor 竞态 | 6 | 6 | 0 | 0 |
| P1-3 旧版入口移除 | 4 | 4 | 0 | 0 |
| P1-4 Bridge 协议 | 7 | 7 | 0 | 0 |
| P2 协议检查 | 6 | 6 | 0 | 0 |
| Godot 运行验收 | 12 | 12 | 0 | 0 |
| **总计** | **49** | **49** | **0** | **0** |
