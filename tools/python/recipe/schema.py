"""
Phase 5 — Recipe Schema 验证

基于 recipe_v1.json Schema 的数据验证，不依赖 jsonschema 库。
"""

import os
import json
from typing import Dict, Any, List, Tuple

from recipe.models import (
    PlacementMode, ModuleRole, RecipeCategory, CollisionPolicy,
)
from recipe.exceptions import RecipeValidationError


# Schema 文件路径
_SCHEMA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "schemas",
)


def load_recipe_schema() -> Dict[str, Any]:
    """加载 recipe_v1.json Schema"""
    schema_path = os.path.join(_SCHEMA_DIR, "recipe_v1.json")
    with open(schema_path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_recipe_data(data: Dict[str, Any]) -> None:
    """
    验证 Recipe 数据字典是否符合 recipe_v1.json Schema。
    不依赖 jsonschema 库，手动实现关键验证逻辑。

    Raises:
        RecipeValidationError: 验证失败时抛出
    """
    if not isinstance(data, dict):
        raise RecipeValidationError("Recipe data must be a dictionary")

    # 必填字段
    required = ["schema_version", "recipe_id", "display_name", "coordinate_frame", "modules"]
    for field_name in required:
        if field_name not in data:
            raise RecipeValidationError(
                f"Missing required field: '{field_name}'",
                field=field_name,
            )

    # schema_version
    if data["schema_version"] != "1.0":
        raise RecipeValidationError(
            f"schema_version must be '1.0', got '{data['schema_version']}'",
            field="schema_version",
        )

    # recipe_id
    recipe_id = data["recipe_id"]
    if not isinstance(recipe_id, str) or len(recipe_id) < 8 or len(recipe_id) > 160:
        raise RecipeValidationError(
            "recipe_id must be 8-160 characters",
            field="recipe_id",
        )

    # display_name
    display_name = data["display_name"]
    if not isinstance(display_name, str) or len(display_name) > 256:
        raise RecipeValidationError(
            "display_name must be a string (max 256 chars)",
            field="display_name",
        )

    # coordinate_frame
    if data["coordinate_frame"] not in ("godot_y_up_meters",):
        raise RecipeValidationError(
            f"coordinate_frame must be 'godot_y_up_meters', got '{data['coordinate_frame']}'",
            field="coordinate_frame",
        )

    # category (optional)
    if "category" in data and data["category"]:
        if data["category"] not in RecipeCategory.ALL:
            raise RecipeValidationError(
                f"Invalid category: '{data['category']}'",
                field="category",
            )

    # version (optional)
    if "version" in data and data["version"]:
        import re
        if not re.match(r"^[0-9]+\.[0-9]+\.[0-9]+$", data["version"]):
            raise RecipeValidationError(
                f"version must match pattern 'X.Y.Z', got '{data['version']}'",
                field="version",
            )

    # modules
    modules = data["modules"]
    if not isinstance(modules, list):
        raise RecipeValidationError("modules must be an array", field="modules")

    if len(modules) == 0:
        raise RecipeValidationError("modules must have at least 1 entry", field="modules")

    module_ids = set()
    for i, mod in enumerate(modules):
        _validate_module_entry(mod, i, module_ids)

    # root_module_id (optional)
    if "root_module_id" in data and data["root_module_id"]:
        if data["root_module_id"] not in module_ids:
            raise RecipeValidationError(
                f"root_module_id '{data['root_module_id']}' not found in modules",
                field="root_module_id",
            )

    # collision_policy (optional)
    if "collision_policy" in data and data["collision_policy"]:
        if data["collision_policy"] not in CollisionPolicy.ALL:
            raise RecipeValidationError(
                f"Invalid collision_policy: '{data['collision_policy']}'",
                field="collision_policy",
            )


def _validate_module_entry(mod: Dict[str, Any], index: int, module_ids: set) -> None:
    """验证单个 module_entry"""
    prefix = f"modules[{index}]"

    required = ["module_id", "asset_id", "placement", "role"]
    for field_name in required:
        if field_name not in mod:
            raise RecipeValidationError(
                f"{prefix}: missing required field '{field_name}'",
                field=f"{prefix}.{field_name}",
            )

    # module_id
    module_id = mod["module_id"]
    if not isinstance(module_id, str) or len(module_id) < 1 or len(module_id) > 100:
        raise RecipeValidationError(
            f"{prefix}: module_id must be 1-100 characters",
            field=f"{prefix}.module_id",
        )
    if module_id in module_ids:
        raise RecipeValidationError(
            f"{prefix}: duplicate module_id '{module_id}'",
            field=f"{prefix}.module_id",
        )
    module_ids.add(module_id)

    # asset_id
    asset_id = mod["asset_id"]
    if not isinstance(asset_id, str) or len(asset_id) < 8:
        raise RecipeValidationError(
            f"{prefix}: asset_id must be at least 8 characters",
            field=f"{prefix}.asset_id",
        )

    # role
    role = mod["role"]
    if role not in ModuleRole.ALL:
        raise RecipeValidationError(
            f"{prefix}: invalid role '{role}'",
            field=f"{prefix}.role",
        )

    # placement
    _validate_placement(mod["placement"], prefix)

    # connector_constraints (optional)
    if "connector_constraints" in mod:
        constraints = mod["connector_constraints"]
        if not isinstance(constraints, list):
            raise RecipeValidationError(
                f"{prefix}: connector_constraints must be an array",
                field=f"{prefix}.connector_constraints",
            )
        for j, cc in enumerate(constraints):
            _validate_connector_constraint(cc, f"{prefix}.connector_constraints[{j}]")


def _validate_placement(placement: Dict[str, Any], prefix: str) -> None:
    """验证 placement 对象"""
    if not isinstance(placement, dict):
        raise RecipeValidationError(
            f"{prefix}.placement must be an object",
            field=f"{prefix}.placement",
        )

    if "mode" not in placement:
        raise RecipeValidationError(
            f"{prefix}.placement: missing required field 'mode'",
            field=f"{prefix}.placement.mode",
        )

    mode = placement["mode"]
    if mode not in PlacementMode.ALL:
        raise RecipeValidationError(
            f"{prefix}.placement: invalid mode '{mode}'",
            field=f"{prefix}.placement.mode",
        )

    if mode == PlacementMode.EXPLICIT:
        if "position_m" not in placement:
            raise RecipeValidationError(
                f"{prefix}.placement: explicit mode requires position_m",
                field=f"{prefix}.placement.position_m",
            )
        _validate_vector3(placement.get("position_m"), f"{prefix}.placement.position_m")
        if "rotation_deg" in placement:
            _validate_vector3(placement.get("rotation_deg"), f"{prefix}.placement.rotation_deg")
        if "scale" in placement:
            _validate_positive_vector3(placement.get("scale"), f"{prefix}.placement.scale")

    elif mode == PlacementMode.CONNECTOR_ATTACH:
        if not placement.get("source_connector_id"):
            raise RecipeValidationError(
                f"{prefix}.placement: connector_attach mode requires source_connector_id",
                field=f"{prefix}.placement.source_connector_id",
            )
        if not placement.get("target_connector_id"):
            raise RecipeValidationError(
                f"{prefix}.placement: connector_attach mode requires target_connector_id",
                field=f"{prefix}.placement.target_connector_id",
            )


def _validate_connector_constraint(cc: Dict[str, Any], prefix: str) -> None:
    """验证 connector_constraint 对象"""
    required = ["source_connector_id", "target_module_id", "target_connector_id"]
    for field_name in required:
        if field_name not in cc:
            raise RecipeValidationError(
                f"{prefix}: missing required field '{field_name}'",
                field=f"{prefix}.{field_name}",
            )


def _validate_vector3(value: Any, prefix: str) -> None:
    """验证 vector3（3个数字的数组）"""
    if not isinstance(value, list) or len(value) != 3:
        raise RecipeValidationError(
            f"{prefix} must be an array of 3 numbers",
            field=prefix,
        )
    for v in value:
        if not isinstance(v, (int, float)):
            raise RecipeValidationError(
                f"{prefix} must contain only numbers",
                field=prefix,
            )


def _validate_positive_vector3(value: Any, prefix: str) -> None:
    """验证 positive_vector3（3个正数的数组）"""
    _validate_vector3(value, prefix)
    for v in value:
        if v <= 0:
            raise RecipeValidationError(
                f"{prefix} must contain only positive numbers",
                field=prefix,
            )
