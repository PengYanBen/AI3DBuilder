"""
Phase 3 Task 6 — Manifest Schema V2 验证测试

测试 validate_manifest_record 对 v2 schema 的验证逻辑：
- v2 category enum 合法/非法值
- v2 unknown subcategory 只允许 other category
- v2 provenance 合法/非法值
- create_manifest_record 生成 v2 record
- v1 record 向后兼容验证
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from manifest_writer import (
    ManifestError, create_manifest_record, validate_manifest_record,
    MANIFEST_SCHEMA_VERSION,
)


def make_minimal_v2_record(**classification_overrides):
    """创建最小合法 v2 manifest record"""
    record = create_manifest_record(
        library_id="test_lib",
        relative_path="models/test.glb",
        extension=".glb",
        sha256="a" * 64,
        file_size_bytes=1024,
        analysis_result={
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
            "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
            "bounds": {"min": [-1, -1, -1], "max": [1, 1, 1], "dimensions": [2, 2, 2]},
            "mesh_count": 1,
            "node_count": 1,
            "nodes": [],
            "materials": [],
            "warnings": [],
        },
    )
    if classification_overrides:
        record["classification"].update(classification_overrides)
    return record


class TestSchemaVersion(unittest.TestCase):

    def test_schema_version_is_2_0(self):
        """MANIFEST_SCHEMA_VERSION 应为 2.0"""
        self.assertEqual(MANIFEST_SCHEMA_VERSION, "2.0")

    def test_create_manifest_record_has_v2_schema_version(self):
        """create_manifest_record 生成的 record 应有 schema_version=2.0"""
        record = make_minimal_v2_record()
        self.assertEqual(record["schema_version"], "2.0")

    def test_validate_accepts_v1_record(self):
        """v1 schema_version=1.0 的 record 应通过验证"""
        record = make_minimal_v2_record()
        record["schema_version"] = "1.0"
        # v1 不验证 category enum，所以 unknown category 也能通过
        record["classification"]["category"] = "building_part"
        self.assertTrue(validate_manifest_record(record))

    def test_validate_rejects_invalid_schema_version(self):
        """非法 schema_version 应被拒绝"""
        record = make_minimal_v2_record()
        record["schema_version"] = "3.0"
        with self.assertRaises(ManifestError):
            validate_manifest_record(record)


class TestV2CategoryValidation(unittest.TestCase):

    def test_all_valid_v2_categories_pass(self):
        """所有 Taxonomy v1.0 category 值应通过 v2 验证"""
        # 每个 category 配一个合法 subcategory（非 "unknown"，因为 unknown 只允许 other）
        valid_pairs = [
            ("architecture", "wall"),
            ("structural", "beam"),
            ("prop", "furniture"),
            ("nature", "tree"),
            ("vehicle", "car"),
            ("character", "humanoid"),
            ("environment", "ground"),
            ("other", "unknown"),
        ]
        for cat, sub in valid_pairs:
            record = make_minimal_v2_record(category=cat, subcategory=sub)
            self.assertTrue(validate_manifest_record(record),
                            f"Category '{cat}' with subcategory '{sub}' should be valid")

    def test_invalid_v2_category_rejected(self):
        """非 Taxonomy v1.0 category 值应被 v2 验证拒绝"""
        invalid_categories = [
            "building_part", "road", "sidewalk", "unknown",
            "furniture", "weapon", "",
        ]
        for cat in invalid_categories:
            record = make_minimal_v2_record(category=cat)
            with self.assertRaises(ManifestError):
                validate_manifest_record(record)

    def test_v1_category_passes_v1_validation(self):
        """v1 category 值在 v1 schema_version 下应通过验证"""
        v1_categories = ["building_part", "road", "sidewalk"]
        for cat in v1_categories:
            record = make_minimal_v2_record(category=cat)
            record["schema_version"] = "1.0"
            self.assertTrue(validate_manifest_record(record))


class TestV2SubcategoryValidation(unittest.TestCase):

    def test_unknown_subcategory_only_for_other(self):
        """unknown subcategory 只允许 other category"""
        # other.unknown 合法
        record = make_minimal_v2_record(category="other", subcategory="unknown")
        self.assertTrue(validate_manifest_record(record))

        # architecture.unknown 非法
        record = make_minimal_v2_record(category="architecture", subcategory="unknown")
        with self.assertRaises(ManifestError):
            validate_manifest_record(record)

        # prop.unknown 非法
        record = make_minimal_v2_record(category="prop", subcategory="unknown")
        with self.assertRaises(ManifestError):
            validate_manifest_record(record)

    def test_valid_subcategory_for_architecture(self):
        """architecture 的合法 subcategory 应通过"""
        for sub in ["wall", "door", "window", "roof", "floor", "column", "stairs"]:
            record = make_minimal_v2_record(category="architecture", subcategory=sub)
            self.assertTrue(validate_manifest_record(record))


class TestV2ProvenanceValidation(unittest.TestCase):

    def test_all_valid_v2_provenances_pass(self):
        """所有 v2 provenance 值应通过验证"""
        valid_provenances = ["rules", "ai", "hybrid", "human", "unknown"]
        for prov in valid_provenances:
            record = make_minimal_v2_record(provenance=prov)
            self.assertTrue(validate_manifest_record(record),
                            f"Provenance '{prov}' should be valid")

    def test_invalid_v2_provenance_rejected(self):
        """非法 provenance 值应被 v2 验证拒绝"""
        invalid_provenances = ["manual", "auto", "deterministic", ""]
        for prov in invalid_provenances:
            record = make_minimal_v2_record(provenance=prov)
            with self.assertRaises(ManifestError):
                validate_manifest_record(record)


class TestV2ClassificationFields(unittest.TestCase):

    def test_create_manifest_record_has_all_v2_fields(self):
        """create_manifest_record 应包含所有 v2 classification 字段"""
        record = make_minimal_v2_record()
        cls = record["classification"]
        expected_fields = [
            "category", "subcategory", "role", "tags",
            "facade_orientation", "confidence", "provenance",
            "evidence", "needs_review", "classifier_name",
            "classifier_version", "matched_rules", "conflicts",
        ]
        for field in expected_fields:
            self.assertIn(field, cls, f"Missing v2 field: {field}")

    def test_default_classification_values(self):
        """create_manifest_record 的默认分类值应正确"""
        record = make_minimal_v2_record()
        cls = record["classification"]
        self.assertEqual(cls["category"], "other")
        self.assertEqual(cls["subcategory"], "unknown")
        self.assertEqual(cls["role"], "none")
        self.assertEqual(cls["facade_orientation"], "unknown")
        self.assertEqual(cls["confidence"], 0.0)
        self.assertEqual(cls["provenance"], "unknown")
        self.assertEqual(cls["needs_review"], True)
        self.assertEqual(cls["tags"], [])
        self.assertEqual(cls["evidence"], [])
        self.assertEqual(cls["matched_rules"], [])
        self.assertEqual(cls["conflicts"], [])
        self.assertEqual(cls["classifier_name"], "")
        self.assertEqual(cls["classifier_version"], "")

    def test_no_deprecated_v1_fields_in_new_record(self):
        """新创建的 v2 record 不应包含 v1 废弃字段"""
        record = make_minimal_v2_record()
        cls = record["classification"]
        self.assertNotIn("facade_forward_local", cls)
        self.assertNotIn("assembly_roles", cls)


if __name__ == "__main__":
    unittest.main()
