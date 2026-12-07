# Phase 2A — Python API Reference

## ManifestRepository (统一入口)

```python
from manifest_repository import ManifestRepository

repo = ManifestRepository(manifest_dir, db_path)
```

| 属性 | 类型 | 描述 |
|------|------|------|
| `crud` | AssetRepository | CRUD 操作 |
| `sync` | ManifestSync | JSON ↔ SQLite 同步 |
| `search` | AssetSearch | 搜索 API |
| `annotations` | AnnotationStore | 标注存储 |
| `scan_status` | ScanStatusTracker | 扫描状态跟踪 |
| `versions` | AssetVersionManager | 版本管理 |
| `migration` | DatabaseMigration | 数据库迁移 |

### 方法

| 方法 | 返回值 | 描述 |
|------|--------|------|
| `init()` | int | 初始化数据库，返回 schema 版本 |
| `get_stats()` | Dict | 获取数据库统计信息 |

---

## AssetRepository (CRUD)

```python
repo.crud.create(manifest_record) → str  # 返回 asset_id
repo.crud.read(asset_id) → Optional[Dict]  # 返回完整 manifest
repo.crud.update(asset_id, updates) → Optional[Dict]
repo.crud.delete(asset_id, hard_delete=False) → bool
```

---

## ManifestSync (同步)

```python
repo.sync.sync_manifest_to_db(manifest_path) → Optional[str]
repo.sync.sync_all_manifests() → {"synced": int, "failed": int}
repo.sync.detect_stale_db_entries() → List[str]
repo.sync.detect_missing_manifests() → List[str]
repo.sync.mark_deleted_in_db(asset_ids) → int
```

---

## AssetSearch (搜索)

### search(**filters)

支持的过滤器:

| 过滤器 | 类型 | 描述 |
|--------|------|------|
| category | str | 分类 |
| subcategory | str | 子分类 |
| extension | str | 扩展名 |
| library_id | str | 库 ID |
| status | str | active / deleted / superseded |
| scan_status | str | pending / analyzing / succeeded / failed |
| needs_review | int | 0 / 1 |
| has_transparent_material | int | 0 / 1 |
| has_texture | int | 0 / 1 |
| min_mesh_count | int | 网格数下限 |
| max_mesh_count | int | 网格数上限 |
| min_vertex_count | int | 顶点数下限 |
| max_vertex_count | int | 顶点数上限 |

```python
results = repo.search.search(category="prop", needs_review=0)
# → [{"asset_id": "...", "asset_key": "...", ...}, ...]
```

### find_similar_dimensions(dims, tolerance)

```python
results = repo.search.find_similar_dimensions((2.0, 2.0, 2.0), tolerance=0.1)
# → 尺寸在 ±10% 范围内的资产列表
```

### find_by_path(library_id, relative_path)

```python
result = repo.search.find_by_path("my_lib", "models/cube.glb")
# → {"asset_id": "...", ...} 或 None
```

### find_by_asset_key(asset_key)

```python
results = repo.search.find_by_asset_key("key_abc123...")
# → 该逻辑资产的所有版本
```

---

## AnnotationStore (标注)

```python
repo.annotations.set_annotation(asset_id, key, value, user="") → None
repo.annotations.get_annotations(asset_id) → Dict
repo.annotations.get_annotation(asset_id, key) → Optional[str]
repo.annotations.delete_annotation(asset_id, key) → bool
```

标注同时写入:
- **SQLite annotations 表**（搜索用）
- **Manifest JSON annotations 字段**（权威持久化源）

---

## ScanStatusTracker (扫描状态)

```python
scan_id = repo.scan_status.start_scan() → int
repo.scan_status.update_asset_status(asset_id, status) → None
repo.scan_status.complete_scan(scan_id, stats) → None
repo.scan_status.get_scan_history(limit=10) → List[Dict]
```

---

## AssetVersionManager (版本管理)

```python
repo.versions.record_version(asset_id, asset_key, sha256, supersedes=None) → int
repo.versions.get_version_chain(asset_key) → List[Dict]
repo.versions.get_current_version(asset_key) → Optional[Dict]
repo.versions.get_superseded_versions(asset_key) → List[Dict]
```

---

## Database (底层)

```python
from database import (
    DatabaseConnection, DatabaseMigration,
    generate_asset_key, init_database
)

# 初始化数据库
init_database(db_path) → int  # schema 版本

# 连接管理器（上下文管理器）
with DatabaseConnection(db_path) as conn:
    conn.execute("SELECT * FROM assets")

# 迁移
migration = DatabaseMigration(db_path)
migration.migrate() → int
migration.get_version() → int

# asset_key 生成
key = generate_asset_key(library_id, relative_path) → str
```

---

## AssetScanner 集成

```python
from asset_scanner import AssetScanner

scanner = AssetScanner(
    allowed_roots=["data/source"],
    project_dir=".",
    db_path="data/asset_index.db",  # 可选
    enable_thumbnails=True,
    enable_godot_validation=True,
)
scanner.scan()  # 自动初始化 DB、同步索引、记录扫描历史
```

扫描器在 `__init__` 时自动调用 `repo.init()`，在 `scan()` 完成后自动同步所有 manifest 到 SQLite。
