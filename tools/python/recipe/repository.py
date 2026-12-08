"""
Phase 5 — Recipe Repository

Recipe 的持久化管理：JSON 文件作为权威数据源，SQLite 用于索引和查询。
不破坏现有 ManifestRepository。
"""

import os
import json
import sqlite3
import hashlib
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from recipe.models import Recipe, RecipeModule, Placement, ConnectorConstraint
from recipe.exceptions import RecipeNotFoundError, RecipeDuplicateError, RecipeValidationError
from recipe.schema import validate_recipe_data


class RecipeRepository:
    """
    Recipe 持久化管理。

    - JSON 文件（recipe_dir/recipe_id.json）作为权威数据源
    - SQLite（db_path）用于索引和查询
    - 支持创建、读取、更新、删除
    - 支持版本信息
    """

    DB_SCHEMA_VERSION = 1

    def __init__(self, recipe_dir: str, db_path: str):
        self.recipe_dir = recipe_dir
        self.db_path = db_path
        os.makedirs(recipe_dir, exist_ok=True)

    def init(self) -> int:
        """初始化 SQLite 数据库，返回 schema 版本"""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS recipes (
                    recipe_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    category TEXT DEFAULT '',
                    version TEXT DEFAULT '1.0.0',
                    module_count INTEGER DEFAULT 0,
                    root_module_id TEXT DEFAULT '',
                    coordinate_frame TEXT DEFAULT 'godot_y_up_meters',
                    json_path TEXT NOT NULL,
                    sha256 TEXT DEFAULT '',
                    created_at TEXT DEFAULT '',
                    updated_at TEXT DEFAULT '',
                    status TEXT DEFAULT 'active'
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_recipe_category
                ON recipes(category)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_recipe_status
                ON recipes(status)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS recipe_modules (
                    recipe_id TEXT NOT NULL,
                    module_id TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    role TEXT DEFAULT '',
                    placement_mode TEXT DEFAULT '',
                    PRIMARY KEY (recipe_id, module_id),
                    FOREIGN KEY (recipe_id) REFERENCES recipes(recipe_id)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_recipe_modules_asset
                ON recipe_modules(asset_id)
            """)
            conn.commit()
        finally:
            conn.close()
        return self.DB_SCHEMA_VERSION

    def create(self, recipe_data: Dict[str, Any]) -> str:
        """
        创建新 Recipe。

        Args:
            recipe_data: Recipe 数据字典（符合 recipe_v1.json Schema）

        Returns:
            recipe_id

        Raises:
            RecipeValidationError: 数据验证失败
            RecipeDuplicateError: recipe_id 已存在
        """
        validate_recipe_data(recipe_data)
        recipe_id = recipe_data["recipe_id"]

        # 检查重复
        if self._json_exists(recipe_id):
            raise RecipeDuplicateError(recipe_id)

        # 保存 JSON
        json_path = self._get_json_path(recipe_id)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(recipe_data, f, indent=2, ensure_ascii=False)

        # 更新 SQLite 索引
        sha256 = self._compute_sha256(json_path)
        now = datetime.now(timezone.utc).isoformat()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("""
                INSERT INTO recipes
                    (recipe_id, display_name, description, category, version,
                     module_count, root_module_id, coordinate_frame,
                     json_path, sha256, created_at, updated_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
            """, (
                recipe_id,
                recipe_data.get("display_name", ""),
                recipe_data.get("description", ""),
                recipe_data.get("category", ""),
                recipe_data.get("version", "1.0.0"),
                len(recipe_data.get("modules", [])),
                recipe_data.get("root_module_id", ""),
                recipe_data.get("coordinate_frame", "godot_y_up_meters"),
                json_path,
                sha256,
                now,
                now,
            ))
            # 索引模块
            for mod in recipe_data.get("modules", []):
                conn.execute("""
                    INSERT INTO recipe_modules
                        (recipe_id, module_id, asset_id, role, placement_mode)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    recipe_id,
                    mod.get("module_id", ""),
                    mod.get("asset_id", ""),
                    mod.get("role", ""),
                    mod.get("placement", {}).get("mode", ""),
                ))
            conn.commit()
        finally:
            conn.close()

        return recipe_id

    def read(self, recipe_id: str) -> Optional[Dict[str, Any]]:
        """
        读取 Recipe 数据。

        Args:
            recipe_id: Recipe ID

        Returns:
            Recipe 数据字典，不存在则返回 None
        """
        json_path = self._get_json_path(recipe_id)
        if not os.path.exists(json_path):
            return None
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def read_recipe(self, recipe_id: str) -> Optional[Recipe]:
        """读取并解析为 Recipe 对象"""
        data = self.read(recipe_id)
        if data is None:
            return None
        return Recipe.from_dict(data)

    def update(self, recipe_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        更新 Recipe。

        Args:
            recipe_id: 要更新的 Recipe ID
            updates: 要更新的字段（深度合并）

        Returns:
            更新后的 Recipe 数据字典

        Raises:
            RecipeNotFoundError: Recipe 不存在
            RecipeValidationError: 数据验证失败
        """
        current = self.read(recipe_id)
        if current is None:
            raise RecipeNotFoundError(recipe_id)

        # 深度合并更新
        merged = _deep_merge(current, updates)

        # 验证合并后的数据
        validate_recipe_data(merged)

        # 保存 JSON
        json_path = self._get_json_path(recipe_id)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, ensure_ascii=False)

        # 更新 SQLite 索引
        sha256 = self._compute_sha256(json_path)
        now = datetime.now(timezone.utc).isoformat()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("""
                UPDATE recipes SET
                    display_name = ?, description = ?, category = ?, version = ?,
                    module_count = ?, root_module_id = ?, coordinate_frame = ?,
                    sha256 = ?, updated_at = ?
                WHERE recipe_id = ?
            """, (
                merged.get("display_name", ""),
                merged.get("description", ""),
                merged.get("category", ""),
                merged.get("version", "1.0.0"),
                len(merged.get("modules", [])),
                merged.get("root_module_id", ""),
                merged.get("coordinate_frame", "godot_y_up_meters"),
                sha256,
                now,
                recipe_id,
            ))
            # 重建模块索引
            conn.execute("DELETE FROM recipe_modules WHERE recipe_id = ?", (recipe_id,))
            for mod in merged.get("modules", []):
                conn.execute("""
                    INSERT INTO recipe_modules
                        (recipe_id, module_id, asset_id, role, placement_mode)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    recipe_id,
                    mod.get("module_id", ""),
                    mod.get("asset_id", ""),
                    mod.get("role", ""),
                    mod.get("placement", {}).get("mode", ""),
                ))
            conn.commit()
        finally:
            conn.close()

        return merged

    def delete(self, recipe_id: str, hard_delete: bool = False) -> bool:
        """
        删除 Recipe。

        Args:
            recipe_id: 要删除的 Recipe ID
            hard_delete: True=物理删除 JSON 文件，False=软删除（标记 status=deleted）

        Returns:
            是否成功删除
        """
        json_path = self._get_json_path(recipe_id)
        if not os.path.exists(json_path):
            return False

        if hard_delete:
            os.remove(json_path)
        else:
            # 软删除：在 JSON 中标记
            data = self.read(recipe_id)
            if data is not None:
                data.setdefault("metadata", {})["deleted"] = True
                data["metadata"]["deleted_at"] = datetime.now(timezone.utc).isoformat()
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)

        conn = sqlite3.connect(self.db_path)
        try:
            if hard_delete:
                conn.execute("DELETE FROM recipes WHERE recipe_id = ?", (recipe_id,))
                conn.execute("DELETE FROM recipe_modules WHERE recipe_id = ?", (recipe_id,))
            else:
                conn.execute("UPDATE recipes SET status = 'deleted' WHERE recipe_id = ?", (recipe_id,))
            conn.commit()
        finally:
            conn.close()

        return True

    def list_recipes(self, category: str = "", include_deleted: bool = False) -> List[Dict[str, Any]]:
        """
        列出所有 Recipe 的摘要信息。

        Args:
            category: 按分类过滤（空字符串=所有）
            include_deleted: 是否包含已删除的

        Returns:
            Recipe 摘要列表
        """
        conn = sqlite3.connect(self.db_path)
        try:
            query = "SELECT recipe_id, display_name, description, category, version, module_count, status FROM recipes"
            conditions = []
            params = []
            if category:
                conditions.append("category = ?")
                params.append(category)
            if not include_deleted:
                conditions.append("status = 'active'")
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY display_name"
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
        finally:
            conn.close()

        return [
            {
                "recipe_id": r[0],
                "display_name": r[1],
                "description": r[2],
                "category": r[3],
                "version": r[4],
                "module_count": r[5],
                "status": r[6],
            }
            for r in rows
        ]

    def find_by_asset(self, asset_id: str) -> List[Dict[str, Any]]:
        """查找使用了指定资产的所有 Recipe"""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute("""
                SELECT DISTINCT r.recipe_id, r.display_name, r.category, r.version
                FROM recipes r
                JOIN recipe_modules m ON r.recipe_id = m.recipe_id
                WHERE m.asset_id = ? AND r.status = 'active'
                ORDER BY r.display_name
            """, (asset_id,))
            rows = cursor.fetchall()
        finally:
            conn.close()

        return [
            {
                "recipe_id": r[0],
                "display_name": r[1],
                "category": r[2],
                "version": r[3],
            }
            for r in rows
        ]

    def reconcile(self) -> Dict[str, int]:
        """从 JSON 文件重建 SQLite 索引"""
        json_files = [
            f for f in os.listdir(self.recipe_dir)
            if f.endswith(".json") and not f.startswith(".")
        ]
        added = 0
        updated = 0
        skipped = 0

        conn = sqlite3.connect(self.db_path)
        try:
            for fname in json_files:
                json_path = os.path.join(self.recipe_dir, fname)
                try:
                    with open(json_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except (json.JSONDecodeError, OSError):
                    skipped += 1
                    continue

                recipe_id = data.get("recipe_id", "")
                if not recipe_id:
                    skipped += 1
                    continue

                sha256 = self._compute_sha256(json_path)
                now = datetime.now(timezone.utc).isoformat()

                # 检查是否已存在
                cursor = conn.execute(
                    "SELECT sha256 FROM recipes WHERE recipe_id = ?", (recipe_id,)
                )
                existing = cursor.fetchone()

                if existing is None:
                    conn.execute("""
                        INSERT INTO recipes
                            (recipe_id, display_name, description, category, version,
                             module_count, root_module_id, coordinate_frame,
                             json_path, sha256, created_at, updated_at, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
                    """, (
                        recipe_id,
                        data.get("display_name", ""),
                        data.get("description", ""),
                        data.get("category", ""),
                        data.get("version", "1.0.0"),
                        len(data.get("modules", [])),
                        data.get("root_module_id", ""),
                        data.get("coordinate_frame", "godot_y_up_meters"),
                        json_path,
                        sha256,
                        now,
                        now,
                    ))
                    added += 1
                else:
                    conn.execute("""
                        UPDATE recipes SET
                            display_name = ?, description = ?, category = ?, version = ?,
                            module_count = ?, root_module_id = ?, coordinate_frame = ?,
                            sha256 = ?, updated_at = ?
                        WHERE recipe_id = ?
                    """, (
                        data.get("display_name", ""),
                        data.get("description", ""),
                        data.get("category", ""),
                        data.get("version", "1.0.0"),
                        len(data.get("modules", [])),
                        data.get("root_module_id", ""),
                        data.get("coordinate_frame", "godot_y_up_meters"),
                        sha256,
                        now,
                        recipe_id,
                    ))
                    updated += 1

                # 重建模块索引
                conn.execute("DELETE FROM recipe_modules WHERE recipe_id = ?", (recipe_id,))
                for mod in data.get("modules", []):
                    conn.execute("""
                        INSERT INTO recipe_modules
                            (recipe_id, module_id, asset_id, role, placement_mode)
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        recipe_id,
                        mod.get("module_id", ""),
                        mod.get("asset_id", ""),
                        mod.get("role", ""),
                        mod.get("placement", {}).get("mode", ""),
                    ))

            conn.commit()
        finally:
            conn.close()

        return {"added": added, "updated": updated, "skipped": skipped}

    # ========================================================================
    # 内部方法
    # ========================================================================

    def _get_json_path(self, recipe_id: str) -> str:
        return os.path.join(self.recipe_dir, f"{recipe_id}.json")

    def _json_exists(self, recipe_id: str) -> bool:
        return os.path.exists(self._get_json_path(recipe_id))

    @staticmethod
    def _compute_sha256(file_path: str) -> str:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()


def _deep_merge(base: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    """深度合并两个字典"""
    result = dict(base)
    for key, value in updates.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
