"""
Phase 3 Task 4 — AI Classifier Data Models

统一 AI 分类器的输入/输出数据结构。

核心原则：
- Request 和 Response 都是 frozen dataclass，保证不可变
- confidence 范围 0.0-1.0
- evidence 必须是结构化的 ClassificationEvidence
- 不包含可执行代码或工具调用
- 图片输入使用引用（URL/路径/Base64），不内嵌二进制数据
"""

import uuid
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


# ============================================================================
# Image Input
# ============================================================================

@dataclass(frozen=True)
class ImageInput:
    """
    图片输入引用。不内嵌二进制数据，只保存引用。

    image_type 支持的值：
    - thumbnail: 缩略图
    - front_view: 正视图
    - side_view: 侧视图
    - top_view: 顶视图
    - perspective_view: 透视图
    - custom: 自定义
    """
    image_id: str
    image_type: str
    reference: str  # URL / 文件路径 / Base64 数据 URI
    mime_type: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


# ============================================================================
# Classification Evidence
# ============================================================================

@dataclass(frozen=True)
class ClassificationEvidence:
    """
    结构化分类证据。

    evidence_type 支持的值：
    - geometry: 几何形状证据
    - dimensions: 尺寸证据
    - node_name: 节点名证据
    - mesh_name: mesh 名证据
    - material: 材质证据
    - image: 图像证据
    - metadata: 元数据证据
    - other: 其他证据

    supports 用于说明证据支持哪个分类判断（如 "architecture" 或 "architecture.wall"）。
    """
    evidence_type: str
    source: str
    observation: str
    supports: str
    confidence: Optional[float] = None


# ============================================================================
# AI Classification Request
# ============================================================================

@dataclass(frozen=True)
class AIClassificationRequest:
    """
    AI 分类请求。

    从 Manifest 构建的可序列化请求，不包含完整 GLB 二进制数据。
    """
    request_id: str
    asset_id: str
    asset_key: str
    taxonomy_version: str
    asset_name: str
    source_format: str
    node_names: Tuple[str, ...] = ()
    mesh_names: Tuple[str, ...] = ()
    material_names: Tuple[str, ...] = ()
    dimensions: Dict = field(default_factory=dict)
    bounds: Dict = field(default_factory=dict)
    mesh_count: int = 0
    node_count: int = 0
    existing_classification: Optional[Dict] = None
    deterministic_result: Optional[Dict] = None
    image_inputs: Tuple[ImageInput, ...] = ()
    metadata: Dict = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        asset_id: str,
        asset_key: str,
        taxonomy_version: str,
        asset_name: str,
        source_format: str,
        **kwargs,
    ) -> "AIClassificationRequest":
        """创建请求，自动生成 request_id"""
        return cls(
            request_id=str(uuid.uuid4()),
            asset_id=asset_id,
            asset_key=asset_key,
            taxonomy_version=taxonomy_version,
            asset_name=asset_name,
            source_format=source_format,
            **kwargs,
        )

    def to_dict(self) -> Dict:
        """序列化为字典"""
        return {
            "request_id": self.request_id,
            "asset_id": self.asset_id,
            "asset_key": self.asset_key,
            "taxonomy_version": self.taxonomy_version,
            "asset_name": self.asset_name,
            "source_format": self.source_format,
            "node_names": list(self.node_names),
            "mesh_names": list(self.mesh_names),
            "material_names": list(self.material_names),
            "dimensions": self.dimensions,
            "bounds": self.bounds,
            "mesh_count": self.mesh_count,
            "node_count": self.node_count,
            "existing_classification": self.existing_classification,
            "deterministic_result": self.deterministic_result,
            "image_inputs": [
                {
                    "image_id": img.image_id,
                    "image_type": img.image_type,
                    "reference": img.reference,
                    "mime_type": img.mime_type,
                    "width": img.width,
                    "height": img.height,
                }
                for img in self.image_inputs
            ],
            "metadata": self.metadata,
        }


# ============================================================================
# AI Classification Response
# ============================================================================

@dataclass(frozen=True)
class AIClassificationResponse:
    """
    AI 分类响应。

    Provider 返回的分类建议，必须经过验证后才能使用。
    """
    request_id: str
    asset_id: str
    provider_name: str
    model_name: str
    model_version: Optional[str]
    taxonomy_version: str
    category: str
    subcategory: str
    role: str
    facade_orientation: str
    confidence: float
    tags: Tuple[str, ...] = ()
    description: Optional[str] = None
    reasoning_summary: Optional[str] = None
    evidence: Tuple[ClassificationEvidence, ...] = ()
    needs_review: bool = True
    warnings: Tuple[str, ...] = ()
    response_metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """序列化为字典"""
        return {
            "request_id": self.request_id,
            "asset_id": self.asset_id,
            "provider_name": self.provider_name,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "taxonomy_version": self.taxonomy_version,
            "category": self.category,
            "subcategory": self.subcategory,
            "role": self.role,
            "facade_orientation": self.facade_orientation,
            "confidence": self.confidence,
            "tags": list(self.tags),
            "description": self.description,
            "reasoning_summary": self.reasoning_summary,
            "evidence": [
                {
                    "evidence_type": e.evidence_type,
                    "source": e.source,
                    "observation": e.observation,
                    "supports": e.supports,
                    "confidence": e.confidence,
                }
                for e in self.evidence
            ],
            "needs_review": self.needs_review,
            "warnings": list(self.warnings),
            "response_metadata": self.response_metadata,
        }


# ============================================================================
# Validated AI Classification Result
# ============================================================================

@dataclass(frozen=True)
class ValidatedAIClassificationResult:
    """
    经 AIResultValidator 验证后的 AI 分类结果。

    包含原始 Response + 验证警告 + 最终 needs_review 决定 +
    与确定性分类器的冲突信息。
    """
    response: AIClassificationResponse
    validation_warnings: Tuple[str, ...] = ()
    needs_review: bool = True
    conflicts_with_deterministic: bool = False
    conflict_description: Optional[str] = None

    @property
    def category(self) -> str:
        return self.response.category

    @property
    def subcategory(self) -> str:
        return self.response.subcategory

    @property
    def role(self) -> str:
        return self.response.role

    @property
    def confidence(self) -> float:
        return self.response.confidence

    @property
    def tags(self) -> Tuple[str, ...]:
        return self.response.tags

    @property
    def facade_orientation(self) -> str:
        return self.response.facade_orientation

    @property
    def provenance(self) -> str:
        return "ai"

    @property
    def provider_name(self) -> str:
        return self.response.provider_name

    @property
    def model_name(self) -> str:
        return self.response.model_name

    def to_classification_result_dict(self) -> Dict:
        """
        转换为 ClassificationResult 兼容的字典格式。

        可用于 ClassificationResult.from_dict() 创建对象。
        """
        evidence_strs = [
            f"[{e.evidence_type}] {e.source}: {e.observation} "
            f"(supports: {e.supports})"
            for e in self.response.evidence
        ]
        return {
            "category": self.response.category,
            "subcategory": self.response.subcategory,
            "role": self.response.role,
            "tags": list(self.response.tags),
            "facade_orientation": self.response.facade_orientation,
            "confidence": self.response.confidence,
            "matched_rules": [],
            "needs_review": self.needs_review,
            "classifier_name": self.response.provider_name,
            "classifier_version": self.response.model_version or "",
            "provenance": "ai",
            "evidence": evidence_strs,
            "conflicts": (
                [{"description": self.conflict_description}]
                if self.conflicts_with_deterministic and self.conflict_description
                else []
            ),
        }
