# Phase 3 Task 6 — Pre-Implementation Audit

**审计日期**: 2026-12-07  
**审计范围**: 所有 Phase 1-3 模块、Schema、数据库、历史数据  
**审计目的**: 为 Manifest Schema Unification & Data Migration 提供完整现状分析

---

## 1. Schema 审计

### 1.1 Asset Manifest Schema v1 (`schemas/asset_manifest_v1.json`)

| 属性 | 值 | 备注 |
|------|-----|------|
| schema_version | "1.0" (const) | 硬编码常量 |
| additionalProperties | false | 严格模式 |
| classification.category enum | building_part, building, road, sidewalk, vehicle, vegetation, street_furniture, signage, lighting, interior, terrain, other, unknown | **与 Taxonomy v1.0 不兼容** |
| classification.subcategory | string (maxLength=100) | 无 enum 约束 |
| classification.provenance enum | rules, ai, hybrid, human, unknown | 比 ClassificationSource 多 hybrid/unknown |
| classification.facade_forward_local | vector3 (array of 3 numbers) | **与 Taxonomy 的 facade_orientation 不兼容** |
| classification.assembly_roles | array of strings | **与 Taxonomy 的 role (single string) 不兼容** |
| classification.tags | array of strings (uniqueItems, maxLength=64) | OK |
| classification.confidence | number (0-1) | OK |
| classification.evidence | array of strings (maxLength=500) | OK |
| classification.needs_review | boolean | OK |

**关键问题**:
- category enum 使用旧分类体系（building_part, road, sidewalk 等），与 Taxonomy v1.0（architecture, structural, prop 等）完全不兼容
- `facade_forward_local` 是 vector3（3D 向量），而 Taxonomy 使用 `facade_orientation`（enum: unknown/north/south/east/west）
- `assembly_roles` 是数组，而 Taxonomy 使用 `role`（单个字符串）
- `unknown` 作为 category 在 Schema v1 中合法，但在 Taxonomy v1.0 中 `unknown` 只是 `other` category 的一个 subcategory

### 1.2 Classification Taxonomy Schema v1 (`schemas/classification_taxonomy_v1.json`)

| 属性 | 值 | 备注 |
|------|-----|------|
| taxonomy_version | "1.0" (const) | |
| categories | 8 个: architecture, structural, prop, nature, vehicle, character, environment, other | |
| facade_orientations | unknown, north, south, east, west | |
| roles | 10 个 (structural_wall_segment, wall_module, door_module, window_module, floor_module, roof_module, road_segment, none, etc.) | |
| subcategory constraint | 只有 `other` category 可以有 `unknown` subcategory | |

### 1.3 Classification Migration Schema v1 (`schemas/classification_migration_v1.json`)

| 属性 | 值 | 备注 |
|------|-----|------|
| migration_version | "1.0" (const) | |
| category_mappings | 旧→新映射，strategy: automatic/manual_review | |
| subcategory_mappings | 旧→新映射，按 old_category 分组 | |
| provenance_mappings | 旧→新映射，全部 direct mapping | |
| default_strategy | unmapped_category=other, unmapped_subcategory=unknown, unmapped_provenance=unknown | |

### 1.4 AI Classification Request/Response Schemas

| Schema | 版本 | 关键字段 | 备注 |
|--------|------|----------|------|
| `ai_classification_request_v1.json` | 1.0 | request_id, asset_id, asset_key, taxonomy_version, node_names, mesh_names, material_names, dimensions, bounds, existing_classification, deterministic_result, image_inputs | OK |
| `ai_classification_response_v1.json` | 1.0 | request_id, asset_id, provider_name, model_name, taxonomy_version, category, subcategory, role, facade_orientation, confidence, tags, evidence, needs_review | 使用 Taxonomy v1.0 字段名（role, facade_orientation），与 Manifest v1 不一致 |

### 1.5 Building Recipe Schema v1 (`schemas/building_recipe_v1.json`)

| 属性 | 值 | 备注 |
|------|-----|------|
| schema_version | "1.0" | |
| module_entry.role enum | wall, wall_corner, door, window, floor, foundation, roof, column, stairs, prop, other | **与 Taxonomy roles 不一致**（Taxonomy 用 structural_wall_segment, wall_module 等） |

### 1.6 Scene Manifest Schema v1 (`schemas/scene_manifest_v1.json`)

| 属性 | 值 | 备注 |
|------|-----|------|
| schema_version | "1.0" | 无 classification 相关字段 |

---

## 2. 代码模块审计

### 2.1 Manifest Writer (`tools/python/manifest_writer.py`)

| 属性 | 值 | 问题 |
|------|-----|------|
| MANIFEST_SCHEMA_VERSION | "1.0" | 需升级到 "2.0" |
| 默认 classification | {category: "unknown", subcategory: "unknown", confidence: 0.0, provenance: "unknown", needs_review: True} | **"unknown" 不是 Taxonomy v1.0 的合法 category**，应为 "other" |
| validate_manifest_record() | 手动验证，只检查字段存在性 | **不验证 category/subcategory/provenance 的值合法性** |
| validate_manifest_record() | 检查 schema_version == "1.0" | 需支持 "2.0" |
| create_manifest_record() | 不包含 role, facade_orientation, tags 字段 | 缺少 Taxonomy v1.0 要求的字段 |

### 2.2 Classification Taxonomy (`tools/python/classification_taxonomy.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| TAXONOMY_VERSION | "1.0" | |
| validate_classification() | 全面验证 category/subcategory/role/facade_orientation | OK |
| get_default_classification() | {category: "other", subcategory: "unknown", role: "none", facade_orientation: "unknown", confidence: 0.0, provenance: "unknown", needs_review: True} | **与 manifest_writer 默认值不一致** |

### 2.3 Classification Migrator (`tools/python/classification_migrator.py`)

| 属性 | 值 | 问题 |
|------|-----|------|
| MIGRATION_VERSION | "1.0" | |
| dry_run() | ✅ 支持 | |
| migrate() | ✅ 支持，自动备份 | |
| rollback() | ❌ **不支持** | 需要新增 |
| 幂等性 | ✅ 通过 `migration_version` 字段检查 | |
| human override 保护 | ✅ 检查 provenance == "human" 跳过 | |
| 保留原始值 | ✅ original_category, original_subcategory | |
| 迁移元数据 | ✅ migration_version, migration_status, migrated_at | |
| 备份策略 | shutil.copytree 整目录备份 | OK，但无回滚机制 |
| manual_review 处理 | 标记 needs_review，不自动迁移 | OK |

### 2.4 Classification Result (`tools/python/classifier/classification_result.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| 默认值 | category="other", subcategory="unknown", role="none" | 与 Taxonomy 一致 |
| provenance | 接受 rules/ai/hybrid/human/unknown | 比 ClassificationSource 多 hybrid/unknown |
| to_dict() | 输出包含 role, facade_orientation, tags, matched_rules, conflicts | **比 Manifest v1 classification 字段更丰富** |
| from_dict() | 从字典重建，默认值与 Taxonomy 一致 | OK |

### 2.5 Deterministic Classifier (`tools/python/classifier/deterministic_classifier.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| CLASSIFIER_NAME | "deterministic" | |
| CLASSIFIER_VERSION | "1.0.0" | |
| 输出 | ClassificationResult（使用 Taxonomy v1.0 字段） | OK |
| 无匹配规则时 | 返回 other.unknown, needs_review=True | OK |
| classify_from_manifest() | 从 Manifest 提取输入数据 | OK |

### 2.6 Classification Rules (`tools/python/classifier/classification_rules.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| 规则类型 | FilenameRule, NodeNameRule, MeshNameRule, MaterialTagRule, DimensionRule | |
| 默认规则 | ~40 条，覆盖 architecture/structural/prop/nature/vehicle/character/environment | 使用 Taxonomy v1.0 category |
| 确定性保证 | 规则按定义顺序执行，结果聚合确定性算法 | OK |

### 2.7 AI Classifier Modules (`tools/python/classifier/ai/`)

| 模块 | 功能 | 备注 |
|------|------|------|
| `models.py` | AIClassificationRequest, AIClassificationResponse, ValidatedAIClassificationResult | 使用 Taxonomy v1.0 字段（role, facade_orientation） |
| `base.py` | AIClassifierProvider 抽象基类 | OK |
| `result_validator.py` | AIResultValidator — 验证 Taxonomy 合法性、身份、置信度、完整性、冲突 | OK |
| `classifier_service.py` | AIClassifierService — 调度入口，带超时控制 | OK |
| `request_builder.py` | AIClassificationRequestBuilder — 从 Manifest 构建 Request | OK |
| `mock_provider.py` | MockAIClassifierProvider — 测试用 | |
| `provider_registry.py` | ProviderRegistry — Provider 注册表 | |
| `exceptions.py` | AI 分类器异常定义 | |
| `__init__.py` | 包初始化 | |

**关键发现**: AI 模块使用 Taxonomy v1.0 字段名（role, facade_orientation），但 Manifest v1 使用不同字段名（assembly_roles, facade_forward_local）。**这是 Schema 不一致的核心矛盾**。

### 2.8 Classification History Repository (`tools/python/classifier/history/`)

| 模块 | 功能 | 备注 |
|------|------|------|
| `classification_source.py` | ClassificationSource enum: rules/ai/human | 不含 hybrid/unknown |
| `classification_candidate.py` | ClassificationCandidate dataclass | |
| `classification_decision.py` | ClassificationDecision dataclass | |
| `classification_event.py` | ClassificationEvent dataclass | |
| `classification_resolver.py` | ClassificationResolver — 多源分类决策 | |
| `classification_history_repository.py` | ClassificationHistoryRepository — JSON + SQLite 持久化 | |

**关键发现**: ClassificationSource 只有 rules/ai/human 三个值，但 Manifest v1 provenance 有 5 个值（rules/ai/hybrid/human/unknown）。ClassificationSource.from_provenance() 已处理降级（hybrid→ai, unknown→rules）。

### 2.9 Manifest Repository (`tools/python/manifest_repository.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| AssetRepository.update() | 深度合并策略 | 不会覆盖未在 updates 中的字段 |
| AssetRepository.create() | 直接写入新 record | |
| _upsert_db_entry() | 将 classification 摘要写入 SQLite assets 表 | |

### 2.10 Incremental Scanner (`tools/python/incremental_scanner.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| 重新分析判断 | SHA-256 + analyzer_version + blender_version + settings_hash | |
| classification 检查 | ❌ **不检查 classification 字段** | 重新分析时不会覆盖分类（但新 record 会覆盖） |

### 2.11 Asset Scanner (`tools/python/asset_scanner.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| 扫描流程 | 不包含分类步骤 | OK |
| 新 Manifest | 使用 create_manifest_record()，默认 classification = unknown/unknown | **应改为 other/unknown** |
| 重新扫描 | 通过 IncrementalScanner 判断是否复用 | 复用时 classification 保留；重新分析时新 record 会覆盖 |

### 2.12 Database (`tools/python/database.py`)

| 属性 | 值 | 备注 |
|------|-----|------|
| DB_SCHEMA_VERSION | 3 | Task 5 升级 |
| assets 表 | 包含 category, subcategory, confidence, needs_review 字段 | |
| classification_candidates 表 | Task 5 新增 | |
| classification_decisions 表 | Task 5 新增 | |
| classification_events 表 | Task 5 新增 | |
| MIGRATIONS | 3 个版本迁移 | |

---

## 3. 数据审计

### 3.1 现有 Manifest 数据

| 项目 | 值 | 备注 |
|------|-----|------|
| Manifest 文件数 | 45 | `data/manifests/` |
| schema_version | 全部 "1.0" | |
| classification.category | 全部 "unknown" | **不是 Taxonomy v1.0 合法值** |
| classification.subcategory | 全部 "unknown" | |
| classification.confidence | 全部 0.0 | |
| classification.provenance | 全部 "unknown" | |
| classification.needs_review | 全部 true | |
| classification.role | **不存在** | Manifest v1 Schema 无此字段 |
| classification.facade_orientation | **不存在** | Manifest v1 Schema 有 facade_forward_local 但数据中未使用 |
| classification.tags | **不存在** | Manifest v1 Schema 有但数据中未使用 |
| classification.assembly_roles | **不存在** | Manifest v1 Schema 有但数据中未使用 |

### 3.2 Classification History 数据

| 项目 | 值 | 备注 |
|------|-----|------|
| `data/classification_history/` | **目录不存在** | 无实际分类历史数据 |

### 3.3 SQLite 数据库

| 项目 | 值 | 备注 |
|------|-----|------|
| 数据库文件 | `data/asset_registry.db` | |
| DB_SCHEMA_VERSION | 3 | |
| 实际数据 | 45 条 asset 记录 | category/subcategory 应为 unknown/unknown |

---

## 4. 核心问题汇总

### 4.1 高严重度问题

| # | 问题 | 影响 | 解决方案 |
|---|------|------|----------|
| H1 | Manifest Schema v1 category enum 与 Taxonomy v1.0 不兼容 | 45 个 Manifest 的 category="unknown" 不合法；新 Manifest 也会写入不合法值 | 创建 v2 Schema，category 改为 Taxonomy v1.0 的 8 个值 |
| H2 | Manifest Schema v1 有 facade_forward_local/assembly_roles，Taxonomy 用 facade_orientation/role | 字段名不一致，AI/确定性分类器输出无法直接写入 Manifest | v2 Schema 使用 facade_orientation/role，废弃 facade_forward_local/assembly_roles |
| H3 | manifest_writer 默认分类是 unknown.unknown，Taxonomy 默认是 other.unknown | 新创建的 Manifest 分类不合法 | 修改 manifest_writer 默认值为 other.unknown |
| H4 | Scanner 重新分析时可能覆盖有价值的分类 | 新 record 的默认 classification 会覆盖已有分类 | 实施分类合并策略：保留已有非默认分类 |
| H5 | validate_manifest_record 不验证 category 合法性 | 非法 category 值可以写入 Manifest | v2 验证应使用 Taxonomy 验证 |

### 4.2 中严重度问题

| # | 问题 | 影响 | 解决方案 |
|---|------|------|----------|
| M1 | ClassificationMigrator 不支持 rollback | 迁移后无法回滚 | 新增 rollback() 方法 |
| M2 | Building Recipe role enum 与 Taxonomy roles 不一致 | Recipe 组装时角色映射困难 | 后续 Task 统一（不在 Task 6 范围内） |
| M3 | Manifest v1 classification 缺少 role/tags/facade_orientation 字段 | 分类信息不完整 | v2 Schema 添加这些字段 |
| M4 | provenance 有 hybrid/unknown 但 ClassificationSource 只有 rules/ai/human | 多源分类（hybrid）无法精确表示 | ClassificationSource.from_provenance() 已处理降级 |

### 4.3 低严重度问题

| # | 问题 | 影响 | 解决方案 |
|---|------|------|----------|
| L1 | Manifest v1 Schema additionalProperties=false | 添加新字段会违反 Schema | v2 Schema 需要更新字段列表 |
| L2 | 现有 45 个 Manifest 全是默认分类 | 迁移工作量小（全部 unknown→other.unknown） | 迁移即可 |

---

## 5. 字段映射分析

### 5.1 Manifest v1 → v2 Classification 字段映射

| Manifest v1 字段 | Manifest v2 字段 | 映射策略 |
|------------------|------------------|----------|
| category (enum: building_part, building, road, ...) | category (enum: architecture, structural, prop, ...) | 使用 migration_v1_data.json 映射 |
| subcategory (string) | subcategory (string) | 使用 migration_v1_data.json 映射 |
| confidence (number) | confidence (number) | 直接保留 |
| provenance (enum: rules/ai/hybrid/human/unknown) | provenance (enum: rules/ai/hybrid/human/unknown) | 直接保留 |
| needs_review (boolean) | needs_review (boolean) | 直接保留 |
| tags (array) | tags (array) | 直接保留 |
| evidence (array) | evidence (array) | 直接保留 |
| facade_forward_local (vector3) | facade_orientation (enum) | **废弃**，新字段语义不同 |
| assembly_roles (array) | role (string) | **废弃**，取第一个或 "none" |
| — (不存在) | role (string) | **新增**，默认 "none" |
| — (不存在) | facade_orientation (enum) | **新增**，默认 "unknown" |
| — (不存在) | classifier_name (string) | **新增** |
| — (不存在) | classifier_version (string) | **新增** |
| — (不存在) | matched_rules (array) | **新增** |
| — (不存在) | conflicts (array) | **新增** |
| — (不存在) | migration_version (string) | **新增**（迁移元数据） |
| — (不存在) | migration_status (string) | **新增**（迁移元数据） |
| — (不存在) | original_category (string) | **新增**（迁移元数据） |
| — (不存在) | original_subcategory (string) | **新增**（迁移元数据） |
| — (不存在) | migrated_at (string) | **新增**（迁移元数据） |

### 5.2 ClassificationResult → Manifest v2 Classification 字段映射

| ClassificationResult 字段 | Manifest v2 字段 | 映射策略 |
|---------------------------|------------------|----------|
| category | category | 直接映射 |
| subcategory | subcategory | 直接映射 |
| role | role | 直接映射 |
| tags | tags | 直接映射 |
| facade_orientation | facade_orientation | 直接映射 |
| confidence | confidence | 直接映射 |
| matched_rules | matched_rules | 直接映射 |
| needs_review | needs_review | 直接映射 |
| classifier_name | classifier_name | 直接映射 |
| classifier_version | classifier_version | 直接映射 |
| provenance | provenance | 直接映射 |
| evidence | evidence | 直接映射 |
| conflicts | conflicts | 直接映射 |

**结论**: ClassificationResult 的字段与 Manifest v2 classification 完全对齐，这是 v2 Schema 设计的核心目标。

---

## 6. 测试覆盖审计

### 6.1 现有测试文件

| 测试文件 | 测试的模块 | 备注 |
|----------|-----------|------|
| test_manifest_writer.py | manifest_writer | 需要更新以支持 v2 |
| test_manifest_repository.py | manifest_repository | 需要更新以支持 v2 |
| test_classification_taxonomy.py | classification_taxonomy | |
| test_deterministic_classifier.py | deterministic_classifier | |
| test_ai_classifier_models.py | ai/models | |
| test_ai_result_validator.py | ai/result_validator | |
| test_ai_classifier_service.py | ai/classifier_service | |
| test_ai_mock_provider.py | ai/mock_provider | |
| test_ai_provider_registry.py | ai/provider_registry | |
| test_ai_classifier_interface.py | ai/classifier_interface | |
| test_ai_classifier_integration.py | ai 集成测试 | |
| test_classification_source.py | history/classification_source | |
| test_classification_candidate.py | history/classification_candidate | |
| test_classification_decision.py | history/classification_decision | |
| test_classification_event.py | history/classification_event | |
| test_classification_resolver.py | history/classification_resolver | |
| test_classification_history_repository.py | history/classification_history_repository | |
| test_incremental_scanner.py | incremental_scanner | |
| test_scanner_with_repository.py | scanner + repository | |
| test_geometry_analyzer.py | geometry_analyzer | |
| test_material_analyzer.py | material_analyzer | |
| test_blender_importer.py | blender_importer | |
| test_godot_validator.py | godot_validator | |
| test_thumbnail_renderer.py | thumbnail_renderer | |
| test_asset_browser_data.py | asset_browser_data | |
| test_scan_report.py | scan_report | |
| test_source_integrity.py | source_integrity | |
| test_path_policy.py | path_policy | |

### 6.2 Task 6 需要新增的测试

| 测试文件 | 测试内容 |
|----------|----------|
| test_manifest_schema_v2.py | v2 Schema 验证测试 |
| test_manifest_migration_v2.py | v1→v2 迁移测试（dry_run, migrate, rollback） |
| test_classification_contract.py | ClassificationResult ↔ Manifest v2 字段一致性 |
| test_classification_repository_integration.py | Repository 与 v2 Schema 集成 |
| test_classification_reconcile.py | JSON↔SQLite 一致性恢复 |
| test_scanner_classification_compatibility.py | Scanner 与 v2 分类兼容性 |

---

## 7. 安全风险评估

| 风险 | 严重度 | 状态 | 备注 |
|------|--------|------|------|
| 迁移时覆盖人工分类 | 高 | ✅ 已防护 | ClassificationMigrator 检查 provenance=="human" 跳过 |
| 迁移不可回滚 | 中 | ❌ 未防护 | ClassificationMigrator 无 rollback() |
| Scanner 覆盖有价值分类 | 高 | ❌ 未防护 | 重新分析时新 record 覆盖已有分类 |
| 非法 category 值写入 Manifest | 高 | ❌ 未防护 | validate_manifest_record 不验证 category 合法性 |
| SQLite 与 JSON 不一致 | 中 | ✅ 已防护 | ClassificationHistoryRepository.reconcile() |
| 备份失败导致数据丢失 | 中 | ⚠️ 部分 | shutil.copytree 无错误处理 |

---

## 8. Task 6 实施建议

### 8.1 优先级排序

1. **Step 2: 创建 `schemas/asset_manifest_v2.json`** — 统一 Schema 是所有后续步骤的基础
2. **Step 3: 统一 Classification 数据模型** — 确保 ClassificationResult ↔ Manifest v2 完全对齐
3. **Step 4: 扩展 ClassificationMigrator** — 支持 v1→v2 迁移 + rollback
4. **Step 5: SQLite Schema 与 Repository 集成** — 更新 DB_SCHEMA_VERSION 到 4
5. **Step 6: Scanner 兼容验证** — 修复分类覆盖问题
6. **Step 7-9: 测试与验收**

### 8.2 关键设计决策

| 决策点 | 建议 | 理由 |
|--------|------|------|
| v2 Schema 的 category enum | 使用 Taxonomy v1.0 的 8 个值 | 统一数据契约 |
| v2 Schema 的 classification 字段 | 与 ClassificationResult.to_dict() 完全对齐 | 消除字段映射 |
| v2 Schema 是否保留 facade_forward_local | 废弃，用 facade_orientation 替代 | 语义不同，无法自动转换 |
| v2 Schema 是否保留 assembly_roles | 废弃，用 role 替代 | 语义不同（数组→单值） |
| manifest_writer 默认分类 | other.unknown | 与 Taxonomy 一致 |
| 迁移策略 | unknown→other.unknown (automatic), 其他旧值按 migration_v1_data.json | 现有数据全是 unknown |
| Scanner 分类保护 | 重新分析时保留已有非默认分类 | 防止分类丢失 |
| rollback 实现 | 从备份目录恢复 | 简单可靠 |

### 8.3 不在 Task 6 范围内

- Building Recipe role 与 Taxonomy role 的统一（后续 Task）
- Scene Manifest Schema 升级（后续 Task）
- UI 开发
- Building Composer
- 真实 AI Provider 实现

---

## 9. 审计结论

**总体状态**: Phase 1-3 Task 1-5 的代码质量良好，测试覆盖充分。核心问题是 Manifest Schema v1 与 Taxonomy v1.0 的分类体系不兼容，这是 Phase 1（Schema 设计）和 Phase 3（分类系统）分别演进导致的预期不一致。Task 6 的目标就是统一这两套体系。

**数据安全**: 现有 45 个 Manifest 的分类全是默认值（unknown/unknown），迁移风险极低。ClassificationMigrator 已有人工分类保护机制。需要补充 rollback 功能和 Scanner 分类保护。

**无阻塞性问题**: 审计未发现需要停止实施的问题。可以继续进入 Step 2。
