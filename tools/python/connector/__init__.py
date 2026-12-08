"""
Phase 4 — Modular Connectors

3D 模块连接系统：让 AI3DBuilder 理解不同 3D 资产之间的连接关系。

子模块：
- models: Connector 数据模型
- exceptions: Connector 异常体系
- repository: Connector CRUD 操作（基于 ManifestRepository）
"""

from connector.models import Connector, ConnectorType, Provenance, ReviewStatus
from connector.exceptions import (
    ConnectorError,
    ConnectorNotFoundError,
    ConnectorValidationError,
    ConnectorDuplicateError,
)
from connector.repository import ConnectorRepository
from connector.service import ConnectorService

__all__ = [
    "Connector",
    "ConnectorType",
    "Provenance",
    "ReviewStatus",
    "ConnectorError",
    "ConnectorNotFoundError",
    "ConnectorValidationError",
    "ConnectorDuplicateError",
    "ConnectorRepository",
    "ConnectorService",
]
