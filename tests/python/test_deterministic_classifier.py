"""
Phase 3 — Deterministic Classifier Tests

15 个测试场景覆盖所有分类器功能要求。
使用实际 Manifest 结构构造测试样本。
"""

import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from deterministic_classifier import DeterministicClassifier, CLASSIFIER_NAME, CLASSIFIER_VERSION
from classification_result import ClassificationResult
from classification_rules import (
    FilenameRule, NodeNameRule, MeshNameRule, MaterialTagRule,
    DimensionRule, ClassificationRuleEngine,
)
from classification_taxonomy import ClassificationTaxonomy
from classification_migrator import ClassificationMigrator


TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_taxonomy_v1_data.json"
)
MIGRATION_DATA_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_migration_v1_data.json"
)


def make_test_manifest(
    filename="test_cube.glb",
    node_names=None,
    mesh_names=None,
    material_names=None,
    dimensions=None,
    mesh_count=1,
):
    """构造测试用 Manifest 结构"""
    if node_names is None:
        node_names = []
    if mesh_names is None:
        mesh_names = []
    if material_names is None:
        material_names = []
    if dimensions is None:
        dimensions = [1.0, 1.0, 1.0]

    nodes = []
    for i, name in enumerate(node_names):
        node = {
            "node_path": name,
            "node_type": "MESH",
            "mesh_name": mesh_names[i] if i < len(mesh_names) else "",
        }
        nodes.append(node)

    materials = []
    for name in material_names:
        materials.append({"slot_index": 0, "material_name": name})

    return {
        "schema_version": "1.0",
        "asset_id": "asset_test_001",
        "source": {
            "library_id": "test_lib",
            "relative_path": filename,
            "extension": ".glb",
            "sha256": "a" * 64,
        },
        "analysis": {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "coordinate_frame": {"up_axis": "+Y", "forward_axis": "-Z", "unit": "meter"},
            "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
            "bounds": {"min": [0, 0, 0], "max": dimensions, "dimensions": dimensions},
            "mesh_count": mesh_count,
            "node_count": len(nodes),
            "nodes": nodes,
            "materials": materials,
        },
        "classification": {
            "category": "unknown",
            "subcategory": "unknown",
            "confidence": 0.0,
            "provenance": "unknown",
            "needs_review": True,
        },
        "review": {"status": "unreviewed"},
        "annotations": {},
    }


class Test1FilenameClassification(unittest.TestCase):
    """1. filename 分类"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_wall_filename(self):
        result = self.classifier.classify({
            "filename": "Brick_Wall_01.glb",
            "node_names": [], "mesh_names": [], "material_names": [],
            "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "wall")

    def test_door_filename(self):
        result = self.classifier.classify({
            "filename": "Door_01.glb",
            "node_names": [], "mesh_names": [], "material_names": [],
            "dimensions": [1.0, 0.1, 2.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "door")

    def test_tree_filename(self):
        result = self.classifier.classify({
            "filename": "Oak_Tree_01.glb",
            "node_names": [], "mesh_names": [], "material_names": [],
            "dimensions": [2.0, 2.0, 5.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "nature")
        self.assertEqual(result.subcategory, "tree")

    def test_car_filename(self):
        result = self.classifier.classify({
            "filename": "Sedan_Car_01.glb",
            "node_names": [], "mesh_names": [], "material_names": [],
            "dimensions": [4.0, 2.0, 1.5], "mesh_count": 1,
        })
        self.assertEqual(result.category, "vehicle")
        self.assertEqual(result.subcategory, "car")


class Test2NodeNameClassification(unittest.TestCase):
    """2. node name 分类"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_wall_node_name(self):
        result = self.classifier.classify({
            "filename": "model_01.glb",
            "node_names": ["WallSegment"],
            "mesh_names": [], "material_names": [],
            "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "wall")

    def test_column_node_name(self):
        result = self.classifier.classify({
            "filename": "model_02.glb",
            "node_names": ["ColumnBase"],
            "mesh_names": [], "material_names": [],
            "dimensions": [0.5, 0.5, 3.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "structural")
        self.assertEqual(result.subcategory, "column")


class Test3MeshNameClassification(unittest.TestCase):
    """3. mesh name 分类"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_window_mesh_name(self):
        result = self.classifier.classify({
            "filename": "model_03.glb",
            "node_names": ["Node1"],
            "mesh_names": ["WindowFrame"],
            "material_names": [],
            "dimensions": [1.0, 0.1, 1.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "window")

    def test_roof_mesh_name(self):
        result = self.classifier.classify({
            "filename": "model_04.glb",
            "node_names": ["Node1"],
            "mesh_names": ["RoofPanel"],
            "material_names": [],
            "dimensions": [4.0, 4.0, 0.2], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "roof")


class Test4MaterialTagExtraction(unittest.TestCase):
    """4. material 标签提取"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_metal_tag(self):
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": ["SteelBeam"],
            "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertIn("metal", result.tags)

    def test_wood_tag(self):
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": ["OakPlank"],
            "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertIn("wood", result.tags)

    def test_brick_tag(self):
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": ["BrickWall"],
            "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertIn("brick", result.tags)

    def test_multiple_material_tags(self):
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": ["SteelFrame", "GlassPanel"],
            "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertIn("metal", result.tags)
        self.assertIn("glass", result.tags)


class Test5DimensionAssist(unittest.TestCase):
    """5. dimensions 辅助判断"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_wall_like_dimensions(self):
        # Wall-like: thin in one axis, tall in another
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        # Should at least get some architecture score from dimensions
        self.assertTrue(any(r["rule_name"] == "dim_wall_like"
                           for r in result.matched_rules))

    def test_tall_thin_dimensions(self):
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [0.3, 0.3, 3.0], "mesh_count": 1,
        })
        self.assertTrue(any(r["rule_name"] == "dim_tall_thin"
                           for r in result.matched_rules))


class Test6MultiRuleConflict(unittest.TestCase):
    """6. 多规则冲突"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_conflict_detected(self):
        # filename says "wall" but node says "door"
        result = self.classifier.classify({
            "filename": "Wall_01.glb",
            "node_names": ["DoorFrame"],
            "mesh_names": [],
            "material_names": [],
            "dimensions": [1.0, 0.1, 2.0], "mesh_count": 1,
        })
        # Should detect conflict between wall and door
        self.assertTrue(len(result.conflicts) > 0,
                       f"Expected conflict, got: {result.conflicts}")
        # Conflict forces needs_review
        self.assertTrue(result.needs_review)

    def test_conflict_reduces_confidence(self):
        result_conflict = self.classifier.classify({
            "filename": "Wall_01.glb",
            "node_names": ["DoorFrame"],
            "mesh_names": [], "material_names": [],
            "dimensions": [1.0, 0.1, 2.0], "mesh_count": 1,
        })
        result_no_conflict = self.classifier.classify({
            "filename": "Wall_01.glb",
            "node_names": ["WallSegment"],
            "mesh_names": [], "material_names": [],
            "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        self.assertLess(result_conflict.confidence, result_no_conflict.confidence)


class Test7LowConfidence(unittest.TestCase):
    """7. 低置信度"""

    def setUp(self):
        self.classifier = DeterministicClassifier(confidence_threshold=0.5)

    def test_low_confidence_triggers_review(self):
        # Only dimension rule matches (score=0.1), below threshold
        result = self.classifier.classify({
            "filename": "model.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [0.3, 0.3, 3.0], "mesh_count": 1,
        })
        self.assertTrue(result.needs_review)
        self.assertLess(result.confidence, 0.5)


class Test8UnknownResult(unittest.TestCase):
    """8. unknown 结果"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_no_match_returns_other_unknown(self):
        result = self.classifier.classify({
            "filename": "test_cube.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "other")
        self.assertEqual(result.subcategory, "unknown")
        self.assertTrue(result.needs_review)
        self.assertEqual(len(result.matched_rules), 0)


class Test9InvalidClassificationRejected(unittest.TestCase):
    """9. 不合法分类拒绝"""

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()
        self.classifier = DeterministicClassifier()

    def test_classifier_output_validates_against_taxonomy(self):
        # Run classifier on various inputs and verify all outputs are valid
        test_inputs = [
            {"filename": "Wall_01.glb", "node_names": [], "mesh_names": [],
             "material_names": [], "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1},
            {"filename": "Door_01.glb", "node_names": [], "mesh_names": [],
             "material_names": [], "dimensions": [1.0, 0.1, 2.0], "mesh_count": 1},
            {"filename": "Tree_01.glb", "node_names": [], "mesh_names": [],
             "material_names": [], "dimensions": [2.0, 2.0, 5.0], "mesh_count": 1},
            {"filename": "test.glb", "node_names": [], "mesh_names": [],
             "material_names": [], "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1},
        ]
        for inp in test_inputs:
            result = self.classifier.classify(inp)
            ok, errors = self.taxonomy.validate_classification(
                category=result.category,
                subcategory=result.subcategory,
                role=result.role,
                facade_orientation=result.facade_orientation,
                tags=result.tags,
            )
            self.assertTrue(ok,
                           f"Classifier output invalid for {inp['filename']}: {errors}")


class Test10DeterministicSameResult(unittest.TestCase):
    """10. 相同输入重复运行结果一致"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_same_input_same_output(self):
        input_data = {
            "filename": "Brick_Wall_01.glb",
            "node_names": ["WallSegment"],
            "mesh_names": ["WallMesh"],
            "material_names": ["BrickMaterial"],
            "dimensions": [4.0, 0.2, 3.0],
            "mesh_count": 1,
        }
        result1 = self.classifier.classify(input_data)
        result2 = self.classifier.classify(input_data)
        result3 = self.classifier.classify(input_data)
        self.assertEqual(result1, result2)
        self.assertEqual(result2, result3)

    def test_different_classifier_instances_same_result(self):
        input_data = {
            "filename": "Door_01.glb",
            "node_names": [],
            "mesh_names": [],
            "material_names": [],
            "dimensions": [1.0, 0.1, 2.0],
            "mesh_count": 1,
        }
        c1 = DeterministicClassifier()
        c2 = DeterministicClassifier()
        r1 = c1.classify(input_data)
        r2 = c2.classify(input_data)
        self.assertEqual(r1, r2)


class Test11RoleCategoryCompatibility(unittest.TestCase):
    """11. Role 与 Category 兼容性"""

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()
        self.classifier = DeterministicClassifier()

    def test_wall_role_compatible_with_architecture(self):
        result = self.classifier.classify({
            "filename": "Wall_01.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.role, "structural_wall_segment")
        ok = self.taxonomy.validate_role_for_category(
            result.role, result.category
        )
        self.assertTrue(ok)

    def test_door_role_compatible_with_architecture(self):
        result = self.classifier.classify({
            "filename": "Door_01.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [1.0, 0.1, 2.0], "mesh_count": 1,
        })
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.role, "door_module")
        ok = self.taxonomy.validate_role_for_category(
            result.role, result.category
        )
        self.assertTrue(ok)


class Test12ManifestNotModified(unittest.TestCase):
    """12. 原始 Manifest 不被修改"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_classify_from_manifest_does_not_modify(self):
        manifest = make_test_manifest(
            filename="Wall_01.glb",
            node_names=["Wall"],
            mesh_names=["WallMesh"],
            material_names=["BrickMat"],
            dimensions=[4.0, 0.2, 3.0],
        )
        original = copy.deepcopy(manifest)
        self.classifier.classify_from_manifest(manifest)
        self.assertEqual(manifest, original,
                        "Manifest should not be modified by classify_from_manifest")


class Test13MatchedRulesTraceable(unittest.TestCase):
    """13. matched_rules 可追溯"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_matched_rules_contain_rule_names(self):
        result = self.classifier.classify({
            "filename": "Brick_Wall_01.glb",
            "node_names": ["WallSegment"],
            "mesh_names": ["WallMesh"],
            "material_names": ["BrickMat"],
            "dimensions": [4.0, 0.2, 3.0],
            "mesh_count": 1,
        })
        # Each matched rule must have rule_name, score, evidence
        for mr in result.matched_rules:
            self.assertIn("rule_name", mr)
            self.assertIn("score", mr)
            self.assertIn("evidence", mr)
            self.assertIsInstance(mr["rule_name"], str)
            self.assertIsInstance(mr["evidence"], str)

    def test_evidence_explains_classification(self):
        result = self.classifier.classify({
            "filename": "Brick_Wall_01.glb",
            "node_names": [], "mesh_names": [],
            "material_names": [],
            "dimensions": [4.0, 0.2, 3.0],
            "mesh_count": 1,
        })
        # Evidence should mention the filename keyword
        self.assertTrue(any("Wall" in e or "wall" in e
                           for e in result.evidence))


class Test14MigrationDryRun(unittest.TestCase):
    """14. 旧分类迁移 dry-run"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

        # Create test manifests with legacy classification
        for i in range(3):
            manifest = make_test_manifest(filename=f"test_{i}.glb")
            manifest["classification"]["category"] = "unknown"
            manifest["classification"]["subcategory"] = "unknown"
            manifest["classification"]["provenance"] = "unknown"
            manifest["asset_id"] = f"asset_test_{i:03d}"
            path = os.path.join(self.manifest_dir, f"asset_test_{i:03d}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(manifest, f)

        self.migrator = ClassificationMigrator(
            manifest_dir=self.manifest_dir,
            migration_data_path=MIGRATION_DATA_PATH,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_dry_run_does_not_modify_files(self):
        # Record original file contents
        original_contents = {}
        for fn in os.listdir(self.manifest_dir):
            with open(os.path.join(self.manifest_dir, fn), "r") as f:
                original_contents[fn] = f.read()

        self.migrator.dry_run()

        # Verify files unchanged
        for fn in os.listdir(self.manifest_dir):
            with open(os.path.join(self.manifest_dir, fn), "r") as f:
                self.assertEqual(f.read(), original_contents[fn],
                               f"File {fn} was modified during dry-run")

    def test_dry_run_returns_correct_mapping(self):
        results = self.migrator.dry_run()
        self.assertEqual(len(results), 3)
        for r in results:
            self.assertEqual(r.old_category, "unknown")
            self.assertEqual(r.new_category, "other")
            self.assertEqual(r.new_subcategory, "unknown")
            self.assertEqual(r.migration_status, "migrated")


class Test15HumanOverrideNotOverwritten(unittest.TestCase):
    """15. human_override 不被迁移覆盖"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

        # Create a manifest with human override
        manifest = make_test_manifest(filename="wall.glb")
        manifest["classification"]["category"] = "architecture"
        manifest["classification"]["subcategory"] = "wall"
        manifest["classification"]["provenance"] = "human"
        manifest["asset_id"] = "asset_human_001"
        path = os.path.join(self.manifest_dir, "asset_human_001.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest, f)

        self.migrator = ClassificationMigrator(
            manifest_dir=self.manifest_dir,
            migration_data_path=MIGRATION_DATA_PATH,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_human_override_skipped_in_dry_run(self):
        results = self.migrator.dry_run()
        self.assertEqual(len(results), 1)
        r = results[0]
        self.assertEqual(r.migration_status, "skipped")
        self.assertTrue(r.has_human_override)
        self.assertEqual(r.reason, "Human override exists, not overwriting")

    def test_human_override_skipped_in_migrate(self):
        # Record original content
        path = os.path.join(self.manifest_dir, "asset_human_001.json")
        with open(path, "r") as f:
            original = json.load(f)

        self.migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        with open(path, "r") as f:
            after = json.load(f)

        # Human override should be preserved
        self.assertEqual(after["classification"]["category"], "architecture")
        self.assertEqual(after["classification"]["subcategory"], "wall")
        self.assertEqual(after["classification"]["provenance"], "human")


class TestClassifierMetadata(unittest.TestCase):
    """分类器元数据验证"""

    def setUp(self):
        self.classifier = DeterministicClassifier()

    def test_classifier_name(self):
        result = self.classifier.classify({
            "filename": "test.glb", "node_names": [], "mesh_names": [],
            "material_names": [], "dimensions": [1.0, 1.0, 1.0], "mesh_count": 1,
        })
        self.assertEqual(result.classifier_name, CLASSIFIER_NAME)
        self.assertEqual(result.classifier_version, CLASSIFIER_VERSION)

    def test_provenance_is_rules(self):
        result = self.classifier.classify({
            "filename": "Wall_01.glb", "node_names": [], "mesh_names": [],
            "material_names": [], "dimensions": [4.0, 0.2, 3.0], "mesh_count": 1,
        })
        self.assertEqual(result.provenance, "rules")


if __name__ == "__main__":
    unittest.main()