# Phase 3 Task 7 — Pre-Implementation Audit Report

**日期**: 2026-12-07  
**审计范围**: 分类管理 UI 与人工审核工作流  
**审计目标**: 评估现有 Godot UI 架构和 Python 数据层，识别 Task 7 实现所需的改造点

---

## 1. Godot UI 架构现状

### 1.1 核心文件清单

| 文件 | 行数 | 职责 |
|------|------|------|
| `asset_repository_bridge.gd` | 382 | 数据访问层 — 直接读取 Manifest JSON 和 SQLite |
| `asset_browser.gd` | 522 | 三面板布局主界面（左：分类/过滤，中：缩略图网格，右：属性详情） |
| `asset_preview_panel.gd` | 231 | 3D 预览面板 |
| `annotation_editor.gd` | 142 | 标注编辑器 — **直接写 Manifest JSON** |
| `thumbnail_viewer.gd` | 70 | 缩略图查看器（四视角 TabContainer） |
| `version_history.gd` | 62 | 版本历史面板 |
| `status_panel.gd` | 104 | 状态面板 |

### 1.2 数据访问架构

**`asset_repository_bridge.gd`** 是所有 UI 组件的数据访问入口。关键发现：

1. **直接文件 I/O** — Bridge 直接读取 Manifest JSON 文件和 SQLite 数据库，**没有** Python 子进程通信机制
2. **同步操作** — 所有数据操作都是同步的，没有异步请求/响应模式
3. **直接写入 Manifest** — `update_classification()` 方法直接修改 Manifest JSON 文件，违反 Task 7 核心原则

关键方法：
- `get_asset_list()` — 从 SQLite 查询资产列表
- `get_asset_detail(asset_id)` — 从 Manifest JSON 读取完整资产记录
- `get_thumbnail_paths(asset_id)` — 获取缩略图路径
- `update_classification(asset_id, category, subcategory, confidence, needs_review)` — **直接写 Manifest JSON**（需改造）
- `_extract_summary(manifest)` — 从 Manifest 提取分类摘要（缺少 role、facade_orientation、source 字段）

### 1.3 分类数据提取

`_extract_summary()` 当前提取的字段：
- `category` ✅
- `subcategory` ✅
- `confidence` ✅
- `needs_review` ✅

**缺少的字段**（Task 7 需要）：
- `role` ❌ — 组装角色
- `facade_orientation` ❌ — 立面朝向
- `provenance` ❌ — 分类来源（rules/ai/human/hybrid）
- `tags` ❌ — 标签列表
- `evidence` ❌ — 证据列表
- `matched_rules` ❌ — 匹配规则列表
- `conflicts` ❌ — 冲突信息

### 1.4 现有分类编辑能力

**`annotation_editor.gd`** 提供有限的分类编辑能力：
- Category 下拉选择（8 个分类）
- Subcategory 下拉选择（根据 category 动态更新）
- Confidence 滑块
- Needs Review 复选框
- Save 按钮调用 `_bridge.update_classification()` 直接写 Manifest

**问题**：
1. 没有 role 编辑
2. 没有 facade_orientation 编辑
3. 没有 tags 编辑
4. 没有分类历史查看
5. 没有候选审核功能
6. 没有 override/restore 操作
7. 直接写 Manifest，不经过 Python 服务层，不产生 ClassificationDecision 和 ClassificationEvent

### 1.5 UI 布局结构

`asset_browser.gd` 的右侧面板当前包含：
- ThumbnailViewer — 缩略图查看
- AssetPreviewPanel — 3D 预览
- AnnotationEditor — 标注编辑（需改造）
- VersionHistory — 版本历史

Task 7 需要新增的 UI 组件：
- ClassificationInspector — 分类详情查看（当前分类、来源、置信度、证据）
- ClassificationEditor — 分类编辑（override 操作）
- ClassificationCandidatePanel — 候选审核（accept/reject）
- ClassificationHistoryPanel — 分类历史（决策和事件时间线）
- ClassificationReviewQueue — 审核队列（needs_review 资产列表）

---

## 2. Python 数据层架构现状

### 2.1 核心文件清单

| 文件 | 行数 | 职责 |
|------|------|------|
| `manifest_repository.py` | 890 | 统一入口 API（AssetRepository, ManifestSync, AnnotationStore 等） |
| `classification_taxonomy.py` | 242 | 分类体系加载、验证和查询 |
| `classifier/__init__.py` | 5 | 包入口（隐式相对导入） |
| `classifier/classification_result.py` | 128 | 分类结果数据结构 |
| `classifier/classification_rules.py` | 847 | 规则引擎（FilenameRule, NodeNameRule 等） |
| `classifier/deterministic_classifier.py` | 236 | 确定性分类器 |
| `classifier/history/__init__.py` | 41 | 历史包入口 |
| `classifier/history/classification_source.py` | 51 | 分类来源枚举（RULES/AI/HUMAN） |
| `classifier/history/classification_candidate.py` | 253 | 候选数据结构 |
| `classifier/history/classification_decision.py` | 131 | 决策数据结构（ACCEPT/REJECT/OVERRIDE/RESTORE） |
| `classifier/history/classification_event.py` | 200 | 事件数据结构（不可变） |
| `classifier/history/classification_resolver.py` | 223 | 分类解析器 |
| `classifier/history/classification_history_repository.py` | 377 | 历史存储和检索 |

### 2.2 数据模型

#### ClassificationSource（来源枚举）
- `RULES` (priority=1) — 确定性规则分类器输出
- `AI` (priority=2) — AI 分类器输出
- `HUMAN` (priority=3) — 人工确认（最高优先级）
- `from_provenance()` 支持 rules/ai/hybrid/human/unknown 映射

#### ClassificationCandidate（候选）
核心字段：candidate_id, asset_id, source, category, subcategory, role, facade_orientation, confidence, evidence, matched_rules, conflicts, created_at, classifier_name, classifier_version

#### ClassificationDecision（决策）
- `DecisionType.ACCEPT` — 接受候选
- `DecisionType.REJECT` — 拒绝候选
- `DecisionType.OVERRIDE` — 用人工分类覆盖
- `DecisionType.RESTORE` — 恢复到之前的状态
- 核心字段：decision_id, asset_id, candidate_id, decision_type, decided_by, decided_at, override_category, override_subcategory, override_role, override_facade_orientation, notes

#### ClassificationEvent（事件，不可变）
- `EventType.CANDIDATE_CREATED` — 候选创建
- `EventType.ACCEPTED` — 候选被接受
- `EventType.REJECTED` — 候选被拒绝
- `EventType.DECISION_OVERRIDDEN` — 决策被覆盖
- `EventType.RESTORED` — 恢复到之前状态

#### ClassificationResolver（解析器）
- `resolve(asset_id)` — 根据候选和决策历史解析当前正式分类
- 人工分类保护：HUMAN 来源的候选被 ACCEPT 后，后续 RULES/AI 候选不会自动覆盖
- 自动 accept 判断：confidence >= 0.8 且无冲突的候选自动 accept

#### ClassificationHistoryRepository（历史存储）
- JSON 文件为权威源，SQLite 为搜索索引
- `add_candidate()` — 添加候选
- `add_decision()` — 添加决策（同时生成事件）
- `get_candidates()` — 获取资产的所有候选
- `get_decisions()` — 获取资产的所有决策
- `get_history()` — 获取完整历史（候选+决策+事件）
- `reconcile()` — 从 JSON 重建 SQLite 索引

### 2.3 分类体系（Taxonomy v1.0）

8 个 category：architecture, structural, prop, nature, vehicle, character, environment, other

每个 category 下的 subcategory：
- architecture: wall, floor, roof, door, window, stairs, building
- structural: column, beam, pillar, foundation
- prop: furniture, street_furniture, decoration
- nature: tree, rock, plant, terrain
- vehicle: car, truck, aircraft
- character: human, creature, robot
- environment: road, water, bridge, landscape
- other: unknown

10 个 role：structural_wall_segment, wall_corner, door_module, window_module, floor_module, roof_module, road_segment, road_intersection, decoration, none

5 个 facade_orientation：unknown, north, south, east, west

### 2.4 Manifest V2 分类字段

Manifest V2 的 `classification` 对象包含：
- 必填：category, subcategory, confidence, provenance, needs_review
- 可选：role, tags, facade_orientation, evidence, classifier_name, classifier_version, matched_rules, conflicts
- 迁移字段：migration_version, migration_status, original_category, original_subcategory, migrated_at

Manifest V2 的 `review` 对象包含：
- 必填：status (unreviewed/needs_review/approved/rejected)
- 可选：reviewed_by, reviewed_at, notes

### 2.5 技术债务

1. **隐式相对导入** — `classifier/__init__.py` 使用 `from classification_result import` 而非 `from .classification_result import`，需要 `sys.path.insert` workaround
2. **无 Python UI 服务层** — 目前没有 `classification_ui_service.py` 或类似的 Python 服务层来处理 UI 请求
3. **Godot 与 Python 无通信通道** — 没有子进程调用、JSON 协议或 HTTP 服务

---

## 3. 关键架构差距

### 3.1 通信架构差距

| 方面 | 现状 | Task 7 需求 |
|------|------|-------------|
| Godot → Python | 无通信通道 | 需要 Python 服务层处理分类操作 |
| 数据写入 | GDScript 直接写 Manifest | 必须经过 Python 服务层 |
| 异步操作 | 无 | 需要 async 请求/响应模式 |
| 错误处理 | 无 | 需要结构化错误报告 |

### 3.2 数据模型差距

| 方面 | 现状 | Task 7 需求 |
|------|------|-------------|
| 分类摘要 | 4 个字段 | 需要 10+ 个字段（role, facade_orientation, provenance, tags, evidence 等） |
| 分类历史 | 无 | 需要完整的候选/决策/事件历史 |
| 候选审核 | 无 | 需要 accept/reject/override/restore 操作 |
| 审核队列 | 无 | 需要 needs_review 资产筛选和批量操作 |

### 3.3 UI 组件差距

| 组件 | 现状 | Task 7 需求 |
|------|------|-------------|
| 分类查看 | AnnotationEditor 提供有限查看 | 需要 ClassificationInspector 显示完整分类信息 |
| 分类编辑 | AnnotationEditor 直接写 Manifest | 需要 ClassificationEditor 通过 Python 服务层提交 override |
| 候选审核 | 无 | 需要 ClassificationCandidatePanel 显示候选列表和 accept/reject 按钮 |
| 分类历史 | 无 | 需要 ClassificationHistoryPanel 显示决策和事件时间线 |
| 审核队列 | 无 | 需要 ClassificationReviewQueue 显示 needs_review 资产列表 |

---

## 4. 数据流分析

### 4.1 现有数据流（需改造）

```
用户操作 → AnnotationEditor → AssetRepositoryBridge.update_classification()
    → 直接修改 Manifest JSON 文件
    → 无历史记录
    → 无决策/事件
```

### 4.2 Task 7 目标数据流

```
用户操作 → ClassificationEditor → AssetRepositoryBridge（改造后）
    → Python 服务层（classification_ui_service.py）
    → ClassificationHistoryRepository.add_candidate() + add_decision()
    → ClassificationResolver.resolve() 更新当前分类
    → Manifest JSON 更新（由 Python 服务层执行）
    → 事件记录（ClassificationEvent）
    → 返回结果给 Godot UI
```

### 4.3 通信协议方向

由于现有架构没有 Python 子进程通信，需要设计新的通信机制。可选方案：

1. **JSON Request/Response via subprocess** — Godot 启动 Python 子进程，通过 stdin/stdout 交换 JSON
2. **HTTP 微服务** — Python 启动本地 HTTP 服务器，Godot 通过 HTTPClient 请求
3. **文件交换** — Godot 写请求 JSON 文件，Python 监控并处理，写响应 JSON 文件
4. **扩展 Bridge 为混合模式** — 读操作继续直接读文件，写操作通过 Python 子进程

**推荐方案**：方案 1（JSON Request/Response via subprocess），原因：
- 最简单，不需要额外的服务进程管理
- 与现有架构兼容性最好
- 适合低频的分类操作（不需要持续连接）
- 可以复用现有的 Python 代码

---

## 5. 风险评估

### 5.1 高风险

1. **通信架构新建** — 从零设计 Godot-Python 通信协议，没有现有模式可参考
2. **Bridge 改造影响面大** — `asset_repository_bridge.gd` 被 6 个 UI 组件使用，改造可能引入回归
3. **分类历史与 Manifest 同步** — 需要确保 ClassificationHistoryRepository 和 Manifest JSON 的一致性

### 5.2 中风险

1. **UI 布局空间** — 右侧面板已有 4 个组件，新增 5 个组件需要重新设计布局
2. **隐式相对导入** — Python 包导入问题可能影响服务层设计
3. **异步操作** — Godot 的 async/await 模式与 Python 子进程通信的集成

### 5.3 低风险

1. **分类体系验证** — ClassificationTaxonomy 已完整实现，可直接复用
2. **数据模型** — Candidate/Decision/Event 已完整实现，可直接复用
3. **Resolver 逻辑** — ClassificationResolver 已完整实现，可直接复用

---

## 6. 可复用资产

### 6.1 Python 层（可直接复用）

- `ClassificationTaxonomy` — 分类体系加载和验证
- `ClassificationCandidate` — 候选数据结构
- `ClassificationDecision` — 决策数据结构
- `ClassificationEvent` — 事件数据结构
- `ClassificationResolver` — 分类解析器
- `ClassificationHistoryRepository` — 历史存储和检索
- `ClassificationSource` — 来源枚举
- `ClassificationResult` — 分类结果数据结构
- `DeterministicClassifier` — 确定性分类器
- `ClassificationRuleEngine` — 规则引擎

### 6.2 Godot 层（需改造后复用）

- `AssetRepositoryBridge` — 需扩展为支持 Python 服务层通信
- `AnnotationEditor` — 需改造为通过 Python 服务层提交操作
- `AssetBrowser` — 需扩展右侧面板布局
- `ThumbnailViewer` — 可直接复用
- `AssetPreviewPanel` — 可直接复用
- `VersionHistory` — 可直接复用

### 6.3 Schema（可直接复用）

- `classification_taxonomy_v1_data.json` — 分类体系定义
- `asset_manifest_v2.json` — Manifest V2 schema（包含 classification 和 review 字段）

---

## 7. 建议的架构方向

### 7.1 Python 服务层

新建 `tools/python/classification_ui_service.py`，提供以下 API：

```python
# 查询操作
get_classification_detail(asset_id) → {current, candidates, decisions, events}
get_review_queue(filters) → [asset_summary]
get_taxonomy() → {categories, subcategories, roles, facade_orientations}

# 操作
submit_override(asset_id, category, subcategory, role, facade_orientation, tags, notes) → decision
accept_candidate(asset_id, candidate_id, notes) → decision
reject_candidate(asset_id, candidate_id, notes) → decision
restore_classification(asset_id, target_decision_id, notes) → decision
```

### 7.2 通信协议

JSON Request/Response via subprocess：

```
Request: {"action": "get_classification_detail", "params": {"asset_id": "..."}}
Response: {"status": "ok", "data": {...}} 或 {"status": "error", "error": "..."}
```

### 7.3 Bridge 改造策略

- 读操作：保持现有直接读取方式（性能好，无依赖）
- 写操作：改为通过 Python 服务层提交
- 新增：分类历史查询、候选审核、审核队列等通过 Python 服务层

### 7.4 UI 布局策略

右侧面板改为 TabContainer 或可折叠分区：
- Tab 1: Overview（ThumbnailViewer + AssetPreviewPanel）
- Tab 2: Classification（ClassificationInspector + ClassificationEditor）
- Tab 3: Candidates（ClassificationCandidatePanel）
- Tab 4: History（ClassificationHistoryPanel）
- Tab 5: Annotations（AnnotationEditor 改造后）
- Tab 6: Version（VersionHistory）

左侧面板新增：
- Review Queue 模式切换（显示 needs_review 资产列表）

---

## 8. 下一步

1. **Step 2：UI 数据协议设计** — 详细设计 JSON Request/Response 协议、Python 服务层 API、Bridge 改造方案
2. 提交审计报告与架构设计，等待用户确认
3. 开始逐步实现 UI 模块
