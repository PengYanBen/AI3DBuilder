# Phase 3 Task 7 — Architecture Design (V2)

**日期**: 2026-12-07  
**基于**: phase3_task7_pre_audit.md + 用户反馈  
**目标**: 设计分类管理 UI 与人工审核工作流的完整架构

---

## 1. 通信架构

### 1.1 方案：临时文件 + Python CLI Subprocess

Godot 4 的 `OS.execute()` 不支持 stdin 输入参数。因此采用临时文件方案：

```
Godot UI
  → 生成临时 Request JSON 文件（含 request_id）
  → 启动 Python 子进程，传入 request 文件路径作为 CLI 参数
  → Python CLI 读取 Request 文件
  → Python 调用 ClassificationUIService 处理请求
  → Python stdout 输出单一 JSON Response
  → Godot 解析 stdout，更新 UI
  → 清理临时文件
```

**不引入 HTTP 微服务，也不需要长驻 Python 服务。**

### 1.2 临时文件管理

- **文件位置**: `data/tmp/classification_requests/`
- **文件命名**: `{request_id}.json`（request_id 使用 UUID 或时间戳+随机数）
- **Request 文件内容**: 完整的 JSON Request（见 §2）
- **清理策略**: 
  - 请求成功后立即删除临时文件
  - 请求失败时保留临时文件用于调试，但标记为 `.failed`
  - 启动时清理超过 1 小时的残留临时文件

### 1.3 Python CLI 命令协议

```bash
python tools/python/classification_ui_service.py \
    --request-file "data/tmp/classification_requests/{request_id}.json" \
    --project-root "D:/godotLearn/AI3DEnvironmentBuilder"
```

- `--request-file`: Request JSON 文件路径（必填）
- `--project-root`: 项目根目录路径（必填）
- stdout: 只输出协议 JSON Response（不输出任何其他内容）
- stderr: 日志输出（调试信息、错误堆栈等）
- 退出码: 0=成功，1=请求处理错误，2=参数错误，3=系统错误

### 1.4 Godot Bridge 异步执行方案

Python 请求不能阻塞 Godot 主线程。使用 `WorkerThreadPool` 执行异步请求：

```gdscript
# Bridge 中的异步执行
func _execute_python_service_async(
    action: String,
    params: Dictionary,
    callback: Callable
) -> void:
    # 1. 生成 request_id
    var request_id := _generate_request_id()
    
    # 2. 写入临时 Request 文件
    var request := {
        "request_id": request_id,
        "action": action,
        "params": params
    }
    var request_path := _get_request_file_path(request_id)
    _write_request_file(request_path, request)
    
    # 3. 在 WorkerThreadPool 中执行
    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path),
        "classification_service_" + request_id
    )
```

**UI 状态管理**：
- **Loading**: 请求发出后，UI 显示 Loading 状态（旋转图标或进度条）
- **Success**: 收到成功响应，UI 更新数据，显示内容
- **Error**: 收到错误响应或超时，UI 显示错误信息，提供重试按钮

### 1.5 请求超时和异常处理

- **默认超时**: 30 秒（Python 启动 + 处理时间通常 <5 秒）
- **超时处理**: 超时后取消任务，删除临时文件，UI 显示超时错误
- **进程崩溃**: 检查退出码，非 0 时解析 stderr 获取错误信息
- **JSON 解析失败**: stdout 不是合法 JSON 时，返回解析错误
- **网络/文件错误**: 临时文件写入失败时，返回 IO 错误

### 1.6 错误码设计

| 错误码 | 含义 | HTTP 类比 |
|--------|------|-----------|
| `OK` | 请求成功 | 200 |
| `VALIDATION_ERROR` | 分类验证失败（无效的 category/subcategory/role 等） | 400 |
| `NOT_FOUND` | 资产或候选不存在 | 404 |
| `CONFLICT` | 并发冲突（版本不匹配） | 409 |
| `INTERNAL_ERROR` | Python 服务内部错误 | 500 |
| `TIMEOUT` | 请求超时 | 504 |
| `IO_ERROR` | 文件读写错误 | 500 |
| `PARSE_ERROR` | JSON 解析错误 | 400 |

Response 中的错误格式：
```json
{
    "status": "error",
    "error_code": "VALIDATION_ERROR",
    "error_message": "Invalid category: 'spaceship'",
    "error_details": ["Valid categories: architecture, structural, prop, ..."]
}
```

---

## 2. JSON Request/Response Schema

### 2.1 Request Schema

所有 Request 共享统一外层结构：

```json
{
    "request_id": "req_20261207_001",
    "action": "get_classification_detail",
    "params": { ... }
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| request_id | string | 是 | 唯一请求标识（UUID 或时间戳+随机数） |
| action | string | 是 | 操作名称 |
| params | object | 是 | 操作参数（各 action 不同） |

### 2.2 Response Schema

所有 Response 共享统一外层结构：

```json
{
    "request_id": "req_20261207_001",
    "status": "ok",
    "data": { ... }
}
```

或错误时：

```json
{
    "request_id": "req_20261207_001",
    "status": "error",
    "error_code": "VALIDATION_ERROR",
    "error_message": "...",
    "error_details": [...]
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| request_id | string | 是 | 与 Request 的 request_id 对应 |
| status | string | 是 | "ok" 或 "error" |
| data | object | status=ok 时 | 操作返回数据 |
| error_code | string | status=error 时 | 错误码（见 §1.6） |
| error_message | string | status=error 时 | 人类可读的错误描述 |
| error_details | array | 可选 | 错误详情列表 |

### 2.3 分类数据读写边界

**通过 Python Service 获取的数据**（不允许 Godot 直接读取）：

| 数据 | 对应 API |
|------|----------|
| Current Classification | `get_classification_detail` |
| Classification Candidates | `get_candidates` |
| Classification Decisions | `get_classification_detail` / `get_classification_history` |
| Classification Events | `get_classification_detail` / `get_classification_history` |
| Taxonomy | `get_taxonomy` |
| Review Queue | `get_review_queue` |

**保留现有 Godot 直接读取的数据**（非分类业务数据）：

| 数据 | 现有方法 |
|------|----------|
| 资产基础元数据（文件名、路径等） | `get_asset_detail()` |
| 缩略图路径 | `get_thumbnail_paths()` |
| 资产列表 | `get_asset_list()` |
| 3D Preview 数据 | `AssetPreviewPanel` 内部逻辑 |

**所有写操作必须经过 Python Service**（不允许 Godot GDScript 直接修改 Manifest JSON 或 SQLite）：

| 操作 | 对应 API |
|------|----------|
| 人工覆盖分类 | `submit_override` |
| 接受候选 | `accept_candidate` |
| 拒绝候选 | `reject_candidate` |
| 恢复分类 | `restore_classification` |

### 2.4 并发修改冲突处理

为避免过期 UI 覆盖最新分类，所有修改操作需要携带 `expected_version`：

- `get_classification_detail` 返回 `current` 时包含 `version` 字段（基于最新 decision 的 timestamp 或序号）
- 修改操作（submit_override, accept_candidate, reject_candidate, restore_classification）的 Request 中携带 `expected_version`
- Python 服务层比较 `expected_version` 与当前实际 version：
  - 匹配 → 执行操作
  - 不匹配 → 返回 `CONFLICT` 错误，包含当前最新分类数据
- Godot UI 收到 `CONFLICT` 错误后，刷新分类详情，提示用户数据已变更

---

## 3. Python Service API 清单

### 3.1 查询操作

#### get_classification_detail

获取资产的完整分类信息（当前分类 + 候选 + 决策 + 事件）。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7"
}
```

**Response data**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "current": {
        "category": "architecture",
        "subcategory": "wall",
        "role": "structural_wall_segment",
        "facade_orientation": "unknown",
        "confidence": 0.5,
        "provenance": "rules",
        "needs_review": true,
        "tags": ["brick"],
        "evidence": ["Filename contains 'brick'"],
        "matched_rules": [{"rule_name": "filename_wall", "score": 0.3}],
        "conflicts": [],
        "classifier_name": "deterministic",
        "classifier_version": "1.0.0",
        "version": "2026-12-07T10:00:01Z"
    },
    "candidates": [...],
    "decisions": [...],
    "events": [...]
}
```

#### get_candidates

获取资产的候选列表（不含决策和事件）。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "source_filter": null
}
```

**Response data**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "candidates": [
        {
            "candidate_id": "cand_001",
            "source": "rules",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "confidence": 0.5,
            "evidence": [...],
            "matched_rules": [...],
            "conflicts": [],
            "created_at": "2026-12-07T10:00:00Z",
            "classifier_name": "deterministic",
            "classifier_version": "1.0.0",
            "decision": {
                "decision_id": "dec_001",
                "decision_type": "ACCEPT",
                "decided_by": "auto",
                "decided_at": "2026-12-07T10:00:01Z"
            }
        }
    ]
}
```

#### get_classification_history

获取资产的分类历史（决策 + 事件时间线，不含候选详情）。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "limit": 50,
    "offset": 0
}
```

**Response data**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "total": 5,
    "decisions": [...],
    "events": [...]
}
```

#### get_review_queue

获取需要审核的资产列表，支持分页。

**Request params**:
```json
{
    "filters": {
        "category": "architecture",
        "min_confidence": 0.0,
        "max_confidence": 0.3,
        "provenance": "rules",
        "has_conflicts": false
    },
    "limit": 50,
    "offset": 0
}
```

**Response data**:
```json
{
    "total": 15,
    "limit": 50,
    "offset": 0,
    "items": [
        {
            "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
            "display_name": "Brick_InteriorWall_3",
            "category": "architecture",
            "subcategory": "wall",
            "confidence": 0.5,
            "provenance": "rules",
            "needs_review": true,
            "has_conflicts": false,
            "candidate_count": 1,
            "thumbnail_path": "data/thumbnails/.../perspective.png"
        }
    ]
}
```

#### get_taxonomy

获取分类体系定义。

**Request params**: `{}`

**Response data**:
```json
{
    "taxonomy_version": "1.0",
    "categories": [
        {
            "name": "architecture",
            "description": "Building components...",
            "subcategories": ["wall", "floor", "roof", "door", "window", "stairs", "building"]
        }
    ],
    "roles": [
        {
            "name": "structural_wall_segment",
            "description": "...",
            "applicable_categories": ["architecture"]
        }
    ],
    "facade_orientations": ["unknown", "north", "south", "east", "west"]
}
```

### 3.2 操作

#### submit_override

人工覆盖分类。创建 HUMAN 来源的候选，然后自动 ACCEPT。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "expected_version": "2026-12-07T10:00:01Z",
    "category": "architecture",
    "subcategory": "wall",
    "role": "structural_wall_segment",
    "facade_orientation": "north",
    "tags": ["brick", "interior"],
    "notes": "User corrected classification"
}
```

**Response data**:
```json
{
    "candidate_id": "cand_002",
    "decision_id": "dec_002",
    "current": {
        "category": "architecture",
        "subcategory": "wall",
        "role": "structural_wall_segment",
        "facade_orientation": "north",
        "confidence": 1.0,
        "provenance": "human",
        "needs_review": false,
        "tags": ["brick", "interior"],
        "version": "2026-12-07T11:00:00Z"
    }
}
```

#### accept_candidate

接受一个候选。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "expected_version": "2026-12-07T10:00:01Z",
    "candidate_id": "cand_001",
    "notes": "Looks correct"
}
```

#### reject_candidate

拒绝一个候选。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "expected_version": "2026-12-07T10:00:01Z",
    "candidate_id": "cand_001",
    "notes": "Wrong classification"
}
```

#### restore_classification

恢复到之前的某个决策状态。

**Request params**:
```json
{
    "asset_id": "fd7b5318b25ca62422b4ca581cb528e7",
    "expected_version": "2026-12-07T11:00:00Z",
    "target_decision_id": "dec_001",
    "notes": "Restoring to auto-accepted state"
}
```

---

## 4. Bridge 调用流程

### 4.1 流程图

```
[Godot UI Component]
    │
    │ 1. 用户触发操作（如点击 Accept 按钮）
    ▼
[ClassificationCandidatePanel._on_accept_pressed()]
    │
    │ 2. 调用 Bridge 方法
    ▼
[AssetRepositoryBridge.accept_candidate(asset_id, candidate_id, notes)]
    │
    │ 3. 生成 request_id，写入临时 Request JSON 文件
    ▼
[临时文件: data/tmp/classification_requests/{request_id}.json]
    │
    │ 4. WorkerThreadPool 启动异步任务
    ▼
[_python_service_task(request_path)]
    │
    │ 5. OS.execute() 启动 Python 子进程
    ▼
[Python: classification_ui_service.py --request-file {path} --project-root {root}]
    │
    │ 6. Python 读取 Request 文件，处理请求
    │ 7. Python stdout 输出 JSON Response
    ▼
[Godot: 解析 stdout，获取 Response]
    │
    │ 8. 删除临时文件
    │ 9. 通过 Callable 回调通知 UI 组件
    ▼
[ClassificationCandidatePanel._on_accept_result(response)]
    │
    │ 10. UI 更新：显示 Success 或 Error 状态
    ▼
[Godot UI Component — 更新完成]
```

### 4.2 Bridge 新增方法

```gdscript
# === 查询操作（异步） ===
func get_classification_detail_async(
    asset_id: String,
    callback: Callable
) -> void

func get_candidates_async(
    asset_id: String,
    callback: Callable,
    source_filter: String = ""
) -> void

func get_classification_history_async(
    asset_id: String,
    callback: Callable,
    limit: int = 50,
    offset: int = 0
) -> void

func get_review_queue_async(
    callback: Callable,
    filters: Dictionary = {},
    limit: int = 50,
    offset: int = 0
) -> void

func get_taxonomy_async(
    callback: Callable
) -> void

# === 操作（异步） ===
func submit_override_async(
    asset_id: String,
    category: String,
    subcategory: String,
    role: String,
    facade_orientation: String,
    tags: Array,
    notes: String,
    expected_version: String,
    callback: Callable
) -> void

func accept_candidate_async(
    asset_id: String,
    candidate_id: String,
    notes: String,
    expected_version: String,
    callback: Callable
) -> void

func reject_candidate_async(
    asset_id: String,
    candidate_id: String,
    notes: String,
    expected_version: String,
    callback: Callable
) -> void

func restore_classification_async(
    asset_id: String,
    target_decision_id: String,
    notes: String,
    expected_version: String,
    callback: Callable
) -> void
```

### 4.3 现有方法保留

以下现有方法**保留不变**（非分类业务数据）：

- `get_asset_list()` — 资产列表
- `get_asset_detail(asset_id)` — 资产详情（文件名、路径、分析数据等）
- `get_thumbnail_paths(asset_id)` — 缩略图路径
- `_extract_summary(manifest)` — 保留但扩展（见 §4.4）

### 4.4 _extract_summary 扩展

`_extract_summary()` 继续从 Manifest JSON 提取基础分类摘要（用于资产列表显示），但**分类详情**通过 Python Service 获取：

```gdscript
func _extract_summary(manifest: Dictionary) -> Dictionary:
    var classification := manifest.get("classification", {})
    return {
        "category": classification.get("category", "other"),
        "subcategory": classification.get("subcategory", "unknown"),
        "role": classification.get("role", "none"),
        "facade_orientation": classification.get("facade_orientation", "unknown"),
        "confidence": classification.get("confidence", 0.0),
        "provenance": classification.get("provenance", "unknown"),
        "needs_review": classification.get("needs_review", true),
        "tags": classification.get("tags", []),
    }
```

### 4.5 annotation_editor.gd 改造

现有 `annotation_editor.gd` 的 `update_classification()` 直接修改 Manifest JSON，必须改为通过 Python Service：

**改造前**（直接写 Manifest）：
```gdscript
func _on_save_pressed() -> void:
    _bridge.update_classification(
        _asset_id, _category, _subcategory, _confidence, _needs_review
    )
```

**改造后**（通过 Python Service）：
```gdscript
func _on_save_pressed() -> void:
    _bridge.submit_override_async(
        _asset_id,
        _category, _subcategory, _role,
        _facade_orientation, _tags, _notes,
        _current_version,
        _on_override_result
    )

func _on_override_result(response: Dictionary) -> void:
    if response.status == "ok":
        # 更新 UI 显示新分类
        _update_ui_from_classification(response.data.current)
    elif response.error_code == "CONFLICT":
        # 数据已变更，刷新分类详情
        _show_conflict_warning(response.data.current)
    else:
        _show_error(response.error_message)
```

### 4.6 现有 update_classification 方法处理

现有 `asset_repository_bridge.gd` 中的 `update_classification()` 方法直接修改 Manifest JSON。改造方案：

1. **保留方法签名**但改为内部调用 `submit_override_async()`
2. **废弃直接写 Manifest 的代码路径**
3. 添加 `@deprecated` 注释引导调用方迁移

---

## 5. UI 组件设计

### 5.1 右侧面板布局

保留现有三面板 Asset Browser，右侧面板改为 TabContainer：

| Tab | 组件 | 职责 |
|-----|------|------|
| Overview | ThumbnailViewer + AssetPreviewPanel | 缩略图和 3D 预览 |
| Classification | ClassificationInspector + ClassificationEditor | 分类查看和编辑 |
| Candidates | ClassificationCandidatePanel | 候选审核 |
| History | ClassificationHistoryPanel | 分类历史时间线 |
| Annotations | AnnotationEditor（改造后） | 标注编辑 |
| Version | VersionHistory | 版本历史 |

### 5.2 ClassificationInspector

**职责**：显示资产的当前分类信息（只读）

**显示内容**：
- Category + Subcategory（带颜色标识）
- Role
- Facade Orientation
- Confidence（进度条）
- Provenance（来源标识：rules/ai/human）
- Tags
- Evidence（证据列表）
- Matched Rules（匹配规则列表）
- Conflicts（冲突信息）
- Needs Review 标识

**数据来源**：`get_classification_detail` 返回的 `current` 字段

**接口**：
```gdscript
func show_classification(asset_id: String) -> void
func _on_classification_loaded(response: Dictionary) -> void
```

### 5.3 ClassificationEditor

**职责**：允许用户修改分类（override 操作）

**UI 元素**：
- Category 下拉选择
- Subcategory 下拉选择（根据 category 动态更新）
- Role 下拉选择（根据 category 过滤）
- Facade Orientation 下拉选择
- Tags 编辑（可添加/删除）
- Notes 输入框
- Submit 按钮 → 调用 `submit_override_async()`
- Reset 按钮 → 恢复到当前分类

**数据来源**：`get_taxonomy` 提供下拉选项，`get_classification_detail` 提供当前值

**接口**：
```gdscript
func show_editor(asset_id: String) -> void
func _on_submit_pressed() -> void
func _on_reset_pressed() -> void
func _on_override_result(response: Dictionary) -> void
```

### 5.4 ClassificationCandidatePanel

**职责**：显示候选列表，支持 accept/reject 操作

**UI 元素**：
- 候选列表（每个候选显示来源、分类、置信度、证据）
- Accept 按钮 → 调用 `accept_candidate_async()`
- Reject 按钮 → 调用 `reject_candidate_async()`
- 已决策的候选显示决策结果

**数据来源**：`get_candidates` 或 `get_classification_detail` 的 `candidates` 字段

**接口**：
```gdscript
func show_candidates(asset_id: String) -> void
func _on_accept_pressed(candidate_id: String) -> void
func _on_reject_pressed(candidate_id: String) -> void
func _on_accept_result(response: Dictionary) -> void
func _on_reject_result(response: Dictionary) -> void
```

### 5.5 ClassificationHistoryPanel

**职责**：显示分类历史时间线

**UI 元素**：
- 时间线列表（事件 + 决策，按时间排序）
- 每个条目显示：时间、事件类型、详情
- Restore 按钮（在决策条目上）→ 调用 `restore_classification_async()`

**数据来源**：`get_classification_history`

**接口**：
```gdscript
func show_history(asset_id: String) -> void
func _on_restore_pressed(decision_id: String) -> void
func _on_restore_result(response: Dictionary) -> void
```

### 5.6 ClassificationReviewQueue

**职责**：显示 needs_review 资产列表

**UI 元素**：
- 左侧面板新增 "Review Queue" 模式切换
- 显示 needs_review 资产列表
- 过滤器（category, confidence range, provenance, has_conflicts）
- 分页控件（上一页/下一页）
- 点击资产 → 在右侧面板显示分类详情

**数据来源**：`get_review_queue`

**接口**：
```gdscript
func show_review_queue(filters: Dictionary) -> void
func _on_asset_selected(asset_id: String) -> void
func _on_next_page_pressed() -> void
func _on_prev_page_pressed() -> void
```

### 5.7 UI 刷新机制

- **操作成功后**：刷新当前 Tab 的数据（调用对应的 get_* API）
- **操作失败后**：保持当前 UI 状态，显示错误信息
- **CONFLICT 错误**：刷新所有分类相关 Tab 的数据，提示用户数据已变更
- **资产切换时**：所有分类相关 Tab 重新加载数据
- **审核队列刷新**：手动刷新按钮 + 操作成功后自动刷新

---

## 6. Python 服务层设计

### 6.1 classification_ui_service.py

```python
"""
Phase 3 Task 7 — Classification UI Service

Godot UI 的 Python 服务层。通过 CLI 接收 JSON 请求，执行分类操作，返回 JSON 响应。

核心原则：
- 所有写操作必须经过 ClassificationHistoryRepository
- 所有写操作必须产生 ClassificationDecision 和 ClassificationEvent
- Manifest JSON 的更新由本服务层执行，不允许 Godot 直接写入
- 所有修改操作支持并发冲突检查（expected_version）
"""

import json
import sys
import os
import argparse

# 添加项目根目录到 sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "tools", "python"))

from classification_taxonomy import ClassificationTaxonomy
from classifier.history import (
    ClassificationHistoryRepository,
    ClassificationCandidate,
    ClassificationDecision,
    DecisionType,
    ClassificationSource,
    ClassificationResolver,
)
from manifest_repository import ManifestRepository


class ClassificationUIService:
    """分类 UI 服务层"""

    def __init__(self, project_root: str):
        self.project_root = project_root
        self.taxonomy = ClassificationTaxonomy(
            os.path.join(project_root, "schemas",
                         "classification_taxonomy_v1_data.json")
        )
        self.taxonomy.load()
        self.history_repo = ClassificationHistoryRepository(
            os.path.join(project_root, "data", "classification_history"),
            os.path.join(project_root, "data", "classification_history.db")
        )
        self.manifest_repo = ManifestRepository(
            os.path.join(project_root, "data", "manifests")
        )

    def handle_request(self, request: dict) -> dict:
        """处理 JSON 请求，返回 JSON 响应"""
        request_id = request.get("request_id", "")
        action = request.get("action", "")
        params = request.get("params", {})

        handlers = {
            "get_classification_detail": self._get_classification_detail,
            "get_candidates": self._get_candidates,
            "get_classification_history": self._get_classification_history,
            "get_review_queue": self._get_review_queue,
            "get_taxonomy": self._get_taxonomy,
            "submit_override": self._submit_override,
            "accept_candidate": self._accept_candidate,
            "reject_candidate": self._reject_candidate,
            "restore_classification": self._restore_classification,
        }

        handler = handlers.get(action)
        if handler is None:
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": "VALIDATION_ERROR",
                "error_message": f"Unknown action: {action}",
            }

        try:
            data = handler(params)
            return {
                "request_id": request_id,
                "status": "ok",
                "data": data,
            }
        except Exception as e:
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": type(e).__name__,
                "error_message": str(e),
            }


def main():
    """主入口：CLI 模式"""
    parser = argparse.ArgumentParser(
        description="Classification UI Service for Godot"
    )
    parser.add_argument(
        "--request-file",
        required=True,
        help="Path to request JSON file"
    )
    parser.add_argument(
        "--project-root",
        required=True,
        help="Project root directory"
    )
    args = parser.parse_args()

    # 读取 Request 文件
    with open(args.request_file, "r", encoding="utf-8") as f:
        request = json.load(f)

    # 处理请求
    service = ClassificationUIService(args.project_root)
    response = service.handle_request(request)

    # stdout 只输出协议 JSON
    sys.stdout.write(json.dumps(response, ensure_ascii=False))


if __name__ == "__main__":
    main()
```

### 6.2 服务层与现有模块的依赖关系

```
classification_ui_service.py
    ├── classification_taxonomy.py (ClassificationTaxonomy)
    ├── classifier/history/__init__.py
    │   ├── ClassificationHistoryRepository
    │   ├── ClassificationCandidate
    │   ├── ClassificationDecision + DecisionType
    │   ├── ClassificationSource
    │   └── ClassificationResolver
    └── manifest_repository.py (ManifestRepository)
```

### 6.3 与现有代码的兼容性说明

| 现有代码 | 兼容性 | 说明 |
|----------|--------|------|
| `ClassificationTaxonomy` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationCandidate` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationDecision` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationEvent` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationResolver` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationHistoryRepository` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationSource` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationResult` | ✅ 完全兼容 | 直接复用，无需修改 |
| `DeterministicClassifier` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ClassificationRuleEngine` | ✅ 完全兼容 | 直接复用，无需修改 |
| `ManifestRepository` | ⚠️ 需验证 | 需确认 `update_classification()` 方法是否存在 |
| `classifier/__init__.py` | ⚠️ 隐式导入 | 使用 `sys.path.insert` workaround，不影响服务层 |
| `asset_repository_bridge.gd` | 🔧 需改造 | 新增异步方法，改造 update_classification |
| `annotation_editor.gd` | 🔧 需改造 | 改为通过 Python Service 提交操作 |
| `asset_browser.gd` | 🔧 需扩展 | 右侧面板改为 TabContainer |

---

## 7. 数据一致性保障

### 7.1 Manifest 与 History 的同步

所有写操作流程：
1. Python 服务层接收请求
2. 验证 `expected_version`（并发冲突检查）
3. 通过 ClassificationHistoryRepository 创建候选/决策/事件
4. 通过 ClassificationResolver 解析新的当前分类
5. 通过 ManifestRepository 更新 Manifest JSON 的 classification 字段
6. 返回结果给 Godot UI

### 7.2 失败回滚

如果 Manifest 更新失败：
- 候选/决策/事件已经写入 History（不可撤销）
- 下次 resolver 解析时会重新计算当前分类
- Manifest 可以通过 reconcile 操作重建

如果 History 写入失败：
- 不更新 Manifest
- 返回错误给 Godot UI
- 用户可以重试

### 7.3 缓存策略

- Taxonomy 数据可以缓存在 Godot 端（启动时加载一次）
- 审核队列结果可以缓存（30 秒过期）
- 分类详情不缓存（每次都从 Python 服务层获取最新数据）

---

## 8. 实现顺序

| Step | 组件 | Python API | Bridge 方法 |
|------|------|------------|-------------|
| Step 3 | ClassificationInspector | `get_classification_detail` | `get_classification_detail_async` |
| Step 4 | ClassificationEditor | `submit_override`, `get_taxonomy` | `submit_override_async`, `get_taxonomy_async` |
| Step 5 | ClassificationCandidatePanel | `get_candidates`, `accept_candidate`, `reject_candidate` | `get_candidates_async`, `accept_candidate_async`, `reject_candidate_async` |
| Step 6 | ClassificationHistoryPanel | `get_classification_history`, `restore_classification` | `get_classification_history_async`, `restore_classification_async` |
| Step 7 | ClassificationReviewQueue | `get_review_queue` | `get_review_queue_async` |

每个 Step 的实现包括：
1. Python 服务层 API 实现
2. Bridge 异步方法实现
3. Godot UI 组件实现
4. 集成测试
