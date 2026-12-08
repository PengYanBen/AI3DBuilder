"""
Phase 5 — Recipe 数据模型

定义 Recipe、RecipeModule、Placement、ConnectorConstraint 等 dataclass，
与 recipe_v1.json Schema 对齐。
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any


# ========================================================================
# 常量
# ========================================================================

class PlacementMode:
    EXPLICIT = "explicit"
    CONNECTOR_ATTACH = "connector_attach"
    ALL = frozenset({"explicit", "connector_attach"})


class ModuleRole:
    WALL = "wall"
    WALL_CORNER = "wall_corner"
    DOOR = "door"
    WINDOW = "window"
    FLOOR = "floor"
    FOUNDATION = "foundation"
    ROOF = "roof"
    COLUMN = "column"
    STAIRS = "stairs"
    PROP = "prop"
    OTHER = "other"
    ALL = frozenset({
        "wall", "wall_corner", "door", "window",
        "floor", "foundation", "roof", "column", "stairs", "prop", "other",
    })


class RecipeCategory:
    BUILDING = "building"
    INTERIOR = "interior"
    EXTERIOR = "exterior"
    LANDSCAPE = "landscape"
    INFRASTRUCTURE = "infrastructure"
    CUSTOM = "custom"
    ALL = frozenset({
        "building", "interior", "exterior",
        "landscape", "infrastructure", "custom",
    })


class CollisionPolicy:
    NONE = "none"
    FROM_SOURCE = "from_source"
    GENERATED = "generated"
    MIXED = "mixed"
    ALL = frozenset({"none", "from_source", "generated", "mixed"})


# ========================================================================
# 数据模型
# ========================================================================

@dataclass
class ConnectorConstraint:
    """模块间的 Connector 连接约束"""

    source_connector_id: str       # 当前模块的 Connector ID
    target_module_id: str          # 目标模块的 ID
    target_connector_id: str       # 目标模块的 Connector ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_connector_id": self.source_connector_id,
            "target_module_id": self.target_module_id,
            "target_connector_id": self.target_connector_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ConnectorConstraint":
        return cls(
            source_connector_id=data["source_connector_id"],
            target_module_id=data["target_module_id"],
            target_connector_id=data["target_connector_id"],
        )


@dataclass
class Placement:
    """模块的放置方式"""

    mode: str = PlacementMode.EXPLICIT
    position_m: Optional[List[float]] = None      # [x, y, z]
    rotation_deg: Optional[List[float]] = None     # [rx, ry, rz]
    scale: Optional[List[float]] = None            # [sx, sy, sz]
    source_connector_id: str = ""                  # connector_attach: 当前模块的 Connector
    target_connector_id: str = ""                  # connector_attach: 目标模块的 Connector

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {"mode": self.mode}
        if self.position_m is not None:
            result["position_m"] = list(self.position_m)
        if self.rotation_deg is not None:
            result["rotation_deg"] = list(self.rotation_deg)
        if self.scale is not None:
            result["scale"] = list(self.scale)
        if self.source_connector_id:
            result["source_connector_id"] = self.source_connector_id
        if self.target_connector_id:
            result["target_connector_id"] = self.target_connector_id
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Placement":
        return cls(
            mode=data.get("mode", PlacementMode.EXPLICIT),
            position_m=data.get("position_m"),
            rotation_deg=data.get("rotation_deg"),
            scale=data.get("scale"),
            source_connector_id=data.get("source_connector_id", ""),
            target_connector_id=data.get("target_connector_id", ""),
        )


@dataclass
class RecipeModule:
    """Recipe 中的模块条目"""

    module_id: str                                 # Recipe 内唯一标识
    asset_id: str                                  # 对应的 Manifest 资产 ID
    placement: Placement                           # 放置方式
    role: str = ModuleRole.OTHER                   # 模块角色
    connector_constraints: List[ConnectorConstraint] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "module_id": self.module_id,
            "asset_id": self.asset_id,
            "placement": self.placement.to_dict(),
            "role": self.role,
        }
        if self.connector_constraints:
            result["connector_constraints"] = [
                c.to_dict() for c in self.connector_constraints
            ]
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RecipeModule":
        constraints = [
            ConnectorConstraint.from_dict(c)
            for c in data.get("connector_constraints", [])
        ]
        return cls(
            module_id=data["module_id"],
            asset_id=data["asset_id"],
            placement=Placement.from_dict(data["placement"]),
            role=data.get("role", ModuleRole.OTHER),
            connector_constraints=constraints,
        )


@dataclass
class Recipe:
    """完整的 Recipe 定义"""

    recipe_id: str
    display_name: str
    coordinate_frame: str = "godot_y_up_meters"
    modules: List[RecipeModule] = field(default_factory=list)
    description: str = ""
    category: str = ""
    version: str = "1.0.0"
    root_module_id: str = ""                       # 空字符串表示自动推断
    footprint_m: Optional[List[float]] = None
    floor_count: Optional[int] = None
    floor_height_m: Optional[float] = None
    constraints: List[Dict[str, str]] = field(default_factory=list)
    parameters: Dict[str, str] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    material_overrides: List[Dict[str, Any]] = field(default_factory=list)
    collision_policy: str = CollisionPolicy.NONE
    validation_requirements: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "schema_version": "1.0",
            "recipe_id": self.recipe_id,
            "display_name": self.display_name,
            "coordinate_frame": self.coordinate_frame,
            "modules": [m.to_dict() for m in self.modules],
        }
        if self.description:
            result["description"] = self.description
        if self.category:
            result["category"] = self.category
        if self.version:
            result["version"] = self.version
        if self.root_module_id:
            result["root_module_id"] = self.root_module_id
        if self.footprint_m is not None:
            result["footprint_m"] = list(self.footprint_m)
        if self.floor_count is not None:
            result["floor_count"] = self.floor_count
        if self.floor_height_m is not None:
            result["floor_height_m"] = self.floor_height_m
        if self.constraints:
            result["constraints"] = list(self.constraints)
        if self.parameters:
            result["parameters"] = dict(self.parameters)
        if self.metadata:
            result["metadata"] = dict(self.metadata)
        if self.material_overrides:
            result["material_overrides"] = list(self.material_overrides)
        if self.collision_policy != CollisionPolicy.NONE:
            result["collision_policy"] = self.collision_policy
        if self.validation_requirements:
            result["validation_requirements"] = list(self.validation_requirements)
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Recipe":
        modules = [
            RecipeModule.from_dict(m)
            for m in data.get("modules", [])
        ]
        return cls(
            recipe_id=data["recipe_id"],
            display_name=data["display_name"],
            coordinate_frame=data.get("coordinate_frame", "godot_y_up_meters"),
            modules=modules,
            description=data.get("description", ""),
            category=data.get("category", ""),
            version=data.get("version", "1.0.0"),
            root_module_id=data.get("root_module_id", ""),
            footprint_m=data.get("footprint_m"),
            floor_count=data.get("floor_count"),
            floor_height_m=data.get("floor_height_m"),
            constraints=data.get("constraints", []),
            parameters=data.get("parameters", {}),
            metadata=data.get("metadata", {}),
            material_overrides=data.get("material_overrides", []),
            collision_policy=data.get("collision_policy", CollisionPolicy.NONE),
            validation_requirements=data.get("validation_requirements", []),
        )

    def get_module(self, module_id: str) -> Optional[RecipeModule]:
        """按 module_id 查找模块"""
        for m in self.modules:
            if m.module_id == module_id:
                return m
        return None

    def get_root_module(self) -> RecipeModule:
        """获取根模块：优先使用 root_module_id，否则找第一个 explicit placement"""
        if self.root_module_id:
            m = self.get_module(self.root_module_id)
            if m is not None:
                return m
        for m in self.modules:
            if m.placement.mode == PlacementMode.EXPLICIT:
                return m
        if self.modules:
            return self.modules[0]
        raise ValueError("Recipe has no modules")
