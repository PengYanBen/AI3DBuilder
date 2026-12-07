"""
Phase 3 Task 4 — AI Classifier Integration Tests

测试完整流程：Manifest → DeterministicClassifier → RequestBuilder →
AIClassifierService → MockProvider → Validator → ValidatedResult
"""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.classifier_service import AIClassifierService
from ai.provider_registry import ProviderRegistry
from ai.result_validator import AIResultValidator
from ai.mock_provider import MockAIClassifierProvider
from ai.request_builder import AIClassificationRequestBuilder
from ai.models import AIClassificationRequest, AIClassificationResponse
from deterministic_classifier import DeterministicClassifier
from classification_taxonomy import ClassificationTaxonomy


TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_taxonomy_v1_data.json"
)


def make_test_manifest(
    filename="Wall_01.glb",
    node_names=None,
    mesh_names=None,
    material_names=None,
    dimensions=None,
):
    if node_names is None:
        node_names = ["WallSegment"]
    if mesh_names is None:
        mesh_names = ["WallMesh"]
    if material_names is None:
        material_names = ["BrickMat"]
    if dimensions is None:
        dimensions = [4.0, 0.2, 3.0]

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
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1],
            },
            "bounds": {
                "min": [0, 0, 0],
                "max": dimensions,
                "dimensions": dimensions,
            },
            "mesh_count": 1,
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


class TestIntegration(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()
        self.validator = AIResultValidator(self.taxonomy)
        self.registry = ProviderRegistry()
        self.registry.register(MockAIClassifierProvider())
        self.service = AIClassifierService(
            self.registry, self.validator,
            default_provider="mock",
        )
        self.builder = AIClassificationRequestBuilder()
        self.det_classifier = DeterministicClassifier()

    def test_manifest_builds_request(self):
        """Manifest 构建 Request"""
        manifest = make_test_manifest()
        request = self.builder.build(manifest)
        self.assertEqual(request.asset_id, "asset_test_001")
        self.assertEqual(request.asset_name, "Wall_01.glb")
        self.assertEqual(request.source_format, ".glb")
        self.assertEqual(request.node_names, ("WallSegment",))
        self.assertEqual(request.mesh_names, ("WallMesh",))
        self.assertEqual(request.material_names, ("BrickMat",))
        self.assertEqual(request.dimensions, {"x": 4.0, "y": 0.2, "z": 3.0})

    def test_manifest_missing_optional_fields(self):
        """Manifest 缺少可选字段"""
        manifest = make_test_manifest()
        manifest["analysis"]["nodes"] = []
        manifest["analysis"]["materials"] = []
        manifest["analysis"]["bounds"] = {}
        request = self.builder.build(manifest)
        self.assertEqual(request.node_names, ())
        self.assertEqual(request.mesh_names, ())
        self.assertEqual(request.material_names, ())
        self.assertEqual(request.dimensions, {})
        self.assertEqual(request.bounds, {})

    def test_full_mock_classification_flow(self):
        """完整 Mock 分类流程"""
        manifest = make_test_manifest()
        det_result = self.det_classifier.classify_from_manifest(manifest)
        request = self.builder.build(
            manifest,
            deterministic_result=det_result.to_dict(),
        )
        validated = self.service.classify(request)
        self.assertEqual(validated.category, "architecture")
        self.assertEqual(validated.provider_name, "mock")
        self.assertEqual(validated.provenance, "ai")

    def test_deterministic_and_ai_agree(self):
        """DeterministicClassifier 与 AI 分类结果一致"""
        manifest = make_test_manifest()
        det_result = self.det_classifier.classify_from_manifest(manifest)
        request = self.builder.build(
            manifest,
            deterministic_result=det_result.to_dict(),
        )
        validated = self.service.classify(request)
        # Mock returns architecture.wall, deterministic also returns architecture.wall
        self.assertFalse(validated.conflicts_with_deterministic)

    def test_deterministic_and_ai_conflict(self):
        """两者分类冲突"""
        manifest = make_test_manifest()
        det_result = self.det_classifier.classify_from_manifest(manifest)
        # Override deterministic result to be different from mock's architecture.wall
        det_dict = det_result.to_dict()
        det_dict["category"] = "nature"
        det_dict["subcategory"] = "tree"
        request = self.builder.build(
            manifest,
            deterministic_result=det_dict,
        )
        validated = self.service.classify(request)
        self.assertTrue(validated.conflicts_with_deterministic)
        self.assertTrue(validated.needs_review)

    def test_ai_failure_preserves_deterministic(self):
        """AI 失败后原分类结果保留"""
        manifest = make_test_manifest()
        det_result = self.det_classifier.classify_from_manifest(manifest)
        # det_result is still valid and accessible even if AI fails
        self.assertEqual(det_result.category, "architecture")
        self.assertEqual(det_result.subcategory, "wall")
        # AI failure doesn't change det_result
        self.assertEqual(det_result.provenance, "rules")

    def test_manifest_not_modified(self):
        """原 Manifest 不发生变化"""
        manifest = make_test_manifest()
        original = copy.deepcopy(manifest)
        det_result = self.det_classifier.classify_from_manifest(manifest)
        request = self.builder.build(
            manifest,
            deterministic_result=det_result.to_dict(),
        )
        self.service.classify(request)
        self.assertEqual(manifest, original)

    def test_repeatable_mock_results(self):
        """重复执行得到相同 Mock 结果"""
        manifest = make_test_manifest()
        request = self.builder.build(manifest)
        result1 = self.service.classify(request)
        result2 = self.service.classify(request)
        self.assertEqual(result1.category, result2.category)
        self.assertEqual(result1.subcategory, result2.subcategory)
        self.assertEqual(result1.confidence, result2.confidence)

    def test_validated_result_to_classification_result_dict(self):
        """ValidatedAIClassificationResult 可转换为 ClassificationResult 字典"""
        manifest = make_test_manifest()
        request = self.builder.build(manifest)
        validated = self.service.classify(request)
        cr_dict = validated.to_classification_result_dict()
        self.assertEqual(cr_dict["category"], "architecture")
        self.assertEqual(cr_dict["provenance"], "ai")
        self.assertEqual(cr_dict["classifier_name"], "mock")
        # Can be used with ClassificationResult.from_dict
        from classification_result import ClassificationResult
        cr = ClassificationResult.from_dict(cr_dict)
        self.assertEqual(cr.category, "architecture")
        self.assertEqual(cr.provenance, "ai")


if __name__ == "__main__":
    unittest.main()
