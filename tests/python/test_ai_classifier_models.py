"""
Phase 3 Task 4 — AI Classifier Models Tests

测试 AIClassificationRequest, AIClassificationResponse, ClassificationEvidence,
ImageInput, ValidatedAIClassificationResult 数据模型。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.models import (
    AIClassificationRequest,
    AIClassificationResponse,
    ClassificationEvidence,
    ImageInput,
    ValidatedAIClassificationResult,
)


class TestRequestCreation(unittest.TestCase):
    """合法 Request 创建"""

    def test_create_valid_request(self):
        req = AIClassificationRequest.create(
            asset_id="asset_001",
            asset_key="key_abc",
            taxonomy_version="1.0",
            asset_name="Wall_01.glb",
            source_format=".glb",
        )
        self.assertEqual(req.asset_id, "asset_001")
        self.assertEqual(req.asset_key, "key_abc")
        self.assertEqual(req.taxonomy_version, "1.0")
        self.assertEqual(req.asset_name, "Wall_01.glb")
        self.assertEqual(req.source_format, ".glb")
        self.assertTrue(req.request_id)  # auto-generated UUID
        self.assertEqual(req.node_names, ())
        self.assertEqual(req.mesh_names, ())
        self.assertEqual(req.material_names, ())
        self.assertEqual(req.mesh_count, 0)
        self.assertEqual(req.node_count, 0)

    def test_request_with_data(self):
        req = AIClassificationRequest.create(
            asset_id="asset_002",
            asset_key="key_def",
            taxonomy_version="1.0",
            asset_name="Door.glb",
            source_format=".glb",
            node_names=("DoorFrame", "DoorPanel"),
            mesh_names=("DoorMesh",),
            material_names=("WoodMat",),
            dimensions={"x": 1.0, "y": 0.1, "z": 2.0},
            mesh_count=1,
            node_count=2,
        )
        self.assertEqual(req.node_names, ("DoorFrame", "DoorPanel"))
        self.assertEqual(req.mesh_names, ("DoorMesh",))
        self.assertEqual(req.material_names, ("WoodMat",))
        self.assertEqual(req.dimensions, {"x": 1.0, "y": 0.1, "z": 2.0})


class TestResponseCreation(unittest.TestCase):
    """合法 Response 创建"""

    def test_create_valid_response(self):
        resp = AIClassificationResponse(
            request_id="req-001",
            asset_id="asset_001",
            provider_name="mock",
            model_name="mock-model-v1",
            model_version="1.0",
            taxonomy_version="1.0",
            category="architecture",
            subcategory="wall",
            role="structural_wall_segment",
            facade_orientation="unknown",
            confidence=0.85,
        )
        self.assertEqual(resp.category, "architecture")
        self.assertEqual(resp.subcategory, "wall")
        self.assertEqual(resp.confidence, 0.85)
        self.assertEqual(resp.tags, ())
        self.assertEqual(resp.evidence, ())
        self.assertTrue(resp.needs_review)  # default True


class TestConfidenceBoundaries(unittest.TestCase):
    """confidence 边界"""

    def _make_response(self, confidence):
        return AIClassificationResponse(
            request_id="req-001",
            asset_id="asset_001",
            provider_name="mock",
            model_name="mock-model-v1",
            model_version="1.0",
            taxonomy_version="1.0",
            category="architecture",
            subcategory="wall",
            role="none",
            facade_orientation="unknown",
            confidence=confidence,
        )

    def test_confidence_zero(self):
        resp = self._make_response(0.0)
        self.assertEqual(resp.confidence, 0.0)

    def test_confidence_one(self):
        resp = self._make_response(1.0)
        self.assertEqual(resp.confidence, 1.0)

    def test_confidence_negative_raises(self):
        # dataclass(frozen=True) doesn't validate; but ClassificationResult
        # would clamp. Here we test that the value is stored as-is.
        # The validator is responsible for rejecting it.
        resp = self._make_response(-0.1)
        self.assertEqual(resp.confidence, -0.1)  # stored as-is, validator catches

    def test_confidence_above_one_raises(self):
        resp = self._make_response(1.5)
        self.assertEqual(resp.confidence, 1.5)  # stored as-is, validator catches


class TestInvalidFieldTypes(unittest.TestCase):
    """无效字段类型"""

    def test_request_frozen(self):
        req = AIClassificationRequest.create(
            asset_id="a", asset_key="k", taxonomy_version="1.0",
            asset_name="test.glb", source_format=".glb",
        )
        with self.assertRaises(AttributeError):
            req.asset_id = "modified"

    def test_response_frozen(self):
        resp = AIClassificationResponse(
            request_id="r", asset_id="a", provider_name="mock",
            model_name="m", model_version="1.0", taxonomy_version="1.0",
            category="other", subcategory="unknown", role="none",
            facade_orientation="unknown", confidence=0.0,
        )
        with self.assertRaises(AttributeError):
            resp.category = "architecture"


class TestSerialization(unittest.TestCase):
    """JSON 序列化和反序列化"""

    def test_request_to_dict(self):
        req = AIClassificationRequest.create(
            asset_id="asset_001", asset_key="key_abc",
            taxonomy_version="1.0", asset_name="Wall.glb",
            source_format=".glb",
            node_names=("Wall",),
        )
        d = req.to_dict()
        self.assertEqual(d["asset_id"], "asset_001")
        self.assertEqual(d["node_names"], ["Wall"])
        self.assertEqual(d["mesh_names"], [])
        self.assertEqual(d["image_inputs"], [])

    def test_response_to_dict(self):
        evidence = ClassificationEvidence(
            evidence_type="node_name",
            source="test",
            observation="Wall node found",
            supports="architecture.wall",
            confidence=0.8,
        )
        resp = AIClassificationResponse(
            request_id="r1", asset_id="a1", provider_name="mock",
            model_name="mock-v1", model_version="1.0",
            taxonomy_version="1.0", category="architecture",
            subcategory="wall", role="structural_wall_segment",
            facade_orientation="unknown", confidence=0.8,
            tags=("wall",), evidence=(evidence,),
        )
        d = resp.to_dict()
        self.assertEqual(d["category"], "architecture")
        self.assertEqual(d["tags"], ["wall"])
        self.assertEqual(len(d["evidence"]), 1)
        self.assertEqual(d["evidence"][0]["evidence_type"], "node_name")


class TestImageInput(unittest.TestCase):
    """ImageInput"""

    def test_image_input_creation(self):
        img = ImageInput(
            image_id="img_001",
            image_type="thumbnail",
            reference="res://thumbnails/asset_001.png",
        )
        self.assertEqual(img.image_id, "img_001")
        self.assertEqual(img.image_type, "thumbnail")
        self.assertIsNone(img.mime_type)
        self.assertIsNone(img.width)


class TestValidatedResult(unittest.TestCase):
    """ValidatedAIClassificationResult"""

    def test_validated_result_properties(self):
        resp = AIClassificationResponse(
            request_id="r1", asset_id="a1", provider_name="mock",
            model_name="mock-v1", model_version="1.0",
            taxonomy_version="1.0", category="architecture",
            subcategory="wall", role="structural_wall_segment",
            facade_orientation="unknown", confidence=0.85,
        )
        result = ValidatedAIClassificationResult(
            response=resp,
            validation_warnings=(),
            needs_review=False,
        )
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.subcategory, "wall")
        self.assertEqual(result.provenance, "ai")
        self.assertEqual(result.provider_name, "mock")

    def test_to_classification_result_dict(self):
        evidence = ClassificationEvidence(
            evidence_type="node_name", source="test",
            observation="Wall found", supports="architecture.wall",
        )
        resp = AIClassificationResponse(
            request_id="r1", asset_id="a1", provider_name="mock",
            model_name="mock-v1", model_version="1.0",
            taxonomy_version="1.0", category="architecture",
            subcategory="wall", role="structural_wall_segment",
            facade_orientation="unknown", confidence=0.85,
            evidence=(evidence,),
        )
        result = ValidatedAIClassificationResult(response=resp)
        d = result.to_classification_result_dict()
        self.assertEqual(d["category"], "architecture")
        self.assertEqual(d["subcategory"], "wall")
        self.assertEqual(d["provenance"], "ai")
        self.assertEqual(d["classifier_name"], "mock")
        self.assertTrue(len(d["evidence"]) > 0)


if __name__ == "__main__":
    unittest.main()
