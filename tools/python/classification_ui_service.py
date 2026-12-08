"""
Phase 3 Task 7 — Classification UI Service

Godot UI 的 Python 服务层。通过 CLI 接收 JSON 请求，执行分类操作，返回 JSON 响应。

核心原则：
- 所有写操作必须经过 ClassificationHistoryRepository
- 所有写操作必须产生 ClassificationDecision 和 ClassificationEvent
- Manifest JSON 的更新由本服务层执行，不允许 Godot 直接写入
- 所有修改操作支持并发冲突检查（expected_version）

CLI 用法：
    python classification_ui_service.py \
        --request-file "data/tmp/classification_requests/{request_id}.json" \
        --project-root "D:/godotLearn/AI3DEnvironmentBuilder"

    stdout: 只输出协议 JSON Response
    stderr: 日志输出（调试信息、错误堆栈等）
    退出码: 0=成功, 1=请求处理错误, 2=参数错误, 3=系统错误
"""

import argparse
import json
import os
import sys
import traceback
from datetime import datetime, timezone
from typing import Dict, List, Optional


class ClassificationUIService:
    """分类 UI 服务层"""

    def __init__(self, project_root: str):
        self.project_root = project_root

        # 添加 tools/python 和 tools/python/classifier 到 sys.path
        # classifier/__init__.py 使用隐式相对导入，需要 classifier 目录在 sys.path 中
        tools_python = os.path.join(project_root, "tools", "python")
        if tools_python not in sys.path:
            sys.path.insert(0, tools_python)
        classifier_dir = os.path.join(tools_python, "classifier")
        if classifier_dir not in sys.path:
            sys.path.insert(0, classifier_dir)

        from classification_taxonomy import ClassificationTaxonomy
        from classifier.history import (
            ClassificationHistoryRepository,
            ClassificationResolver,
            ClassificationCandidate,
            ClassificationDecision,
            ClassificationSource,
            DecisionType,
        )
        from manifest_repository import ManifestRepository, ManifestRecoveryError
        from database import generate_asset_key

        self.taxonomy = ClassificationTaxonomy(
            os.path.join(project_root, "schemas",
                         "classification_taxonomy_v1_data.json")
        )
        self.taxonomy.load()

        self.history_repo = ClassificationHistoryRepository(
            os.path.join(project_root, "data", "classification_history"),
            os.path.join(project_root, "data", "asset_index.db"),
        )

        self.resolver = ClassificationResolver()

        self.manifest_repo = ManifestRepository(
            os.path.join(project_root, "data", "manifests"),
            os.path.join(project_root, "data", "asset_index.db"),
        )

        # 保存引用供方法使用
        self._ClassificationCandidate = ClassificationCandidate
        self._ClassificationDecision = ClassificationDecision
        self._ClassificationSource = ClassificationSource
        self._DecisionType = DecisionType
        self._generate_asset_key = generate_asset_key

        # 文件锁目录（用于并发写入保护）
        self._lock_dir = os.path.join(project_root, "data", "tmp",
                                       "classification_locks")
        os.makedirs(self._lock_dir, exist_ok=True)

    def handle_request(self, request: dict) -> dict:
        """处理 JSON 请求，返回 JSON 响应"""
        request_id = request.get("request_id", "")
        action = request.get("action", "")
        params = request.get("params", {})

        # 将 request_id 传入 params，供 submit_override 做去重
        params["_request_id"] = request_id

        # P2: 空 asset_id 拒绝（对需要 asset_id 的操作）
        if action in ("get_classification_detail", "submit_override"):
            asset_id = params.get("asset_id", "")
            if not asset_id:
                return {
                    "request_id": request_id,
                    "status": "error",
                    "error_code": "VALIDATION_ERROR",
                    "error_message": "asset_id is required",
                }

        handlers = {
            "get_classification_detail": self._get_classification_detail,
            "get_taxonomy": self._get_taxonomy,
            "submit_override": self._submit_override,
        }

        handler = handlers.get(action)
        if handler is None:
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": "VALIDATION_ERROR",
                "error_message": f"Unknown action: {action}",
            }

        try:
            data = handler(params)
            return {
                "request_id": request_id,
                "status": "ok",
                "data": data,
            }
        except _ConflictError as e:
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": "CONFLICT",
                "error_message": str(e),
                "error_details": e.details,
            }
        except _ValidationError as e:
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": "VALIDATION_ERROR",
                "error_message": str(e),
            }
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            return {
                "request_id": request_id,
                "status": "error",
                "error_code": type(e).__name__,
                "error_message": str(e),
            }

    # ========================================================================
    # 辅助：asset_key 计算
    # ========================================================================

    def _get_asset_key(self, asset_id: str) -> str:
        """从 manifest 数据计算 asset_key"""
        manifest = self.manifest_repo.crud.read(asset_id)
        if manifest is None:
            raise _ValidationError(f"Asset not found: {asset_id}")

        source = manifest.get("source", {})
        library_id = source.get("library_id", "")
        relative_path = source.get("relative_path", "")

        if not library_id or not relative_path:
            raise _ValidationError(
                f"Cannot compute asset_key: missing library_id or relative_path "
                f"in manifest for asset_id={asset_id}"
            )

        return self._generate_asset_key(library_id, relative_path)

    # ========================================================================
    # 查询操作
    # ========================================================================

    def _get_classification_detail(self, params: dict) -> dict:
        """
        获取资产的完整分类信息（当前分类 + 候选 + 决策 + 事件）。

        当前分类来源优先级：
        1. 如果 History 中有候选和决策，使用 Resolver 解析
        2. 否则从 Manifest JSON 的 classification 字段读取
        """
        asset_id = params["asset_id"]

        # 计算 asset_key（History 使用 asset_key，不是 asset_id）
        asset_key = self._get_asset_key(asset_id)

        # 从 Manifest 读取分类信息
        manifest = self.manifest_repo.crud.read(asset_id)
        manifest_classification = None
        if manifest:
            manifest_classification = manifest.get("classification", {})

        # 从 History 读取候选、决策、事件（使用 asset_key）
        candidates = self.history_repo.get_candidates(asset_key)
        decisions = self.history_repo.get_decisions(asset_key)
        events = self.history_repo.get_events(asset_key)

        # 使用 Resolver 解析当前分类
        current = None
        if candidates and decisions:
            current = self.resolver.resolve(candidates, decisions)

        # 如果 Resolver 无法解析，回退到 Manifest 中的分类
        if current is None and manifest_classification:
            current = manifest_classification

        # 构建 version（基于最新决策时间或 Manifest 分类时间）
        version = ""
        if decisions:
            latest_decision = max(decisions, key=lambda d: d.created_at)
            version = latest_decision.created_at
        elif manifest_classification:
            version = manifest.get("review", {}).get(
                "reviewed_at", ""
            )

        # 构建候选响应（包含决策信息）
        candidate_list = []
        decision_map = {}
        for d in decisions:
            if d.candidate_id not in decision_map:
                decision_map[d.candidate_id] = []
            decision_map[d.candidate_id].append({
                "decision_id": d.decision_id,
                "decision_type": d.decision_type.value
                                 if hasattr(d.decision_type, "value")
                                 else str(d.decision_type),
                "actor_type": d.actor_type,
                "decided_at": d.created_at,
                "reason": d.reason,
            })

        for c in candidates:
            candidate_dict = self._candidate_to_dict(c)
            candidate_dict["decisions"] = decision_map.get(
                c.candidate_id, []
            )
            candidate_list.append(candidate_dict)

        # 构建决策响应
        decision_list = []
        for d in decisions:
            decision_list.append({
                "decision_id": d.decision_id,
                "candidate_id": d.candidate_id,
                "decision_type": d.decision_type.value
                                 if hasattr(d.decision_type, "value")
                                 else str(d.decision_type),
                "actor_type": d.actor_type,
                "decided_at": d.created_at,
                "reason": d.reason,
            })

        # 构建事件响应
        event_list = []
        for e in events:
            event_list.append({
                "event_id": e.event_id,
                "event_type": e.event_type.value
                              if hasattr(e.event_type, "value")
                              else str(e.event_type),
                "source": e.source.value
                          if hasattr(e.source, "value")
                          else str(e.source),
                "candidate_id": e.candidate_id,
                "decision_id": e.decision_id,
                "created_at": e.created_at,
                "metadata": e.metadata,
            })

        # 检查恢复标记文件（ManifestRecoveryError 后的未完成操作）
        from recovery_pending import get_recovery_pending
        from recovery_pending import RecoveryPendingCorruptedError

        recovery_info = None
        recovery_corrupted = False
        recovery_corrupted_error = ""
        try:
            recovery_info = get_recovery_pending(
                os.path.join(self.project_root, "data"), asset_key
            )
        except RecoveryPendingCorruptedError as e:
            recovery_corrupted = True
            recovery_corrupted_error = str(e)

        result = {
            "asset_id": asset_id,
            "current": self._add_version(current, version)
                       if current else None,
            "candidates": candidate_list,
            "decisions": decision_list,
            "events": event_list,
        }

        if recovery_corrupted:
            result["recovery_corrupted"] = True
            result["recovery_corrupted_error"] = recovery_corrupted_error

        if recovery_info:
            result["recovery_pending"] = True
            result["recovery_info"] = {
                "old_classification": recovery_info.get("old_classification"),
                "new_classification": recovery_info.get("new_classification"),
                "error": recovery_info.get("error"),
                "created_at": recovery_info.get("created_at"),
            }

        return result

    def _get_taxonomy(self, params: dict) -> dict:
        """获取分类体系定义"""
        categories = []
        for cat_name in self.taxonomy.get_categories():
            cat_def = self.taxonomy.get_category_definition(cat_name)
            subcats = self.taxonomy.get_subcategories(cat_name)
            # subcategories 可能是字符串列表或字典列表，统一处理
            subcat_list = []
            for sc in subcats:
                if isinstance(sc, dict):
                    subcat_list.append(sc.get("name", ""))
                else:
                    subcat_list.append(sc)
            categories.append({
                "name": cat_name,
                "description": cat_def.get("description", ""),
                "subcategories": subcat_list,
            })

        roles = []
        for role_name in self.taxonomy.get_roles():
            role_def = self.taxonomy.get_role_definition(role_name)
            roles.append({
                "name": role_name,
                "description": role_def.get("description", ""),
                "applicable_categories": role_def.get(
                    "applicable_categories", []
                ),
            })

        return {
            "taxonomy_version": self.taxonomy.get_version(),
            "categories": categories,
            "roles": roles,
            "facade_orientations": self.taxonomy.get_facade_orientations(),
        }

    # ========================================================================
    # 操作：submit_override
    # ========================================================================

    def _submit_override(self, params: dict) -> dict:
        """
        人工覆盖分类。

        P0-1 并发版本检查：
        - expected_version 必须存在且非空，缺失时拒绝写入
        - current_version 必须存在且可验证，缺失时拒绝写入
        - 版本不一致时返回 CONFLICT，携带最新分类数据和最新 version
        - 版本比较和写入必须具有原子性（文件锁 compare-and-write）

        P0-2 分类写入一致性：
        - request_id 去重：重复提交相同 request_id 不重复产生历史事件
        - 失败回滚：Candidate/Decision/Manifest 写入失败时回滚已持久化数据
        - Manifest 和 History 最终一致，SQLite 可通过权威数据重建
        """
        asset_id = params["asset_id"]
        request_id = params.get("_request_id", "")
        expected_version = params.get("expected_version", "")
        category = params.get("category", "other")
        subcategory = params.get("subcategory", "unknown")
        role = params.get("role", "none")
        facade_orientation = params.get("facade_orientation", "unknown")
        tags = params.get("tags", [])
        notes = params.get("notes", "")

        # 1. expected_version 强制非空
        if not expected_version:
            raise _ValidationError(
                "expected_version is required for override operations"
            )

        # 2. 验证分类值
        self._validate_classification(category, subcategory, role, facade_orientation)

        # 3. 计算 asset_key
        asset_key = self._get_asset_key(asset_id)

        # 4. 获取文件锁（保护 compare-and-write 原子性）
        lock_path = os.path.join(self._lock_dir, f"{asset_key}.lock")
        lock = _AssetLock(lock_path)
        try:
            lock.acquire()

            # 5. 读取当前 manifest
            manifest = self.manifest_repo.crud.read(asset_id)
            if manifest is None:
                raise _ValidationError(f"Asset not found: {asset_id}")

            # 6. request_id 去重检查
            existing_classification = manifest.get("classification", {})
            last_request_id = existing_classification.get(
                "last_override_request_id", ""
            )
            if request_id and last_request_id == request_id:
                # 重复请求：直接返回当前分类数据（幂等）
                current_cls = self._get_current_classification(
                    asset_key, manifest
                )
                current_version = self._compute_current_version(
                    asset_key, manifest
                )
                current_with_version = self._add_version(
                    current_cls, current_version
                )
                return {
                    "candidate_id": "",
                    "decision_id": "",
                    "current": current_with_version,
                    "idempotent": True,
                }

            # 7. 版本冲突检查（expected_version 必须匹配 current_version）
            current_version = self._compute_current_version(
                asset_key, manifest
            )
            if not current_version:
                raise _ValidationError(
                    f"Cannot determine current version for asset {asset_id}"
                )

            if expected_version != current_version:
                # 版本冲突：返回当前分类数据 + version 供 UI 刷新
                current_cls = self._get_current_classification(
                    asset_key, manifest
                )
                current_with_version = self._add_version(
                    current_cls, current_version
                )
                raise _ConflictError(
                    f"Version mismatch: expected={expected_version}, "
                    f"actual={current_version}",
                    details={
                        "current": current_with_version,
                        "version": current_version,
                    },
                )

            # 8. 保存当前分类（用于 previous_classification）
            previous_classification = manifest.get("classification", {})

            # 9. 创建 HUMAN 来源的 Candidate
            now = datetime.now(timezone.utc).isoformat()
            candidate = self._ClassificationCandidate(
                asset_key=asset_key,
                asset_id=asset_id,
                source=self._ClassificationSource.HUMAN,
                category=category,
                subcategory=subcategory,
                role=role,
                facade_orientation=facade_orientation,
                confidence=1.0,
                tags=tags,
                needs_review=False,
                evidence=[f"Human override: {notes}"] if notes else ["Human override"],
                matched_rules=[],
                conflicts=[],
                classifier_name="human",
                classifier_version="1.0.0",
                taxonomy_version=self.taxonomy.get_version(),
                created_at=now,
            )

            # 10. 添加 Candidate 到 History（有幂等检查）
            self.history_repo.add_candidate(candidate)

            # 11. 创建 OVERRIDE Decision
            resulting_classification = candidate.to_classification_result_dict()
            decision = self._ClassificationDecision(
                asset_key=asset_key,
                candidate_id=candidate.candidate_id,
                decision_type=self._DecisionType.OVERRIDE,
                previous_classification=previous_classification if previous_classification else None,
                resulting_classification=resulting_classification,
                reason=notes if notes else "Human override",
                created_at=now,
                actor_type="human",
            )

            # 12. 添加 Decision 到 History（有幂等检查）
            try:
                self.history_repo.add_decision(
                    decision,
                    source=self._ClassificationSource.HUMAN,
                    asset_id=asset_id,
                )
            except Exception:
                # 回滚 Candidate
                self._rollback_candidate(asset_key, candidate.candidate_id)
                raise

            # 13. 更新 Manifest JSON 的 classification 字段
            new_classification = dict(resulting_classification)
            new_classification["provenance"] = "human"
            new_classification["needs_review"] = False
            new_classification["last_override_request_id"] = request_id

            manifest_updates = {
                "classification": new_classification,
                "review": {
                    "status": "reviewed",
                    "reviewed_at": now,
                    "reviewed_by": "human",
                },
            }

            try:
                update_result = self.manifest_repo.crud.update(
                    asset_id, manifest_updates
                )
            except Exception as exc:
                # 检查是否是 ManifestRecoveryError（Manifest 恢复失败）
                from manifest_repository import ManifestRecoveryError
                if isinstance(exc, ManifestRecoveryError):
                    # Manifest 恢复失败：Manifest 已是新值，SQLite assets 未同步
                    # 不回滚 History（保留 Decision + Candidate），创建恢复标记文件
                    # 后续可通过 Reconcile 恢复 SQLite assets 表
                    from recovery_pending import create_recovery_pending
                    manifest_path = os.path.join(
                        self.manifest_repo.crud.manifest_dir, f"{asset_id}.json"
                    )
                    try:
                        create_recovery_pending(
                            os.path.join(self.project_root, "data"),
                            asset_key,
                            asset_id,
                            manifest_path,
                            previous_classification,
                            new_classification,
                            exc,
                        )
                    except Exception as marker_err:
                        # 标记创建失败：Manifest 已是新值但无恢复标记
                        # 数据处于未完成恢复状态，无法通过 Reconcile 自动恢复
                        # 保留原始 ManifestRecoveryError 和标记创建错误
                        raise _RecoveryMarkerCreationError(
                            original_error=exc,
                            marker_error=marker_err,
                            asset_id=asset_id,
                            asset_key=asset_key,
                        ) from marker_err
                    raise
                # 其他异常：回滚 Decision 和 Candidate
                self._rollback_decision(asset_key, decision.decision_id)
                self._rollback_candidate(asset_key, candidate.candidate_id)
                raise

            # 检查 update() 是否返回 None（Manifest 不存在）
            if update_result is None:
                # Manifest 不存在，视为操作失败，回滚 History
                self._rollback_decision(asset_key, decision.decision_id)
                self._rollback_candidate(asset_key, candidate.candidate_id)
                raise ValueError(
                    f"Manifest not found for asset_id={asset_id}, "
                    f"override cannot be applied"
                )

            # 14. 返回新的当前分类（含 version）
            current_with_version = self._add_version(new_classification, now)

            return {
                "candidate_id": candidate.candidate_id,
                "decision_id": decision.decision_id,
                "current": current_with_version,
            }
        finally:
            lock.release()

    # ========================================================================
    # 辅助方法
    # ========================================================================

    def _validate_classification(
        self, category: str, subcategory: str, role: str, facade_orientation: str
    ) -> None:
        """验证分类值是否合法"""
        # 验证 category
        valid_categories = self.taxonomy.get_categories()
        if category not in valid_categories:
            raise _ValidationError(
                f"Invalid category: '{category}'. "
                f"Valid categories: {', '.join(valid_categories)}"
            )

        # 验证 subcategory
        valid_subcategories = self.taxonomy.get_subcategories(category)
        # subcategories 可能是字符串列表或字典列表
        valid_subcat_names = []
        for sc in valid_subcategories:
            if isinstance(sc, dict):
                valid_subcat_names.append(sc.get("name", ""))
            else:
                valid_subcat_names.append(sc)
        if subcategory not in valid_subcat_names:
            raise _ValidationError(
                f"Invalid subcategory: '{subcategory}' for category '{category}'. "
                f"Valid subcategories: {', '.join(valid_subcat_names)}"
            )

        # 验证 role
        valid_roles = self.taxonomy.get_roles()
        if role not in valid_roles and role != "none":
            raise _ValidationError(
                f"Invalid role: '{role}'. Valid roles: {', '.join(valid_roles + ['none'])}"
            )

        # 验证 role 的 applicable_categories
        if role != "none":
            role_def = self.taxonomy.get_role_definition(role)
            applicable = role_def.get("applicable_categories", [])
            if applicable and category not in applicable:
                raise _ValidationError(
                    f"Role '{role}' is not applicable to category '{category}'. "
                    f"Applicable categories: {', '.join(applicable)}"
                )

        # 验证 facade_orientation
        valid_orientations = self.taxonomy.get_facade_orientations()
        if facade_orientation not in valid_orientations:
            raise _ValidationError(
                f"Invalid facade_orientation: '{facade_orientation}'. "
                f"Valid orientations: {', '.join(valid_orientations)}"
            )

    def _compute_current_version(self, asset_key: str, manifest: dict) -> str:
        """计算当前分类的 version（基于最新 decision 时间或 manifest review 时间）"""
        decisions = self.history_repo.get_decisions(asset_key)
        if decisions:
            latest_decision = max(decisions, key=lambda d: d.created_at)
            return latest_decision.created_at

        review = manifest.get("review", {})
        return review.get("reviewed_at", "")

    def _get_current_classification(
        self, asset_key: str, manifest: dict
    ) -> Optional[dict]:
        """获取当前分类（Resolver 优先，回退到 Manifest）"""
        candidates = self.history_repo.get_candidates(asset_key)
        decisions = self.history_repo.get_decisions(asset_key)

        current = None
        if candidates and decisions:
            current = self.resolver.resolve(candidates, decisions)

        if current is None:
            current = manifest.get("classification", {})

        return current

    def _candidate_to_dict(self, candidate) -> dict:
        """将 ClassificationCandidate 转换为字典"""
        return {
            "candidate_id": candidate.candidate_id,
            "source": candidate.source.value
                      if hasattr(candidate.source, "value")
                      else str(candidate.source),
            "category": candidate.category,
            "subcategory": candidate.subcategory,
            "role": candidate.role,
            "facade_orientation": candidate.facade_orientation,
            "confidence": candidate.confidence,
            "evidence": candidate.evidence,
            "matched_rules": candidate.matched_rules,
            "conflicts": candidate.conflicts,
            "created_at": candidate.created_at,
            "classifier_name": candidate.classifier_name,
            "classifier_version": candidate.classifier_version,
        }

    def _add_version(self, classification: dict, version: str) -> dict:
        """为分类字典添加 version 字段"""
        if classification is None:
            return None
        result = dict(classification)
        result["version"] = version
        return result

    def _rollback_candidate(self, asset_key: str, candidate_id: str) -> None:
        """
        回滚：从 History JSON 和 SQLite 中删除指定的 Candidate 及其创建事件。

        JSON 是权威源，SQLite 是可重建索引：
        - JSON 回滚成功后，尝试删除 SQLite 中的对应记录
        - SQLite 删除失败时记录警告但不阻止回滚完成（可通过 reconcile 重建）
        - JSON 回滚失败时抛出异常，上层需要知道回滚未成功
        """
        # 1. 回滚 JSON（权威源）
        try:
            history = self.history_repo._load_history(asset_key)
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
            self.history_repo._save_history(asset_key, history)
        except Exception as e:
            # JSON 回滚失败是严重问题，不能静默吞掉
            print(
                f"[ROLLBACK_ERROR] Failed to rollback candidate "
                f"{candidate_id} from JSON for asset_key={asset_key}: {e}",
                file=sys.stderr,
            )
            raise

        # 2. 同步删除 SQLite 索引（可重建，失败时记录警告）
        if self.history_repo.db_path:
            try:
                self.history_repo._delete_candidate_from_db(candidate_id)
                self.history_repo._delete_events_by_candidate_from_db(candidate_id)
            except Exception as e:
                # SQLite 是可重建索引，删除失败可通过 reconcile 恢复
                print(
                    f"[ROLLBACK_WARN] Failed to delete candidate {candidate_id} "
                    f"from SQLite for asset_key={asset_key}: {e}. "
                    f"Run reconcile to rebuild SQLite index.",
                    file=sys.stderr,
                )

    def _rollback_decision(self, asset_key: str, decision_id: str) -> None:
        """
        回滚：从 History JSON 和 SQLite 中删除指定的 Decision 及其事件。

        JSON 是权威源，SQLite 是可重建索引：
        - JSON 回滚成功后，尝试删除 SQLite 中的对应记录
        - SQLite 删除失败时记录警告但不阻止回滚完成（可通过 reconcile 重建）
        - JSON 回滚失败时抛出异常，上层需要知道回滚未成功
        """
        # 1. 回滚 JSON（权威源）
        try:
            history = self.history_repo._load_history(asset_key)
            history["decisions"] = [
                d for d in history.get("decisions", [])
                if d.get("decision_id") != decision_id
            ]
            history["events"] = [
                e for e in history.get("events", [])
                if e.get("decision_id") != decision_id
            ]
            self.history_repo._save_history(asset_key, history)
        except Exception as e:
            # JSON 回滚失败是严重问题，不能静默吞掉
            print(
                f"[ROLLBACK_ERROR] Failed to rollback decision "
                f"{decision_id} from JSON for asset_key={asset_key}: {e}",
                file=sys.stderr,
            )
            raise

        # 2. 同步删除 SQLite 索引（可重建，失败时记录警告）
        if self.history_repo.db_path:
            try:
                self.history_repo._delete_decision_from_db(decision_id)
                self.history_repo._delete_events_by_decision_from_db(decision_id)
            except Exception as e:
                # SQLite 是可重建索引，删除失败可通过 reconcile 恢复
                print(
                    f"[ROLLBACK_WARN] Failed to delete decision {decision_id} "
                    f"from SQLite for asset_key={asset_key}: {e}. "
                    f"Run reconcile to rebuild SQLite index.",
                    file=sys.stderr,
                )


# ============================================================================
# 自定义异常
# ============================================================================

class _ValidationError(Exception):
    """分类验证错误"""
    pass


class _ConflictError(Exception):
    """并发冲突错误"""

    def __init__(self, message: str, details: dict = None):
        super().__init__(message)
        self.details = details or {}


class _RecoveryMarkerCreationError(Exception):
    """
    恢复标记创建失败异常。

    ManifestRecoveryError 发生后，尝试创建恢复标记文件也失败时抛出。
    包含原始 ManifestRecoveryError 和标记创建错误。
    数据处于未完成恢复状态：Manifest 已是新值，SQLite assets 未同步，
    且无恢复标记文件可供 Reconcile 自动发现。
    """

    def __init__(
        self,
        original_error: Exception,
        marker_error: Exception,
        asset_id: str,
        asset_key: str,
    ):
        self.original_error = original_error
        self.marker_error = marker_error
        self.asset_id = asset_id
        self.asset_key = asset_key
        super().__init__(
            f"Recovery marker creation failed for asset {asset_id} "
            f"(asset_key={asset_key}). "
            f"Manifest is updated but SQLite assets is NOT synced. "
            f"No recovery marker exists for Reconcile to discover. "
            f"Original error: {original_error}. "
            f"Marker creation error: {marker_error}"
        )


# ============================================================================
# 跨进程文件锁（保护 compare-and-write 原子性）
# ============================================================================

class _AssetLock:
    """
    跨进程资产文件锁。

    每个资产使用独立的锁文件，不同资产的写入操作不会互相阻塞。
    锁文件位于 data/tmp/classification_locks/{asset_key}.lock。
    """

    def __init__(self, lock_path: str):
        self.lock_path = lock_path
        self._lock_file = None

    def acquire(self) -> None:
        """获取锁（阻塞等待）"""
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        self._lock_file = open(self.lock_path, "w")
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX)

    def release(self) -> None:
        """释放锁"""
        if self._lock_file is not None:
            if sys.platform == "win32":
                import msvcrt
                try:
                    msvcrt.locking(
                        self._lock_file.fileno(), msvcrt.LK_UNLCK, 1
                    )
                except OSError:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            self._lock_file.close()
            self._lock_file = None


# ============================================================================
# CLI 入口
# ============================================================================

def main():
    """主入口：CLI 模式"""
    parser = argparse.ArgumentParser(
        description="Classification UI Service for Godot"
    )
    parser.add_argument(
        "--request-file",
        required=True,
        help="Path to request JSON file",
    )
    parser.add_argument(
        "--project-root",
        required=True,
        help="Project root directory",
    )
    args = parser.parse_args()

    # 读取 Request 文件
    try:
        with open(args.request_file, "r", encoding="utf-8") as f:
            request = json.load(f)
    except FileNotFoundError:
        response = {
            "request_id": "",
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": f"Request file not found: {args.request_file}",
        }
        sys.stdout.write(json.dumps(response, ensure_ascii=False))
        sys.exit(2)
    except json.JSONDecodeError as e:
        response = {
            "request_id": "",
            "status": "error",
            "error_code": "PARSE_ERROR",
            "error_message": f"Invalid JSON in request file: {e}",
        }
        sys.stdout.write(json.dumps(response, ensure_ascii=False))
        sys.exit(2)

    # 处理请求
    try:
        service = ClassificationUIService(args.project_root)
        response = service.handle_request(request)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        response = {
            "request_id": request.get("request_id", ""),
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "error_message": str(e),
        }

    # stdout 只输出协议 JSON
    sys.stdout.write(json.dumps(response, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
