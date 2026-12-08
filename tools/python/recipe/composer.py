"""
Phase 5 — Scene Composer 核心组合引擎

根据 Recipe 自动组合多个 3D 资产，通过 Connector 匹配、Transform 计算、
验证，生成完整的资产 Placement 列表。

核心流程：
1. 读取 Recipe
2. 加载参与组合的资产
3. 确定组合顺序（拓扑排序）
4. 对每个模块按顺序处理：
   - explicit placement：直接使用指定位置
   - connector_attach：调用 ConnectorService 获取 Transform
5. 检查 Connector 重复占用
6. 验证连接
7. 输出 CompositionResult
"""

from typing import Dict, Any, List, Optional, Set, Tuple
from collections import deque

from recipe.models import (
    Recipe, RecipeModule, Placement, PlacementMode, ConnectorConstraint,
)
from recipe.composition_result import (
    CompositionResult, Placement as ResultPlacement,
    ConnectionRecord, ConnectionStatus, CompositionStatus,
)
from recipe.exceptions import (
    CompositionError, CircularDependencyError, AssetNotFoundError,
    NoMatchingConnectorError, ConnectorOccupiedError, RootModuleError,
    RecipeNotFoundError,
)

# 复用 Phase 4 的数学工具和 Connector 服务
from connector.math_utils import (
    mat4_identity, mat4_from_translation, mat4_from_rotation_basis,
    mat4_from_scale, mat4_mul, mat3_from_euler_deg, mat3_identity,
)
from connector.service import ConnectorService


class SceneComposer:
    """
    Scene Composer — 根据 Recipe 组合 3D 资产。

    依赖：
    - RecipeRepository：读取 Recipe
    - ManifestRepository：读取资产 Manifest
    - ConnectorService：Connector 匹配和 Transform 计算
    """

    def __init__(self, recipe_repo, manifest_repo):
        """
        Args:
            recipe_repo: RecipeRepository 实例
            manifest_repo: ManifestRepository 实例
        """
        self.recipe_repo = recipe_repo
        self.manifest_repo = manifest_repo
        self.connector_service = ConnectorService(manifest_repo)

    def compose(
        self,
        recipe_id: str,
        parameters: Optional[Dict[str, Any]] = None,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
        position_tolerance: float = 0.02,
    ) -> CompositionResult:
        """
        执行 Recipe 组合。

        Args:
            recipe_id: 要组合的 Recipe ID
            parameters: 可配置参数（覆盖 Recipe 中的默认参数）
            angle_tolerance_deg: 角度容差（度）
            size_tolerance: 尺寸容差（米）
            position_tolerance: 位置容差（米）

        Returns:
            CompositionResult 包含所有 Placement、Connection 和验证结果

        Raises:
            RecipeNotFoundError: Recipe 不存在
            AssetNotFoundError: 引用的资产不存在
            CircularDependencyError: 循环依赖
            NoMatchingConnectorError: 无匹配 Connector
            ConnectorOccupiedError: Connector 已被占用
        """
        # Step 1: 读取 Recipe
        recipe_data = self.recipe_repo.read(recipe_id)
        if recipe_data is None:
            raise RecipeNotFoundError(recipe_id)
        recipe = Recipe.from_dict(recipe_data)

        result = CompositionResult(recipe_id=recipe_id)

        # Step 2: 验证所有资产存在，收集缺失资产的模块
        missing_asset_modules = self._validate_assets_exist(recipe, result)

        # Step 3: 确定组合顺序（拓扑排序）
        order = self._topological_sort(recipe, result)

        # Step 4: 逐步组合
        # 维护已放置模块的世界变换矩阵
        module_world_transforms: Dict[str, List[List[float]]] = {}
        # 维护已占用 Connector 集合: (module_id, connector_id)
        occupied_connectors: Set[Tuple[str, str]] = set()

        for module_id in order:
            module = recipe.get_module(module_id)
            if module is None:
                result.add_error(
                    "MODULE_NOT_FOUND",
                    f"Module '{module_id}' not found in Recipe",
                    module_id=module_id,
                )
                continue

            # 修复2: 缺失资产的模块不能生成 Placement
            if module_id in missing_asset_modules:
                continue

            try:
                self._place_module(
                    module,
                    recipe,
                    module_world_transforms,
                    occupied_connectors,
                    result,
                    angle_tolerance_deg=angle_tolerance_deg,
                    size_tolerance=size_tolerance,
                    position_tolerance=position_tolerance,
                )
            except AssetNotFoundError as e:
                result.add_error("ASSET_NOT_FOUND", str(e), module_id=module_id)
            except NoMatchingConnectorError as e:
                result.add_error("NO_MATCHING_CONNECTOR", str(e), module_id=module_id)
            except ConnectorOccupiedError as e:
                result.add_error("CONNECTOR_OCCUPIED", str(e), module_id=module_id)
            except CompositionError as e:
                result.add_error("COMPOSITION_ERROR", str(e), module_id=module_id)

        # Step 5: 最终验证 — 检查所有连接
        self._validate_all_connections(
            recipe, module_world_transforms, result,
            position_tolerance=position_tolerance,
            angle_tolerance_deg=angle_tolerance_deg,
            size_tolerance=size_tolerance,
        )

        # 更新状态
        if result.status == CompositionStatus.SUCCESS and result.placements:
            pass  # 保持 success
        elif not result.placements:
            result.status = CompositionStatus.FAILED

        return result

    # ========================================================================
    # 内部方法
    # ========================================================================

    def _validate_assets_exist(
        self, recipe: Recipe, result: CompositionResult
    ) -> Set[str]:
        """
        验证 Recipe 中引用的所有资产都存在于 ManifestRepository。

        Returns:
            缺失资产的模块 ID 集合
        """
        missing_modules: Set[str] = set()
        for module in recipe.modules:
            asset = self.manifest_repo.crud.read(module.asset_id)
            if asset is None:
                result.add_error(
                    "ASSET_NOT_FOUND",
                    f"Asset '{module.asset_id}' (module '{module.module_id}') not found in Manifest",
                    module_id=module.module_id,
                )
                missing_modules.add(module.module_id)
        return missing_modules

    def _topological_sort(
        self, recipe: Recipe, result: CompositionResult
    ) -> List[str]:
        """
        对 Recipe 中的模块进行拓扑排序。

        依赖关系：
        - explicit placement 模块无依赖（根模块）
        - connector_attach 模块依赖于其 target module
        - connector_constraints 定义了额外的依赖关系

        Returns:
            模块 ID 的有序列表（根模块在前）

        Raises:
            CircularDependencyError: 检测到循环依赖
        """
        # 构建依赖图
        deps: Dict[str, Set[str]] = {m.module_id: set() for m in recipe.modules}

        for module in recipe.modules:
            if module.placement.mode == PlacementMode.CONNECTOR_ATTACH:
                # 从 connector_constraints 找到依赖
                for cc in module.connector_constraints:
                    deps[module.module_id].add(cc.target_module_id)

                # 如果没有 connector_constraints，尝试从 placement 推断
                if not module.connector_constraints:
                    # connector_attach 模式必须通过 constraints 指定 target module
                    # 如果没有 constraints，依赖所有已放置的模块（按顺序）
                    # 这里我们标记为依赖根模块
                    root = recipe.get_root_module()
                    if root.module_id != module.module_id:
                        deps[module.module_id].add(root.module_id)

        # Kahn's algorithm
        in_degree: Dict[str, int] = {
            m_id: len(d) for m_id, d in deps.items()
        }
        queue = deque([m_id for m_id, deg in in_degree.items() if deg == 0])
        order: List[str] = []

        while queue:
            node = queue.popleft()
            order.append(node)
            for m_id, d in deps.items():
                if node in d:
                    d.discard(node)
                    in_degree[m_id] -= 1
                    if in_degree[m_id] == 0:
                        queue.append(m_id)

        if len(order) != len(recipe.modules):
            # 检测循环依赖
            remaining = [m_id for m_id in deps if m_id not in order]
            cycle = self._find_cycle(remaining, deps)
            raise CircularDependencyError(cycle)

        # 确保根模块在第一位
        root = recipe.get_root_module()
        if root.module_id in order:
            order.remove(root.module_id)
            order.insert(0, root.module_id)

        return order

    def _find_cycle(
        self, nodes: List[str], deps: Dict[str, Set[str]]
    ) -> List[str]:
        """尝试找到一个循环路径"""
        if not nodes:
            return []
        visited: Set[str] = set()
        path: List[str] = []

        def dfs(node: str) -> List[str]:
            if node in path:
                idx = path.index(node)
                return path[idx:] + [node]
            if node in visited:
                return []
            visited.add(node)
            path.append(node)
            for dep in deps.get(node, set()):
                result = dfs(dep)
                if result:
                    return result
            path.pop()
            return []

        for node in nodes:
            result = dfs(node)
            if result:
                return result
        return nodes

    def _place_module(
        self,
        module: RecipeModule,
        recipe: Recipe,
        module_world_transforms: Dict[str, List[List[float]]],
        occupied_connectors: Set[Tuple[str, str]],
        result: CompositionResult,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
        position_tolerance: float = 0.02,
    ) -> None:
        """放置单个模块"""
        if module.placement.mode == PlacementMode.EXPLICIT:
            self._place_explicit(module, module_world_transforms, result)
        elif module.placement.mode == PlacementMode.CONNECTOR_ATTACH:
            self._place_connector_attach(
                module, recipe, module_world_transforms,
                occupied_connectors, result,
                angle_tolerance_deg=angle_tolerance_deg,
                size_tolerance=size_tolerance,
                position_tolerance=position_tolerance,
            )

    def _place_explicit(
        self,
        module: RecipeModule,
        module_world_transforms: Dict[str, List[List[float]]],
        result: CompositionResult,
    ) -> None:
        """处理 explicit placement 模块"""
        pos = module.placement.position_m or [0.0, 0.0, 0.0]
        rot = module.placement.rotation_deg or [0.0, 0.0, 0.0]
        scale = module.placement.scale or [1.0, 1.0, 1.0]

        # 构建 4x4 世界变换矩阵（包含 scale）
        world_transform = self._build_world_transform(pos, rot, scale)

        module_world_transforms[module.module_id] = world_transform

        result.placements.append(ResultPlacement(
            module_id=module.module_id,
            asset_id=module.asset_id,
            role=module.role,
            position=list(pos),
            rotation=list(rot),
            scale=list(scale),
            world_transform=world_transform,
        ))

    def _place_connector_attach(
        self,
        module: RecipeModule,
        recipe: Recipe,
        module_world_transforms: Dict[str, List[List[float]]],
        occupied_connectors: Set[Tuple[str, str]],
        result: CompositionResult,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
        position_tolerance: float = 0.02,
    ) -> None:
        """
        处理 connector_attach placement 模块。

        修复1: 每个 connector_constraint 使用自己的 target_module_id
        查找对应的 source module 和世界变换，不再使用统一的 source。
        """
        constraints = module.connector_constraints
        if not constraints:
            # 从 placement 推断约束，使用根模块作为 target
            root = recipe.get_root_module()
            constraints = [ConnectorConstraint(
                source_connector_id=module.placement.source_connector_id,
                target_module_id=root.module_id,
                target_connector_id=module.placement.target_connector_id,
            )]

        # 尝试每个约束，直到找到匹配
        placed = False
        for cc in constraints:
            # 修复1: 每个 constraint 使用自己的 target_module_id
            source_module = recipe.get_module(cc.target_module_id)
            if source_module is None:
                result.add_error(
                    "MODULE_NOT_FOUND",
                    f"Source module '{cc.target_module_id}' not found in Recipe",
                    module_id=module.module_id,
                )
                continue

            if cc.target_module_id not in module_world_transforms:
                result.add_error(
                    "COMPOSITION_ERROR",
                    f"Source module '{cc.target_module_id}' has not been placed yet",
                    module_id=module.module_id,
                )
                continue

            source_world_transform = module_world_transforms[cc.target_module_id]

            try:
                placement_transform = self._connect_via_constraint(
                    source_module, module, cc,
                    source_world_transform,
                    occupied_connectors,
                    result,
                    angle_tolerance_deg=angle_tolerance_deg,
                    size_tolerance=size_tolerance,
                    position_tolerance=position_tolerance,
                )

                if placement_transform is not None:
                    # 构建目标模块的世界变换矩阵（包含 scale）
                    pos = placement_transform.get("position_m", [0.0, 0.0, 0.0])
                    rot = placement_transform.get("rotation_deg", [0.0, 0.0, 0.0])
                    scale = placement_transform.get("scale", [1.0, 1.0, 1.0])

                    world_transform = self._build_world_transform(pos, rot, scale)
                    module_world_transforms[module.module_id] = world_transform

                    result.placements.append(ResultPlacement(
                        module_id=module.module_id,
                        asset_id=module.asset_id,
                        role=module.role,
                        position=list(pos),
                        rotation=list(rot),
                        scale=list(scale),
                        world_transform=world_transform,
                    ))
                    placed = True
                    break

            except NoMatchingConnectorError:
                continue
            except ConnectorOccupiedError as e:
                result.add_error("CONNECTOR_OCCUPIED", str(e), module_id=module.module_id)
                continue

        if not placed:
            raise NoMatchingConnectorError(
                module.module_id, "?",
                "All connector constraints failed"
            )

    def _connect_via_constraint(
        self,
        source_module: RecipeModule,
        target_module: RecipeModule,
        cc: ConnectorConstraint,
        source_world_transform: List[List[float]],
        occupied_connectors: Set[Tuple[str, str]],
        result: CompositionResult,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
        position_tolerance: float = 0.02,
    ) -> Optional[Dict[str, Any]]:
        """
        通过单个 Connector 约束连接两个模块。

        source_module = 已放置的模块（A）
        target_module = 要放置的模块（B）
        cc.source_connector_id = A 的 Connector（target_connector_id in connect_assets 语义）
        cc.target_connector_id = B 的 Connector（source_connector_id in connect_assets 语义）

        注意：connect_assets 的参数命名中：
        - source = 第一个资产（已放置的）
        - target = 第二个资产（要放置的）
        - source_connector_id = source 资产的 Connector
        - target_connector_id = target 资产的 Connector

        而在 Recipe 的 connector_constraint 中：
        - source_connector_id = 当前模块（target_module）的 Connector
        - target_module_id = 要连接到的模块（source_module）
        - target_connector_id = 目标模块（source_module）的 Connector

        所以映射关系是：
        connect_assets(source_asset_id=source_module.asset_id,
                       target_asset_id=target_module.asset_id,
                       source_connector_id=cc.target_connector_id,  # source_module 的 Connector
                       target_connector_id=cc.source_connector_id,  # target_module 的 Connector
                       source_world_transform=source_world_transform)
        """
        # 修复6: 使用 (module_id, connector_id) 作为占用键，避免同 asset_id 多实例冲突
        source_key = (source_module.module_id, cc.target_connector_id)
        target_key = (target_module.module_id, cc.source_connector_id)

        if source_key in occupied_connectors:
            raise ConnectorOccupiedError(
                source_module.asset_id, cc.target_connector_id,
                module_id=target_module.module_id,
            )
        if target_key in occupied_connectors:
            raise ConnectorOccupiedError(
                target_module.asset_id, cc.source_connector_id,
                module_id=target_module.module_id,
            )

        # 调用 ConnectorService.connect_assets()
        connect_result = self.connector_service.connect_assets(
            source_asset_id=source_module.asset_id,
            target_asset_id=target_module.asset_id,
            source_world_transform=source_world_transform,
            source_connector_id=cc.target_connector_id,    # source_module 的 Connector
            target_connector_id=cc.source_connector_id,    # target_module 的 Connector
            angle_tolerance_deg=angle_tolerance_deg,
            size_tolerance=size_tolerance,
            position_tolerance=position_tolerance,
        )

        if not connect_result.get("success", False):
            error_msg = connect_result.get("error", "Unknown error")
            result.connections.append(ConnectionRecord(
                source_module_id=source_module.module_id,
                target_module_id=target_module.module_id,
                source_asset_id=source_module.asset_id,
                target_asset_id=target_module.asset_id,
                source_connector_id=cc.target_connector_id,
                target_connector_id=cc.source_connector_id,
                status=ConnectionStatus.FAILED,
                error=error_msg,
            ))
            return None

        # 成功连接
        match = connect_result.get("match", {})
        placement_transform = connect_result.get("placement_transform")

        match_score = match.get("match_score", 0.0) if match else 0.0

        result.connections.append(ConnectionRecord(
            source_module_id=source_module.module_id,
            target_module_id=target_module.module_id,
            source_asset_id=source_module.asset_id,
            target_asset_id=target_module.asset_id,
            source_connector_id=cc.target_connector_id,
            target_connector_id=cc.source_connector_id,
            status=ConnectionStatus.CONNECTED,
            match_score=match_score,
        ))

        # 标记 Connector 为已占用
        occupied_connectors.add(source_key)
        occupied_connectors.add(target_key)

        return placement_transform

    def _build_world_transform(
        self,
        position: List[float],
        rotation_deg: List[float],
        scale: Optional[List[float]] = None,
    ) -> List[List[float]]:
        """
        从 position、rotation 和 scale 构建 4x4 世界变换矩阵。

        变换顺序：T * R * S（先缩放，再旋转，最后平移）
        """
        t = mat4_from_translation(position[0], position[1], position[2])
        r = mat4_from_rotation_basis(
            mat3_from_euler_deg(rotation_deg[0], rotation_deg[1], rotation_deg[2])
        )
        if scale is not None:
            s = mat4_from_scale(scale[0], scale[1], scale[2])
            return mat4_mul(t, mat4_mul(r, s))
        return mat4_mul(t, r)

    def _validate_all_connections(
        self,
        recipe: Recipe,
        module_world_transforms: Dict[str, List[List[float]]],
        result: CompositionResult,
        position_tolerance: float = 0.02,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
    ) -> None:
        """验证所有已建立的连接"""
        from connector.validation.engine import validate_connections

        connection_pairs = []
        for conn in result.connections:
            if conn.status != ConnectionStatus.CONNECTED:
                continue

            source_module = recipe.get_module(conn.source_module_id)
            target_module = recipe.get_module(conn.target_module_id)
            if source_module is None or target_module is None:
                continue

            source_wt = module_world_transforms.get(conn.source_module_id)
            target_wt = module_world_transforms.get(conn.target_module_id)
            if source_wt is None or target_wt is None:
                continue

            source_connectors = self.connector_service.get_connectors(conn.source_asset_id)
            target_connectors = self.connector_service.get_connectors(conn.target_asset_id)

            source_conn = None
            for sc in source_connectors:
                if sc.get("connector_id") == conn.source_connector_id:
                    source_conn = sc
                    break

            target_conn = None
            for tc in target_connectors:
                if tc.get("connector_id") == conn.target_connector_id:
                    target_conn = tc
                    break

            if source_conn is None or target_conn is None:
                continue

            connection_pairs.append({
                "source_connector": source_conn,
                "target_connector": target_conn,
                "source_world_transform": source_wt,
                "target_world_transform": target_wt,
                "source_asset_id": conn.source_asset_id,
                "target_asset_id": conn.target_asset_id,
            })

        if not connection_pairs:
            return

        validation = validate_connections(
            connection_pairs,
            position_tolerance=position_tolerance,
            angle_tolerance_deg=angle_tolerance_deg,
            size_tolerance=size_tolerance,
        )

        if not validation.valid:
            for err in validation.errors:
                result.add_error(
                    "VALIDATION_ERROR",
                    f"{err.code}: {err.message}",
                )

        for warn in validation.warnings:
            result.add_warning(
                "VALIDATION_WARNING",
                f"{warn.code}: {warn.message}",
            )
