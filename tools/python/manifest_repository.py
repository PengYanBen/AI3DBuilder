"""
Phase 2A — Manifest Repository

统一入口 API，整合 SQLite 索引和 Manifest JSON 文件。

核心原则：
- Manifest JSON 是权威详细记录
- SQLite 是可搜索索引（仅存储摘要字段）
- 不是所有 Manifest 字段都复制到 SQLite

包含子模块：
- AssetRepository: CRUD 操作
- ManifestSync: JSON ↔ SQLite 同步
- AssetSearch: 搜索 API
- AnnotationStore: 人工标注
- ScanStatusTracker: 扫描状态跟踪
- AssetVersionManager: 版本链管理
"""

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from database import (
    DatabaseConnection, DatabaseMigration, generate_asset_key,
    init_database, DB_SCHEMA_VERSION
)
from manifest_writer import (
    compute_sha256, generate_asset_id, load_manifest, save_manifest,
    validate_manifest_record, ManifestError
)


class ManifestRecoveryError(Exception):
    """
    Manifest 恢复失败异常。

    当 SQLite 同步失败后 Manifest JSON 恢复也失败时抛出。
    包含原始 SQLite 错误和 Manifest 恢复错误，便于诊断。
    """
    def __init__(
        self,
        original_error: Exception,
        recovery_error: Exception,
        asset_id: str,
    ):
        self.original_error = original_error
        self.recovery_error = recovery_error
        self.asset_id = asset_id
        super().__init__(
            f"SQLite sync failed for asset {asset_id} and Manifest recovery "
            f"also failed. Original error: {original_error}. "
            f"Recovery error: {recovery_error}"
        )


# ============================================================================
# Asset Repository — CRUD Operations
# ============================================================================

class AssetRepository:
    """资产 CRUD 操作：创建、读取、更新、删除"""

    def __init__(self, manifest_dir: str, db_path: str):
        self.manifest_dir = manifest_dir
        self.db_path = db_path

    def create(self, manifest_record: Dict) -> str:
        """
        保存 manifest JSON + 插入 SQLite 索引条目。

        Returns:
            asset_id
        """
        asset_id = manifest_record["asset_id"]

        # 1. 保存 manifest JSON
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        save_manifest(manifest_record, manifest_path)

        # 2. 插入 SQLite 索引
        self._upsert_db_entry(manifest_record, manifest_path)

        return asset_id

    def read(self, asset_id: str) -> Optional[Dict]:
        """从 JSON 文件加载完整 manifest"""
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        if os.path.isfile(manifest_path):
            return load_manifest(manifest_path)
        return None

    def update(self, asset_id: str, updates: Dict) -> Optional[Dict]:
        """
        更新 manifest JSON + 同步 SQLite 索引。

        updates 中的字段会合并到现有 manifest 中。

        部分成功恢复：
        - 如果 Manifest JSON 保存成功但 SQLite 更新失败，
          会恢复 Manifest JSON 到旧值并抛出异常。
        - Manifest JSON 是权威源，SQLite 是可重建索引。
        - SQLite 失败时恢复 Manifest 保证两者一致性。
        """
        record = self.read(asset_id)
        if record is None:
            return None

        # 保存旧 Manifest 内容（用于 SQLite 失败时恢复）
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        old_record = None
        if os.path.isfile(manifest_path):
            old_record = load_manifest(manifest_path)

        # 深度合并 updates
        for key, value in updates.items():
            if isinstance(value, dict) and isinstance(record.get(key), dict):
                record[key].update(value)
            else:
                record[key] = value

        # 重新验证
        validate_manifest_record(record)

        # 保存 Manifest JSON（权威源）
        save_manifest(record, manifest_path)

        # 同步 SQLite（搜索索引）
        try:
            self._upsert_db_entry(record, manifest_path)
        except Exception as sqlite_err:
            # SQLite 更新失败：恢复 Manifest JSON 到旧值
            if old_record is not None:
                try:
                    save_manifest(old_record, manifest_path)
                except Exception as recovery_err:
                    # 恢复也失败：抛出包含原始错误和恢复错误的专用异常
                    raise ManifestRecoveryError(
                        original_error=sqlite_err,
                        recovery_error=recovery_err,
                        asset_id=asset_id,
                    ) from recovery_err
            raise sqlite_err

        return record

    def delete(self, asset_id: str, hard_delete: bool = False) -> bool:
        """
        删除资产。

        Args:
            asset_id: 资产 ID
            hard_delete: True=物理删除文件+DB条目，False=软删除（标记 status=deleted）

        Returns:
            是否成功删除
        """
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")

        if hard_delete:
            # 物理删除 manifest JSON
            if os.path.isfile(manifest_path):
                os.remove(manifest_path)
            # 物理删除 DB 条目
            conn_manager = DatabaseConnection(self.db_path)
            with conn_manager as conn:
                conn.execute("DELETE FROM assets WHERE asset_id = ?", (asset_id,))
                conn.execute("DELETE FROM annotations WHERE asset_id = ?", (asset_id,))
                conn.execute("DELETE FROM asset_versions WHERE asset_id = ?", (asset_id,))
            return True
        else:
            # 软删除：标记 status=deleted，保留 manifest JSON
            conn_manager = DatabaseConnection(self.db_path)
            with conn_manager as conn:
                conn.execute(
                    "UPDATE assets SET status = 'deleted' WHERE asset_id = ?",
                    (asset_id,)
                )
            # 同时更新 manifest JSON 中的 review.status
            record = self.read(asset_id)
            if record:
                record["review"]["status"] = "deleted"
                save_manifest(record, manifest_path)
            return True

    def _upsert_db_entry(self, record: Dict, manifest_path: str) -> None:
        """将 manifest 摘要 upsert 到 SQLite"""
        source = record.get("source", {})
        analysis = record.get("analysis", {})
        classification = record.get("classification", {})
        bounds = analysis.get("bounds", {})
        coord_frame = analysis.get("coordinate_frame", {})
        thumbnail = analysis.get("thumbnail", {})

        asset_id = record["asset_id"]
        library_id = source.get("library_id", "")
        relative_path = source.get("relative_path", "")
        asset_key = generate_asset_key(library_id, relative_path)

        # 几何摘要
        mesh_count = analysis.get("mesh_count", 0)
        node_count = analysis.get("node_count", 0)
        vertex_count = 0
        face_count = 0
        for node in analysis.get("nodes", []):
            if isinstance(node, dict):
                vertex_count += node.get("vertex_count", 0)
                face_count += node.get("face_count", 0)

        # 材质摘要
        materials = analysis.get("materials", [])
        material_count = len(materials)
        has_transparent = 0
        has_texture = 0
        for mat in materials:
            if isinstance(mat, dict):
                if mat.get("alpha_mode", "OPAQUE") != "OPAQUE":
                    has_transparent = 1
                if mat.get("texture_count", 0) > 0 or mat.get("has_texture", False):
                    has_texture = 1

        bounds_min = bounds.get("min", [0, 0, 0])
        bounds_max = bounds.get("max", [0, 0, 0])
        dimensions = bounds.get("dimensions", [0, 0, 0])

        now = datetime.now(timezone.utc).isoformat()

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            # 检查是否已存在（决定 first_seen 和保留 status）
            existing = conn.execute(
                "SELECT first_seen, status FROM assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()
            first_seen = existing["first_seen"] if existing else now
            # 保留已有的 deleted/superseded 状态，不强制覆盖为 active
            preserved_status = existing["status"] if existing else "active"

            conn.execute("""
                INSERT OR REPLACE INTO assets (
                    asset_id, asset_key, library_id, relative_path, extension,
                    sha256, file_size_bytes, status, scan_status,
                    analyzer_version, blender_version, settings_hash,
                    mesh_count, node_count, vertex_count, face_count,
                    bounds_min_x, bounds_min_y, bounds_min_z,
                    bounds_max_x, bounds_max_y, bounds_max_z,
                    dimensions_x, dimensions_y, dimensions_z,
                    material_count, has_transparent_material, has_texture,
                    source_up_axis, source_forward_axis,
                    thumbnail_path, thumbnail_status,
                    category, subcategory, role, facade_orientation,
                    confidence, needs_review,
                    first_seen, last_analyzed, manifest_path
                ) VALUES (
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?, ?
                )
            """, (
                asset_id, asset_key, library_id, relative_path,
                source.get("extension", ""),
                source.get("sha256", ""),
                source.get("file_size_bytes", 0),
                preserved_status,
                analysis.get("status", "pending"),
                analysis.get("analyzer_version", ""),
                analysis.get("blender_version", ""),
                analysis.get("settings_hash", ""),
                mesh_count, node_count, vertex_count, face_count,
                bounds_min[0] if len(bounds_min) > 0 else 0,
                bounds_min[1] if len(bounds_min) > 1 else 0,
                bounds_min[2] if len(bounds_min) > 2 else 0,
                bounds_max[0] if len(bounds_max) > 0 else 0,
                bounds_max[1] if len(bounds_max) > 1 else 0,
                bounds_max[2] if len(bounds_max) > 2 else 0,
                dimensions[0] if len(dimensions) > 0 else 0,
                dimensions[1] if len(dimensions) > 1 else 0,
                dimensions[2] if len(dimensions) > 2 else 0,
                material_count, has_transparent, has_texture,
                coord_frame.get("up_axis", ""),
                coord_frame.get("forward_axis", ""),
                thumbnail.get("project_relative_path", ""),
                thumbnail.get("status", "unavailable"),
                classification.get("category", "other"),
                classification.get("subcategory", "unknown"),
                classification.get("role", "none"),
                classification.get("facade_orientation", "unknown"),
                classification.get("confidence", 0.0),
                1 if classification.get("needs_review", True) else 0,
                first_seen, now, manifest_path
            ))


# ============================================================================
# Manifest Sync — JSON ↔ SQLite Synchronization
# ============================================================================

class ManifestSync:
    """Manifest JSON 与 SQLite 索引的同步管理"""

    def __init__(self, manifest_dir: str, db_path: str):
        self.manifest_dir = manifest_dir
        self.db_path = db_path

    def sync_manifest_to_db(self, manifest_path: str) -> Optional[str]:
        """
        读取 manifest JSON，upsert 摘要到 SQLite。

        Returns:
            asset_id，或 None（失败时）
        """
        try:
            record = load_manifest(manifest_path)
            repo = AssetRepository(self.manifest_dir, self.db_path)
            repo._upsert_db_entry(record, manifest_path)
            return record["asset_id"]
        except (json.JSONDecodeError, KeyError, IOError):
            return None

    def sync_all_manifests(self) -> Dict[str, int]:
        """
        同步 manifest_dir 中所有 manifest JSON 到 SQLite。

        Returns:
            {"synced": N, "failed": N}
        """
        synced = 0
        failed = 0

        if not os.path.isdir(self.manifest_dir):
            return {"synced": 0, "failed": 0}

        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            manifest_path = os.path.join(self.manifest_dir, filename)
            result = self.sync_manifest_to_db(manifest_path)
            if result is not None:
                synced += 1
            else:
                failed += 1

        return {"synced": synced, "failed": failed}

    def detect_stale_db_entries(self) -> List[str]:
        """
        查找 DB 条目中 manifest JSON 已被更新（last_analyzed 时间戳不匹配）的条目。

        Returns:
            需要重新同步的 asset_id 列表
        """
        stale = []
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT asset_id, manifest_path FROM assets WHERE status = 'active'"
            ).fetchall()

            for row in rows:
                manifest_path = row["manifest_path"]
                if not os.path.isfile(manifest_path):
                    continue
                try:
                    record = load_manifest(manifest_path)
                    # 如果 manifest 的 asset_id 与 DB 中的不匹配，说明内容已变更
                    if record.get("asset_id") != row["asset_id"]:
                        stale.append(row["asset_id"])
                except (json.JSONDecodeError, IOError):
                    stale.append(row["asset_id"])

        return stale

    def detect_missing_manifests(self) -> List[str]:
        """
        查找 DB 条目中 manifest JSON 文件已不存在的条目。

        Returns:
            manifest 文件已丢失的 asset_id 列表
        """
        missing = []
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT asset_id, manifest_path FROM assets WHERE status = 'active'"
            ).fetchall()

            for row in rows:
                if not os.path.isfile(row["manifest_path"]):
                    missing.append(row["asset_id"])

        return missing

    def mark_deleted_in_db(self, asset_ids: List[str]) -> int:
        """将 DB 条目标记为 deleted（manifest 文件已丢失时）"""
        if not asset_ids:
            return 0
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            for asset_id in asset_ids:
                conn.execute(
                    "UPDATE assets SET status = 'deleted' WHERE asset_id = ?",
                    (asset_id,)
                )
        return len(asset_ids)


# ============================================================================
# Asset Search — Search API
# ============================================================================

class AssetSearch:
    """搜索 API：基于 SQLite 索引搜索资产"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def search(self, **filters) -> List[Dict]:
        """
        搜索资产，支持多条件过滤。

        可用过滤器：
        - category, subcategory: 分类过滤
        - extension: 扩展名过滤
        - library_id: 库 ID 过滤
        - status: 资产状态（active, deleted, superseded）
        - scan_status: 扫描状态
        - needs_review: 是否需要审查（1/0）
        - has_transparent_material: 是否有透明材质（1/0）
        - has_texture: 是否有纹理（1/0）
        - min_mesh_count, max_mesh_count: 网格数量范围
        - min_vertex_count, max_vertex_count: 顶点数量范围

        Returns:
            资产摘要字典列表（来自 SQLite，非完整 manifest）
        """
        conditions = []
        params = []

        filter_map = {
            "category": "category = ?",
            "subcategory": "subcategory = ?",
            "extension": "extension = ?",
            "library_id": "library_id = ?",
            "status": "status = ?",
            "scan_status": "scan_status = ?",
            "needs_review": "needs_review = ?",
            "has_transparent_material": "has_transparent_material = ?",
            "has_texture": "has_texture = ?",
        }

        for key, condition in filter_map.items():
            if key in filters:
                conditions.append(condition)
                params.append(filters[key])

        # 范围过滤器
        if "min_mesh_count" in filters:
            conditions.append("mesh_count >= ?")
            params.append(filters["min_mesh_count"])
        if "max_mesh_count" in filters:
            conditions.append("mesh_count <= ?")
            params.append(filters["max_mesh_count"])
        if "min_vertex_count" in filters:
            conditions.append("vertex_count >= ?")
            params.append(filters["min_vertex_count"])
        if "max_vertex_count" in filters:
            conditions.append("vertex_count <= ?")
            params.append(filters["max_vertex_count"])

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                f"SELECT * FROM assets WHERE {where_clause}", params
            ).fetchall()

        return [dict(row) for row in rows]

    def find_similar_dimensions(
        self, dims: Tuple[float, float, float], tolerance: float = 0.1
    ) -> List[Dict]:
        """
        查找尺寸相似的资产（用于模块化套件匹配）。

        Args:
            dims: (x, y, z) 目标尺寸
            tolerance: 容差比例（0.1 = ±10%）

        Returns:
            尺寸相似的资产摘要列表
        """
        dx, dy, dz = dims
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute("""
                SELECT * FROM assets
                WHERE status = 'active'
                AND dimensions_x BETWEEN ? AND ?
                AND dimensions_y BETWEEN ? AND ?
                AND dimensions_z BETWEEN ? AND ?
            """, (
                dx * (1 - tolerance), dx * (1 + tolerance),
                dy * (1 - tolerance), dy * (1 + tolerance),
                dz * (1 - tolerance), dz * (1 + tolerance),
            )).fetchall()

        return [dict(row) for row in rows]

    def find_by_path(
        self, library_id: str, relative_path: str
    ) -> Optional[Dict]:
        """通过精确路径查找资产"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT * FROM assets WHERE library_id = ? AND relative_path = ? AND status = 'active'",
                (library_id, relative_path)
            ).fetchone()

        return dict(row) if row else None

    def find_by_asset_key(self, asset_key: str) -> List[Dict]:
        """通过 asset_key 查找所有版本"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT * FROM assets WHERE asset_key = ? ORDER BY last_analyzed DESC",
                (asset_key,)
            ).fetchall()

        return [dict(row) for row in rows]


# ============================================================================
# Annotation Store — Human Annotations
# ============================================================================

class AnnotationStore:
    """人工标注存储：SQLite（搜索） + Manifest JSON（持久化，权威源）"""

    def __init__(self, db_path: str, manifest_dir: str):
        self.db_path = db_path
        self.manifest_dir = manifest_dir

    def set_annotation(
        self, asset_id: str, key: str, value: str, user: str = ""
    ) -> None:
        """
        设置或更新人工标注。

        先写 Manifest JSON（权威源），再写 SQLite（搜索索引）。
        如果 Manifest 写入失败，SQLite 不会被更新，保证一致性。
        """
        now = datetime.now(timezone.utc).isoformat()

        # 1. 先写 Manifest JSON（权威源）
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        if os.path.isfile(manifest_path):
            record = load_manifest(manifest_path)
            if "annotations" not in record:
                record["annotations"] = {}
            record["annotations"][key] = {
                "value": value,
                "set_by": user,
                "set_at": now
            }
            save_manifest(record, manifest_path)

        # 2. 再写 SQLite（搜索索引）— Manifest 成功后才写
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute("""
                INSERT OR REPLACE INTO annotations
                    (asset_id, key, value, created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (asset_id, key, value, user, now, now))

    def get_annotations(self, asset_id: str) -> Dict:
        """获取资产的所有人工标注（从 Manifest JSON 权威源）"""
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        if os.path.isfile(manifest_path):
            record = load_manifest(manifest_path)
            return record.get("annotations", {})
        return {}

    def get_annotation(self, asset_id: str, key: str) -> Optional[str]:
        """获取单个标注值"""
        annotations = self.get_annotations(asset_id)
        entry = annotations.get(key)
        if isinstance(entry, dict):
            return entry.get("value")
        return entry

    def delete_annotation(self, asset_id: str, key: str) -> bool:
        """删除指定标注（先从 Manifest JSON 删除，再从 SQLite 删除）"""
        # 1. 先从 Manifest JSON 删除（权威源）
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        deleted_from_manifest = False
        if os.path.isfile(manifest_path):
            record = load_manifest(manifest_path)
            if "annotations" in record and key in record["annotations"]:
                del record["annotations"][key]
                save_manifest(record, manifest_path)
                deleted_from_manifest = True

        # 2. 再从 SQLite 删除（搜索索引）
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "DELETE FROM annotations WHERE asset_id = ? AND key = ?",
                (asset_id, key)
            )

        return deleted_from_manifest


# ============================================================================
# Scan Status Tracker — Scan History
# ============================================================================

class ScanStatusTracker:
    """扫描状态跟踪：记录扫描历史和资产扫描状态"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def start_scan(self) -> int:
        """创建 scan_history 条目，返回 scan_id"""
        now = datetime.now(timezone.utc).isoformat()
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            cursor = conn.execute(
                "INSERT INTO scan_history (started_at) VALUES (?)",
                (now,)
            )
            return cursor.lastrowid

    def update_asset_status(self, asset_id: str, status: str) -> None:
        """更新资产的 scan_status"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "UPDATE assets SET scan_status = ? WHERE asset_id = ?",
                (status, asset_id)
            )

    def complete_scan(self, scan_id: int, stats: Dict) -> None:
        """标记扫描完成，写入统计数据"""
        now = datetime.now(timezone.utc).isoformat()
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute("""
                UPDATE scan_history SET
                    completed_at = ?,
                    total_files = ?,
                    succeeded = ?,
                    failed = ?,
                    reused = ?,
                    skipped = ?,
                    orphaned_cleaned = ?,
                    report_path = ?
                WHERE scan_id = ?
            """, (
                now,
                stats.get("total_files", 0),
                stats.get("succeeded", 0),
                stats.get("failed", 0),
                stats.get("reused", 0),
                stats.get("skipped", 0),
                stats.get("orphaned_cleaned", 0),
                stats.get("report_path", ""),
                scan_id
            ))

    def get_scan_history(self, limit: int = 10) -> List[Dict]:
        """获取最近的扫描历史"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT * FROM scan_history ORDER BY scan_id DESC LIMIT ?",
                (limit,)
            ).fetchall()

        return [dict(row) for row in rows]


# ============================================================================
# Asset Version Manager — Version Chain
# ============================================================================

class AssetVersionManager:
    """资产版本管理：跟踪同一逻辑资产的内容变更历史"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def record_version(
        self,
        asset_id: str,
        asset_key: str,
        sha256: str,
        supersedes: Optional[str] = None,
    ) -> int:
        """
        记录一个新版本。

        如果 asset_id 已存在版本记录，返回已有版本号（幂等）。
        否则创建新版本记录，版本号递增。

        Returns:
            version_number
        """
        now = datetime.now(timezone.utc).isoformat()

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            # 幂等检查：如果 asset_id 已有版本记录，直接返回
            existing = conn.execute(
                "SELECT version_number FROM asset_versions WHERE asset_id = ?",
                (asset_id,)
            ).fetchone()
            if existing is not None:
                return existing["version_number"]

            # 查找当前 asset_key 的最大版本号
            row = conn.execute(
                "SELECT MAX(version_number) as max_ver FROM asset_versions WHERE asset_key = ?",
                (asset_key,)
            ).fetchone()
            next_version = (row["max_ver"] or 0) + 1

            conn.execute("""
                INSERT OR REPLACE INTO asset_versions
                    (asset_id, asset_key, sha256, version_number, first_seen, supersedes)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (asset_id, asset_key, sha256, next_version, now, supersedes))

            # 如果有前驱版本，将前驱标记为 superseded
            if supersedes:
                conn.execute(
                    "UPDATE assets SET status = 'superseded' WHERE asset_id = ?",
                    (supersedes,)
                )

        return next_version

    def get_version_chain(self, asset_key: str) -> List[Dict]:
        """获取 asset_key 的完整版本链"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT * FROM asset_versions WHERE asset_key = ? ORDER BY version_number",
                (asset_key,)
            ).fetchall()

        return [dict(row) for row in rows]

    def get_current_version(self, asset_key: str) -> Optional[Dict]:
        """获取 asset_key 的当前版本（status=active 的那条）"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT * FROM assets WHERE asset_key = ? AND status = 'active' ORDER BY last_analyzed DESC LIMIT 1",
                (asset_key,)
            ).fetchone()

        return dict(row) if row else None

    def get_superseded_versions(self, asset_key: str) -> List[Dict]:
        """获取已被取代的旧版本列表"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            rows = conn.execute(
                "SELECT * FROM assets WHERE asset_key = ? AND status = 'superseded' ORDER BY last_analyzed DESC",
                (asset_key,)
            ).fetchall()

        return [dict(row) for row in rows]


# ============================================================================
# Manifest Repository — Unified Entry Point
# ============================================================================

class ManifestRepository:
    """
    Manifest Repository 统一入口。

    整合所有子模块，提供单一 API 接口。

    用法：
        repo = ManifestRepository(manifest_dir, db_path)
        repo.init()  # 初始化数据库
        repo.crud.create(manifest_record)
        results = repo.search.search(category="prop")
    """

    def __init__(self, manifest_dir: str, db_path: str):
        self.manifest_dir = manifest_dir
        self.db_path = db_path

        # 子模块
        self.crud = AssetRepository(manifest_dir, db_path)
        self.sync = ManifestSync(manifest_dir, db_path)
        self.search = AssetSearch(db_path)
        self.annotations = AnnotationStore(db_path, manifest_dir)
        self.scan_status = ScanStatusTracker(db_path)
        self.versions = AssetVersionManager(db_path)
        self.migration = DatabaseMigration(db_path)

    def init(self) -> int:
        """初始化数据库（创建表和索引），返回 schema 版本"""
        os.makedirs(self.manifest_dir, exist_ok=True)
        return self.migration.migrate()

    def get_stats(self) -> Dict:
        """获取数据库统计信息"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            total = conn.execute("SELECT COUNT(*) as c FROM assets").fetchone()["c"]
            active = conn.execute("SELECT COUNT(*) as c FROM assets WHERE status = 'active'").fetchone()["c"]
            deleted = conn.execute("SELECT COUNT(*) as c FROM assets WHERE status = 'deleted'").fetchone()["c"]
            superseded = conn.execute("SELECT COUNT(*) as c FROM assets WHERE status = 'superseded'").fetchone()["c"]
            annotations = conn.execute("SELECT COUNT(*) as c FROM annotations").fetchone()["c"]
            versions = conn.execute("SELECT COUNT(*) as c FROM asset_versions").fetchone()["c"]
            scans = conn.execute("SELECT COUNT(*) as c FROM scan_history").fetchone()["c"]

        return {
            "total_assets": total,
            "active": active,
            "deleted": deleted,
            "superseded": superseded,
            "annotations": annotations,
            "version_records": versions,
            "scan_runs": scans,
        }

    def reconcile(self) -> Dict[str, int]:
        """
        从 Manifest JSON 文件重建 SQLite 索引，保证一致性。

        Manifest JSON 是权威源。此方法：
        1. 扫描 manifest_dir 中所有 JSON 文件
        2. 将每个 manifest 的摘要 upsert 到 SQLite
        3. 将 manifest 中的 annotations 同步到 SQLite annotations 表
        4. 检测 DB 中有但 manifest 文件不存在的条目，标记为 deleted
        5. 清理 SQLite annotations 表中指向不存在 asset_id 的条目

        Returns:
            {"synced": N, "annotations_restored": N, "stale_marked": N,
             "orphan_annotations_cleaned": N}
        """
        synced = 0
        annotations_restored = 0
        stale_marked = 0
        orphan_annotations_cleaned = 0

        if not os.path.isdir(self.manifest_dir):
            return {
                "synced": 0, "annotations_restored": 0,
                "stale_marked": 0, "orphan_annotations_cleaned": 0
            }

        # 1. 同步所有 manifest 到 SQLite
        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            manifest_path = os.path.join(self.manifest_dir, filename)
            try:
                record = load_manifest(manifest_path)
                self.crud._upsert_db_entry(record, manifest_path)
                synced += 1

                # 2. 从 manifest annotations 恢复 SQLite annotations
                annotations = record.get("annotations", {})
                asset_id = record["asset_id"]
                for ann_key, ann_val in annotations.items():
                    if isinstance(ann_val, dict):
                        value = ann_val.get("value", "")
                        user = ann_val.get("set_by", "")
                        set_at = ann_val.get("set_at", "")
                    else:
                        value = str(ann_val)
                        user = ""
                        set_at = ""

                    conn_manager = DatabaseConnection(self.db_path)
                    with conn_manager as conn:
                        conn.execute("""
                            INSERT OR REPLACE INTO annotations
                                (asset_id, key, value, created_by, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (asset_id, ann_key, value, user, set_at, set_at))
                    annotations_restored += 1

            except (json.JSONDecodeError, KeyError, IOError):
                pass

        # 3. 检测 DB 中有但 manifest 不存在的条目
        missing = self.sync.detect_missing_manifests()
        if missing:
            self.sync.mark_deleted_in_db(missing)
            stale_marked = len(missing)

        # 4. 清理指向不存在 asset_id 的 annotations
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            orphan_rows = conn.execute("""
                SELECT a.asset_id FROM annotations a
                LEFT JOIN assets s ON a.asset_id = s.asset_id
                WHERE s.asset_id IS NULL
            """).fetchall()
            for row in orphan_rows:
                conn.execute(
                    "DELETE FROM annotations WHERE asset_id = ?",
                    (row["asset_id"],)
                )
            orphan_annotations_cleaned = len(orphan_rows)

        return {
            "synced": synced,
            "annotations_restored": annotations_restored,
            "stale_marked": stale_marked,
            "orphan_annotations_cleaned": orphan_annotations_cleaned,
        }
