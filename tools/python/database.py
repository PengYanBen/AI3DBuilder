"""
Phase 2A — SQLite Database Management

管理 SQLite 索引数据库，包含 4 张表：
- assets: 资产搜索索引（Manifest JSON 的摘要）
- asset_versions: 资产版本历史（asset_key → asset_id 链）
- annotations: 人工标注（搜索用，Manifest JSON 为权威源）
- scan_history: 扫描历史记录

关键原则：Manifest JSON 是权威详细记录，SQLite 是可搜索索引。
不是所有 Manifest 字段都复制到 SQLite。
"""

import hashlib
import os
import sqlite3
from typing import Dict, List, Optional, Tuple


# ============================================================================
# Schema Version
# ============================================================================

DB_SCHEMA_VERSION = 4


# ============================================================================
# SQL Definitions
# ============================================================================

INITIAL_SCHEMA_SQL = """
-- _meta table: stores schema version
CREATE TABLE IF NOT EXISTS _meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- assets: searchable index of manifest summaries
CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    asset_key TEXT NOT NULL,
    library_id TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    extension TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    file_size_bytes INTEGER,
    status TEXT DEFAULT 'active',
    scan_status TEXT DEFAULT 'pending',
    analyzer_version TEXT,
    blender_version TEXT,
    settings_hash TEXT,

    -- Geometry summary
    mesh_count INTEGER,
    node_count INTEGER,
    vertex_count INTEGER,
    face_count INTEGER,
    bounds_min_x REAL, bounds_min_y REAL, bounds_min_z REAL,
    bounds_max_x REAL, bounds_max_y REAL, bounds_max_z REAL,
    dimensions_x REAL, dimensions_y REAL, dimensions_z REAL,

    -- Material summary
    material_count INTEGER,
    has_transparent_material INTEGER DEFAULT 0,
    has_texture INTEGER DEFAULT 0,

    -- Coordinate frame
    source_up_axis TEXT,
    source_forward_axis TEXT,

    -- Thumbnail
    thumbnail_path TEXT,
    thumbnail_status TEXT,

    -- Classification (v2: aligned with Taxonomy v1.0)
    category TEXT DEFAULT 'other',
    subcategory TEXT DEFAULT 'unknown',
    confidence REAL DEFAULT 0.0,
    needs_review INTEGER DEFAULT 1,

    -- Timestamps
    first_seen TEXT,
    last_analyzed TEXT,
    manifest_path TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_asset_key ON assets(asset_key);
CREATE INDEX IF NOT EXISTS idx_library_path ON assets(library_id, relative_path);
CREATE INDEX IF NOT EXISTS idx_category ON assets(category, subcategory);
CREATE INDEX IF NOT EXISTS idx_status ON assets(status);
CREATE INDEX IF NOT EXISTS idx_dimensions ON assets(dimensions_x, dimensions_y, dimensions_z);

-- asset_versions: track content version history per logical asset
CREATE TABLE IF NOT EXISTS asset_versions (
    asset_id TEXT PRIMARY KEY,
    asset_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    first_seen TEXT NOT NULL,
    supersedes TEXT
);

CREATE INDEX IF NOT EXISTS idx_versions_key ON asset_versions(asset_key);

-- annotations: human annotations for search
CREATE TABLE IF NOT EXISTS annotations (
    asset_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT,
    created_by TEXT,
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (asset_id, key),
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);

-- scan_history: track scan runs
CREATE TABLE IF NOT EXISTS scan_history (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    total_files INTEGER,
    succeeded INTEGER,
    failed INTEGER,
    reused INTEGER,
    skipped INTEGER,
    orphaned_cleaned INTEGER,
    report_path TEXT
);
"""


# ============================================================================
# Database Connection Manager
# ============================================================================

class DatabaseConnection:
    """SQLite 连接管理器，支持上下文管理器协议"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def connect(self) -> sqlite3.Connection:
        """打开数据库连接"""
        if self._conn is None:
            os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
        return self._conn

    def close(self) -> None:
        """关闭数据库连接"""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> sqlite3.Connection:
        return self.connect()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self.close()


# ============================================================================
# Database Migration
# ============================================================================

class DatabaseMigration:
    """数据库迁移管理"""

    MIGRATIONS: List[Tuple[int, str, str]] = [
        (1, "initial schema", INITIAL_SCHEMA_SQL),
        (2, "add unique constraint on asset_versions", """
            -- Create a new asset_versions table with UNIQUE(asset_key, version_number)
            CREATE TABLE IF NOT EXISTS asset_versions_v2 (
                asset_id TEXT PRIMARY KEY,
                asset_key TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                first_seen TEXT NOT NULL,
                supersedes TEXT,
                UNIQUE(asset_key, version_number)
            );
            -- Copy data from old table
            INSERT OR IGNORE INTO asset_versions_v2
                SELECT * FROM asset_versions;
            -- Replace old table
            DROP TABLE IF EXISTS asset_versions;
            ALTER TABLE asset_versions_v2 RENAME TO asset_versions;
            CREATE INDEX IF NOT EXISTS idx_versions_key ON asset_versions(asset_key);
        """),
        (3, "add classification history tables", """
            -- classification_candidates: search index for classification candidates
            CREATE TABLE IF NOT EXISTS classification_candidates (
                candidate_id TEXT PRIMARY KEY,
                asset_key TEXT NOT NULL,
                asset_id TEXT,
                source TEXT NOT NULL,
                category TEXT,
                subcategory TEXT,
                role TEXT,
                confidence REAL DEFAULT 0.0,
                needs_review INTEGER DEFAULT 1,
                created_at TEXT,
                classifier_name TEXT,
                classifier_version TEXT,
                taxonomy_version TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_cand_asset_key
                ON classification_candidates(asset_key);
            CREATE INDEX IF NOT EXISTS idx_cand_source
                ON classification_candidates(source);
            CREATE INDEX IF NOT EXISTS idx_cand_category
                ON classification_candidates(category, subcategory);

            -- classification_decisions: search index for classification decisions
            CREATE TABLE IF NOT EXISTS classification_decisions (
                decision_id TEXT PRIMARY KEY,
                asset_key TEXT NOT NULL,
                candidate_id TEXT,
                decision_type TEXT NOT NULL,
                actor_type TEXT,
                reason TEXT,
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_dec_asset_key
                ON classification_decisions(asset_key);
            CREATE INDEX IF NOT EXISTS idx_dec_type
                ON classification_decisions(decision_type);

            -- classification_events: search index for classification events
            CREATE TABLE IF NOT EXISTS classification_events (
                event_id TEXT PRIMARY KEY,
                asset_key TEXT NOT NULL,
                asset_id TEXT,
                event_type TEXT NOT NULL,
                source TEXT NOT NULL,
                candidate_id TEXT,
                decision_id TEXT,
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_evt_asset_key
                ON classification_events(asset_key);
            CREATE INDEX IF NOT EXISTS idx_evt_type
                ON classification_events(event_type);
        """),
        (4, "add v2 classification fields to assets", """
            -- Add role and facade_orientation columns to assets table
            ALTER TABLE assets ADD COLUMN role TEXT DEFAULT 'none';
            ALTER TABLE assets ADD COLUMN facade_orientation TEXT DEFAULT 'unknown';

            -- Update legacy 'unknown' category to 'other' (Taxonomy v1.0)
            UPDATE assets SET category = 'other' WHERE category = 'unknown';
        """),
    ]

    def __init__(self, db_path: str):
        self.db_path = db_path

    def migrate(self) -> int:
        """应用待执行的迁移，返回应用后的版本号"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            current_version = self._get_version(conn)

            for version, description, sql in self.MIGRATIONS:
                if version > current_version:
                    conn.executescript(sql)
                    conn.execute(
                        "INSERT OR REPLACE INTO _meta (key, value) VALUES (?, ?)",
                        ("schema_version", str(version))
                    )
                    conn.commit()

            return self._get_version(conn)

    def get_version(self) -> int:
        """获取当前 schema 版本"""
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            return self._get_version(conn)

    def _get_version(self, conn: sqlite3.Connection) -> int:
        """内部方法：从 _meta 表读取版本号"""
        try:
            row = conn.execute(
                "SELECT value FROM _meta WHERE key = ?", ("schema_version",)
            ).fetchone()
            return int(row["value"]) if row else 0
        except sqlite3.OperationalError:
            return 0


# ============================================================================
# Asset Key Generation
# ============================================================================

def generate_asset_key(library_id: str, relative_path: str) -> str:
    """
    生成 asset_key — 逻辑身份标识。

    asset_key 基于 library_id + relative_path，不包含内容哈希。
    当文件在同一路径被替换时，asset_key 保持不变，
    但 asset_id 会因 sha256 变化而改变。

    与 generate_asset_id 的区别：
    - asset_key = hash(library_id + relative_path) — 稳定的逻辑身份
    - asset_id = hash(library_id + relative_path + sha256[:16]) — 内容版本身份
    """
    raw = f"{library_id}:{relative_path}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"key_{h}"


# ============================================================================
# Database Helper Functions
# ============================================================================

def init_database(db_path: str) -> int:
    """初始化数据库，创建所有表和索引，返回 schema 版本"""
    migration = DatabaseMigration(db_path)
    return migration.migrate()


def get_db_connection(db_path: str) -> DatabaseConnection:
    """获取数据库连接管理器"""
    return DatabaseConnection(db_path)
