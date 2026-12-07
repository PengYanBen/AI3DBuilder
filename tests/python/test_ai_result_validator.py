"""
Phase 3 Task 4 — AI Result Validator Tests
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
)
from ai.exceptions import AIResponseValidationError
from ai.result_validator import AIResultValidator
from classification_taxonomy import ClassificationTaxonomy


TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_taxonomy_v1_data.json"
)


def make_request(asset_id="asset_001"):
    return AIClassificationRequest.create(
        asset_id=asset_id, asset_key="key_abc",
        taxonomy_version="1.0", asset_name="test.glb",
        source_format=".glb",
    )


def make_response(
    request=None,
    category="architecture",
    subcategory="wall",
    role="structural_wall_segment",
    confidence=0.85,
    needs_review=False,
    request_id=None,
    asset_id=None,
    evidence=None,
):
    if request is None:
        request = make_request()
    return AIClassificationResponse(
        request_id=request_id or request.request_id,
        asset_id=asset_id or request.asset_id,
        provider_name="mock",
        model_name="mock-v1",
        model_version="1.0",
        taxonomy_version="1.0",
        category=category,
        subcategory=subcategory,
        role=role,
        facade_orientation="unknown",
        confidence=confidence,
        needs_review=needs_review,
        evidence=evidence or (),
    )


class TestResultValidator(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()
        self.validator = AIResultValidator(self.taxonomy)

    def test_valid_result_passes(self):
        """合法结果通过"""
        req = make_request()
        resp = make_response(req)
        result = self.validator.validate(req, resp)
        self.assertEqual(result.category, "architecture")
        self.assertFalse(result.conflicts_with_deterministic)

    def test_invalid_category(self):
        """非法 category"""
        req = make_request()
        resp = make_response(req, category="spaceship")
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_invalid_subcategory(self):
        """非法 subcategory"""
        req = make_request()
        resp = make_response(req, subcategory="spaceship")
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_unknown_subcategory_not_other(self):
        """unknown 不属于 other"""
        req = make_request()
        resp = make_response(
            req, category="architecture", subcategory="unknown"
        )
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_invalid_role(self):
        """非法 role"""
        req = make_request()
        resp = make_response(req, role="spaceship_role")
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_role_category_incompatible(self):
        """role/category 不兼容"""
        req = make_request()
        # road_segment is for environment, not architecture
        resp = make_response(
            req, category="architecture",
            role="road_segment",
        )
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_invalid_facade_orientation(self):
        """非法 facade_orientation"""
        req = make_request()
        resp = AIClassificationResponse(
            request_id=req.request_id, asset_id=req.asset_id,
            provider_name="mock", model_name="mock-v1",
            model_version="1.0", taxonomy_version="1.0",
            category="architecture", subcategory="wall",
            role="none", facade_orientation="upward",
            confidence=0.8,
        )
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_confidence_out_of_range(self):
        """confidence 越界"""
        req = make_request()
        resp = make_response(req, confidence=1.5)
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_evidence_confidence_out_of_range(self):
        """evidence confidence 越界"""
        req = make_request()
        evidence = ClassificationEvidence(
            evidence_type="node_name", source="test",
            observation="test", supports="architecture",
            confidence=2.0,
        )
        resp = make_response(req, evidence=(evidence,))
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_request_id_mismatch(self):
        """request_id 不一致"""
        req = make_request()
        resp = make_response(req, request_id="wrong-id")
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_asset_id_mismatch(self):
        """asset_id 不一致"""
        req = make_request()
        resp = make_response(req, asset_id="wrong-asset")
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_missing_provider_name(self):
        """缺少 provider_name"""
        req = make_request()
        resp = AIClassificationResponse(
            request_id=req.request_id, asset_id=req.asset_id,
            provider_name="", model_name="mock-v1",
            model_version="1.0", taxonomy_version="1.0",
            category="architecture", subcategory="wall",
            role="none", facade_orientation="unknown",
            confidence=0.8,
        )
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_missing_model_name(self):
        """缺少 model_name"""
        req = make_request()
        resp = AIClassificationResponse(
            request_id=req.request_id, asset_id=req.asset_id,
            provider_name="mock", model_name="",
            model_version="1.0", taxonomy_version="1.0",
            category="architecture", subcategory="wall",
            role="none", facade_orientation="unknown",
            confidence=0.8,
        )
        with self.assertRaises(AIResponseValidationError):
            self.validator.validate(req, resp)

    def test_low_confidence_auto_needs_review(self):
        """低置信度自动 needs_review"""
        req = make_request()
        resp = make_response(req, confidence=0.3, needs_review=False)
        result = self.validator.validate(req, resp)
        self.assertTrue(result.needs_review)

    def test_conflict_with_deterministic(self):
        """分类冲突自动 needs_review"""
        req = make_request()
        resp = make_response(
            req, category="nature", subcategory="tree",
            role="none",
        )
        det_result = {"category": "architecture", "subcategory": "wall"}
        result = self.validator.validate(req, resp, deterministic_result=det_result)
        self.assertTrue(result.conflicts_with_deterministic)
        self.assertTrue(result.needs_review)
        self.assertIsNotNone(result.conflict_description)

    def test_no_conflict_when_deterministic_matches(self):
        """AI 与规则分类一致时无冲突"""
        req = make_request()
        resp = make_response(req, category="architecture", subcategory="wall")
        det_result = {"category": "architecture", "subcategory": "wall"}
        result = self.validator.validate(req, resp, deterministic_result=det_result)
        self.assertFalse(result.conflicts_with_deterministic)


if __name__ == "__main__":
    unittest.main()
