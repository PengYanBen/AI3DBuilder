"""
Phase 3 Task 5 — Classification Source

分类来源枚举。所有分类候选必须标记其来源。

来源优先级（从高到低）：
1. human — 人工确认的分类，具有最高优先级
2. ai — AI 分类器的输出
3. rules — 确定性规则分类器的输出
"""

from enum import Enum


class ClassificationSource(str, Enum):
    """分类来源枚举"""

    RULES = "rules"
    AI = "ai"
    HUMAN = "human"

    @classmethod
    def from_provenance(cls, provenance: str) -> "ClassificationSource":
        """
        从 ClassificationResult.provenance 值创建 ClassificationSource。

        provenance 合法值：rules / ai / hybrid / human / unknown
        - rules → RULES
        - ai → AI
        - human → HUMAN
        - hybrid → RULES（hybrid 视为规则主导）
        - unknown → RULES（默认降级为规则）
        """
        mapping = {
            "rules": cls.RULES,
            "ai": cls.AI,
            "human": cls.HUMAN,
            "hybrid": cls.RULES,
            "unknown": cls.RULES,
        }
        return mapping.get(provenance, cls.RULES)

    @property
    def priority(self) -> int:
        """来源优先级数值（越大优先级越高）"""
        priorities = {
            self.RULES: 1,
            self.AI: 2,
            self.HUMAN: 3,
        }
        return priorities[self]
