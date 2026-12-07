"""
Phase 3 Task 5 — Classification Decision

分类决策：对候选的 accept/reject/override/restore 操作。

关键约束：
- Decision 是对 Candidate 的操作，不是独立分类
- accept: 将候选提升为正式分类
- reject: 拒绝候选，不影响正式分类
- override: 用新候选替换当前正式分类
- restore: 恢复到之前的分类状态（必须创建新事件）
- 被 reject 的候选不能成为当前分类
- 已确认的人工分类不能被 AI/Rule 自动覆盖
"""

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, Optional


class DecisionType(str, Enum):
    """决策类型枚举"""

    ACCEPT = "accept"
    REJECT = "reject"
    OVERRIDE = "override"
    RESTORE = "restore"


class ClassificationDecision:
    """
    分类决策数据结构。

    属性：
        decision_id: 唯一标识
        asset_key: 逻辑资产身份
        candidate_id: 被决策的候选 ID
        decision_type: 决策类型（accept/reject/override/restore）
        previous_classification: 决策前的分类（Optional）
        resulting_classification: 决策后的分类
        reason: 决策原因
        created_at: 创建时间（ISO 8601 UTC）
        actor_type: 决策者类型（system/human）
        metadata: 额外元数据
    """

    def __init__(
        self,
        asset_key: str,
        candidate_id: str,
        decision_type: DecisionType,
        previous_classification: Optional[Dict] = None,
        resulting_classification: Optional[Dict] = None,
        reason: str = "",
        created_at: str = "",
        actor_type: str = "system",
        metadata: Optional[Dict] = None,
        decision_id: str = "",
    ):
        self.asset_key = asset_key
        self.candidate_id = candidate_id
        self.decision_type = (
            decision_type
            if isinstance(decision_type, DecisionType)
            else DecisionType(decision_type)
        )
        self.previous_classification = previous_classification
        self.resulting_classification = resulting_classification or {}
        self.reason = reason
        self.created_at = created_at or datetime.now(timezone.utc).isoformat()
        self.actor_type = actor_type
        self.metadata = metadata if metadata is not None else {}
        self.decision_id = decision_id or self._generate_id()

    def _generate_id(self) -> str:
        """生成 decision_id — 基于内容的确定性哈希"""
        content = {
            "asset_key": self.asset_key,
            "candidate_id": self.candidate_id,
            "decision_type": self.decision_type.value,
            "created_at": self.created_at,
        }
        raw = json.dumps(content, sort_keys=True)
        h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"dec_{h}"

    def to_dict(self) -> Dict:
        """转换为字典，用于持久化"""
        return {
            "decision_id": self.decision_id,
            "asset_key": self.asset_key,
            "candidate_id": self.candidate_id,
            "decision_type": self.decision_type.value,
            "previous_classification": self.previous_classification,
            "resulting_classification": self.resulting_classification,
            "reason": self.reason,
            "created_at": self.created_at,
            "actor_type": self.actor_type,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ClassificationDecision":
        """从字典重建 Decision"""
        return cls(
            decision_id=data.get("decision_id", ""),
            asset_key=data.get("asset_key", ""),
            candidate_id=data.get("candidate_id", ""),
            decision_type=DecisionType(data.get("decision_type", "accept")),
            previous_classification=data.get("previous_classification"),
            resulting_classification=data.get("resulting_classification", {}),
            reason=data.get("reason", ""),
            created_at=data.get("created_at", ""),
            actor_type=data.get("actor_type", "system"),
            metadata=data.get("metadata", {}),
        )

    def __eq__(self, other) -> bool:
        if not isinstance(other, ClassificationDecision):
            return False
        return self.decision_id == other.decision_id

    def __repr__(self) -> str:
        return (
            f"ClassificationDecision(id={self.decision_id!r}, "
            f"asset_key={self.asset_key!r}, "
            f"type={self.decision_type.value!r}, "
            f"candidate={self.candidate_id!r})"
        )
