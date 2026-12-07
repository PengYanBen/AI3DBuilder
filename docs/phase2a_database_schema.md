# Phase 2A — SQLite Database Schema

## 数据库文件

- **路径**: `data/asset_index.db`
- **格式**: SQLite 3.45+
- **日志模式**: WAL (Write-Ahead Logging)
- **外键约束**: 启用

## Schema 版本管理

数据库使用 `_meta` 表存储 schema 版本号，通过 `DatabaseMigration` 类管理迁移。

```python
from database import DatabaseMigration

migration = DatabaseMigration("data/asset_index.db")
print(migration.get_version())  # 当前版本
migration.migrate()  # 应用待执行的迁移
```

## 表结构

### 1. assets — 资产搜索索引

存储 Manifest JSON 的摘要字段，用于快速搜索和过滤。

| 列名 | 类型 | 描述 |
|------|------|------|
| asset_id | TEXT PK | 内容版本身份（来自 manifest） |
| asset_key | TEXT NOT NULL | 逻辑身份（同路径稳定） |
| library_id | TEXT NOT NULL | 库 ID |
| relative_path | TEXT NOT NULL | 相对路径 |
| extension | TEXT NOT NULL | 文件扩展名 |
| sha256 | TEXT NOT NULL | 内容哈希 |
| file_size_bytes | INTEGER | 文件大小 |
| status | TEXT | active / deleted / superseded |
| scan_status | TEXT | pending / analyzing / succeeded / failed |
| analyzer_version | TEXT | 分析器版本 |
| blender_version | TEXT | Blender 版本 |
| settings_hash | TEXT | 分析设置哈希 |
| mesh_count | INTEGER | 网格数量 |
| node_count | INTEGER | 节点数量 |
| vertex_count | INTEGER | 顶点总数 |
| face_count | INTEGER | 面总数 |
| bounds_min_x/y/z | REAL | 边界最小值 |
| bounds_max_x/y/z | REAL | 边界最大值 |
| dimensions_x/y/z | REAL | 尺寸 |
| material_count | INTEGER | 材质数量 |
| has_transparent_material | INTEGER | 是否有透明材质 |
| has_texture | INTEGER | 是否有纹理 |
| source_up_axis | TEXT | 上轴方向 |
| source_forward_axis | TEXT | 前轴方向 |
| thumbnail_path | TEXT | 缩略图路径 (res://) |
| thumbnail_status | TEXT | available / unavailable |
| category | TEXT | 分类 |
| subcategory | TEXT | 子分类 |
| confidence | REAL | 分类置信度 |
| needs_review | INTEGER | 是否需要审查 |
| first_seen | TEXT | 首次发现时间 |
| last_analyzed | TEXT | 最后分析时间 |
| manifest_path | TEXT NOT NULL | Manifest JSON 文件路径 |

**索引**:
- `idx_asset_key` — asset_key
- `idx_library_path` — (library_id, relative_path)
- `idx_category` — (category, subcategory)
- `idx_status` — status
- `idx_dimensions` — (dimensions_x, dimensions_y, dimensions_z)

### 2. asset_versions — 版本历史

跟踪同一逻辑资产（asset_key）的内容变更历史。

| 列名 | 类型 | 描述 |
|------|------|------|
| asset_id | TEXT PK | 内容版本身份 |
| asset_key | TEXT NOT NULL | 逻辑身份 |
| sha256 | TEXT NOT NULL | 内容哈希 |
| version_number | INTEGER NOT NULL | 版本号（递增） |
| first_seen | TEXT NOT NULL | 首次发现时间 |
| supersedes | TEXT | 前驱 asset_id |

**索引**: `idx_versions_key` — asset_key

### 3. annotations — 人工标注

存储人工标注的搜索索引（Manifest JSON 中的 annotations 字段为权威源）。

| 列名 | 类型 | 描述 |
|------|------|------|
| asset_id | TEXT NOT NULL | 资产 ID |
| key | TEXT NOT NULL | 标注键名 |
| value | TEXT | 标注值 |
| created_by | TEXT | 创建者 |
| created_at | TEXT | 创建时间 |
| updated_at | TEXT | 更新时间 |

**主键**: (asset_id, key)

### 4. scan_history — 扫描历史

记录每次扫描运行的统计信息。

| 列名 | 类型 | 描述 |
|------|------|------|
| scan_id | INTEGER PK AUTO | 扫描 ID |
| started_at | TEXT NOT NULL | 开始时间 |
| completed_at | TEXT | 完成时间 |
| total_files | INTEGER | 总文件数 |
| succeeded | INTEGER | 成功数 |
| failed | INTEGER | 失败数 |
| reused | INTEGER | 复用数 |
| skipped | INTEGER | 跳过数 |
| orphaned_cleaned | INTEGER | 清理孤立数 |
| report_path | TEXT | 报告文件路径 |

### 5. _meta — 元数据

存储 schema 版本号等元数据。

| 列名 | 类型 | 描述 |
|------|------|------|
| key | TEXT PK | 元数据键 |
| value | TEXT NOT NULL | 元数据值 |

## 资产身份模型

| 标识 | 定义 | 用途 |
|------|------|------|
| asset_key | `hash(library_id + relative_path)` | 逻辑身份，内容变化时保持不变 |
| asset_id | `hash(library_id + relative_path + sha256[:16])` | 内容版本身份 |
| sha256 | 完整 64 字符内容哈希 | 内容指纹 |

**版本链示例**:
1. 文件 `models/cube.glb` 内容为 A → asset_key=K, asset_id=ID1, version=1
2. 文件 `models/cube.glb` 内容替换为 B → asset_key=K（不变）, asset_id=ID2, version=2, supersedes=ID1
3. ID1 在 assets 表中标记为 status=superseded

## 迁移策略

- Schema 版本存储在 `_meta` 表中
- 迁移是顺序的、幂等的
- 首次运行创建所有表；后续运行应用增量迁移
