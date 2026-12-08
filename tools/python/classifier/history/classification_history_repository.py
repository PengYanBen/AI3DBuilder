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
import sqlite3
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .classification_source import ClassificationSource
from .classification_candidate import ClassificationCandidate
from .classification_decision import ClassificationDecision
from .classification_event import ClassificationEvent


class ClassificationHistoryError(Exception):
    """分类历史存储错误"""


class ClassificationHistoryRecoveryError(ClassificationHistoryError):
    """
    分类历史恢复失败错误。

    当 SQLite 写入失败后 JSON 回滚也失败时抛出。
    包含原始 SQLite 错误和 JSON 回滚错误，便于诊断。
    """
    def __init__(
        self,
        original_error: Exception,
        recovery_error: Exception,
        message: str,
    ):
        self.original_error = original_error
        self.recovery_error = recovery_error
        super().__init__(message)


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

        # 同步 SQLite（搜索索引）— Candidate + Event 在同一事务中
        if self.db_path:
            try:
                self._upsert_candidate_and_event_to_db(candidate, event)
            except Exception as sqlite_err:
                # SQLite 写入失败：从 JSON 中回滚已添加的记录
                try:
                    self._rollback_candidate_from_json(
                        candidate.asset_key, candidate.candidate_id
                    )
                except Exception as rollback_err:
                    raise ClassificationHistoryRecoveryError(
                        original_error=sqlite_err,
                        recovery_error=rollback_err,
                        message=(
                            f"Failed to sync candidate {candidate.candidate_id} "
                            f"to SQLite for asset_key={candidate.asset_key}. "
                            f"JSON rollback also failed. "
                            f"SQLite error: {sqlite_err}. "
                            f"Rollback error: {rollback_err}"
                        ),
                    ) from rollback_err
                raise ClassificationHistoryError(
                    f"Failed to sync candidate {candidate.candidate_id} "
                    f"to SQLite for asset_key={candidate.asset_key}. "
                    f"JSON has been rolled back."
                ) from sqlite_err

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

        # 同步 SQLite（搜索索引）— Decision + Event 在同一事务中
        if self.db_path:
            try:
                self._upsert_decision_and_event_to_db(decision, event)
            except Exception as sqlite_err:
                # SQLite 写入失败：从 JSON 中回滚已添加的记录
                try:
                    self._rollback_decision_from_json(
                        decision.asset_key, decision.decision_id
                    )
                except Exception as rollback_err:
                    raise ClassificationHistoryRecoveryError(
                        original_error=sqlite_err,
                        recovery_error=rollback_err,
                        message=(
                            f"Failed to sync decision {decision.decision_id} "
                            f"to SQLite for asset_key={decision.asset_key}. "
                            f"JSON rollback also failed. "
                            f"SQLite error: {sqlite_err}. "
                            f"Rollback error: {rollback_err}"
                        ),
                    ) from rollback_err
                raise ClassificationHistoryError(
                    f"Failed to sync decision {decision.decision_id} "
                    f"to SQLite for asset_key={decision.asset_key}. "
                    f"JSON has been rolled back."
                ) from sqlite_err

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

    def _upsert_candidate_and_event_to_db(
        self, candidate: ClassificationCandidate, event: ClassificationEvent
    ) -> None:
        """
        在同一个 SQLite 事务中 upsert Candidate 和 Event。

        保证 Candidate + Event 的原子性：要么两者都成功写入，
        要么两者都不写入（事务回滚）。
        """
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

    def _upsert_decision_and_event_to_db(
        self, decision: ClassificationDecision, event: ClassificationEvent
    ) -> None:
        """
        在同一个 SQLite 事务中 upsert Decision 和 Event。

        保证 Decision + Event 的原子性：要么两者都成功写入，
        要么两者都不写入（事务回滚）。
        """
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

    def _delete_stale_sqlite_records(
        self,
        asset_keys: set,
        json_candidate_ids: set,
        json_decision_ids: set,
        json_event_ids: set,
    ) -> int:
        """
        删除 SQLite 中存在于指定 asset_keys 但不存在于对应 JSON 记录中的多余记录。

        只处理有对应 JSON 文件的 asset_key，不影响其他资产的 SQLite 记录。
        处理 candidates、decisions、events 三张表。

        Returns:
            删除的记录总数
        """
        from database import DatabaseConnection

        if not asset_keys:
            return 0

        deleted = 0
        asset_key_list = list(asset_keys)
        placeholders = ",".join("?" * len(asset_key_list))

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            # 删除多余的 candidate 记录
            rows = conn.execute(
                f"SELECT candidate_id FROM classification_candidates "
                f"WHERE asset_key IN ({placeholders})",
                asset_key_list,
            ).fetchall()
            for row in rows:
                cid = row["candidate_id"]
                if cid not in json_candidate_ids:
                    conn.execute(
                        "DELETE FROM classification_candidates "
                        "WHERE candidate_id = ?",
                        (cid,),
                    )
                    deleted += 1

            # 删除多余的 decision 记录
            rows = conn.execute(
                f"SELECT decision_id FROM classification_decisions "
                f"WHERE asset_key IN ({placeholders})",
                asset_key_list,
            ).fetchall()
            for row in rows:
                did = row["decision_id"]
                if did not in json_decision_ids:
                    conn.execute(
                        "DELETE FROM classification_decisions "
                        "WHERE decision_id = ?",
                        (did,),
                    )
                    deleted += 1

            # 删除多余的 event 记录
            rows = conn.execute(
                f"SELECT event_id FROM classification_events "
                f"WHERE asset_key IN ({placeholders})",
                asset_key_list,
            ).fetchall()
            for row in rows:
                eid = row["event_id"]
                if eid not in json_event_ids:
                    conn.execute(
                        "DELETE FROM classification_events WHERE event_id = ?",
                        (eid,),
                    )
                    deleted += 1

        return deleted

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

        1. 对每个 JSON 文件，upsert 所有 candidates/decisions/events 到 SQLite
        2. 对每个有对应 JSON 文件的 asset_key，删除 SQLite 中该 asset_key 下
           但 JSON 中不存在的多余记录（candidates、decisions、events 三张表）
        3. 不删除没有对应 JSON 文件的 asset_key 的 SQLite 记录

        Returns:
            {"synced": N, "deleted": N, "failed": N}
        """
        if not self.db_path:
            return {"synced": 0, "deleted": 0, "failed": 0}

        synced = 0
        failed = 0

        if not os.path.isdir(self.history_dir):
            return {"synced": 0, "deleted": 0, "failed": 0}

        # 收集所有 JSON 文件中的 asset_key 和对应的记录 ID
        json_asset_keys: set = set()
        json_candidate_ids: set = set()
        json_decision_ids: set = set()
        json_event_ids: set = set()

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

                json_asset_keys.add(asset_key)

                # 收集 JSON 中的所有 ID
                for cand_dict in history.get("candidates", []):
                    json_candidate_ids.add(cand_dict.get("candidate_id", ""))

                for dec_dict in history.get("decisions", []):
                    json_decision_ids.add(dec_dict.get("decision_id", ""))

                for evt_dict in history.get("events", []):
                    json_event_ids.add(evt_dict.get("event_id", ""))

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

        # 删除 SQLite 中存在于 JSON asset_keys 但不存在于 JSON 记录中的多余记录
        deleted = self._delete_stale_sqlite_records(
            json_asset_keys, json_candidate_ids, json_decision_ids, json_event_ids
        )

        # 恢复标记文件处理：同步 SQLite assets 表
        recovered = 0
        recovery_failed = 0
        recovery_cleanup_failed = 0
        corrupted_markers = 0
        if self.db_path:
            data_dir = os.path.dirname(self.history_dir)
            from recovery_pending import (
                get_all_recovery_pending, delete_recovery_pending,
                RecoveryPendingCorruptedError,
            )
            from database import DatabaseConnection
            from manifest_writer import load_manifest, validate_manifest_record
            from manifest_writer import ManifestError

            valid_list, corrupted_list = get_all_recovery_pending(data_dir)
            corrupted_markers = len(corrupted_list)

            for recovery_info in valid_list:
                asset_key = recovery_info.get("asset_key", "")
                manifest_path = recovery_info.get("manifest_path", "")
                expected_asset_id = recovery_info.get("asset_id", "")

                # RC-4: Manifest 文件不存在时不删除标记，保留供后续重试
                if not os.path.isfile(manifest_path):
                    recovery_failed += 1
                    continue

                try:
                    record = load_manifest(manifest_path)

                    # 完整 Manifest 结构验证
                    validate_manifest_record(record)

                    # 验证 asset_id 与 Recovery Pending 中的一致
                    if record["asset_id"] != expected_asset_id:
                        recovery_failed += 1
                        continue

                    classification = record.get("classification", {})

                    # 验证需要同步到 SQLite 的字段类型
                    # 不使用默认值掩盖结构错误
                    str_fields = ["category", "subcategory", "role",
                                  "facade_orientation"]
                    for field_name in str_fields:
                        val = classification.get(field_name)
                        if not isinstance(val, str):
                            recovery_failed += 1
                            continue

                    # confidence 必须为数值且在合法范围
                    confidence = classification.get("confidence")
                    if not isinstance(confidence, (int, float)):
                        recovery_failed += 1
                        continue
                    if not (0.0 <= confidence <= 1.0):
                        recovery_failed += 1
                        continue

                    # needs_review 必须为 bool
                    needs_review = classification.get("needs_review")
                    if not isinstance(needs_review, bool):
                        recovery_failed += 1
                        continue

                    conn_manager = DatabaseConnection(self.db_path)
                    with conn_manager as conn:
                        cursor = conn.execute(
                            "UPDATE assets SET "
                            "category = ?, subcategory = ?, "
                            "role = ?, facade_orientation = ?, "
                            "confidence = ?, needs_review = ? "
                            "WHERE asset_id = ?",
                            (
                                classification["category"],
                                classification["subcategory"],
                                classification["role"],
                                classification["facade_orientation"],
                                confidence,
                                1 if needs_review else 0,
                                record["asset_id"],
                            ),
                        )

                        # Task 1: 检查 rowcount
                        if cursor.rowcount != 1:
                            recovery_failed += 1
                            continue

                    # RC-1: 只有恢复成功后才删除标记文件
                    recovered += 1
                    if asset_key:
                        try:
                            delete_recovery_pending(data_dir, asset_key)
                        except OSError:
                            # Task 2: 删除失败单独报告，不影响 recovered
                            recovery_cleanup_failed += 1
                except (sqlite3.Error, IOError, json.JSONDecodeError,
                        KeyError, ManifestError):
                    # RC-2: 精确捕获异常；保留标记供后续重试
                    recovery_failed += 1

        return {
            "synced": synced,
            "deleted": deleted,
            "failed": failed,
            "recovered": recovered,
            "recovery_failed": recovery_failed,
            "recovery_cleanup_failed": recovery_cleanup_failed,
            "corrupted_markers": corrupted_markers,
        }
