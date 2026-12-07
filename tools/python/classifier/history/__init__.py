"""
Phase 3 Task 5 — Classification History

多来源分类与分类历史系统。

核心概念：
- ClassificationSource: 分类来源（rules / ai / human）
- ClassificationCandidate: 分类候选（来自 Rule/AI/Human 的分类提议）
- ClassificationDecision: 分类决策（accept/reject/override/restore）
- ClassificationEvent: 分类事件（不可变的历史记录）
- ClassificationResolver: 根据候选和决策解析最终分类
- ClassificationHistoryRepository: 分类历史的存储和检索

数据流：
    Rule/AI/Human → Candidate → Decision → Event → Current Classification

关键原则：
- Candidate、Decision、Event、Current Classification 必须分离
- AI 输出不等于正式分类；Rule 输出不等于正式分类
- Human 确认后具有最高优先级
- 不能仅通过 confidence 最大值决定最终分类
- Manifest 是权威数据源，SQLite 是可重建的查询索引
"""

from .classification_source import ClassificationSource
from .classification_candidate import ClassificationCandidate
from .classification_decision import ClassificationDecision, DecisionType
from .classification_event import ClassificationEvent, EventType
from .classification_resolver import ClassificationResolver
from .classification_history_repository import (
    ClassificationHistoryRepository,
    ClassificationHistoryError,
)

__all__ = [
    "ClassificationSource",
    "ClassificationCandidate",
    "ClassificationDecision",
    "DecisionType",
    "ClassificationEvent",
    "EventType",
    "ClassificationResolver",
    "ClassificationHistoryRepository",
    "ClassificationHistoryError",
]
