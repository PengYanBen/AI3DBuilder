"""
Phase 4 — Connector 异常体系

所有 Connector 操作相关的异常都继承自 ConnectorError。
"""

class ConnectorError(Exception):
    """Connector 操作基础异常"""
    pass


class ConnectorNotFoundError(ConnectorError):
    """Connector 不存在时抛出"""

    def __init__(self, asset_id: str, connector_id: str):
        self.asset_id = asset_id
        self.connector_id = connector_id
        super().__init__(
            f"Connector '{connector_id}' not found in asset '{asset_id}'"
        )


class ConnectorValidationError(ConnectorError):
    """Connector 数据验证失败时抛出"""

    def __init__(self, message: str, field: str = "", connector_id: str = ""):
        self.field = field
        self.connector_id = connector_id
        super().__init__(message)


class ConnectorDuplicateError(ConnectorError):
    """Connector ID 在同一资产内重复时抛出"""

    def __init__(self, asset_id: str, connector_id: str):
        self.asset_id = asset_id
        self.connector_id = connector_id
        super().__init__(
            f"Duplicate connector_id '{connector_id}' in asset '{asset_id}'"
        )
