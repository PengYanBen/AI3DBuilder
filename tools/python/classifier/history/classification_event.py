"""
Phase 3 Task 5 — Classification Event

分类事件：不可变的历史记录。

关键约束：
- Event 是不可变的（创建后不能修改）
- 每个 Candidate 创建和 Decision 操作都会生成 Event
- Event 用于审计追踪和分类历史查询
- restore 必须创建新事件（不能修改旧事件）
"""

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, Optional

from .classification_source import ClassificationSource


class EventType(str, Enum):
    """事件类型枚举"""

    CANDIDATE_CREATED = "candidate_created"
    CANDIDATE_ACCEPTED = "candidate_accepted"
    CANDIDATE_REJECTED = "candidate_rejected"
    DECISION_OVERRIDDEN = "decision_overridden"
    DECISION_RESTORED = "decision_restored"


class ClassificationEvent:
    """
    分类事件数据结构（不可变）。

    属性：
        event_id: 唯一标识
        asset_key: 逻辑资产身份
        asset_id: 内容版本身份
        event_type: 事件类型
        source: 分类来源
        candidate_id: 关联的候选 ID（Optional）
        decision_id: 关联的决策 ID（Optional）
        previous_classification: 事件前的分类（Optional）
        resulting_classification: 事件后的分类（Optional）
        created_at: 创建时间（ISO 8601 UTC）
        metadata: 额外元数据
        schema_version: 事件 schema 版本
    """

    SCHEMA_VERSION = "1.0"

    def __init__(
        self,
        asset_key: str,
        event_type: EventType,
        source: ClassificationSource,
        asset_id: str = "",
        candidate_id: str = "",
        decision_id: str = "",
        previous_classification: Optional[Dict] = None,
        resulting_classification: Optional[Dict] = None,
        created_at: str = "",
        metadata: Optional[Dict] = None,
        event_id: str = "",
    ):
        self.asset_key = asset_key
        self.asset_id = asset_id
        self.event_type = (
            event_type
            if isinstance(event_type, EventType)
            else EventType(event_type)
        )
        self.source = (
            source
            if isinstance(source, ClassificationSource)
            else ClassificationSource(source)
        )
        self.candidate_id = candidate_id
        self.decision_id = decision_id
        self.previous_classification = previous_classification
        self.resulting_classification = resulting_classification
        self.created_at = created_at or datetime.now(timezone.utc).isoformat()
        self.metadata = metadata if metadata is not None else {}
        self.event_id = event_id or self._generate_id()

    def _generate_id(self) -> str:
        """生成 event_id — 基于内容的确定性哈希"""
        content = {
            "asset_key": self.asset_key,
            "event_type": self.event_type.value,
            "source": self.source.value,
            "candidate_id": self.candidate_id,
            "decision_id": self.decision_id,
            "created_at": self.created_at,
        }
        raw = json.dumps(content, sort_keys=True)
        h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"evt_{h}"

    def to_dict(self) -> Dict:
        """转换为字典，用于持久化"""
        return {
            "event_id": self.event_id,
            "asset_key": self.asset_key,
            "asset_id": self.asset_id,
            "event_type": self.event_type.value,
            "source": self.source.value,
            "candidate_id": self.candidate_id,
            "decision_id": self.decision_id,
            "previous_classification": self.previous_classification,
            "resulting_classification": self.resulting_classification,
            "created_at": self.created_at,
            "metadata": self.metadata,
            "schema_version": self.SCHEMA_VERSION,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ClassificationEvent":
        """从字典重建 Event"""
        return cls(
            event_id=data.get("event_id", ""),
            asset_key=data.get("asset_key", ""),
            asset_id=data.get("asset_id", ""),
            event_type=EventType(data.get("event_type", "candidate_created")),
            source=ClassificationSource(data.get("source", "rules")),
            candidate_id=data.get("candidate_id", ""),
            decision_id=data.get("decision_id", ""),
            previous_classification=data.get("previous_classification"),
            resulting_classification=data.get("resulting_classification"),
            created_at=data.get("created_at", ""),
            metadata=data.get("metadata", {}),
        )

    @classmethod
    def from_candidate(
        cls, candidate: "ClassificationCandidate"
    ) -> "ClassificationEvent":
        """从 Candidate 创建 CANDIDATE_CREATED 事件"""
        return cls(
            asset_key=candidate.asset_key,
            asset_id=candidate.asset_id,
            event_type=EventType.CANDIDATE_CREATED,
            source=candidate.source,
            candidate_id=candidate.candidate_id,
            resulting_classification=candidate.to_classification_result_dict(),
            metadata={
                "category": candidate.category,
                "subcategory": candidate.subcategory,
                "confidence": candidate.confidence,
                "taxonomy_version": candidate.taxonomy_version,
            },
        )

    @classmethod
    def from_decision(
        cls,
        decision: "ClassificationDecision",
        source: ClassificationSource,
        asset_id: str = "",
    ) -> "ClassificationEvent":
        """从 Decision 创建对应事件"""
        event_type_map = {
            "accept": EventType.CANDIDATE_ACCEPTED,
            "reject": EventType.CANDIDATE_REJECTED,
            "override": EventType.DECISION_OVERRIDDEN,
            "restore": EventType.DECISION_RESTORED,
        }
        event_type = event_type_map.get(decision.decision_type.value)
        if event_type is None:
            raise ValueError(
                f"Unknown decision type: {decision.decision_type.value}"
            )
        return cls(
            asset_key=decision.asset_key,
            asset_id=asset_id,
            event_type=event_type,
            source=source,
            candidate_id=decision.candidate_id,
            decision_id=decision.decision_id,
            previous_classification=decision.previous_classification,
            resulting_classification=decision.resulting_classification,
            metadata={
                "reason": decision.reason,
                "actor_type": decision.actor_type,
            },
        )

    def __eq__(self, other) -> bool:
        if not isinstance(other, ClassificationEvent):
            return False
        return self.event_id == other.event_id

    def __repr__(self) -> str:
        return (
            f"ClassificationEvent(id={self.event_id!r}, "
            f"asset_key={self.asset_key!r}, "
            f"type={self.event_type.value!r}, "
            f"source={self.source.value!r})"
        )
