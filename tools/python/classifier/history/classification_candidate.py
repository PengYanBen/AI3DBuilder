"""
Phase 3 Task 5 — Classification Candidate

分类候选：来自 Rule/AI/Human 的分类提议。

关键约束：
- Candidate 不是正式分类，仅是提议
- 需要经过 Decision（accept/reject/override）才能成为正式分类
- 每个 Candidate 记录其来源、置信度、证据和输入指纹
- 相同输入 + 相同规则版本 = 相同 Candidate（确定性要求）
"""

import hashlib
import json
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .classification_source import ClassificationSource


class ClassificationCandidate:
    """
    分类候选数据结构。

    属性：
        candidate_id: 唯一标识
        asset_key: 逻辑资产身份（hash(library_id + relative_path)）
        asset_id: 内容版本身份（hash(library_id + relative_path + sha256[:16])）
        source: 分类来源（rules / ai / human）
        category: 主分类（必须来自 taxonomy v1.0）
        subcategory: 子分类
        role: 组装角色
        facade_orientation: 立面朝向
        confidence: 规则置信评分（0.0-1.0）
        tags: 标签列表
        needs_review: 是否需要人工审核
        evidence: 证据列表
        matched_rules: 匹配规则列表
        conflicts: 冲突规则列表
        provider_name: AI provider 名称（仅 AI 来源）
        model_name: AI model 名称（仅 AI 来源）
        model_version: AI model 版本（仅 AI 来源）
        classifier_name: 分类器名称
        classifier_version: 分类器版本
        taxonomy_version: 分类体系版本
        created_at: 创建时间（ISO 8601 UTC）
        input_fingerprint: 输入指纹（用于确定性验证）
        metadata: 额外元数据
    """

    def __init__(
        self,
        asset_key: str,
        asset_id: str,
        source: ClassificationSource,
        category: str = "other",
        subcategory: str = "unknown",
        role: str = "none",
        facade_orientation: str = "unknown",
        confidence: float = 0.0,
        tags: Optional[List[str]] = None,
        needs_review: bool = True,
        evidence: Optional[List[str]] = None,
        matched_rules: Optional[List[Dict]] = None,
        conflicts: Optional[List[Dict]] = None,
        provider_name: str = "",
        model_name: str = "",
        model_version: str = "",
        classifier_name: str = "",
        classifier_version: str = "",
        taxonomy_version: str = "1.0",
        created_at: str = "",
        input_fingerprint: str = "",
        metadata: Optional[Dict] = None,
        candidate_id: str = "",
    ):
        self.asset_key = asset_key
        self.asset_id = asset_id
        self.source = source if isinstance(source, ClassificationSource) else ClassificationSource(source)
        self.category = category
        self.subcategory = subcategory
        self.role = role
        self.facade_orientation = facade_orientation
        self.confidence = max(0.0, min(1.0, confidence))
        self.tags = tags if tags is not None else []
        self.needs_review = needs_review
        self.evidence = evidence if evidence is not None else []
        self.matched_rules = matched_rules if matched_rules is not None else []
        self.conflicts = conflicts if conflicts is not None else []
        self.provider_name = provider_name
        self.model_name = model_name
        self.model_version = model_version
        self.classifier_name = classifier_name
        self.classifier_version = classifier_version
        self.taxonomy_version = taxonomy_version
        self.created_at = created_at or datetime.now(timezone.utc).isoformat()
        self.input_fingerprint = input_fingerprint
        self.metadata = metadata if metadata is not None else {}
        self.candidate_id = candidate_id or self._generate_id()

    def _generate_id(self) -> str:
        """生成 candidate_id — 基于内容的确定性哈希"""
        content = {
            "asset_key": self.asset_key,
            "source": self.source.value,
            "category": self.category,
            "subcategory": self.subcategory,
            "role": self.role,
            "confidence": self.confidence,
            "classifier_name": self.classifier_name,
            "classifier_version": self.classifier_version,
            "input_fingerprint": self.input_fingerprint,
        }
        raw = json.dumps(content, sort_keys=True)
        h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"cand_{h}"

    @classmethod
    def from_classification_result(
        cls,
        result_dict: Dict,
        asset_key: str,
        asset_id: str,
        taxonomy_version: str = "1.0",
        input_fingerprint: str = "",
        provider_name: str = "",
        model_name: str = "",
        model_version: str = "",
        metadata: Optional[Dict] = None,
    ) -> "ClassificationCandidate":
        """
        从 ClassificationResult.to_dict() 输出创建 Candidate。

        这是 Rule/AI → Candidate 的标准转换路径。
        """
        source = ClassificationSource.from_provenance(
            result_dict.get("provenance", "rules")
        )
        return cls(
            asset_key=asset_key,
            asset_id=asset_id,
            source=source,
            category=result_dict.get("category", "other"),
            subcategory=result_dict.get("subcategory", "unknown"),
            role=result_dict.get("role", "none"),
            facade_orientation=result_dict.get("facade_orientation", "unknown"),
            confidence=result_dict.get("confidence", 0.0),
            tags=result_dict.get("tags", []),
            needs_review=result_dict.get("needs_review", True),
            evidence=result_dict.get("evidence", []),
            matched_rules=result_dict.get("matched_rules", []),
            conflicts=result_dict.get("conflicts", []),
            classifier_name=result_dict.get("classifier_name", ""),
            classifier_version=result_dict.get("classifier_version", ""),
            taxonomy_version=taxonomy_version,
            provider_name=provider_name,
            model_name=model_name,
            model_version=model_version,
            input_fingerprint=input_fingerprint,
            metadata=metadata or {},
        )

    def to_dict(self) -> Dict:
        """转换为字典，用于持久化"""
        return {
            "candidate_id": self.candidate_id,
            "asset_key": self.asset_key,
            "asset_id": self.asset_id,
            "source": self.source.value,
            "category": self.category,
            "subcategory": self.subcategory,
            "role": self.role,
            "facade_orientation": self.facade_orientation,
            "confidence": self.confidence,
            "tags": self.tags,
            "needs_review": self.needs_review,
            "evidence": self.evidence,
            "matched_rules": self.matched_rules,
            "conflicts": self.conflicts,
            "provider_name": self.provider_name,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "classifier_name": self.classifier_name,
            "classifier_version": self.classifier_version,
            "taxonomy_version": self.taxonomy_version,
            "created_at": self.created_at,
            "input_fingerprint": self.input_fingerprint,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ClassificationCandidate":
        """从字典重建 Candidate"""
        return cls(
            candidate_id=data.get("candidate_id", ""),
            asset_key=data.get("asset_key", ""),
            asset_id=data.get("asset_id", ""),
            source=ClassificationSource(data.get("source", "rules")),
            category=data.get("category", "other"),
            subcategory=data.get("subcategory", "unknown"),
            role=data.get("role", "none"),
            facade_orientation=data.get("facade_orientation", "unknown"),
            confidence=data.get("confidence", 0.0),
            tags=data.get("tags", []),
            needs_review=data.get("needs_review", True),
            evidence=data.get("evidence", []),
            matched_rules=data.get("matched_rules", []),
            conflicts=data.get("conflicts", []),
            provider_name=data.get("provider_name", ""),
            model_name=data.get("model_name", ""),
            model_version=data.get("model_version", ""),
            classifier_name=data.get("classifier_name", ""),
            classifier_version=data.get("classifier_version", ""),
            taxonomy_version=data.get("taxonomy_version", "1.0"),
            created_at=data.get("created_at", ""),
            input_fingerprint=data.get("input_fingerprint", ""),
            metadata=data.get("metadata", {}),
        )

    def to_classification_result_dict(self) -> Dict:
        """
        转换为 ClassificationResult.from_dict() 兼容的字典。

        这是 Candidate → Manifest classification 字段的转换路径。
        """
        return {
            "category": self.category,
            "subcategory": self.subcategory,
            "role": self.role,
            "tags": self.tags,
            "facade_orientation": self.facade_orientation,
            "confidence": self.confidence,
            "matched_rules": self.matched_rules,
            "needs_review": self.needs_review,
            "classifier_name": self.classifier_name,
            "classifier_version": self.classifier_version,
            "provenance": self.source.value,
            "evidence": self.evidence,
            "conflicts": self.conflicts,
        }

    def __eq__(self, other) -> bool:
        if not isinstance(other, ClassificationCandidate):
            return False
        return self.candidate_id == other.candidate_id

    def __repr__(self) -> str:
        return (
            f"ClassificationCandidate(id={self.candidate_id!r}, "
            f"asset_key={self.asset_key!r}, source={self.source.value!r}, "
            f"category={self.category!r}, subcategory={self.subcategory!r}, "
            f"confidence={self.confidence:.2f})"
        )
