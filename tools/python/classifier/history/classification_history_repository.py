"""
Phase 3 Task 5 — Classification History Repository

分类历史存储和检索。

存储模型：
- 分类历史 JSON 文件（权威源）：data/classification_history/{asset_key}.json
- SQLite 索引（搜索用）：classification_candidates, classification_decisions,
  classification_events 表

双写原则：
- 先写 JSON（权威源），再写 SQLite（搜索索引）
- JSON 写入失败时 SQLite 不会被更新
- reconcile() 可从 JSON 重建 SQLite 索引
"""

import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .classification_source import ClassificationSource
from .classification_candidate import ClassificationCandidate
from .classification_decision import ClassificationDecision
from .classification_event import ClassificationEvent


class ClassificationHistoryError(Exception):
    """分类历史存储错误"""


class ClassificationHistoryRepository:
    """
    分类历史存储和检索。

    用法：
        repo = ClassificationHistoryRepository(
            history_dir="data/classification_history",
            db_path="data/asset_index.db"
        )
        repo.add_candidate(candidate)
        repo.add_decision(decision)
        history = repo.get_history(asset_key)
    """

    HISTORY_SCHEMA_VERSION = "1.0"

    def __init__(self, history_dir: str, db_path: str = ""):
        self.history_dir = history_dir
        self.db_path = db_path

    # ========================================================================
    # JSON 文件操作（权威源）
    # ========================================================================

    def _get_history_path(self, asset_key: str) -> str:
        """获取分类历史 JSON 文件路径"""
        return os.path.join(self.history_dir, f"{asset_key}.json")

    def _load_history(self, asset_key: str) -> Dict:
        """加载分类历史 JSON（权威源）"""
        path = self._get_history_path(asset_key)
        if not os.path.isfile(path):
            return {
                "schema_version": self.HISTORY_SCHEMA_VERSION,
                "asset_key": asset_key,
                "candidates": [],
                "decisions": [],
                "events": [],
            }
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save_history(self, asset_key: str, history: Dict) -> None:
        """保存分类历史 JSON（权威源）"""
        os.makedirs(self.history_dir, exist_ok=True)
        path = self._get_history_path(asset_key)
        # 原子写入：先写临时文件，再重命名
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)

    # ========================================================================
    # Candidate 操作
    # ========================================================================

    def add_candidate(self, candidate: ClassificationCandidate) -> ClassificationEvent:
        """
        添加分类候选。

        1. 写入分类历史 JSON（权威源）
        2. 写入 SQLite 索引（如果配置了 db_path）
        3. 返回 CANDIDATE_CREATED 事件

        异常处理：
        - JSON 保存成功但 SQLite 失败时，从 JSON 中回滚已添加的记录
        - 回滚失败时抛出 ClassificationHistoryError
        """
        history = self._load_history(candidate.asset_key)

        # 检查幂等：如果 candidate_id 已存在，不重复添加
        existing_ids = {c["candidate_id"] for c in history["candidates"]}
        if candidate.candidate_id in existing_ids:
            # 已存在，返回已有的事件（幂等）
            for evt in history["events"]:
                if (
                    evt.get("candidate_id") == candidate.candidate_id
                    and evt.get("event_type") == "candidate_created"
                ):
                    return ClassificationEvent.from_dict(evt)
            # 如果没有对应事件（数据不一致），创建一个
            event = ClassificationEvent.from_candidate(candidate)
            history["events"].append(event.to_dict())
            self._save_history(candidate.asset_key, history)
            return event

        # 添加候选
        history["candidates"].append(candidate.to_dict())

        # 创建事件
        event = ClassificationEvent.from_candidate(candidate)
        history["events"].append(event.to_dict())

        # 保存 JSON（权威源）
        self._save_history(candidate.asset_key, history)

        # 同步 SQLite（搜索索引）
        if self.db_path:
            try:
                self._upsert_candidate_to_db(candidate)
                self._upsert_event_to_db(event)
            except Exception:
                # SQLite 写入失败：从 JSON 中回滚已添加的记录
                self._rollback_candidate_from_json(
                    candidate.asset_key, candidate.candidate_id
                )
                raise ClassificationHistoryError(
                    f"Failed to sync candidate {candidate.candidate_id} "
                    f"to SQLite for asset_key={candidate.asset_key}. "
                    f"JSON has been rolled back."
                )

        return event

    def get_candidates(self, asset_key: str) -> List[ClassificationCandidate]:
        """获取资产的所有候选"""
        history = self._load_history(asset_key)
        return [
            ClassificationCandidate.from_dict(c)
            for c in history.get("candidates", [])
        ]

    # ========================================================================
    # Decision 操作
    # ========================================================================

    def add_decision(
        self,
        decision: ClassificationDecision,
        source: ClassificationSource,
        asset_id: str = "",
    ) -> ClassificationEvent:
        """
        添加分类决策。

        1. 写入分类历史 JSON（权威源）
        2. 写入 SQLite 索引（如果配置了 db_path）
        3. 返回对应的事件

        异常处理：
        - JSON 保存成功但 SQLite 失败时，从 JSON 中回滚已添加的记录
        - 回滚失败时抛出 ClassificationHistoryError
        """
        history = self._load_history(decision.asset_key)

        # 检查幂等：如果 decision_id 已存在，不重复添加
        existing_ids = {d["decision_id"] for d in history["decisions"]}
        if decision.decision_id in existing_ids:
            for evt in history["events"]:
                if evt.get("decision_id") == decision.decision_id:
                    return ClassificationEvent.from_dict(evt)

        # 添加决策
        history["decisions"].append(decision.to_dict())

        # 创建事件
        event = ClassificationEvent.from_decision(
            decision, source=source, asset_id=asset_id
        )
        history["events"].append(event.to_dict())

        # 保存 JSON（权威源）
        self._save_history(decision.asset_key, history)

        # 同步 SQLite（搜索索引）
        if self.db_path:
            try:
                self._upsert_decision_to_db(decision)
                self._upsert_event_to_db(event)
            except Exception:
                # SQLite 写入失败：从 JSON 中回滚已添加的记录
                self._rollback_decision_from_json(
                    decision.asset_key, decision.decision_id
                )
                raise ClassificationHistoryError(
                    f"Failed to sync decision {decision.decision_id} "
                    f"to SQLite for asset_key={decision.asset_key}. "
                    f"JSON has been rolled back."
                )

        return event

    def get_decisions(self, asset_key: str) -> List[ClassificationDecision]:
        """获取资产的所有决策"""
        history = self._load_history(asset_key)
        return [
            ClassificationDecision.from_dict(d)
            for d in history.get("decisions", [])
        ]

    # ========================================================================
    # Event 操作
    # ========================================================================

    def get_events(self, asset_key: str) -> List[ClassificationEvent]:
        """获取资产的所有分类事件（按时间排序）"""
        history = self._load_history(asset_key)
        events = [
            ClassificationEvent.from_dict(e)
            for e in history.get("events", [])
        ]
        return sorted(events, key=lambda e: e.created_at)

    # ========================================================================
    # 综合查询
    # ========================================================================

    def get_history(self, asset_key: str) -> Dict:
        """
        获取资产的完整分类历史。

        Returns:
            {
                "asset_key": str,
                "candidates": List[Dict],
                "decisions": List[Dict],
                "events": List[Dict],
                "current_classification": Optional[Dict],
            }
        """
        history = self._load_history(asset_key)
        candidates = [
            ClassificationCandidate.from_dict(c)
            for c in history.get("candidates", [])
        ]
        decisions = [
            ClassificationDecision.from_dict(d)
            for d in history.get("decisions", [])
        ]

        # 使用 Resolver 解析当前分类
        from .classification_resolver import ClassificationResolver
        resolver = ClassificationResolver()
        current = resolver.resolve(candidates, decisions)

        return {
            "asset_key": asset_key,
            "candidates": [c.to_dict() for c in candidates],
            "decisions": [d.to_dict() for d in decisions],
            "events": history.get("events", []),
            "current_classification": current,
        }

    def get_current_classification(self, asset_key: str) -> Optional[Dict]:
        """获取资产的当前正式分类"""
        history = self.get_history(asset_key)
        return history["current_classification"]

    # ========================================================================
    # SQLite 索引操作（搜索用，可重建）
    # ========================================================================

    def _upsert_candidate_to_db(self, candidate: ClassificationCandidate) -> None:
        """将候选 upsert 到 SQLite（搜索索引）"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute("""
                INSERT OR REPLACE INTO classification_candidates
                    (candidate_id, asset_key, asset_id, source,
                     category, subcategory, role, confidence,
                     needs_review, created_at, classifier_name,
                     classifier_version, taxonomy_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                candidate.candidate_id,
                candidate.asset_key,
                candidate.asset_id,
                candidate.source.value,
                candidate.category,
                candidate.subcategory,
                candidate.role,
                candidate.confidence,
                1 if candidate.needs_review else 0,
                candidate.created_at,
                candidate.classifier_name,
                candidate.classifier_version,
                candidate.taxonomy_version,
            ))

    def _upsert_decision_to_db(self, decision: ClassificationDecision) -> None:
        """将决策 upsert 到 SQLite（搜索索引）"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute("""
                INSERT OR REPLACE INTO classification_decisions
                    (decision_id, asset_key, candidate_id,
                     decision_type, actor_type, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                decision.decision_id,
                decision.asset_key,
                decision.candidate_id,
                decision.decision_type.value,
                decision.actor_type,
                decision.reason,
                decision.created_at,
            ))

    def _upsert_event_to_db(self, event: ClassificationEvent) -> None:
        """将事件 upsert 到 SQLite（搜索索引）"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute("""
                INSERT OR REPLACE INTO classification_events
                    (event_id, asset_key, asset_id, event_type,
                     source, candidate_id, decision_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.event_id,
                event.asset_key,
                event.asset_id,
                event.event_type.value,
                event.source.value,
                event.candidate_id,
                event.decision_id,
                event.created_at,
            ))

    def _delete_candidate_from_db(self, candidate_id: str) -> None:
        """从 SQLite 索引中删除指定 Candidate 记录"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "DELETE FROM classification_candidates WHERE candidate_id = ?",
                (candidate_id,),
            )

    def _delete_decision_from_db(self, decision_id: str) -> None:
        """从 SQLite 索引中删除指定 Decision 记录"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "DELETE FROM classification_decisions WHERE decision_id = ?",
                (decision_id,),
            )

    def _delete_events_by_candidate_from_db(self, candidate_id: str) -> None:
        """从 SQLite 索引中删除与指定 Candidate 关联的 Event 记录"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "DELETE FROM classification_events WHERE candidate_id = ?",
                (candidate_id,),
            )

    def _delete_events_by_decision_from_db(self, decision_id: str) -> None:
        """从 SQLite 索引中删除与指定 Decision 关联的 Event 记录"""
        from database import DatabaseConnection

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            conn.execute(
                "DELETE FROM classification_events WHERE decision_id = ?",
                (decision_id,),
            )

    def _rollback_candidate_from_json(
        self, asset_key: str, candidate_id: str
    ) -> None:
        """
        从 JSON 中回滚指定 Candidate 及其创建事件。

        用于 add_candidate 的 SQLite 写入失败时恢复 JSON 一致性。
        与 Service 层的 _rollback_candidate 不同，此方法不涉及 SQLite 删除
        （因为 SQLite 写入本来就失败了）。
        """
        history = self._load_history(asset_key)
        history["candidates"] = [
            c for c in history.get("candidates", [])
            if c.get("candidate_id") != candidate_id
        ]
        history["events"] = [
            e for e in history.get("events", [])
            if not (
                e.get("candidate_id") == candidate_id
                and e.get("event_type") == "candidate_created"
            )
        ]
        self._save_history(asset_key, history)

    def _rollback_decision_from_json(
        self, asset_key: str, decision_id: str
    ) -> None:
        """
        从 JSON 中回滚指定 Decision 及其事件。

        用于 add_decision 的 SQLite 写入失败时恢复 JSON 一致性。
        与 Service 层的 _rollback_decision 不同，此方法不涉及 SQLite 删除
        （因为 SQLite 写入本来就失败了）。
        """
        history = self._load_history(asset_key)
        history["decisions"] = [
            d for d in history.get("decisions", [])
            if d.get("decision_id") != decision_id
        ]
        history["events"] = [
            e for e in history.get("events", [])
            if e.get("decision_id") != decision_id
        ]
        self._save_history(asset_key, history)

    # ========================================================================
    # 恢复和重建
    # ========================================================================

    def reconcile(self) -> Dict[str, int]:
        """
        从分类历史 JSON 文件重建 SQLite 索引。

        Returns:
            {"synced": N, "failed": N}
        """
        if not self.db_path:
            return {"synced": 0, "failed": 0}

        synced = 0
        failed = 0

        if not os.path.isdir(self.history_dir):
            return {"synced": 0, "failed": 0}

        for filename in os.listdir(self.history_dir):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(self.history_dir, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    history = json.load(f)

                asset_key = history.get("asset_key", "")
                if not asset_key:
                    continue

                # 重建候选索引
                for cand_dict in history.get("candidates", []):
                    candidate = ClassificationCandidate.from_dict(cand_dict)
                    self._upsert_candidate_to_db(candidate)

                # 重建决策索引
                for dec_dict in history.get("decisions", []):
                    decision = ClassificationDecision.from_dict(dec_dict)
                    self._upsert_decision_to_db(decision)

                # 重建事件索引
                for evt_dict in history.get("events", []):
                    event = ClassificationEvent.from_dict(evt_dict)
                    self._upsert_event_to_db(event)

                synced += 1
            except (json.JSONDecodeError, KeyError, IOError):
                failed += 1

        return {"synced": synced, "failed": failed}
