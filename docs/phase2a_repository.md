# Phase 2A — Manifest Repository

## 概述

Manifest Repository 是 Phase 2A 的核心组件，为 AI 3D Environment Builder 项目提供资产索引和搜索能力。

**核心原则**：Manifest JSON 是权威详细记录，SQLite 是可搜索索引。不是所有 Manifest 字段都复制到 SQLite。

## 架构

```
┌─────────────────────────────────────────────┐
│              Asset Scanner (existing)         │
│  geometry_analyzer → manifest_writer → JSON   │
└──────────────────┬──────────────────────────┘
                   │ write JSON
                   ▼
┌─────────────────────────────────────────────┐
│         Manifest Repository (JSON files)      │
│  data/manifests/*.json (authoritative)        │
└──────────────────┬──────────────────────────┘
                   │ sync
                   ▼
┌─────────────────────────────────────────────┐
│           SQLite Index (searchable)           │
│  data/asset_index.db                          │
└──────────────────┬──────────────────────────┘
                   │ query
                   ▼
┌─────────────────────────────────────────────┐
│         Python API / Godot Interface          │
│  search, CRUD, annotations, status            │
└─────────────────────────────────────────────┘
```

## 文件结构

| 文件 | 描述 |
|------|------|
| `tools/python/database.py` | SQLite 数据库管理（连接、迁移、schema） |
| `tools/python/manifest_repository.py` | Repository 主入口（CRUD、Sync、Search、Annotations、Versions） |
| `data/asset_index.db` | SQLite 索引数据库（运行时生成） |
| `data/manifests/*.json` | Manifest JSON 文件（权威详细记录） |

## 使用方法

### 初始化

```python
from manifest_repository import ManifestRepository

repo = ManifestRepository(
    manifest_dir="data/manifests",
    db_path="data/asset_index.db"
)
repo.init()  # 创建数据库表和索引
```

### 创建资产

```python
from manifest_writer import create_manifest_record

record = create_manifest_record(
    library_id="my_library",
    relative_path="models/cube.glb",
    extension=".glb",
    sha256="...",
    file_size_bytes=1024,
    analysis_result={...},
)
asset_id = repo.crud.create(record)
```

### 搜索资产

```python
# 按分类搜索
results = repo.search.search(category="prop", subcategory="furniture")

# 按尺寸搜索（模块化套件匹配）
results = repo.search.find_similar_dimensions((2.0, 2.0, 2.0), tolerance=0.1)

# 按路径搜索
result = repo.search.find_by_path("my_library", "models/cube.glb")
```

### 标注

```python
# 设置标注
repo.annotations.set_annotation(asset_id, "purpose", "decoration", "user1")

# 获取标注
value = repo.annotations.get_annotation(asset_id, "purpose")

# 删除标注
repo.annotations.delete_annotation(asset_id, "purpose")
```

### 版本管理

```python
from database import generate_asset_key

asset_key = generate_asset_key("my_library", "models/cube.glb")

# 记录新版本
repo.versions.record_version(asset_id, asset_key, sha256, supersedes=old_asset_id)

# 获取版本链
chain = repo.versions.get_version_chain(asset_key)

# 获取当前版本
current = repo.versions.get_current_version(asset_key)
```

### 同步

```python
# 同步所有 manifest 到 SQLite
result = repo.sync.sync_all_manifests()

# 检测丢失的 manifest
missing = repo.sync.detect_missing_manifests()

# 标记丢失的为 deleted
repo.sync.mark_deleted_in_db(missing)
```

### 统计

```python
stats = repo.get_stats()
# {"total_assets": 10, "active": 8, "deleted": 1, "superseded": 1, ...}
```

## 扫描器集成

`AssetScanner` 已集成 ManifestRepository。创建扫描器时自动初始化数据库，扫描完成后自动同步到 SQLite 索引。

```python
from asset_scanner import AssetScanner

scanner = AssetScanner(
    allowed_roots=["data/source"],
    project_dir=".",
    enable_thumbnails=True,
    enable_godot_validation=True,
    db_path="data/asset_index.db",  # 可选，默认为 data/asset_index.db
)
scanner.scan()  # 自动同步到 SQLite
```

## 约束

- Manifest JSON 保持权威详细记录地位
- SQLite 仅存储搜索所需的摘要字段
- 不复制所有 Manifest JSON 字段到 SQLite
- Nemotron 不是必需依赖
- Phase 1 和 Phase 1.5 功能完全保留
- Building Composer 未实现
