"""
Phase 5 — Recipe / Scene Composer 异常体系

所有 Recipe 和 Composer 操作相关的异常都继承自 RecipeError。
"""


class RecipeError(Exception):
    """Recipe 操作基础异常"""
    pass


class RecipeValidationError(RecipeError):
    """Recipe 数据验证失败时抛出"""

    def __init__(self, message: str, field: str = ""):
        self.field = field
        super().__init__(message)


class RecipeNotFoundError(RecipeError):
    """Recipe 不存在时抛出"""

    def __init__(self, recipe_id: str):
        self.recipe_id = recipe_id
        super().__init__(f"Recipe '{recipe_id}' not found")


class RecipeDuplicateError(RecipeError):
    """Recipe ID 重复时抛出"""

    def __init__(self, recipe_id: str):
        self.recipe_id = recipe_id
        super().__init__(f"Duplicate recipe_id '{recipe_id}'")


class CompositionError(RecipeError):
    """组合过程中发生错误时抛出"""

    def __init__(self, message: str, module_id: str = ""):
        self.module_id = module_id
        super().__init__(message)


class CircularDependencyError(CompositionError):
    """检测到循环依赖时抛出"""

    def __init__(self, cycle: list):
        self.cycle = cycle
        cycle_str = " -> ".join(cycle)
        super().__init__(f"Circular dependency detected: {cycle_str}")


class AssetNotFoundError(CompositionError):
    """Recipe 引用的资产在 Manifest 中不存在时抛出"""

    def __init__(self, asset_id: str, module_id: str = ""):
        self.asset_id = asset_id
        super().__init__(
            f"Asset '{asset_id}' not found in Manifest Repository"
            + (f" (module '{module_id}')" if module_id else ""),
            module_id=module_id,
        )


class NoMatchingConnectorError(CompositionError):
    """没有找到匹配的 Connector 时抛出"""

    def __init__(self, source_module_id: str, target_module_id: str, reason: str = ""):
        self.source_module_id = source_module_id
        self.target_module_id = target_module_id
        msg = f"No matching connector between module '{source_module_id}' and '{target_module_id}'"
        if reason:
            msg += f": {reason}"
        super().__init__(msg)


class ConnectorOccupiedError(CompositionError):
    """Connector 已被占用时抛出"""

    def __init__(self, asset_id: str, connector_id: str, module_id: str = ""):
        self.asset_id = asset_id
        self.connector_id = connector_id
        super().__init__(
            f"Connector '{connector_id}' on asset '{asset_id}' is already occupied"
            + (f" (module '{module_id}')" if module_id else ""),
            module_id=module_id,
        )


class RootModuleError(CompositionError):
    """根模块相关错误"""

    def __init__(self, message: str, module_id: str = ""):
        super().__init__(message, module_id=module_id)
