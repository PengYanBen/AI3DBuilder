# Phase 3 Task 5 — Pre-Implementation Audit

**日期**: 2026-12-06  
**范围**: 多来源分类与分类历史系统  
**目标**: 在不修改 Manifest Schema（Task 6）和 AnnotationEditor UI（Task 7）的前提下，建立 Candidate/Decision/Event 分离的分类结果管理系统

---

## 1. 现有代码结构审计

### 1.1 ClassificationResult (`tools/python/classifier/classification_result.py`)

**字段清单**:
| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| category | str | "other" | 主分类（taxonomy v1.0） |
| subcategory | str | "unknown" | 子分类 |
| role | str | "none" | 组装角色 |
| tags | List[str] | [] | 标签列表 |
| facade_orientation | str | "unknown" | 立面朝向 |
| confidence | float | 0.0 | 规则置信评分（0.0-1.0） |
| matched_rules | List[Dict] | [] | 匹配规则列表 |
| needs_review | bool | True | 是否需要人工审核 |
| classifier_name | str | "" | 分类器名称 |
| classifier_version | str | "" | 分类器版本 |
| provenance | str | "rules" | 来源（rules/ai/hybrid/human/unknown） |
| evidence | List[str] | [] | 证据列表 |
| conflicts | List[Dict] | [] | 冲突规则列表 |

**关键接口**:
- `to_dict()` → 写入 Manifest JSON 的字典格式
- `from_dict(data)` → 从字典重建对象
- `__eq__` → 精确比较（含 confidence 浮点容差 1e-9）

**审计结论**: ClassificationResult 是所有分类来源的统一输出格式。Task 5 的 Candidate 需要包装 ClassificationResult 并附加来源元数据（source, provider_name, model_name 等）。

### 1.2 Manifest JSON classification 结构

**当前 Schema** (`schemas/asset_manifest_v1.json` 中的 classification 部分):
```json
{
  "category": "unknown",
  "subcategory": "unknown",
  "confidence": 0.0,
  "provenance": "unknown",
  "needs_review": true
}
```

**实际 Manifest 示例** (`data/manifests/asset_c98849df19038d03e59c47d358879447.json`):
```json
"classification": {
  "category": "unknown",
  "subcategory": "unknown",
  "confidence": 0.0,
  "provenance": "unknown",
  "needs_review": true
}
```

**迁移后 Manifest 可能包含的额外字段**（由 ClassificationMigrator 添加）:
- `original_category`, `original_subcategory` — 保留旧值
- `migration_version`, `migration_status`, `migrated_at` — 迁移元数据

**审计结论**: 
- Manifest 中 classification 是单个扁平对象，没有 candidates 或 history 数组
- Task 5 **不能修改 Manifest Schema**（属于 Task 6），因此分类历史必须存储在独立位置
- Task 5 的历史数据需要存储在单独的 JSON 文件或 SQLite 表中，不能直接写入 Manifest 的 classification 字段

### 1.3 SQLite Database (`tools/python/database.py`)

**当前版本**: DB_SCHEMA_VERSION = 2

**现有表**:
| 表名 | 用途 | 关键字段 |
|------|------|----------|
| assets | 资产搜索索引 | asset_id, asset_key, category, subcategory, confidence, needs_review |
| asset_versions | 版本链 | asset_id, asset_key, sha256, version_number, supersedes |
| annotations | 人工标注 | asset_id, key, value, created_by, created_at |
| scan_history | 扫描历史 | scan_id, started_at, completed_at, stats |

**分类相关字段在 assets 表中**:
- `category TEXT DEFAULT 'unknown'`
- `subcategory TEXT DEFAULT 'unknown'`
- `confidence REAL DEFAULT 0.0`
- `needs_review INTEGER DEFAULT 1`

**索引**: `idx_category ON assets(category, subcategory)`

**DatabaseMigration 机制**: 支持版本递增迁移，通过 MIGRATIONS 列表定义每个版本的 SQL

**审计结论**:
- SQLite 中没有分类候选、分类决策、分类事件表
- Task 5 需要新增 SQLite 表来支持分类历史查询（但 Manifest JSON 仍是权威源）
- 可以通过 DatabaseMigration 添加 schema version 3 来创建新表
- assets 表中的分类字段是"当前分类"的快照，由 Resolver 更新

### 1.4 ManifestRepository (`tools/python/manifest_repository.py`)

**子模块**:
| 模块 | 职责 |
|------|------|
| AssetRepository | CRUD：create/read/update/delete，深度合并 updates |
| ManifestSync | JSON ↔ SQLite 同步，检测 stale/missing |
| AssetSearch | 搜索 API，多条件过滤 |
| AnnotationStore | 人工标注：先写 Manifest JSON（权威源），再写 SQLite |
| ScanStatusTracker | 扫描状态跟踪 |
| AssetVersionManager | 版本链管理 |
| ManifestRepository | 统一入口，整合所有子模块 |

**关键方法**:
- `AssetRepository.update(asset_id, updates)` — 深度合并 updates 到现有 manifest
- `AssetRepository._upsert_db_entry(record, manifest_path)` — 将 manifest 摘要 upsert 到 SQLite
- `ManifestRepository.reconcile()` — 从 Manifest JSON 重建 SQLite 索引

**双写模式**: Manifest JSON 先写（权威源），SQLite 后写（搜索索引）。Manifest 写入失败时 SQLite 不会被更新。

**审计结论**:
- Task 5 的 ClassificationHistoryRepository 应遵循相同的双写模式
- 分类历史数据需要独立的存储位置（不能放在 Manifest JSON 的 classification 字段中）
- reconcile() 方法需要扩展以支持分类历史的重建

### 1.5 ClassificationMigrator (`tools/python/classification_migrator.py`)

**关键行为**:
- `_has_human_override(record)` — 检查 `provenance == "human"` 来跳过迁移
- `_is_already_migrated(record)` — 检查 `migration_version` 字段
- 迁移后保留 `original_category`, `original_subcategory`
- 迁移记录 `migration_version`, `migration_status`, `migrated_at`

**审计结论**:
- Migrator 通过 provenance == "human" 识别人工分类，这与 Task 5 的 ClassificationSource.human 一致
- Task 5 的 Resolver 需要尊重同样的逻辑：已确认的人工分类不能被自动覆盖
- Migrator 在 classification 对象中添加了额外字段（original_category 等），这些字段与 Task 5 的历史记录不冲突

### 1.6 AssetScanner (`tools/python/asset_scanner.py`)

**扫描流程**:
1. PathPolicy 扫描目录 → 获取文件列表
2. 逐文件处理：SHA-256 → 增量检查 → 几何分析 → 缩略图 → Godot 验证
3. 创建 Manifest 记录 → 验证 → 保存 JSON → 更新 SQLite → 记录版本
4. 清理孤立 manifest → 同步 SQLite → 保存报告

**分类集成点**: 当前扫描流程中没有分类步骤。分类是后续独立执行的。

**审计结论**:
- Task 5 不需要修改 AssetScanner
- 分类候选的生成是独立于扫描流程的（由 DeterministicClassifier 或 AIClassifierService 触发）

### 1.7 AI Classifier Interface (Task 4)

**关键接口**:
- `ValidatedAIClassificationResult.to_classification_result_dict()` → 返回 ClassificationResult.from_dict() 兼容的字典，provenance="ai"
- `AIClassifierService.classify()` → 主入口，返回 ValidatedAIClassificationResult
- `AIClassificationRequest` / `AIClassificationResponse` → 请求/响应模型
- `ClassificationEvidence` → 证据模型（text, image_region, confidence_score）

**审计结论**:
- Task 4 的 ValidatedAIClassificationResult 可以直接转换为 Task 5 的 AICandidate
- 转换路径：ValidatedAIClassificationResult → to_classification_result_dict() → ClassificationCandidate(source="ai", ...)
- Task 5 不修改 Task 4 的任何接口

### 1.8 DeterministicClassifier (Task 3)

**关键接口**:
- `DeterministicClassifier.classify(manifest_record)` → ClassificationResult
- ClassificationResult.provenance = "rules"
- ClassificationResult.matched_rules 包含规则名和贡献分数
- ClassificationResult.conflicts 记录冲突规则

**审计结论**:
- Task 3 的 ClassificationResult 可以直接转换为 Task 5 的 RuleCandidate
- 转换路径：DeterministicClassifier.classify() → ClassificationResult → ClassificationCandidate(source="rules", ...)

---

## 2. 数据模型兼容性分析

### 2.1 核心约束

| 约束 | 来源 | 影响 |
|------|------|------|
| 不修改 Manifest Schema | Task 6 负责 | 分类历史不能写入 Manifest JSON 的 classification 字段 |
| 不修改 AnnotationEditor UI | Task 7 负责 | 不能添加 UI 组件 |
| 不修改 Task 4 接口 | 已完成 | ValidatedAIClassificationResult 接口不变 |
| Manifest 是权威源 | Phase 2 原则 | 分类历史的权威源也应是 JSON 文件 |
| SQLite 是可重建索引 | Phase 2 原则 | SQLite 中的分类历史表可以被重建 |

### 2.2 存储方案

**分类历史 JSON 文件**: `data/classification_history/{asset_key}.json`
- 每个 asset_key 一个文件，包含该资产的所有候选、决策和事件
- 这是权威源，SQLite 是搜索索引

**SQLite 新表** (schema version 3):
- `classification_candidates` — 候选搜索索引
- `classification_decisions` — 决策搜索索引
- `classification_events` — 事件搜索索引（时间线查询）

### 2.3 Manifest classification 字段更新策略

Task 5 **不修改 Manifest Schema**，但可以通过 `AssetRepository.update()` 更新 classification 字段值：
- 当 Resolver 做出最终决策时，更新 Manifest 中的 `classification` 对象
- 这不是 Schema 修改，只是数据更新（classification 字段已存在于 Schema 中）
- 新增字段（如 `classification_source`, `classification_decided_at`）属于 Task 6 的 Schema 更新范围

**当前 classification 字段可安全更新的属性**:
- category, subcategory, confidence, provenance, needs_review
- role, tags, facade_orientation, matched_rules, classifier_name, classifier_version, evidence, conflicts

**不可添加的字段**（属于 Task 6）:
- candidates, classification_history, classification_source, classification_decided_at

---

## 3. 集成点识别

### 3.1 Rule → Candidate 转换

```
DeterministicClassifier.classify(manifest_record)
    → ClassificationResult(provenance="rules", ...)
    → ClassificationCandidate.from_classification_result(result, source="rules")
```

### 3.2 AI → Candidate 转换

```
AIClassifierService.classify(request)
    → ValidatedAIClassificationResult
    → .to_classification_result_dict()
    → ClassificationResult.from_dict(dict)
    → ClassificationCandidate.from_classification_result(result, source="ai")
```

### 3.3 Human → Candidate 转换

```
人工通过 AnnotationEditor 设置分类（Task 7）
    → ClassificationResult(provenance="human", ...)
    → ClassificationCandidate.from_classification_result(result, source="human")
    → 自动 accept（人工候选默认 accept）
```

### 3.4 Resolver → Manifest 更新

```
ClassificationResolver.resolve(asset_key)
    → ClassificationDecision(decision_type="accept", ...)
    → 更新 Manifest JSON 的 classification 字段
    → 更新 SQLite assets 表的分类字段
```

### 3.5 Reconcile 恢复

```
ManifestRepository.reconcile()
    → 重建 SQLite assets 表分类字段（从 Manifest JSON）
    → 重建 SQLite classification_candidates/decisions/events 表（从分类历史 JSON）
```

---

## 4. 风险和注意事项

| 风险 | 严重度 | 缓解措施 |
|------|--------|----------|
| 分类历史 JSON 文件与 Manifest JSON 不同步 | 高 | 双写模式 + reconcile() 恢复 |
| SQLite schema 升级失败 | 中 | DatabaseMigration 已有版本递增机制 |
| 现有 Manifest 中 classification 值被覆盖 | 高 | Resolver 尊重 provenance=="human" |
| ClassificationMigrator 与 Task 5 冲突 | 低 | Migrator 在 Task 5 之前运行，Task 5 不修改 migration 字段 |
| 并发写入分类历史 | 中 | 文件锁或原子写入（Write-then-rename 模式） |
| asset_key vs asset_id 混淆 | 高 | 分类历史按 asset_key 组织，Candidate/Decision/Event 同时记录两者 |

---

## 5. Task 5 实现范围确认

### 5.1 将要创建的文件

```
tools/python/classifier/history/
    __init__.py
    classification_source.py          — ClassificationSource enum
    classification_candidate.py       — ClassificationCandidate
    classification_decision.py        — ClassificationDecision
    classification_event.py           — ClassificationEvent
    classification_resolver.py        — ClassificationResolver
    classification_history_repository.py — ClassificationHistoryRepository

docs/
    phase3_task5_architecture.md
    phase3_task5_api.md
    phase3_task5_report.md

tests/python/
    test_classification_candidate.py
    test_classification_decision.py
    test_classification_event.py
    test_classification_resolver.py
    test_classification_history_repository.py
    test_classification_history_integration.py
```

### 5.2 将要修改的文件

```
tools/python/database.py             — 添加 schema version 3（新表）
tools/python/manifest_repository.py  — 扩展 reconcile() 支持分类历史恢复
```

### 5.3 不修改的文件

- `tools/python/classifier/classification_result.py` — Task 1-4 成果
- `tools/python/classifier/classification_rules.py` — Task 3 成果
- `tools/python/classifier/deterministic_classifier.py` — Task 3 成果
- `tools/python/classifier/ai/` — 整个目录，Task 4 成果
- `tools/python/classification_taxonomy.py` — Task 2 成果
- `tools/python/classification_migrator.py` — Task 3 成果
- `schemas/asset_manifest_v1.json` — Task 6 负责
- `tools/python/asset_scanner.py` — 扫描流程不变

---

## 6. 审计结论

Task 5 的实现路径清晰：
1. **存储层**: 分类历史 JSON 文件（`data/classification_history/{asset_key}.json`）作为权威源 + SQLite 新表作为搜索索引
2. **数据模型**: ClassificationCandidate / ClassificationDecision / ClassificationEvent 三层分离
3. **Resolver**: 优先级规则明确（human > explicit accept > candidates），尊重现有 human_override 逻辑
4. **集成**: 通过 ClassificationResult 作为中间格式，与 Task 3/4 无缝对接
5. **恢复**: 扩展 reconcile() 支持从分类历史 JSON 重建 SQLite 索引

关键约束已确认：不修改 Manifest Schema、不修改 Task 4 接口、不修改 AnnotationEditor UI。
