"""
Phase 5 — Composition Result 数据结构

定义组合结果的统一数据结构，包括 Placement、Connection、CompositionResult。
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
import uuid


class CompositionStatus:
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    ALL = frozenset({"success", "partial", "failed"})


class ConnectionStatus:
    CONNECTED = "connected"
    FAILED = "failed"
    SKIPPED = "skipped"
    ALL = frozenset({"connected", "failed", "skipped"})


@dataclass
class Placement:
    """单个资产在组合场景中的放置信息"""

    module_id: str                                  # Recipe 中的模块 ID
    asset_id: str                                   # 资产 ID
    role: str                                       # 模块角色
    position: List[float]                           # [x, y, z] 世界坐标
    rotation: List[float]                           # [rx, ry, rz] Euler degrees
    scale: List[float]                              # [sx, sy, sz]
    world_transform: Optional[List[List[float]]] = None  # 4x4 世界变换矩阵

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "module_id": self.module_id,
            "asset_id": self.asset_id,
            "role": self.role,
            "position": list(self.position),
            "rotation": list(self.rotation),
            "scale": list(self.scale),
        }
        if self.world_transform is not None:
            result["world_transform"] = [list(row) for row in self.world_transform]
        return result


@dataclass
class ConnectionRecord:
    """资产之间的连接记录"""

    source_module_id: str
    target_module_id: str
    source_asset_id: str
    target_asset_id: str
    source_connector_id: str
    target_connector_id: str
    status: str = ConnectionStatus.CONNECTED
    error: str = ""
    match_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_module_id": self.source_module_id,
            "target_module_id": self.target_module_id,
            "source_asset_id": self.source_asset_id,
            "target_asset_id": self.target_asset_id,
            "source_connector_id": self.source_connector_id,
            "target_connector_id": self.target_connector_id,
            "status": self.status,
            "error": self.error,
            "match_score": round(self.match_score, 4),
        }


@dataclass
class IssueRecord:
    """组合过程中的问题记录"""

    severity: str       # "error", "warning", "info"
    code: str           # 问题代码
    message: str        # 问题描述
    module_id: str = "" # 相关模块 ID

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }
        if self.module_id:
            result["module_id"] = self.module_id
        return result


@dataclass
class CompositionResult:
    """完整的组合结果"""

    recipe_id: str
    status: str = CompositionStatus.SUCCESS
    placements: List[Placement] = field(default_factory=list)
    connections: List[ConnectionRecord] = field(default_factory=list)
    issues: List[IssueRecord] = field(default_factory=list)
    statistics: Dict[str, Any] = field(default_factory=dict)
    composition_id: str = ""

    def __post_init__(self):
        if not self.statistics:
            self.statistics = {
                "total_modules": 0,
                "placed_modules": 0,
                "total_connections": 0,
                "connected": 0,
                "failed": 0,
                "skipped": 0,
            }
        if not self.composition_id:
            self.composition_id = f"comp_{self.recipe_id}_{uuid.uuid4().hex[:8]}"

    def to_dict(self) -> Dict[str, Any]:
        # 更新统计
        self.statistics = {
            "total_modules": len(self.placements),
            "placed_modules": len(self.placements),
            "total_connections": len(self.connections),
            "connected": sum(1 for c in self.connections if c.status == ConnectionStatus.CONNECTED),
            "failed": sum(1 for c in self.connections if c.status == ConnectionStatus.FAILED),
            "skipped": sum(1 for c in self.connections if c.status == ConnectionStatus.SKIPPED),
        }

        return {
            "composition_id": self.composition_id,
            "recipe_id": self.recipe_id,
            "status": self.status,
            "placements": [p.to_dict() for p in self.placements],
            "connections": [c.to_dict() for c in self.connections],
            "issues": [i.to_dict() for i in self.issues],
            "statistics": self.statistics,
        }

    def add_error(self, code: str, message: str, module_id: str = "") -> None:
        """添加错误"""
        self.issues.append(IssueRecord(severity="error", code=code, message=message, module_id=module_id))
        if self.status == CompositionStatus.SUCCESS:
            self.status = CompositionStatus.FAILED

    def add_warning(self, code: str, message: str, module_id: str = "") -> None:
        """添加警告"""
        self.issues.append(IssueRecord(severity="warning", code=code, message=message, module_id=module_id))
        if self.status == CompositionStatus.SUCCESS:
            self.status = CompositionStatus.PARTIAL
