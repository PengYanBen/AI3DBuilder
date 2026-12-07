# Phase 3 — Architecture Audit

**审计日期**: 2026-12-06  
**审计目标**: 确认现有字段和数据存储方式，避免重复创建已存在的字段或数据库表

---

## 1. Manifest JSON Schema 现状

### 1.1 `classification` 字段（`schemas/asset_manifest_v1.json:232-308`）

现有 classification 对象包含以下字段：

| 字段 | 类型 | 约束 | 现状 |
|------|------|------|------|
| `category` | string (enum) | `building_part, building, road, sidewalk, vehicle, vegetation, street_furniture, signage, lighting, interior, terrain, other, unknown` | 13 个枚举值 |
| `subcategory` | string | maxLength=100 | 自由文本 |
| `tags` | array[string] | uniqueItems, maxLength=64 per item | 已定义但当前未使用 |
| `confidence` | number | 0-1 | 已定义 |
| `provenance` | string (enum) | `rules, ai, hybrid, human, unknown` | 5 个枚举值 |
| `evidence` | array[string] | maxLength=500 per item | 已定义但当前未使用 |
| `needs_review` | boolean | required | 已定义 |
| `facade_forward_local` | vector3 (array[3]) | — | 已定义但当前未使用 |
| `assembly_roles` | array[string] | uniqueItems | 已定义但当前未使用 |

### 1.2 `review` 字段（`schemas/asset_manifest_v1.json:316-344`）

| 字段 | 类型 | 约束 |
|------|------|------|
| `status` | string (enum) | `unreviewed, needs_review, approved, rejected` |
| `reviewed_by` | string | — |
| `reviewed_at` | string (date-time) | — |
| `notes` | string | maxLength=4000 |

### 1.3 `annotations` 字段（`schemas/asset_manifest_v1.json:345-349`）

- 类型: `object` with `additionalProperties: true`
- 当前用途：存储人工标注（tags, usage_notes 等）
- 数据结构：`{key: {value, set_by, set_at}}`
- **关键约束**：`additionalProperties: true` 允许任意键值对

### 1.4 实际 Manifest JSON 样例

以 `asset_2bfc74c1` (Prop_Bollard.gltf) 为例，当前 classification 数据：

```json
"classification": {
    "category": "unknown",
    "subcategory": "unknown",
    "confidence": 0.0,
    "provenance": "unknown",
    "needs_review": true
},
"review": {
    "status": "unreviewed"
},
"annotations": {}
```

所有 45 个 manifest 文件的 classification 均为默认值（unknown/unknown/0.0/unknown/true），尚未经过任何分类处理。

---

## 2. SQLite Schema 现状

### 2.1 `assets` 表中的分类字段（`database.py:75-79`）

| 列名 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `category` | TEXT | `'unknown'` | 分类 |
| `subcategory` | TEXT | `'unknown'` | 子分类 |
| `confidence` | REAL | `0.0` | 置信度 |
| `needs_review` | INTEGER | `1` | 是否需要审查 |

**索引**: `idx_category ON assets(category, subcategory)`

### 2.2 `annotations` 表（`database.py:106-115`）

| 列名 | 类型 | 说明 |
|------|------|------|
| `asset_id` | TEXT NOT NULL | 资产 ID (FK) |
| `key` | TEXT NOT NULL | 标注键名 |
| `value` | TEXT | 标注值 |
| `created_by` | TEXT | 创建者 |
| `created_at` | TEXT | 创建时间 |
| `updated_at` | TEXT | 更新时间 |

**主键**: `(asset_id, key)`

### 2.3 缺失的字段

SQLite `assets` 表中**没有**以下 Manifest JSON classification 字段：
- `provenance` — 无法在 SQLite 中按分类来源过滤
- `tags` — 无法按标签搜索
- `evidence` — 无搜索需求，可不入 SQLite
- `facade_forward_local` — 无搜索需求
- `assembly_roles` — 无搜索需求

---

## 3. Python 端数据流

### 3.1 分类数据写入路径

**扫描时**（`asset_scanner.py:228-240` → `manifest_writer.py:135-142`）：
```python
classification = {
    "category": "unknown",
    "subcategory": "unknown",
    "confidence": 0.0,
    "provenance": "unknown",
    "needs_review": True
}
```
所有新扫描资产默认未分类。

**SQLite 同步**（`manifest_repository.py:141-251` `_upsert_db_entry()`）：
- 从 Manifest JSON 的 `classification` 字段读取 `category, subcategory, confidence, needs_review`
- 写入 SQLite `assets` 表对应列
- **不写入** `provenance, tags, evidence, facade_forward_local, assembly_roles` 到 SQLite

### 3.2 标注数据写入路径

**Python `AnnotationStore`**（`manifest_repository.py:499-575`）：
- `set_annotation(asset_id, key, value, user)` — 先写 Manifest JSON annotations，再写 SQLite annotations 表
- `get_annotations(asset_id)` — 从 Manifest JSON 读取（权威源）
- `delete_annotation(asset_id, key)` — 先删 Manifest JSON，再删 SQLite

**GDScript `AssetRepositoryBridge`**（`asset_repository_bridge.gd:163-196`）：
- `set_annotation(asset_id, key, value, user)` — 只写 Manifest JSON，不写 SQLite
- `get_annotations(asset_id)` — 从 Manifest JSON 读取
- `delete_annotation(asset_id, key)` — 只删 Manifest JSON

**关键差异**：GDScript 端不写 SQLite annotations 表。Python 端的 `reconcile()` 方法可从 Manifest JSON 恢复 SQLite annotations。

### 3.3 分类更新路径

**GDScript `AssetRepositoryBridge.update_classification()`**（`asset_repository_bridge.gd:198-216`）：
```gdscript
record["classification"]["category"] = category
record["classification"]["subcategory"] = subcategory
record["classification"]["needs_review"] = needs_review
```
- 只更新 3 个字段：category, subcategory, needs_review
- **不更新**：confidence, provenance, tags, evidence, facade_forward_local, assembly_roles
- **不写入** SQLite（只写 Manifest JSON）
- 同时更新 `review.status`：needs_review=true → "unreviewed"，false → "reviewed"

**Python `AssetRepository.update()`**（`manifest_repository.py:73-100`）：
- 深度合并 updates 到 manifest，然后 `_upsert_db_entry()` 同步 SQLite
- 支持任意字段更新

---

## 4. GDScript UI 现状

### 4.1 `AnnotationEditor`（`annotation_editor.gd`）

当前 UI 字段：

| UI 控件 | 数据目标 | 写入方式 |
|---------|----------|----------|
| Category LineEdit | `classification.category` | `update_classification()` |
| Subcategory LineEdit | `classification.subcategory` | `update_classification()` |
| Needs Review CheckBox | `classification.needs_review` | `update_classification()` |
| Tags LineEdit | `annotations.tags` | `set_annotation("tags", ...)` |
| Usage Notes TextEdit | `annotations.usage_notes` | `set_annotation("usage_notes", ...)` |
| Save Button | — | 触发保存 |

**关键问题**：
1. Category/Subcategory 是自由文本 LineEdit，不是枚举下拉框 — 用户可输入任意值
2. Tags 存储在 `annotations.tags`（标注层），而非 `classification.tags`（分类层）— 语义混淆
3. 没有 `provenance` 字段的 UI — 无法区分分类来源
4. 没有 `confidence` 字段的 UI
5. 没有 `facade_orientation` 字段的 UI
6. 没有 `role` 字段的 UI
7. 没有 `evidence` 字段的 UI

### 4.2 `AssetBrowser` 分类过滤

`asset_browser.gd` 中的分类过滤使用 `get_categories()` 从 manifest 动态获取分类列表，而非从预定义的分类体系获取。

---

## 5. Phase 3 需求与现有架构的差距分析

### 5.1 分类体系差距

用户要求的初始分类：

| 用户要求的 Category | 现有 Schema Category | 差距 |
|---------------------|----------------------|------|
| Architecture | ❌ 不存在 | 需新增 |
| Structural | ❌ 不存在 | 需新增 |
| Prop | ❌ 不存在（最接近的是 `street_furniture`） | 需新增 |
| Nature | ❌ 不存在（最接近的是 `vegetation`） | 需新增 |
| Vehicle | ✅ `vehicle` | 已有 |
| Character | ❌ 不存在 | 需新增 |
| Environment | ❌ 不存在（部分覆盖在 `road`） | 需新增 |
| Other | ✅ `other` | 已有 |
| — | `building_part` | 用户要求中无此项 |
| — | `building` | 用户要求中无此项（归入 Architecture） |
| — | `road` | 用户要求中归入 Environment |
| — | `sidewalk` | 用户要求中归入 Environment |
| — | `street_furniture` | 用户要求中归入 Prop |
| — | `signage` | 用户要求中归入 Prop |
| — | `lighting` | 用户要求中归入 Prop |
| — | `interior` | 用户要求中归入 Architecture |
| — | `terrain` | 用户要求中归入 Nature |

**结论**：现有 category 枚举与 Phase 3 要求的分类体系不兼容。需要重新定义 category 枚举。

### 5.2 新增字段差距

| 用户要求的字段 | 现有 Schema 字段 | 差距 |
|---------------|-----------------|------|
| `category` | `classification.category` | 枚举值需重新定义 |
| `subcategory` | `classification.subcategory` | 需关联到 category 的子分类枚举 |
| `role` | `classification.assembly_roles` | 现有是数组，用户要求是单值；语义不同 |
| `tags` | `classification.tags` | 已有字段，当前未使用 |
| `facade_orientation` | `classification.facade_forward_local` | 现有是 vector3，用户要求是枚举 (unknown/north/south/east/west) |
| `needs_review` | `classification.needs_review` | 已有 |

### 5.3 多来源分类保存差距

Phase 3 要求三种分类结果（Deterministic/AI/Human）独立保存。现有架构：

- `classification` 对象只有一个 `provenance` 字段，记录当前分类来源
- **没有**保存历史分类记录的机制
- 人工覆盖会直接覆盖 `classification` 中的字段，原始分类数据丢失

**需要新增**：
- `classification_history` 或类似机制，保存每次分类的完整快照
- 或者在 `classification` 中嵌套 `deterministic`, `ai`, `human` 三个子对象

### 5.4 SQLite 索引差距

现有 SQLite `assets` 表只有 `category, subcategory, confidence, needs_review` 四个分类字段。Phase 3 需要新增：

| 需要搜索的字段 | 现有 SQLite 列 | 需新增 |
|---------------|---------------|--------|
| `provenance` | ❌ | 需新增列 |
| `tags` | ❌ | 需新增列或关联表 |
| `role` | ❌ | 需新增列 |
| `facade_orientation` | ❌ | 需新增列 |

---

## 6. 数据一致性约束

### 6.1 Manifest JSON ↔ SQLite 同步规则

现有同步逻辑（`manifest_repository.py:141-251`）：
- `_upsert_db_entry()` 从 Manifest JSON 读取分类字段，写入 SQLite
- 扫描完成后自动 `sync_all_manifests()`
- `reconcile()` 可从 Manifest JSON 重建 SQLite 索引

**Phase 3 需确保**：
- 分类更新后 SQLite 索引同步更新
- GDScript 端更新分类后，需要触发 SQLite 同步（当前缺失）
- 多来源分类数据在 Manifest JSON 和 SQLite 中保持一致

### 6.2 增量扫描保留分类

现有逻辑（`incremental_scanner.py`）：
- 增量扫描时，如果文件未变更，复用已有 manifest
- 如果文件变更（sha256 不同），生成新 manifest，分类默认为 unknown

**Phase 3 需确保**：
- 文件变更后，新的 manifest 应继承之前的分类数据（至少继承 human 分类）
- 或者通过 `asset_key` 关联前驱版本的分类数据

---

## 7. 关键发现总结

### 7.1 可复用的现有字段/表

| 现有资源 | Phase 3 用途 | 复用方式 |
|---------|-------------|---------|
| `classification.category` | 分类体系 category | 重新定义枚举值 |
| `classification.subcategory` | 分类体系 subcategory | 关联到 category 的子分类 |
| `classification.tags` | 标签 | 直接使用 |
| `classification.confidence` | 置信度 | 直接使用 |
| `classification.provenance` | 分类来源 | 直接使用，扩展枚举值 |
| `classification.needs_review` | 审查标记 | 直接使用 |
| `classification.evidence` | 分类证据 | 直接使用 |
| `classification.assembly_roles` | 组装角色 | 可映射为 `role` |
| `review` 对象 | 审查状态 | 直接使用 |
| `annotations` 对象 | 人工标注 | 直接使用 |
| SQLite `annotations` 表 | 标注搜索 | 直接使用 |
| SQLite `assets` 表分类列 | 搜索索引 | 需扩展列 |

### 7.2 需要新增的字段/表

| 需求 | 新增位置 | 说明 |
|------|---------|------|
| `facade_orientation` | Manifest JSON `classification` | 枚举：unknown/north/south/east/west |
| `role` | Manifest JSON `classification` | 单值字符串，与 `assembly_roles`（数组）并存或替换 |
| `classification_history` | Manifest JSON 顶层 | 保存多来源分类历史快照 |
| `provenance` | SQLite `assets` 表 | 新增列，支持按来源搜索 |
| `role` | SQLite `assets` 表 | 新增列 |
| `facade_orientation` | SQLite `assets` 表 | 新增列 |
| `tags` | SQLite 新增关联表或 JSON 列 | 支持按标签搜索 |

### 7.3 需要修改的现有代码

| 文件 | 修改内容 |
|------|---------|
| `schemas/asset_manifest_v1.json` | 更新 category 枚举，新增 facade_orientation, role, classification_history |
| `tools/python/manifest_writer.py` | 更新 `create_manifest_record()` 的默认 classification |
| `tools/python/manifest_repository.py` | 更新 `_upsert_db_entry()` 同步新字段；扩展 `AnnotationStore` 或新增 `ClassificationStore` |
| `tools/python/database.py` | 新增 SQLite 列/迁移 |
| `addons/ai3d_builder/browser/annotation_editor.gd` | 重写 UI：枚举下拉框、新增字段 |
| `addons/ai3d_builder/browser/asset_repository_bridge.gd` | 扩展 `update_classification()` 支持新字段 |
| `addons/ai3d_builder/browser/asset_browser.gd` | 分类过滤使用预定义分类体系 |

---

## 8. 推荐的 Phase 3 架构方案

### 8.1 Manifest JSON classification 扩展

```json
"classification": {
    "category": "architecture",
    "subcategory": "wall",
    "role": "structural_wall_segment",
    "tags": ["brick", "load_bearing"],
    "facade_orientation": "north",
    "confidence": 0.85,
    "provenance": "hybrid",
    "evidence": ["filename contains 'wall'", "dimensions match wall profile"],
    "needs_review": false,
    "classification_history": [
        {
            "source": "rules",
            "category": "architecture",
            "subcategory": "wall",
            "confidence": 0.7,
            "evidence": ["filename contains 'wall'"],
            "timestamp": "2026-12-06T12:00:00Z"
        },
        {
            "source": "ai",
            "category": "architecture",
            "subcategory": "wall",
            "confidence": 0.85,
            "evidence": ["visual analysis: wall-like silhouette"],
            "timestamp": "2026-12-06T12:01:00Z"
        }
    ]
}
```

### 8.2 分类优先级模型

```
Human review (最高优先级)
    ↓ 覆盖
AI classification
    ↓ 覆盖
Deterministic classification (最低优先级)
```

- `classification` 对象始终保存**当前有效**分类（优先级最高的来源）
- `classification_history` 保存所有来源的分类快照
- 人工审核结果写入 `classification` 并添加到 `classification_history`
- 增量扫描时，如果文件变更，保留 `classification_history` 中的 human 分类

### 8.3 SQLite 扩展

新增列（通过 migration v3）：
```sql
ALTER TABLE assets ADD COLUMN provenance TEXT DEFAULT 'unknown';
ALTER TABLE assets ADD COLUMN role TEXT DEFAULT '';
ALTER TABLE assets ADD COLUMN facade_orientation TEXT DEFAULT 'unknown';
```

新增标签搜索表：
```sql
CREATE TABLE asset_tags (
    asset_id TEXT NOT NULL,
    tag TEXT NOT NULL,
    PRIMARY KEY (asset_id, tag),
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);
CREATE INDEX idx_tags ON asset_tags(tag);
```

---

## 9. 结论

Phase 3 可以在现有架构上扩展，不需要推翻已有设计。关键修改点：

1. **重新定义 category 枚举** — 从 13 个旧值迁移到 8 个新值（Architecture/Structural/Prop/Nature/Vehicle/Character/Environment/Other）
2. **新增字段** — facade_orientation, role, classification_history
3. **扩展 SQLite** — 新增 provenance/role/facade_orientation 列 + asset_tags 表
4. **重写 AnnotationEditor UI** — 从自由文本改为枚举下拉框
5. **实现多来源分类保存** — classification_history 数组
6. **实现确定性分类器** — 基于文件名、节点名、尺寸、材质名的规则引擎
7. **定义 AI 分类器接口** — provider-neutral 接口规范
