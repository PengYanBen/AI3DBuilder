"""
Phase 3 — Legacy Classification Migration

将旧版 Manifest JSON 中的 classification 值迁移到 taxonomy v1.0，
并升级 Manifest Schema 从 v1.0 到 v2.0。

核心原则：
- 支持 dry-run（不修改任何文件）
- 支持重复执行（幂等，不产生重复修改）
- 不覆盖已有 human_override
- 迁移前自动备份
- 保留 original_category 和 original_subcategory
- 记录 migration_version 和 migration_status
- 支持 rollback（从备份恢复）
- 生成迁移报告

v1→v2 Schema 升级内容：
- schema_version: "1.0" → "2.0"
- category enum: 旧值 → Taxonomy v1.0 值
- 新增字段: role, facade_orientation, tags, evidence, classifier_name, classifier_version, matched_rules, conflicts
- 废弃字段: facade_forward_local, assembly_roles（移除）
"""

import json
import os
import shutil
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple


MIGRATION_VERSION = "2.0"

# v2 Schema 新增的 classification 字段及其默认值
V2_NEW_FIELDS = {
    "role": "none",
    "facade_orientation": "unknown",
    "tags": [],
    "evidence": [],
    "classifier_name": "",
    "classifier_version": "",
    "matched_rules": [],
    "conflicts": [],
}

# v1 Schema 中已废弃的字段（v2 中不存在）
V1_DEPRECATED_FIELDS = [
    "facade_forward_local",
    "assembly_roles",
]


class MigrationResult:
    """单个 Manifest 的迁移结果"""

    def __init__(self, asset_id: str, manifest_path: str):
        self.asset_id = asset_id
        self.manifest_path = manifest_path
        self.old_category: str = ""
        self.old_subcategory: str = ""
        self.old_provenance: str = ""
        self.new_category: str = ""
        self.new_subcategory: str = ""
        self.new_provenance: str = ""
        self.strategy: str = ""  # automatic, manual_review, skipped, no_change
        self.migration_status: str = ""  # migrated, needs_review, skipped, no_change
        self.reason: str = ""
        self.has_human_override: bool = False

    def to_dict(self) -> Dict:
        return {
            "asset_id": self.asset_id,
            "manifest_path": self.manifest_path,
            "old_category": self.old_category,
            "old_subcategory": self.old_subcategory,
            "old_provenance": self.old_provenance,
            "new_category": self.new_category,
            "new_subcategory": self.new_subcategory,
            "new_provenance": self.new_provenance,
            "strategy": self.strategy,
            "migration_status": self.migration_status,
            "reason": self.reason,
            "has_human_override": self.has_human_override,
        }


class ClassificationMigrator:
    """
    旧分类值迁移器。

    用法：
        migrator = ClassificationMigrator(
            manifest_dir="data/manifests",
            migration_data_path="schemas/classification_migration_v1_data.json",
            taxonomy_path="schemas/classification_taxonomy_v1_data.json"
        )
        results = migrator.dry_run()
        # 检查 results 后再执行实际迁移
        results = migrator.migrate(backup_dir="data/manifests_backup")
    """

    def __init__(
        self,
        manifest_dir: str,
        migration_data_path: str,
        taxonomy_path: str = "",
    ):
        self.manifest_dir = manifest_dir
        self.migration_data_path = migration_data_path
        self.taxonomy_path = taxonomy_path
        self._migration_data: Optional[Dict] = None
        self._category_map: Dict[str, Dict] = {}
        self._subcategory_map: Dict[Tuple[str, str], Dict] = {}
        self._provenance_map: Dict[str, Dict] = {}
        self._default_strategy: Dict = {}

    def load(self) -> None:
        """加载迁移规则数据"""
        with open(self.migration_data_path, "r", encoding="utf-8") as f:
            self._migration_data = json.load(f)

        version = self._migration_data.get("migration_version", "")
        # 接受 v1.0 和 v2.0 迁移数据（分类映射规则未改变）
        if version not in ("1.0", "2.0"):
            raise ValueError(
                f"Migration data version mismatch: expected 1.0 or 2.0, got {version}"
            )

        # 构建快速查找索引
        self._category_map = {}
        for m in self._migration_data.get("category_mappings", []):
            self._category_map[m["old_value"]] = m

        self._subcategory_map = {}
        for m in self._migration_data.get("subcategory_mappings", []):
            key = (m["old_category"], m["old_value"])
            self._subcategory_map[key] = m

        self._provenance_map = {}
        for m in self._migration_data.get("provenance_mappings", []):
            self._provenance_map[m["old_value"]] = m

        self._default_strategy = self._migration_data.get("default_strategy", {
            "unmapped_category": "other",
            "unmapped_subcategory": "unknown",
            "unmapped_provenance": "unknown",
        })

    def _is_loaded(self) -> bool:
        return self._migration_data is not None

    def _ensure_loaded(self) -> None:
        if not self._is_loaded():
            self.load()

    def _has_human_override(self, record: Dict) -> bool:
        """检查 Manifest 是否已有 human override"""
        classification = record.get("classification", {})
        provenance = classification.get("provenance", "")
        return provenance == "human"

    def _is_already_migrated(self, record: Dict) -> bool:
        """检查 Manifest 是否已经迁移过"""
        classification = record.get("classification", {})
        return "migration_version" in classification

    def _map_category(self, old_category: str) -> Tuple[str, str, str]:
        """
        返回 (new_category, strategy, reason)。
        """
        self._ensure_loaded()
        mapping = self._category_map.get(old_category)
        if mapping:
            return (mapping["new_value"], mapping["strategy"], mapping.get("reason", ""))
        # 未找到映射，使用默认策略
        return (
            self._default_strategy.get("unmapped_category", "other"),
            "manual_review",
            f"No mapping for category '{old_category}', using default",
        )

    def _map_subcategory(
        self, old_category: str, old_subcategory: str, new_category: str
    ) -> Tuple[str, str, str]:
        """
        返回 (new_subcategory, strategy, reason)。
        """
        self._ensure_loaded()
        # 先查找精确匹配
        key = (old_category, old_subcategory)
        mapping = self._subcategory_map.get(key)
        if mapping:
            return (mapping["new_value"], mapping["strategy"], mapping.get("reason", ""))

        # 如果旧 category 是 unknown 且旧 subcategory 也是 unknown
        if old_category == "unknown" and old_subcategory == "unknown":
            return ("unknown", "automatic", "Default unknown→other.unknown mapping")

        # 未找到映射，使用默认策略
        return (
            self._default_strategy.get("unmapped_subcategory", "unknown"),
            "manual_review",
            f"No mapping for subcategory '{old_subcategory}' under '{old_category}'",
        )

    def _map_provenance(self, old_provenance: str) -> Tuple[str, str, str]:
        """
        返回 (new_provenance, strategy, reason)。
        """
        self._ensure_loaded()
        mapping = self._provenance_map.get(old_provenance)
        if mapping:
            return (mapping["new_value"], mapping["strategy"], mapping.get("reason", ""))
        return (
            self._default_strategy.get("unmapped_provenance", "unknown"),
            "automatic",
            f"No mapping for provenance '{old_provenance}', using default",
        )

    def _compute_migration(self, record: Dict) -> MigrationResult:
        """计算单个 Manifest 的迁移结果（不修改文件）"""
        asset_id = record.get("asset_id", "")
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")

        result = MigrationResult(asset_id, manifest_path)

        classification = record.get("classification", {})
        result.old_category = classification.get("category", "unknown")
        result.old_subcategory = classification.get("subcategory", "unknown")
        result.old_provenance = classification.get("provenance", "unknown")
        result.has_human_override = self._has_human_override(record)

        # 检查是否已迁移
        if self._is_already_migrated(record):
            result.strategy = "skipped"
            result.migration_status = "skipped"
            result.reason = "Already migrated"
            result.new_category = result.old_category
            result.new_subcategory = result.old_subcategory
            result.new_provenance = result.old_provenance
            return result

        # 不覆盖 human override
        if result.has_human_override:
            result.strategy = "skipped"
            result.migration_status = "skipped"
            result.reason = "Human override exists, not overwriting"
            result.new_category = result.old_category
            result.new_subcategory = result.old_subcategory
            result.new_provenance = result.old_provenance
            return result

        # 计算映射
        new_cat, cat_strategy, cat_reason = self._map_category(result.old_category)
        new_sub, sub_strategy, sub_reason = self._map_subcategory(
            result.old_category, result.old_subcategory, new_cat
        )
        new_prov, prov_strategy, prov_reason = self._map_provenance(result.old_provenance)

        result.new_category = new_cat
        result.new_subcategory = new_sub
        result.new_provenance = new_prov

        # 如果任何映射需要 manual_review，整体标记为 needs_review
        if cat_strategy == "manual_review" or sub_strategy == "manual_review":
            result.strategy = "manual_review"
            result.migration_status = "needs_review"
            reasons = []
            if cat_strategy == "manual_review":
                reasons.append(cat_reason)
            if sub_strategy == "manual_review":
                reasons.append(sub_reason)
            result.reason = "; ".join(reasons)
        elif new_cat == result.old_category and new_sub == result.old_subcategory:
            result.strategy = "automatic"
            result.migration_status = "no_change"
            result.reason = "Values already match v1.0 taxonomy"
        else:
            result.strategy = "automatic"
            result.migration_status = "migrated"
            result.reason = cat_reason or sub_reason or "Automatic mapping applied"

        return result

    def dry_run(self) -> List[MigrationResult]:
        """
        执行 dry-run：计算所有 Manifest 的迁移结果，但不修改任何文件。

        Returns:
            迁移结果列表
        """
        self._ensure_loaded()
        results = []

        for filename in sorted(os.listdir(self.manifest_dir)):
            if not filename.endswith(".json"):
                continue
            manifest_path = os.path.join(self.manifest_dir, filename)
            with open(manifest_path, "r", encoding="utf-8") as f:
                record = json.load(f)

            result = self._compute_migration(record)
            results.append(result)

        return results

    def migrate(self, backup_dir: str = "") -> List[MigrationResult]:
        """
        执行实际迁移。

        Args:
            backup_dir: 备份目录路径。如果为空，使用 manifest_dir + "_backup_pre_migration"

        Returns:
            迁移结果列表
        """
        self._ensure_loaded()

        # 自动备份
        if not backup_dir:
            backup_dir = self.manifest_dir + "_backup_pre_migration"
        if not os.path.isdir(backup_dir):
            shutil.copytree(self.manifest_dir, backup_dir)

        results = []

        for filename in sorted(os.listdir(self.manifest_dir)):
            if not filename.endswith(".json"):
                continue
            manifest_path = os.path.join(self.manifest_dir, filename)
            with open(manifest_path, "r", encoding="utf-8") as f:
                record = json.load(f)

            result = self._compute_migration(record)

            # 只执行 automatic 且需要变更的迁移
            if result.migration_status == "migrated":
                self._apply_migration(record, result)
                with open(manifest_path, "w", encoding="utf-8") as f:
                    json.dump(record, f, indent=2, ensure_ascii=False)

            results.append(result)

        return results

    def _apply_migration(self, record: Dict, result: MigrationResult) -> None:
        """
        将迁移结果应用到 Manifest 记录（内存中）。
        包括 classification 值迁移和 v1→v2 Schema 升级。
        """
        classification = record.setdefault("classification", {})

        # 保留原始值
        classification["original_category"] = result.old_category
        classification["original_subcategory"] = result.old_subcategory

        # 应用新值
        classification["category"] = result.new_category
        classification["subcategory"] = result.new_subcategory
        classification["provenance"] = result.new_provenance

        # 记录迁移元数据
        classification["migration_version"] = MIGRATION_VERSION
        classification["migration_status"] = result.migration_status
        classification["migrated_at"] = datetime.now(timezone.utc).isoformat()

        # v1→v2 Schema 升级
        self._apply_v2_schema_upgrade(record)

    def _apply_v2_schema_upgrade(self, record: Dict) -> None:
        """
        执行 v1→v2 Schema 升级：
        - schema_version: "1.0" → "2.0"
        - 添加 v2 新增 classification 字段（带默认值）
        - 移除 v1 废弃字段
        """
        # 升级 schema_version
        if record.get("schema_version") == "1.0":
            record["schema_version"] = "2.0"

        classification = record.setdefault("classification", {})

        # 添加 v2 新增字段（仅在不存在时添加默认值）
        for field, default_value in V2_NEW_FIELDS.items():
            if field not in classification:
                classification[field] = (
                    list(default_value) if isinstance(default_value, list)
                    else default_value
                )

        # 移除 v1 废弃字段
        for field in V1_DEPRECATED_FIELDS:
            classification.pop(field, None)

    def rollback(self, backup_dir: str) -> List[Dict]:
        """
        从备份目录恢复 Manifest 文件。

        Args:
            backup_dir: 备份目录路径（migrate 时创建的）

        Returns:
            恢复结果列表，每个元素包含 asset_id, status, manifest_path

        Raises:
            FileNotFoundError: 备份目录不存在
        """
        if not os.path.isdir(backup_dir):
            raise FileNotFoundError(
                f"Backup directory not found: {backup_dir}"
            )

        results = []

        for filename in sorted(os.listdir(backup_dir)):
            if not filename.endswith(".json"):
                continue

            backup_path = os.path.join(backup_dir, filename)
            manifest_path = os.path.join(self.manifest_dir, filename)

            with open(backup_path, "r", encoding="utf-8") as f:
                backup_record = json.load(f)

            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(backup_record, f, indent=2, ensure_ascii=False)

            results.append({
                "asset_id": backup_record.get("asset_id", ""),
                "status": "restored",
                "manifest_path": manifest_path,
            })

        return results

    def generate_report(
        self,
        results: List[MigrationResult],
        output_path: str = "",
    ) -> Dict:
        """
        生成迁移报告并保存到 JSON 文件。

        Args:
            results: 迁移结果列表（来自 dry_run 或 migrate）
            output_path: 报告输出路径。如果为空，使用
                         reports/phase3_task6_migration_report.json

        Returns:
            迁移报告字典
        """
        if not output_path:
            output_path = os.path.join(
                os.path.dirname(self.manifest_dir),
                "reports",
                "phase3_task6_migration_report.json",
            )

        # 统计
        total = len(results)
        migrated = sum(1 for r in results if r.migration_status == "migrated")
        needs_review = sum(
            1 for r in results if r.migration_status == "needs_review"
        )
        skipped = sum(1 for r in results if r.migration_status == "skipped")
        no_change = sum(1 for r in results if r.migration_status == "no_change")

        report = {
            "migration_version": MIGRATION_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total": total,
                "migrated": migrated,
                "needs_review": needs_review,
                "skipped": skipped,
                "no_change": no_change,
            },
            "details": [r.to_dict() for r in results],
        }

        # 保存报告
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        return report