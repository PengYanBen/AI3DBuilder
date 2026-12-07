"""
Phase 3 Task 4 — AI Result Validator

验证 AI 分类响应的合法性。核心安全模块。

验证项目：
1. 身份验证 — request_id 和 asset_id 一致性
2. Taxonomy 验证 — category, subcategory, role, facade_orientation
3. 数值验证 — confidence 范围
4. 数据完整性 — provider_name, model_name, tags, warnings, evidence
5. 低置信度处理 — 低于阈值时 needs_review=True
6. 冲突处理 — AI 结果与 deterministic_result 不同时记录冲突

Validator 只验证格式与合法性，不决定最终类别。
"""

from typing import Optional, Tuple

from .exceptions import AIResponseValidationError
from .models import (
    AIClassificationRequest,
    AIClassificationResponse,
    ValidatedAIClassificationResult,
)


# 默认 AI 审核阈值：低于此值时 needs_review 必须为 True
AI_REVIEW_THRESHOLD = 0.65


class AIResultValidator:
    """
    AI 分类结果验证器。

    用法：
        validator = AIResultValidator(taxonomy)
        result = validator.validate(request, response)
    """

    def __init__(
        self,
        taxonomy,
        review_threshold: float = AI_REVIEW_THRESHOLD,
    ):
        """
        Args:
            taxonomy: ClassificationTaxonomy 实例（已加载）
            review_threshold: AI 审核阈值，低于此值时 needs_review=True
        """
        self.taxonomy = taxonomy
        self.review_threshold = review_threshold

    def validate(
        self,
        request: AIClassificationRequest,
        response: AIClassificationResponse,
        deterministic_result: Optional[dict] = None,
    ) -> ValidatedAIClassificationResult:
        """
        验证 AI 分类响应。

        Args:
            request: 原始请求
            response: AI Provider 返回的响应
            deterministic_result: 确定性分类器结果（可选，用于冲突检测）

        Returns:
            ValidatedAIClassificationResult

        Raises:
            AIResponseValidationError: 验证失败
        """
        warnings = []

        # 1. 身份验证
        self._validate_identity(request, response)

        # 2. Taxonomy 验证
        taxonomy_warnings = self._validate_taxonomy(response)
        warnings.extend(taxonomy_warnings)

        # 3. 数值验证
        self._validate_confidence(response)

        # 4. 数据完整性
        integrity_warnings = self._validate_integrity(response)
        warnings.extend(integrity_warnings)

        # 5. 低置信度处理
        needs_review = response.needs_review
        if response.confidence < self.review_threshold:
            needs_review = True
            warnings.append(
                f"AI confidence {response.confidence:.2f} below review "
                f"threshold {self.review_threshold:.2f}"
            )

        # 6. 冲突检测
        conflicts_with_deterministic = False
        conflict_description = None
        if deterministic_result is not None:
            det_cat = deterministic_result.get("category", "")
            det_sub = deterministic_result.get("subcategory", "")
            if det_cat and det_sub:
                if (response.category != det_cat
                        or response.subcategory != det_sub):
                    conflicts_with_deterministic = True
                    conflict_description = (
                        f"AI result ({response.category}."
                        f"{response.subcategory}) differs from "
                        f"deterministic result ({det_cat}.{det_sub})"
                    )
                    needs_review = True
                    warnings.append(conflict_description)

        return ValidatedAIClassificationResult(
            response=response,
            validation_warnings=tuple(warnings),
            needs_review=needs_review,
            conflicts_with_deterministic=conflicts_with_deterministic,
            conflict_description=conflict_description,
        )

    def _validate_identity(
        self,
        request: AIClassificationRequest,
        response: AIClassificationResponse,
    ) -> None:
        """验证 request_id 和 asset_id 一致性"""
        if response.request_id != request.request_id:
            raise AIResponseValidationError(
                f"request_id mismatch: request={request.request_id}, "
                f"response={response.request_id}"
            )
        if response.asset_id != request.asset_id:
            raise AIResponseValidationError(
                f"asset_id mismatch: request={request.asset_id}, "
                f"response={response.asset_id}"
            )

    def _validate_taxonomy(
        self,
        response: AIClassificationResponse,
    ) -> list:
        """验证 Taxonomy 合法性，返回警告列表"""
        warnings = []

        # category 验证
        if not self.taxonomy.validate_category(response.category):
            raise AIResponseValidationError(
                f"Invalid category: '{response.category}'. "
                f"Valid: {self.taxonomy.get_categories()}"
            )

        # subcategory 验证
        if not self.taxonomy.validate_subcategory(
            response.category, response.subcategory
        ):
            raise AIResponseValidationError(
                f"Invalid subcategory: '{response.subcategory}' "
                f"for category '{response.category}'. "
                f"Valid: {self.taxonomy.get_subcategories(response.category)}"
            )

        # unknown subcategory 只允许 other category
        if response.subcategory == "unknown" and response.category != "other":
            raise AIResponseValidationError(
                f"'unknown' subcategory is only valid for 'other' category, "
                f"not '{response.category}'"
            )

        # role 验证
        if response.role and response.role != "none":
            if not self.taxonomy.validate_role(response.role):
                raise AIResponseValidationError(
                    f"Invalid role: '{response.role}'. "
                    f"Valid: {self.taxonomy.get_roles()}"
                )
            if not self.taxonomy.validate_role_for_category(
                response.role, response.category
            ):
                applicable = self.taxonomy.get_roles_for_category(
                    response.category
                )
                raise AIResponseValidationError(
                    f"Role '{response.role}' is not applicable to "
                    f"category '{response.category}'. "
                    f"Applicable: {applicable}"
                )

        # facade_orientation 验证
        if not self.taxonomy.validate_facade_orientation(
            response.facade_orientation
        ):
            raise AIResponseValidationError(
                f"Invalid facade_orientation: "
                f"'{response.facade_orientation}'. "
                f"Valid: {self.taxonomy.get_facade_orientations()}"
            )

        return warnings

    def _validate_confidence(
        self,
        response: AIClassificationResponse,
    ) -> None:
        """验证 confidence 数值范围"""
        if not isinstance(response.confidence, (int, float)):
            raise AIResponseValidationError(
                f"confidence must be a number, got "
                f"{type(response.confidence).__name__}"
            )

        if response.confidence < 0.0 or response.confidence > 1.0:
            raise AIResponseValidationError(
                f"confidence must be 0.0-1.0, got {response.confidence}"
            )

        # evidence confidence 验证
        for e in response.evidence:
            if e.confidence is not None:
                if e.confidence < 0.0 or e.confidence > 1.0:
                    raise AIResponseValidationError(
                        f"evidence confidence must be 0.0-1.0, "
                        f"got {e.confidence} in evidence: {e}"
                    )

    def _validate_integrity(
        self,
        response: AIClassificationResponse,
    ) -> list:
        """验证数据完整性，返回警告列表"""
        warnings = []

        if not response.provider_name:
            raise AIResponseValidationError(
                "provider_name must not be empty"
            )

        if not response.model_name:
            raise AIResponseValidationError(
                "model_name must not be empty"
            )

        # tags 验证
        for tag in response.tags:
            if not isinstance(tag, str):
                raise AIResponseValidationError(
                    f"Tag must be a string, got {type(tag).__name__}: {tag}"
                )
            if len(tag) > 64:
                warnings.append(
                    f"Tag '{tag[:20]}...' exceeds 64 chars"
                )

        # warnings 验证
        for w in response.warnings:
            if not isinstance(w, str):
                raise AIResponseValidationError(
                    f"Warning must be a string, got {type(w).__name__}: {w}"
                )

        # evidence 验证
        for e in response.evidence:
            if not isinstance(e.evidence_type, str):
                raise AIResponseValidationError(
                    "evidence_type must be a string"
                )
            if not isinstance(e.source, str):
                raise AIResponseValidationError(
                    "evidence source must be a string"
                )
            if not isinstance(e.observation, str):
                raise AIResponseValidationError(
                    "evidence observation must be a string"
                )
            if not isinstance(e.supports, str):
                raise AIResponseValidationError(
                    "evidence supports must be a string"
                )

        return warnings
