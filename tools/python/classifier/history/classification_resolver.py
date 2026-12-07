"""
Phase 3 Task 5 — Classification Resolver

分类解析器：根据候选和决策历史，解析资产的当前正式分类。

优先级规则：
1. 已确认的人工分类不能被 AI/Rule 自动覆盖
2. 新的人工 override 可以替换旧人工分类
3. AI 和 Rule 结果仅作为 Candidate
4. 没有人工确认时，只有明确 accept 的结果才成为正式分类
5. 被 reject 的候选不能成为当前分类
6. restore 必须创建新事件
7. 分类结果冲突时不能自动猜测
"""

from typing import Dict, List, Optional, Tuple

from .classification_source import ClassificationSource
from .classification_candidate import ClassificationCandidate
from .classification_decision import ClassificationDecision, DecisionType
from .classification_event import ClassificationEvent, EventType


class ResolverError(Exception):
    """Resolver 错误"""


class ClassificationResolver:
    """
    分类解析器。

    根据候选列表和决策历史，确定资产的当前正式分类。

    用法：
        resolver = ClassificationResolver()
        current = resolver.resolve(candidates, decisions)
    """

    def resolve(
        self,
        candidates: List[ClassificationCandidate],
        decisions: List[ClassificationDecision],
    ) -> Optional[Dict]:
        """
        解析当前正式分类。

        Args:
            candidates: 该资产的所有候选列表
            decisions: 该资产的所有决策列表（按时间排序）

        Returns:
            当前正式分类字典，或 None（如果无有效分类）

        解析逻辑：
        1. 如果有 human accept/override 决策，使用其结果
        2. 如果有 human restore 决策，使用其恢复的分类
        3. 如果有 system accept 决策（非 human 来源的候选被 accept），
           使用其结果
        4. 如果没有 accept 决策，返回 None
        5. 被 reject 的候选不能成为当前分类
        """
        if not decisions:
            return None

        # 构建候选查找索引
        candidate_map: Dict[str, ClassificationCandidate] = {
            c.candidate_id: c for c in candidates
        }

        # 按时间排序决策（从旧到新）
        sorted_decisions = sorted(decisions, key=lambda d: d.created_at)

        # 追踪当前分类状态
        current_classification: Optional[Dict] = None
        current_source: Optional[ClassificationSource] = None

        for decision in sorted_decisions:
            candidate = candidate_map.get(decision.candidate_id)

            # 确定 source：优先用 candidate，否则从 resulting_classification 推断
            if candidate is not None:
                decision_source = candidate.source
            elif decision.resulting_classification:
                decision_source = ClassificationSource.from_provenance(
                    decision.resulting_classification.get("provenance", "rules")
                )
            else:
                decision_source = ClassificationSource.RULES

            if decision.decision_type == DecisionType.ACCEPT:
                # accept：将候选提升为正式分类
                # 规则1：已确认的人工分类不能被 AI/Rule 自动覆盖
                if (
                    current_source == ClassificationSource.HUMAN
                    and decision_source != ClassificationSource.HUMAN
                    and decision.actor_type == "system"
                ):
                    continue

                current_classification = decision.resulting_classification
                current_source = decision_source

            elif decision.decision_type == DecisionType.REJECT:
                # reject：拒绝候选，不影响正式分类
                # 如果被 reject 的候选恰好是当前分类，需要回退
                if (
                    current_classification is not None
                    and decision.resulting_classification == current_classification
                ):
                    current_classification = decision.previous_classification
                    if decision.previous_classification is None:
                        current_source = None
                    else:
                        prev_prov = decision.previous_classification.get(
                            "provenance", "rules"
                        )
                        current_source = ClassificationSource.from_provenance(
                            prev_prov
                        )

            elif decision.decision_type == DecisionType.OVERRIDE:
                # override：用新候选替换当前正式分类
                # 规则1：已确认的人工分类不能被 AI/Rule 自动覆盖
                if (
                    current_source == ClassificationSource.HUMAN
                    and decision_source != ClassificationSource.HUMAN
                    and decision.actor_type == "system"
                ):
                    continue

                current_classification = decision.resulting_classification
                current_source = decision_source

            elif decision.decision_type == DecisionType.RESTORE:
                # restore：恢复到之前的分类状态
                current_classification = decision.resulting_classification
                if decision.resulting_classification is not None:
                    prev_prov = decision.resulting_classification.get(
                        "provenance", "rules"
                    )
                    current_source = ClassificationSource.from_provenance(prev_prov)
                else:
                    current_source = None

        return current_classification

    def get_pending_candidates(
        self,
        candidates: List[ClassificationCandidate],
        decisions: List[ClassificationDecision],
    ) -> List[ClassificationCandidate]:
        """
        获取待决策的候选列表（已有候选但没有对应 accept/reject 决策的）。

        Args:
            candidates: 该资产的所有候选列表
            decisions: 该资产的所有决策列表

        Returns:
            待决策的候选列表
        """
        decided_ids = {d.candidate_id for d in decisions}
        return [c for c in candidates if c.candidate_id not in decided_ids]

    def can_auto_accept(
        self,
        candidate: ClassificationCandidate,
        current_source: Optional[ClassificationSource],
    ) -> bool:
        """
        判断候选是否可以被自动 accept。

        规则：
        - 已确认的人工分类不能被 AI/Rule 自动覆盖
        - 只有 needs_review=False 的候选才可以自动 accept
        - human 来源的候选总是可以自动 accept（人工确认）
        """
        # human 候选总是可以自动 accept
        if candidate.source == ClassificationSource.HUMAN:
            return True

        # 已有人工分类时，非 human 候选不能自动覆盖
        if current_source == ClassificationSource.HUMAN:
            return False

        # needs_review=True 的候选不能自动 accept
        if candidate.needs_review:
            return False

        return True

    def resolve_candidate(
        self,
        candidate: ClassificationCandidate,
        current_classification: Optional[Dict],
        current_source: Optional[ClassificationSource],
    ) -> Tuple[Optional[ClassificationDecision], Optional[ClassificationEvent]]:
        """
        对单个候选做出自动决策。

        Returns:
            (Decision, Event) 或 (None, None) 如果无法自动决策
        """
        if not self.can_auto_accept(candidate, current_source):
            return None, None

        decision = ClassificationDecision(
            asset_key=candidate.asset_key,
            candidate_id=candidate.candidate_id,
            decision_type=DecisionType.ACCEPT,
            previous_classification=current_classification,
            resulting_classification=candidate.to_classification_result_dict(),
            reason=f"Auto-accepted {candidate.source.value} candidate",
            actor_type="system",
        )

        event = ClassificationEvent.from_decision(
            decision,
            source=candidate.source,
            asset_id=candidate.asset_id,
        )

        return decision, event
