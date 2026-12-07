# Phase 3 Task 4 — Pre-Implementation Audit

## 1. 已有接口清单

### 1.1 ClassificationResult (`tools/python/classifier/classification_result.py`)

普通 class（非 dataclass），包含以下字段：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| category | str | "other" | 主分类 |
| subcategory | str | "unknown" | 子分类 |
| role | str | "none" | 组装角色 |
| tags | List[str] | [] | 标签列表 |
| facade_orientation | str | "unknown" | 立面朝向 |
| confidence | float | 0.0 | 置信度（0.0-1.0） |
| matched_rules | List[Dict] | [] | 匹配规则列表 |
| needs_review | bool | True | 是否需要审核 |
| classifier_name | str | "" | 分类器名称 |
| classifier_version | str | "" | 分类器版本 |
| provenance | str | "rules" | 分类来源 |
| evidence | List[str] | [] | 证据列表（人类可读字符串） |
| conflicts | List[Dict] | [] | 冲突列表 |

关键方法：`to_dict()`, `from_dict()`, `__eq__`, `__repr__`

### 1.2 DeterministicClassifier (`tools/python/classifier/deterministic_classifier.py`)

- `CLASSIFIER_NAME = "deterministic"`
- `CLASSIFIER_VERSION = "1.0.0"`
- `DEFAULT_CONFIDENCE_THRESHOLD = 0.3`
- `classify(input_data: Dict) -> ClassificationResult`
- `classify_from_manifest(manifest: Dict) -> ClassificationResult`

input_data 结构：
```python
{
    "filename": str,
    "node_names": [str],
    "mesh_names": [str],
    "material_names": [str],
    "dimensions": [float, float, float],
    "mesh_count": int,
    "bounds": dict,  # 可选
}
```

### 1.3 ClassificationTaxonomy (`tools/python/classification_taxonomy.py`)

- `TAXONOMY_VERSION = "1.0"`
- `load()` — 加载 JSON 数据
- `validate_category(category) -> bool`
- `validate_subcategory(category, subcategory) -> bool`
- `validate_role(role) -> bool`
- `validate_role_for_category(role, category) -> bool` — 注意：返回 bool，不是 tuple
- `validate_facade_orientation(orientation) -> bool`
- `validate_classification(category, subcategory, role, facade_orientation, tags) -> Tuple[bool, List[str]]`
- `get_categories() -> List[str]`
- `get_subcategories(category) -> List[str]`
- `get_roles() -> List[str]`
- `get_roles_for_category(category) -> List[str]`
- `get_default_classification() -> Dict`

### 1.4 ClassificationRuleEngine (`tools/python/classifier/classification_rules.py`)

5 种规则类型：FilenameRule, NodeNameRule, MeshNameRule, MaterialTagRule, DimensionRule
- `evaluate(input_data) -> Dict` — 返回 matched_rules, category_scores, subcategory_scores, role_scores, generated_tags, conflicts

### 1.5 ClassificationMigrator (`tools/python/classification_migrator.py`)

- `MIGRATION_VERSION = "1.0"`
- `dry_run() -> List[MigrationResult]`
- `migrate(backup_dir) -> List[MigrationResult]`

### 1.6 ManifestRepository (`tools/python/manifest_repository.py`)

- `AssetRepository` — CRUD 操作
- `ManifestSync` — JSON ↔ SQLite 同步
- `AssetSearch` — 搜索 API
- `AnnotationStore` — 人工标注
- `ScanStatusTracker` — 扫描状态
- `AssetVersionManager` — 版本链

### 1.7 Database (`tools/python/database.py`)

- `DB_SCHEMA_VERSION = 2`
- 4 张表：assets, asset_versions, annotations, scan_history
- assets 表包含 category, subcategory, confidence, needs_review 字段
- `generate_asset_key(library_id, relative_path) -> str`

### 1.8 Manifest Writer (`tools/python/manifest_writer.py`)

- `MANIFEST_SCHEMA_VERSION = "1.0"`
- `generate_asset_id(library_id, relative_path, sha256) -> str`
- `create_manifest_record(...) -> Dict`
- `save_manifest(record, path) -> str`
- `load_manifest(path) -> Dict`
- `validate_manifest_record(record) -> bool`
- `ManifestError` — 异常类

## 2. Manifest classification 数据结构

### 2.1 当前 Schema 定义 (`schemas/asset_manifest_v1.json`)

```json
{
  "classification": {
    "category": {
      "enum": ["building_part", "building", "road", "sidewalk", "vehicle",
               "vegetation", "street_furniture", "signage", "lighting",
               "interior", "terrain", "other", "unknown"]
    },
    "subcategory": { "type": "string", "maxLength": 100 },
    "tags": { "type": "array", "uniqueItems": true },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 },
    "provenance": { "enum": ["rules", "ai", "hybrid", "human", "unknown"] },
    "evidence": { "type": "array" },
    "needs_review": { "type": "boolean" },
    "facade_forward_local": { "$ref": "#/$defs/vector3" },
    "assembly_roles": { "type": "array", "uniqueItems": true }
  }
}
```

**关键发现**：Manifest Schema 的 category enum 仍是旧值（building_part, sidewalk 等），与 Taxonomy v1.0 的新分类体系（architecture, structural, nature, vehicle, character, environment, prop, other）不兼容。但 Task 3 的 DeterministicClassifier 已经使用新分类体系输出。这意味着 Schema 更新属于 Task 6 的范围，Task 4 不修改 Schema。

### 2.2 Manifest 默认值（`manifest_writer.py:136-142`）

```python
classification = {
    "category": "unknown",
    "subcategory": "unknown",
    "confidence": 0.0,
    "provenance": "unknown",
    "needs_review": True
}
```

### 2.3 Manifest 完整结构关键字段

```python
{
    "schema_version": "1.0",
    "asset_id": "asset_...",
    "source": {
        "library_id": str,
        "relative_path": str,
        "extension": str,
        "sha256": str,
        "file_size_bytes": int,
    },
    "analysis": {
        "status": str,
        "analyzer_version": str,
        "coordinate_frame": {up_axis, forward_axis, unit},
        "source_root_transform": {position, rotation_deg, scale},
        "bounds": {min: [3], max: [3], dimensions: [3]},
        "mesh_count": int,
        "node_count": int,
        "nodes": [{node_path, node_type, mesh_name, ...}],
        "materials": [{slot_index, material_name, ...}],
        "thumbnail": {project_relative_path, status, camera_profile},
    },
    "classification": {...},
    "review": {status, reviewed_by, reviewed_at, notes},
    "annotations": {},
}
```

## 3. Python 包 import 约定

### 3.1 测试文件 import 方式

```python
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))
```

测试使用 `unittest` 框架，不是 pytest。

### 3.2 classifier 包内部 import

`tools/python/classifier/__init__.py` 使用直接 import（无包前缀）：
```python
from classification_result import ClassificationResult
from classification_rules import ClassificationRuleEngine
from deterministic_classifier import DeterministicClassifier
```

`deterministic_classifier.py` 也使用 `sys.path.insert` + 直接 import：
```python
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from classification_result import ClassificationResult
from classification_rules import ClassificationRuleEngine
```

### 3.3 外部模块 import

`manifest_repository.py` 使用：
```python
from database import DatabaseConnection, ...
from manifest_writer import compute_sha256, ...
```

`asset_scanner.py` 使用：
```python
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from path_policy import PathPolicy
```

## 4. 错误处理和日志约定

- 自定义异常类：`ManifestError`, `TaxonomyError`
- 没有统一的日志框架（无 logging 模块使用）
- 异常直接 raise，不吞掉
- 测试使用 `assertRaises` 验证异常

## 5. 需要新增的模块

| 模块 | 路径 | 说明 |
|------|------|------|
| exceptions.py | tools/python/classifier/ai/ | AI 分类器异常定义 |
| models.py | tools/python/classifier/ai/ | AIClassificationRequest, AIClassificationResponse, ClassificationEvidence, ImageInput |
| base.py | tools/python/classifier/ai/ | AIClassifierProvider 抽象基类 |
| provider_registry.py | tools/python/classifier/ai/ | ProviderRegistry |
| mock_provider.py | tools/python/classifier/ai/ | MockAIClassifierProvider |
| result_validator.py | tools/python/classifier/ai/ | AIResultValidator + ValidatedAIClassificationResult |
| request_builder.py | tools/python/classifier/ai/ | AIClassificationRequestBuilder |
| classifier_service.py | tools/python/classifier/ai/ | AIClassifierService |
| __init__.py | tools/python/classifier/ai/ | 包入口 |

## 6. 需要适配的旧模块

**无需修改旧模块**。Task 4 的所有新代码都在 `tools/python/classifier/ai/` 子包中，不修改现有文件。

关键兼容性设计：
- AI 分类结果通过 `ValidatedAIClassificationResult` 输出，可转换为 `ClassificationResult`（通过 `to_classification_result()` 方法），保持与现有体系兼容
- `AIClassificationRequestBuilder` 从 Manifest 提取数据，使用与 `DeterministicClassifier.classify_from_manifest()` 相同的字段路径
- `provenance` 字段使用 "ai" 值，已被现有 ClassificationResult 支持

## 7. 潜在兼容性风险

| 风险 | 影响 | 缓解方案 |
|------|------|----------|
| Manifest Schema category enum 仍是旧值 | AI 分类器输出新 category 值无法通过 Schema 验证 | Task 4 不写 Manifest，只返回建议结果；Schema 更新属于 Task 6 |
| ClassificationResult 不是 dataclass | AI 模型使用 dataclass(frozen=True)，与 ClassificationResult 风格不一致 | 提供 `to_classification_result()` 转换方法，不强制统一风格 |
| `validate_role_for_category` 返回 bool 不是 tuple | 测试代码曾误用 tuple 解包 | 已在 Task 3 修复，AI Validator 中正确使用 bool 返回值 |
| classifier 包使用 sys.path.insert import | 新 ai/ 子包可能需要类似处理 | 在 ai/__init__.py 中使用相对 import 或 sys.path 处理 |
| Python 3.14 路径特殊 | 系统 PATH 中的 python 不可用 | 所有测试使用 `C:/Users/11581/.local/bin/python3.14.exe` |

## 8. 最终实施方案

### 8.1 数据模型设计

- `AIClassificationRequest` — 使用 `dataclass(frozen=True)`，包含 asset_id, asset_key, taxonomy_version, asset_name, source_format, node_names, mesh_names, material_names, dimensions, bounds, mesh_count, node_count, existing_classification, deterministic_result, image_inputs, metadata
- `AIClassificationResponse` — 使用 `dataclass(frozen=True)`，包含 request_id, asset_id, provider_name, model_name, model_version, taxonomy_version, category, subcategory, role, facade_orientation, confidence, tags, description, reasoning_summary, evidence, needs_review, warnings, response_metadata
- `ClassificationEvidence` — 使用 `dataclass(frozen=True)`，包含 evidence_type, source, observation, supports, confidence
- `ImageInput` — 使用 `dataclass(frozen=True)`，包含 image_id, image_type, reference, mime_type, width, height
- `ValidatedAIClassificationResult` — 验证后的结果，包含 AIClassificationResponse + validation_warnings + needs_review（最终值）+ conflicts_with_deterministic

### 8.2 Provider 接口

- `AIClassifierProvider(ABC)` — 抽象基类，定义 `provider_name` property, `classify()`, `health_check()`, `get_capabilities()` 抽象方法

### 8.3 import 策略

ai/ 子包内部使用相对 import（`from .models import ...`），外部通过 sys.path.insert + `from ai.xxx import ...` 访问。与现有 classifier 包的 import 风格保持一致。

### 8.4 测试策略

- 使用 unittest 框架
- 测试文件放在 `tests/python/` 目录
- 使用 `sys.path.insert` 添加 tools/python 和 tools/python/classifier 到路径
- 7 个测试文件，最少 63 个测试用例

### 8.5 JSON Schema

- `schemas/ai_classification_request_v1.json` — 请求 Schema
- `schemas/ai_classification_response_v1.json` — 响应 Schema
- 使用 JSON Schema Draft 2020-12
- 运行时 Taxonomy 验证通过 ClassificationTaxonomy 类，不依赖静态 Schema 枚举
