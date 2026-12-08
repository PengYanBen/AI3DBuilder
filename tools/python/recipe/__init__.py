"""
Phase 5 — Recipe / Scene Composer

组合系统：让 Agent 能够根据资产库中的 3D 模块，通过 Connector 自动匹配、
计算位置和旋转，组合成完整的建筑或场景。

子模块：
- models: Recipe 数据模型
- exceptions: Recipe 异常体系
- schema: Recipe Schema 验证
- repository: Recipe CRUD 操作（JSON + SQLite）
- composition_result: 组合结果数据结构
- composer: Scene Composer 核心引擎
"""

from recipe.models import (
    Recipe, RecipeModule, Placement, ConnectorConstraint,
    PlacementMode, ModuleRole, RecipeCategory, CollisionPolicy,
)
from recipe.exceptions import (
    RecipeError, RecipeValidationError, RecipeNotFoundError,
    RecipeDuplicateError, CompositionError, CircularDependencyError,
    AssetNotFoundError, NoMatchingConnectorError, ConnectorOccupiedError,
    RootModuleError,
)
from recipe.composition_result import (
    CompositionResult, Placement as ResultPlacement,
    ConnectionRecord, IssueRecord,
    CompositionStatus, ConnectionStatus,
)
from recipe.repository import RecipeRepository
from recipe.composer import SceneComposer

__all__ = [
    # Models
    "Recipe", "RecipeModule", "Placement", "ConnectorConstraint",
    "PlacementMode", "ModuleRole", "RecipeCategory", "CollisionPolicy",
    # Exceptions
    "RecipeError", "RecipeValidationError", "RecipeNotFoundError",
    "RecipeDuplicateError", "CompositionError", "CircularDependencyError",
    "AssetNotFoundError", "NoMatchingConnectorError", "ConnectorOccupiedError",
    "RootModuleError",
    # Composition Result
    "CompositionResult", "ResultPlacement", "ConnectionRecord", "IssueRecord",
    "CompositionStatus", "ConnectionStatus",
    # Repository & Composer
    "RecipeRepository", "SceneComposer",
]
