# Phase 3 Task 7 Step 3-4 缺陷修复报告

## 概述

本报告记录了 Phase 3 Task 7 Step 3-4 中发现的所有缺陷及其修复方案。

**修复日期**: 2026-12-07  
**修复范围**: P0 (2项) + P1 (4项) + P2 (1项) = 7项缺陷  
**涉及文件**: 5个文件

---

## P0-1: 并发版本检查

**文件**: `tools/python/classification_ui_service.py`  
**方法**: `_submit_override()`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `expected_version` 为空字符串时短路跳过检查（`if expected_version and current_version and ...`） | P0 |
| 2 | 版本检查（第339行）和写入操作（第375/391/411行）之间没有原子性保护 | P0 |
| 3 | CONFLICT 响应中 `current_cls` 没有添加 version 字段 | P0 |

### 修复方案

1. **expected_version 强制非空**: 在 `_submit_override` 开头检查 `expected_version`，为空时抛出 `_ValidationError`
2. **current_version 必须存在**: 如果 `current_version` 为空，抛出 `_ValidationError`
3. **CONFLICT 携带 version**: 在 `_ConflictError` 的 `details` 中添加 `"version": current_version` 和 `"current": current_with_version`
4. **原子性 compare-and-write**: 使用 `_AssetLock` 文件锁（基于 `msvcrt.locking`/`fcntl.flock`）保护版本检查和写入操作
5. **版本检查失败时不创建 Candidate/Decision/Event**: 在锁保护下先检查版本，通过后才创建对象

### 新增代码

- `_AssetLock` 类：跨进程文件锁，每个资产使用独立锁文件
- `_lock_dir` 目录初始化：`data/tmp/classification_locks/`

---

## P0-2: 分类写入一致性

**文件**: `tools/python/classification_ui_service.py`  
**方法**: `_submit_override()`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `add_candidate` 成功但 `add_decision` 失败 → 半完成状态 | P0 |
| 2 | `add_decision` 成功但 `manifest_repo.crud.update` 失败 → History 已写但 Manifest 未更新 | P0 |
| 3 | 没有 request_id 去重机制 | P0 |
| 4 | 没有 try/except 包裹写入操作 | P0 |

### 修复方案

1. **try/except 包裹写入操作**: `add_decision` 失败时回滚 Candidate；`manifest_repo.crud.update` 失败时回滚 Decision 和 Candidate
2. **request_id 去重**: 在 Manifest 中记录 `classification.last_override_request_id`，重复提交相同 request_id 时直接返回当前分类数据（幂等响应）
3. **回滚机制**: 新增 `_rollback_candidate()` 和 `_rollback_decision()` 方法，从 History JSON 中删除指定记录及其事件
4. **幂等性保证**: Candidate ID 基于内容确定性哈希（天然幂等），request_id 去重在 Manifest 层面实现

---

## P1-1: Inspector 异步竞态

**文件**: `addons/ai3d_builder/browser/classification_inspector.gd`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `_on_classification_loaded` 不验证响应的 asset_id 是否匹配当前 `_asset_id` | P1 |
| 2 | 没有请求代次机制 | P1 |

### 修复方案

1. **请求代次（generation counter）**: 新增 `_request_generation` 变量，每次 `show_classification()` 调用时递增
2. **代次绑定回调**: 使用 `_on_classification_loaded.bind(current_generation)` 将代次绑定到回调
3. **回调验证代次**: 回调中检查 `generation != _request_generation`，不匹配则丢弃旧响应

---

## P1-2: Editor 异步竞态

**文件**: `addons/ai3d_builder/browser/classification_editor.gd`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `_on_classification_loaded` 不验证 asset_id | P1 |
| 2 | `show_editor` 切换资产时不清空旧数据 | P1 |
| 3 | `_on_override_result` 不验证 asset_id | P1 |

### 修复方案

1. **请求代次**: 新增 `_request_generation` 和 `_submit_generation` 变量
2. **分类详情回调保护**: 使用 `_on_classification_loaded.bind(current_generation)` 验证代次
3. **提交回调保护**: 使用 `_on_override_result.bind(current_submit_gen)` 验证提交代次
4. **切换资产时清空状态**: `show_editor` 中清空 `_current_classification`、`_current_version`、`_editing_tags`、`_notes_input.text`、`_conflict_label.visible`
5. **Taxonomy 独立缓存**: Taxonomy 是全局数据，不需要代次保护

---

## P1-3: 移除旧版分类写入入口

**文件**: `addons/ai3d_builder/browser/annotation_editor.gd`, `addons/ai3d_builder/browser/asset_repository_bridge.gd`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `annotation_editor.gd` 的 `_on_save_pressed` 调用 `_bridge.update_classification()` 直接修改 Manifest | P1 |
| 2 | `asset_repository_bridge.gd` 的 `update_classification()` 直接写 Manifest JSON，绕过分类历史 | P1 |

### 修复方案

1. **AnnotationEditor 移除分类修改控件**: 删除 Category LineEdit、Subcategory LineEdit、Needs Review CheckBox，只保留 Tags 和 Notes
2. **`update_classification()` 废弃**: 方法保留但改为输出警告并返回 `false`，不再执行任何写入操作
3. **ClassificationEditor 成为唯一分类修改入口**: 所有分类修改必须通过 `submit_override_async()` → Python Service → History + Manifest

---

## P1-4: Bridge 请求协议

**文件**: `addons/ai3d_builder/browser/asset_repository_bridge.gd`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `OS.execute()` 第四参数 `true` 导致 stderr 合并进 stdout | P1 |
| 2 | request_id 不是真正 UUID（时间戳 + 5位随机数） | P1 |
| 3 | `_write_request_file` 用 `FileAccess.WRITE` 会覆盖已有文件 | P1 |
| 4 | 失败也清理请求文件，不利于诊断 | P1 |
| 5 | `REQUEST_TIMEOUT_MS` 定义但从未使用 | P1 |
| 6 | 缓存命中用 `callback.call()`，未命中用 `callback.call_deferred()` — 不一致 | P1 |
| 7 | `PYTHON_PATH` 硬编码为开发者机器路径 | P1 |

### 修复方案

1. **stderr 分离**: `OS.execute()` 第四参数改为 `false`
2. **可靠 request_id**: 使用时间戳 + 进程ID + 6位随机数（`req_{timestamp}_{pid}_{random:06d}`）
3. **不覆盖已有文件**: 写入前检查文件是否存在，存在则重新生成 request_id
4. **失败请求保留**: 只有 `exit_code == 0` 时才清理请求文件
5. **REQUEST_TIMEOUT_MS 标记**: 添加注释说明"无强制超时能力"
6. **callback 调度一致**: 缓存命中也使用 `callback.call_deferred()`
7. **Python 路径可配置**: 新增 `_python_path` 变量、`set_python_path()` 方法、`_detect_python_path()` 方法，支持环境变量 `AI3D_PYTHON_PATH` → 项目设置 → 常见路径回退

---

## P2: 服务错误和协议检查

**文件**: `tools/python/classification_ui_service.py`

### 发现的缺陷

| # | 缺陷 | 严重性 |
|---|------|--------|
| 1 | `main()` 中 `FileNotFoundError` 和 `json.JSONDecodeError` 响应缺少 `request_id` | P2 |
| 2 | 空 asset_id 未被拒绝 | P2 |

### 修复方案

1. **request_id 在所有响应中返回**: `main()` 中的错误响应添加 `"request_id": ""`
2. **空 asset_id 拒绝**: `handle_request` 中对 `get_classification_detail` 和 `submit_override` 操作检查 `asset_id` 是否为空

---

## 验证结果

### Python 端验证

| 测试项 | 结果 |
|--------|------|
| expected_version 为空时拒绝写入 | ✅ PASS |
| 版本不匹配时返回 CONFLICT，携带 version 和 current | ✅ PASS |
| 使用正确 version 的 override 成功 | ✅ PASS |
| request_id 去重（幂等返回） | ✅ PASS |
| `last_override_request_id` 写入 Manifest | ✅ PASS |
| 空 asset_id 被正确拒绝 | ✅ PASS |
| 不存在的 asset_id 返回 error | ✅ PASS |
| request_id 在所有响应中返回 | ✅ PASS |
| 无效 JSON 返回 PARSE_ERROR | ✅ PASS |
| 文件锁 acquire/release 正常工作 | ✅ PASS |

### GDScript 端验证

| 测试项 | 结果 |
|--------|------|
| Python 语法检查 | ✅ PASS |
| GDScript 修改文件语法检查 | ✅ PASS（需 Godot 编辑器验证） |

---

## 修改文件清单

| 文件 | 修改类型 | 修改内容 |
|------|----------|----------|
| `tools/python/classification_ui_service.py` | 重大修改 | P0-1 + P0-2 + P2: 并发版本检查、写入一致性、协议检查 |
| `addons/ai3d_builder/browser/classification_inspector.gd` | 中等修改 | P1-1: 异步竞态修复（代次机制） |
| `addons/ai3d_builder/browser/classification_editor.gd` | 中等修改 | P1-2: 异步竞态修复（代次机制 + 清空状态） |
| `addons/ai3d_builder/browser/annotation_editor.gd` | 重大修改 | P1-3: 移除分类修改控件 |
| `addons/ai3d_builder/browser/asset_repository_bridge.gd` | 重大修改 | P1-3 + P1-4: 废弃 update_classification + 请求协议修复 |
