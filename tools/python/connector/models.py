"""
Phase 4 — Connector 数据模型

与 asset_manifest_v2.json 中 $defs.connector 定义一致。
Connector 数据存储在 Manifest 的 connectors 数组中。
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


# ============================================================================
# 枚举常量（使用字符串常量而非 Enum，便于 JSON 序列化）
# ============================================================================

class ConnectorType:
    """Connector 类型枚举"""
    WALL_EDGE = "wall_edge"
    WALL_TOP = "wall_top"
    WALL_BOTTOM = "wall_bottom"
    DOOR_OPENING = "door_opening"
    WINDOW_OPENING = "window_opening"
    FLOOR_EDGE = "floor_edge"
    ROOF_EDGE = "roof_edge"
    ROAD_EDGE = "road_edge"
    GENERIC_ATTACH = "generic_attach"

    ALL = frozenset({
        WALL_EDGE, WALL_TOP, WALL_BOTTOM, DOOR_OPENING,
        WINDOW_OPENING, FLOOR_EDGE, ROOF_EDGE, ROAD_EDGE,
        GENERIC_ATTACH,
    })


class Provenance:
    """Connector 来源枚举"""
    MANUAL = "manual"
    RULE_GENERATED = "rule_generated"
    AI_SUGGESTED = "ai_suggested"

    ALL = frozenset({MANUAL, RULE_GENERATED, AI_SUGGESTED})


class ReviewStatus:
    """Connector 审核状态枚举"""
    UNREVIEWED = "unreviewed"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"

    ALL = frozenset({UNREVIEWED, NEEDS_REVIEW, APPROVED, REJECTED})


# ============================================================================
# Connector 数据模型
# ============================================================================

@dataclass
class Connector:
    """
    Connector 数据模型，与 asset_manifest_v2.json $defs.connector 一致。

    Connector 表示 3D 资产上的一个连接点，包含位置、方向、尺寸和兼容性信息。
    local_position 和 local_rotation_deg 使用资产局部坐标系（分析坐标系，+Z up）。
    Connector 框架约定：+Y 为上方向，-Z 为向外/前方方向（法线）。
    """

    connector_id: str
    type: str
    local_position: List[float]  # [x, y, z] 在 Asset local 坐标系中
    local_rotation_deg: List[float]  # [rx, ry, rz] Euler 角度（degrees）
    provenance: str = Provenance.RULE_GENERATED
    confidence: float = 0.5
    review_status: str = ReviewStatus.NEEDS_REVIEW
    compatibility_tags: Optional[List[str]] = None
    profile: Optional[Dict[str, float]] = None  # {width_m, height_m, depth_m}
    notes: str = ""

    def to_dict(self) -> Dict:
        """转换为字典格式（用于 Manifest 存储）"""
        result = {
            "connector_id": self.connector_id,
            "type": self.type,
            "local_position": list(self.local_position),
            "local_rotation_deg": list(self.local_rotation_deg),
            "provenance": self.provenance,
            "confidence": self.confidence,
            "review_status": self.review_status,
        }
        if self.compatibility_tags is not None:
            result["compatibility_tags"] = list(self.compatibility_tags)
        if self.profile is not None:
            result["profile"] = dict(self.profile)
        if self.notes:
            result["notes"] = self.notes
        return result

    @classmethod
    def from_dict(cls, data: Dict) -> "Connector":
        """从字典创建 Connector 实例"""
        return cls(
            connector_id=data["connector_id"],
            type=data["type"],
            local_position=list(data["local_position"]),
            local_rotation_deg=list(data["local_rotation_deg"]),
            provenance=data.get("provenance", Provenance.RULE_GENERATED),
            confidence=data.get("confidence", 0.5),
            review_status=data.get("review_status", ReviewStatus.NEEDS_REVIEW),
            compatibility_tags=data.get("compatibility_tags"),
            profile=data.get("profile"),
            notes=data.get("notes", ""),
        )

    def __post_init__(self):
        """创建后验证基本约束"""
        if not self.connector_id or len(self.connector_id) > 100:
            raise ValueError(
                f"connector_id must be 1-100 characters, got: '{self.connector_id}'"
            )
        if self.type not in ConnectorType.ALL:
            raise ValueError(
                f"Invalid type '{self.type}'. Valid: {sorted(ConnectorType.ALL)}"
            )
        if self.provenance not in Provenance.ALL:
            raise ValueError(
                f"Invalid provenance '{self.provenance}'. Valid: {sorted(Provenance.ALL)}"
            )
        if self.review_status not in ReviewStatus.ALL:
            raise ValueError(
                f"Invalid review_status '{self.review_status}'. Valid: {sorted(ReviewStatus.ALL)}"
            )
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(
                f"confidence must be 0.0-1.0, got: {self.confidence}"
            )
        if len(self.local_position) != 3:
            raise ValueError(
                f"local_position must be 3 elements, got: {len(self.local_position)}"
            )
        if len(self.local_rotation_deg) != 3:
            raise ValueError(
                f"local_rotation_deg must be 3 elements, got: {len(self.local_rotation_deg)}"
            )
