"""
Phase 3 — Classification Taxonomy

分类体系的加载、验证和查询。
分类体系定义在 schemas/classification_taxonomy_v1_data.json 中，
此模块提供编程接口访问分类体系。

核心原则：
- 分类体系是可版本化的（taxonomy_version）
- 不允许使用未定义的 category
- 'unknown' 始终是合法的 category 和 subcategory
- Category、Role、Tags 必须区分
- facade_orientation 只允许 unknown/north/south/east/west
"""

import json
import os
from typing import Dict, List, Optional, Set, Tuple


TAXONOMY_VERSION = "1.0"


class TaxonomyError(Exception):
    """分类体系相关错误"""
    pass


class ClassificationTaxonomy:
    """
    分类体系加载器和验证器。

    用法：
        taxonomy = ClassificationTaxonomy("schemas/classification_taxonomy_v1_data.json")
        taxonomy.load()
        taxonomy.validate_category("architecture")  # True
        taxonomy.validate_category("spaceship")     # False
        taxonomy.get_subcategories("architecture")  # ["wall", "floor", ...]
    """

    def __init__(self, taxonomy_path: str):
        self.taxonomy_path = taxonomy_path
        self._data: Optional[Dict] = None
        self._categories: Dict[str, Dict] = {}
        self._subcategories: Dict[str, Set[str]] = {}
        self._roles: Dict[str, Dict] = {}
        self._facade_orientations: Set[str] = set()

    def load(self) -> None:
        """加载分类体系 JSON 文件"""
        if not os.path.isfile(self.taxonomy_path):
            raise TaxonomyError(f"Taxonomy file not found: {self.taxonomy_path}")

        with open(self.taxonomy_path, "r", encoding="utf-8") as f:
            self._data = json.load(f)

        version = self._data.get("taxonomy_version", "")
        if version != TAXONOMY_VERSION:
            raise TaxonomyError(
                f"Taxonomy version mismatch: expected {TAXONOMY_VERSION}, "
                f"got {version}"
            )

        # 构建快速查找索引
        self._categories = {}
        self._subcategories = {}
        for cat_def in self._data.get("categories", []):
            cat_name = cat_def["name"]
            self._categories[cat_name] = cat_def
            subcats = set()
            for sub_def in cat_def.get("subcategories", []):
                subcats.add(sub_def["name"])
            # 'unknown' subcategory only valid for 'other' category
            if cat_name == "other":
                subcats.add("unknown")
            self._subcategories[cat_name] = subcats

        self._roles = {}
        for role_def in self._data.get("roles", []):
            self._roles[role_def["name"]] = role_def

        self._facade_orientations = set(
            self._data.get("facade_orientations", [])
        )

    def is_loaded(self) -> bool:
        """是否已加载"""
        return self._data is not None

    def get_version(self) -> str:
        """获取分类体系版本"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return self._data["taxonomy_version"]

    def get_categories(self) -> List[str]:
        """获取所有合法 category 名称列表"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return list(self._categories.keys())

    def get_category_definition(self, category: str) -> Optional[Dict]:
        """获取 category 的完整定义"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return self._categories.get(category)

    def get_subcategories(self, category: str) -> List[str]:
        """获取指定 category 的所有合法 subcategory"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        subs = self._subcategories.get(category, set())
        return sorted(list(subs))

    def get_roles(self) -> List[str]:
        """获取所有合法 role 名称列表"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return list(self._roles.keys())

    def get_role_definition(self, role: str) -> Optional[Dict]:
        """获取 role 的完整定义"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return self._roles.get(role)

    def get_roles_for_category(self, category: str) -> List[str]:
        """获取适用于指定 category 的 role 列表"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        result = []
        for role_name, role_def in self._roles.items():
            applicable = role_def.get("applicable_categories", [])
            if not applicable or category in applicable:
                result.append(role_name)
        return sorted(result)

    def get_facade_orientations(self) -> List[str]:
        """获取所有合法 facade_orientation 值"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return sorted(list(self._facade_orientations))

    def validate_category(self, category: str) -> bool:
        """验证 category 是否合法"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return category in self._categories

    def validate_subcategory(self, category: str, subcategory: str) -> bool:
        """验证 subcategory 在指定 category 下是否合法"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        if category not in self._subcategories:
            return False
        return subcategory in self._subcategories[category]

    def validate_role(self, role: str) -> bool:
        """验证 role 是否合法"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return role in self._roles

    def validate_role_for_category(self, role: str, category: str) -> bool:
        """验证 role 是否适用于指定 category"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        if role not in self._roles:
            return False
        applicable = self._roles[role].get("applicable_categories", [])
        return not applicable or category in applicable

    def validate_facade_orientation(self, orientation: str) -> bool:
        """验证 facade_orientation 是否合法"""
        if self._data is None:
            raise TaxonomyError("Taxonomy not loaded")
        return orientation in self._facade_orientations

    def validate_classification(
        self,
        category: str,
        subcategory: str,
        role: str = "",
        facade_orientation: str = "unknown",
        tags: Optional[List[str]] = None,
    ) -> Tuple[bool, List[str]]:
        """
        全面验证分类结果。

        Returns:
            (是否全部合法, 错误消息列表)
        """
        errors = []

        if not self.validate_category(category):
            errors.append(f"Invalid category: '{category}'. Valid: {self.get_categories()}")

        if not self.validate_subcategory(category, subcategory):
            valid_subs = self.get_subcategories(category) if self.validate_category(category) else []
            errors.append(
                f"Invalid subcategory: '{subcategory}' for category '{category}'. "
                f"Valid: {valid_subs}"
            )

        if role and not self.validate_role(role):
            errors.append(f"Invalid role: '{role}'. Valid: {self.get_roles()}")

        if role and self.validate_role(role) and not self.validate_role_for_category(role, category):
            errors.append(
                f"Role '{role}' is not applicable to category '{category}'. "
                f"Applicable roles: {self.get_roles_for_category(category)}"
            )

        if not self.validate_facade_orientation(facade_orientation):
            errors.append(
                f"Invalid facade_orientation: '{facade_orientation}'. "
                f"Valid: {self.get_facade_orientations()}"
            )

        if tags is not None:
            if not isinstance(tags, list):
                errors.append("Tags must be a list of strings")
            else:
                for tag in tags:
                    if not isinstance(tag, str) or len(tag) > 64:
                        errors.append(f"Invalid tag: '{tag}'. Tags must be strings, max 64 chars.")

        return (len(errors) == 0, errors)

    def get_default_classification(self) -> Dict:
        """返回默认未分类结果"""
        return {
            "category": "other",
            "subcategory": "unknown",
            "role": "none",
            "tags": [],
            "facade_orientation": "unknown",
            "confidence": 0.0,
            "provenance": "unknown",
            "evidence": [],
            "needs_review": True,
        }