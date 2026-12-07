"""
Phase 3 — Classification Result

分类结果数据结构。确定性分类器、AI 分类器和人工审核都使用此结构保存结果。

关键约束：
- confidence 是规则置信评分（0.0-1.0），不是 AI 概率
- matched_rules 必须能够解释每个分类结果
- 相同输入、相同规则版本必须得到相同结果
"""

from typing import Dict, List, Optional


class ClassificationResult:
    """
    分类结果数据结构。

    属性：
        category: 主分类（必须来自 taxonomy v1.0）
        subcategory: 子分类（必须属于对应 category）
        role: 组装角色（必须来自 taxonomy v1.0）
        tags: 标签列表（自由文本，但受长度限制）
        facade_orientation: 立面朝向（unknown/north/south/east/west）
        confidence: 规则置信评分（0.0-1.0），不是 AI 概率
        matched_rules: 匹配的规则列表，每条规则包含规则名和贡献分数
        needs_review: 是否需要人工审核
        classifier_name: 分类器名称
        classifier_version: 分类器版本
        provenance: 分类来源（rules/ai/hybrid/human/unknown）
        evidence: 证据列表（人类可读的说明字符串）
        conflicts: 冲突规则列表（多条规则指向不同分类时记录）
    """

    def __init__(
        self,
        category: str = "other",
        subcategory: str = "unknown",
        role: str = "none",
        tags: Optional[List[str]] = None,
        facade_orientation: str = "unknown",
        confidence: float = 0.0,
        matched_rules: Optional[List[Dict]] = None,
        needs_review: bool = True,
        classifier_name: str = "",
        classifier_version: str = "",
        provenance: str = "rules",
        evidence: Optional[List[str]] = None,
        conflicts: Optional[List[Dict]] = None,
    ):
        self.category = category
        self.subcategory = subcategory
        self.role = role
        self.tags = tags if tags is not None else []
        self.facade_orientation = facade_orientation
        self.confidence = max(0.0, min(1.0, confidence))
        self.matched_rules = matched_rules if matched_rules is not None else []
        self.needs_review = needs_review
        self.classifier_name = classifier_name
        self.classifier_version = classifier_version
        self.provenance = provenance
        self.evidence = evidence if evidence is not None else []
        self.conflicts = conflicts if conflicts is not None else []

    def to_dict(self) -> Dict:
        """转换为字典，用于写入 Manifest JSON"""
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
            "provenance": self.provenance,
            "evidence": self.evidence,
            "conflicts": self.conflicts,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ClassificationResult":
        """从字典创建 ClassificationResult"""
        return cls(
            category=data.get("category", "other"),
            subcategory=data.get("subcategory", "unknown"),
            role=data.get("role", "none"),
            tags=data.get("tags", []),
            facade_orientation=data.get("facade_orientation", "unknown"),
            confidence=data.get("confidence", 0.0),
            matched_rules=data.get("matched_rules", []),
            needs_review=data.get("needs_review", True),
            classifier_name=data.get("classifier_name", ""),
            classifier_version=data.get("classifier_version", ""),
            provenance=data.get("provenance", "rules"),
            evidence=data.get("evidence", []),
            conflicts=data.get("conflicts", []),
        )

    def __eq__(self, other) -> bool:
        if not isinstance(other, ClassificationResult):
            return False
        return (
            self.category == other.category
            and self.subcategory == other.subcategory
            and self.role == other.role
            and sorted(self.tags) == sorted(other.tags)
            and self.facade_orientation == other.facade_orientation
            and abs(self.confidence - other.confidence) < 1e-9
            and self.matched_rules == other.matched_rules
            and self.needs_review == other.needs_review
            and self.classifier_name == other.classifier_name
            and self.classifier_version == other.classifier_version
            and self.provenance == other.provenance
            and self.evidence == other.evidence
            and self.conflicts == other.conflicts
        )

    def __repr__(self) -> str:
        return (
            f"ClassificationResult(category={self.category!r}, "
            f"subcategory={self.subcategory!r}, role={self.role!r}, "
            f"confidence={self.confidence:.2f}, "
            f"matched_rules={len(self.matched_rules)}, "
            f"needs_review={self.needs_review})"
        )