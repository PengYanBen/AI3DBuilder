# Phase 3 — Legacy Migration Plan

## 概述

本文档描述将现有 45 个 Manifest 文件中的旧分类值迁移到新分类体系的计划。

## 现状

### 旧分类值统计

扫描 `data/manifests/` 目录下全部 45 个 Manifest JSON 文件，结果：

| 字段 | 值 | 数量 |
|------|-----|------|
| category | `unknown` | 45 |
| subcategory | `unknown` | 45 |
| provenance | `unknown` | 45 |

所有 Manifest 均使用 `manifest_writer.py` 的默认值创建，未经过人工标注或自动分类。

### 旧 Schema 允许的 category 枚举值

`schemas/asset_manifest_v1.json` 定义了以下合法 category 值：

```
building_part, sidewalk, signage, lighting, interior, vegetation, road, terrain, unknown
```

这些值与新分类体系（8 个 category: architecture, structural, nature, vehicle, character, environment, prop, other）不兼容。

## 迁移规则

### Category 映射

| 旧 category | 新 category | 新 subcategory | 说明 |
|-------------|-------------|----------------|------|
| unknown | other | unknown | 证据不足，返回 other.unknown |
| building_part | architecture | building | 建筑构件 |
| sidewalk | environment | road | 人行道归入道路 |
| signage | prop | street_furniture | 标识牌归入街道家具 |
| lighting | prop | street_furniture | 灯具归入街道家具 |
| interior | architecture | interior | 室内构件 |
| vegetation | nature | plant | 植被归入植物 |
| road | environment | road | 道路 |
| terrain | nature | terrain | 地形 |

### Subcategory 映射

| 旧 subcategory | 新 subcategory | 说明 |
|----------------|----------------|------|
| unknown | unknown | 保持 unknown（仅 other category 允许） |
| wall | wall | 直接映射 |
| floor | floor | 直接映射 |
| door | door | 直接映射 |
| window | window | 直接映射 |
| roof | roof | 直接映射 |
| column | column | 直接映射 |
| beam | beam | 直接映射 |
| foundation | foundation | 直接映射 |
| stairs | stairs | 直接映射 |
| building | building | 直接映射 |
| interior | interior | 直接映射 |
| tree | tree | 直接映射 |
| plant | plant | 直接映射 |
| rock | rock | 直接映射 |
| terrain | terrain | 直接映射 |
| car | car | 直接映射 |
| truck | truck | 直接映射 |
| aircraft | aircraft | 直接映射 |
| road | road | 直接映射 |
| water | water | 直接映射 |
| bridge | bridge | 直接映射 |
| furniture | furniture | 直接映射 |
| street_furniture | street_furniture | 直接映射 |
| decoration | decoration | 直接映射 |
| human | human | 直接映射 |
| creature | creature | 直接映射 |
| robot | robot | 直接映射 |

### Provenance 映射

| 旧 provenance | 新 provenance | 说明 |
|---------------|---------------|------|
| unknown | unknown | 保持 unknown |
| human | human | 人工标注保持不变 |
| rules | rules | 规则分类保持不变 |
| ai | ai | AI 分类保持不变 |
| hybrid | hybrid | 混合分类保持不变 |

## 迁移策略

### 1. Dry-Run 优先

```python
migrator = ClassificationMigrator(
    manifest_dir="data/manifests",
    migration_data_path="schemas/classification_migration_v1_data.json",
)
results = migrator.dry_run()  # 不修改任何文件
```

Dry-run 结果：45 个 Manifest 全部 `unknown → other`，状态 `migrated`。

### 2. Human Override 保护

当 Manifest 的 `provenance` 为 `human` 时，迁移器自动跳过该 Manifest，不覆盖人工标注。

### 3. 备份机制

```python
migrator.migrate(backup_dir="data/manifests_backup_phase3")
```

迁移前自动备份所有 Manifest JSON 到指定目录。

### 4. 幂等性

迁移器可多次运行，已迁移的 Manifest 不会被重复处理。

## 迁移文件

| 文件 | 用途 |
|------|------|
| `schemas/classification_migration_v1.json` | 迁移规则 JSON Schema |
| `schemas/classification_migration_v1_data.json` | 迁移规则数据（13 cat + 2 subcat + 5 provenance 映射） |
| `tools/python/classification_migrator.py` | ClassificationMigrator 实现 |

## 执行计划

1. **Phase 3 Task 3 完成后**：运行 dry-run 确认映射正确
2. **Phase 3 Task 5 完成后**：执行实际迁移（含备份）
3. **Phase 3 Task 7 完成后**：通过 AnnotationEditor UI 人工审核迁移结果
4. **Phase 4**：对迁移后的资产运行确定性分类器，补充更精确的分类
