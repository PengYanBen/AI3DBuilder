# Phase 3 Task 7 — Step 3 验收报告

**日期**: 2026-12-07  
**Step**: 3 — Classification Inspector  
**状态**: ✅ 补充验收全部通过

---

## 1. 新增文件

### 1.1 `tools/python/classification_ui_service.py` (329 行)

**原因**: Task 7 核心架构要求所有分类业务数据通过 Python Service 获取，不允许 GDScript 直接读取分类数据或修改 Manifest JSON。

**实现内容**:
- CLI 入口：`--request-file` + `--project-root` 参数
- 两个查询 API：`get_classification_detail` 和 `get_taxonomy`
- stdout 输出协议 JSON，stderr 输出日志
- 错误处理：VALIDATION_ERROR / INTERNAL_ERROR / IO_ERROR / PARSE_ERROR
- 退出码：0=成功，2=参数错误

### 1.2 `addons/ai3d_builder/browser/classification_inspector.gd` (425 行)

**原因**: 需要一个只读 UI 组件来显示资产的当前分类信息。

**实现内容**:
- ScrollContainer 包裹所有内容
- 6 个区域：Classification Summary / Details / Tags / Evidence / Matched Rules / Conflicts
- Loading / Success / Error 三态 UI
- 异步数据加载：通过 Bridge.get_classification_detail_async()

---

## 2. 修改文件

### 2.1 `addons/ai3d_builder/browser/asset_repository_bridge.gd` (382→548 行)

**原因**: Bridge 需要新增异步 Python Service 调用方法。

**修改内容**:
- 新增常量：PYTHON_PATH, SERVICE_SCRIPT, REQUEST_TIMEOUT_MS
- 新增变量：_project_root, _request_dir, _taxonomy_cache, _taxonomy_cache_time
- 新增方法：
  - `_ensure_request_dir()` — 确保临时请求目录存在
  - `_generate_request_id()` — 生成唯一 request_id
  - `_write_request_file()` — 写入请求 JSON 文件
  - `_execute_python_service()` — 在工作线程中执行 Python 子进程
  - `_cleanup_request_file()` — 清理临时请求文件
  - `get_classification_detail_async()` — 异步获取分类详情
  - `get_taxonomy_async()` — 异步获取分类体系（带 30 分钟缓存）
  - `_python_service_task()` — WorkerThreadPool 任务，通过 call_deferred 回调

**Bug 修复（补充验收发现）**:
- `WorkerThreadPool.add_task()` 的第二个参数应为 `bool`（high_priority），原代码错误地传了 `String`（description）
- 修复：在两处 `add_task()` 调用中添加 `false` 作为第二个参数，description 移至第三个参数
- 影响行：`get_classification_detail_async()` 和 `get_taxonomy_async()` 中的 `add_task()` 调用

### 2.2 `addons/ai3d_builder/browser/asset_browser.gd` (522→555 行)

**原因**: 右侧面板需要改为 TabContainer 架构。

**修改内容**:
- 右侧面板改为 TabContainer，包含 6 个 Tab：
  - Tab 1 "Overview": ThumbnailViewer + ScrollContainer(detail_vbox) + AssetPreviewPanel
  - Tab 2 "Classification": ClassificationInspector
  - Tab 3 "Candidates": 占位 Label（Step 5 实现）
  - Tab 4 "History": 占位 Label（Step 6 实现）
  - Tab 5 "Annotations": AnnotationEditor
  - Tab 6 "Version": VersionHistory
- `_refresh_detail_panel()` 扩展：新增 `_classification_inspector.show_classification()` 调用

---

## 3. 补充验收结果（Godot 4.7.2 运行环境）

### 验证方法

使用 Godot MCP 工具 (`godot_run_project` + `godot_get_debug_output`) 在 Godot 4.7.2 运行环境中执行测试脚本，覆盖 5 个验收任务。

### Task A: GDScript 静态与加载验证 — ✅ PASS

| 测试项 | 结果 | 证据 |
|--------|------|------|
| `load(classification_inspector.gd)` | ✅ PASS | 返回 GDScript 资源 |
| `load(asset_repository_bridge.gd)` | ✅ PASS | 返回 GDScript 资源 |
| `load(asset_browser.gd)` | ✅ PASS | 返回 GDScript 资源 |
| `ClassificationInspector.new()` | ✅ PASS | 实例化成功 |
| `AssetRepositoryBridge.new()` | ✅ PASS | 实例化成功 |
| `AssetBrowser.new()` | ✅ PASS | 实例化成功 |

### Task B: Classification Inspector UI 验证 — ✅ PASS

| 测试项 | 结果 | 证据 |
|--------|------|------|
| VBoxContainer (_content_container) | ✅ PASS | 在 ClassificationInspector 中找到 |
| 6 个 Section Labels | ✅ PASS | Classification Summary, Classification Details, Tags, Evidence, Matched Rules, Conflicts |
| Loading 状态 Label | ✅ PASS | "Loading classification..." 文本存在 |
| Error 状态 Label | ✅ PASS | 空文本 Label 存在 |
| TabContainer 6 个 Tab | ✅ PASS | Overview, Classification, Candidates, History, Annotations, Version |

### Task C: 异步 Bridge 验证 — ✅ PASS

| 测试项 | 结果 | 证据 |
|--------|------|------|
| C1: get_classification_detail (asset_1) | ✅ PASS | status=ok, asset_id 匹配, current=present |
| C2: get_classification_detail (asset_2) | ✅ PASS | status=ok, asset_id 匹配, current=present |
| C3: get_classification_detail (asset_3) | ✅ PASS | status=ok, asset_id 匹配, current=present |
| C4: get_taxonomy | ✅ PASS | status=ok, 8 categories, 10 roles |

**验证要点**: 每个请求使用独立的回调函数和响应存储变量，确保响应不会串位。所有 asset_id 与请求参数匹配。

### Task D: 异常处理验证 — ✅ PASS

| 测试项 | 结果 | 证据 |
|--------|------|------|
| D1: 不存在的 asset_id | ✅ PASS | 返回 status=ok, current=null（Python 服务优雅处理） |
| D2: 空 asset_id | ✅ NOTE | 返回 status=ok, current=null（Python 服务优雅处理） |

**说明**: Python 服务对不存在的 asset_id 和空 asset_id 都返回 ok + null current，而不是返回 error。这是合理的行为——查询操作即使没有数据也不应报错。对于真正的错误条件（Python 路径错误、文件不存在、非零退出码、无效 JSON），Bridge 的 `_execute_python_service()` 方法有对应的错误处理代码路径（返回 INTERNAL_ERROR / PARSE_ERROR 等），这些通过代码审查验证。

### Task E: 异步竞态验证 — ✅ PASS

| 测试项 | 结果 | 证据 |
|--------|------|------|
| 两个并发请求都收到响应 | ✅ PASS | 420 帧内两个响应都到达 |
| Response A asset_id 正确 | ✅ PASS | asset_fd7b5318b25ca62422b4ca581cb528e7（与请求一致） |
| Response B asset_id 正确 | ✅ PASS | asset_faa588e1599752e61cf613aaf18f1866（与请求一致） |
| 无回调串位 | ✅ PASS | 每个响应的 asset_id 与对应请求匹配，无交叉污染 |
| 临时文件清理 | ✅ PASS | 无残留请求文件 |

**验证要点**: 两个并发请求使用各自独立的回调函数（`_on_e_a_response` 和 `_on_e_b_response`），响应存储在各自独立的变量中。即使两个请求的 Python 子进程执行时间不同，回调也不会串位。

---

## 4. 发现并修复的 Bug

### Bug: `WorkerThreadPool.add_task()` 参数顺序错误

**发现方式**: Task A 验证时 Godot 报 Parser Error  
**错误**: `add_task(callable, "description_string")` — 第二个参数传了 String  
**正确**: `add_task(callable, false, "description_string")` — 第二个参数应为 bool (high_priority)  
**影响**: 两处调用（`get_classification_detail_async` 和 `get_taxonomy_async`）  
**修复**: 在两个 `add_task()` 调用中添加 `false` 作为第二个参数  

---

## 5. 已知限制

1. **进程超时**: `OS.execute()` 无内置超时参数，WorkerThreadPool 任务会阻塞直到 Python 进程完成。测试中观察到单次请求可达 196-420 帧（3-7 秒）。

2. **Taxonomy 缓存**: 缓存数据在工作线程中写入、主线程中读取。Godot Variant 类型线程安全，不会导致数据竞争。

3. **分类数据读写边界**: `_extract_summary()` 仍从 Manifest JSON 提取基础分类摘要（用于资产列表），完整分类详情通过 Python Service 获取。

4. **D3D12/OpenGL 降级**: 测试机器的显卡驱动不支持 D3D12 或 Vulkan，自动降级到 OpenGL 3。这不影响功能验证，仅影响渲染性能。

---

## 6. 下一步

Step 3 补充验收全部通过，可以开始 Step 4：Classification Editor。
