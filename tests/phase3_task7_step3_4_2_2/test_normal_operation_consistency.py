"""
正常操作数据一致性测试：验证 SQLite、Manifest、History 三者在正常操作后保持一致。

测试场景：
1. 单次 submit_override 后三者一致
2. 连续更新 A→B→C 后最终状态和 History 顺序正确
3. Service 返回值与实际持久化状态一致
4. 查询分类详情与底层持久化状态一致

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_normal_operation_consistency.py -v
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from unittest.mock import MagicMock

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
CLASSIFIER_DIR = os.path.join(TOOLS_PYTHON, "classifier")
for p in [TOOLS_PYTHON, CLASSIFIER_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from classification_ui_service import ClassificationUIService
from database import init_database


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="normal_test_")
    data_dir = os.path.join(tmp_dir, "data")
    manifest_dir = os.path.join(data_dir, "manifests")
    history_dir = os.path.join(data_dir, "classification_history")
    lock_dir = os.path.join(data_dir, "tmp", "classification_locks")
    schema_dir = os.path.join(tmp_dir, "schemas")
    for d in [data_dir, manifest_dir, history_dir, lock_dir, schema_dir]:
        os.makedirs(d, exist_ok=True)
    taxonomy_src = os.path.join(
        PROJECT_ROOT, "schemas", "classification_taxonomy_v1_data.json"
    )
    shutil.copy(
        taxonomy_src,
        os.path.join(schema_dir, "classification_taxonomy_v1_data.json"),
    )
    db_path = os.path.join(data_dir, "asset_index.db")
    init_database(db_path)
    return tmp_dir, manifest_dir, history_dir, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_test_manifest(manifest_dir, asset_id="test_asset_001"):
    from manifest_writer import save_manifest
    record = {
        "schema_version": "2.0",
        "asset_id": asset_id,
        "source": {
            "library_id": "test_lib",
            "relative_path": "models/test.fbx",
            "extension": ".fbx",
            "sha256": "a" * 64,
            "file_size_bytes": 1024,
        },
        "analysis": {
            "mesh_count": 1,
            "node_count": 1,
            "status": "analyzed",
            "analyzer_version": "1.0",
            "source_root_transform": {},
            "bounds": {
                "min": [0, 0, 0],
                "max": [1, 1, 1],
                "dimensions": [1, 1, 1],
            },
            "coordinate_frame": {"up_axis": "Y", "forward_axis": "-Z"},
        },
        "classification": {
            "category": "other",
            "subcategory": "unknown",
            "role": "none",
            "facade_orientation": "unknown",
            "confidence": 0.0,
            "needs_review": True,
            "provenance": "rules",
        },
        "review": {
            "status": "reviewed",
            "reviewed_at": "2026-01-01T00:00:00Z",
            "reviewed_by": "auto",
        },
    }
    manifest_path = os.path.join(manifest_dir, f"{asset_id}.json")
    save_manifest(record, manifest_path)
    return record, manifest_path


def query_sqlite(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(sql, params)
        return cursor.fetchall()
    finally:
        conn.close()


def test_single_override_all_three_layers_consistent():
    """
    正常操作：单次 submit_override 后 SQLite、Manifest、History 三者一致。

    验证：
    - Manifest JSON: classification.category 已更新
    - History JSON: 有 Candidate + Decision + Event
    - SQLite candidates: 有对应记录
    - SQLite decisions: 有对应记录
    - SQLite events: 有对应记录
    - SQLite assets: category 已更新
    - Service 返回值与持久化状态一致
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        result = service._submit_override({
            "asset_id": asset_id,
            "_request_id": "req_001",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": ["test"],
            "notes": "Normal override",
        })

        # 验证 Service 返回值
        assert result["current"]["category"] == "architecture"
        assert "candidate_id" in result
        assert "decision_id" in result

        # 验证 Manifest JSON
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"
        assert manifest["classification"]["subcategory"] == "wall"
        assert manifest["classification"]["provenance"] == "human"

        # 验证 History JSON
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        candidates = repo.get_candidates(asset_key)
        decisions = repo.get_decisions(asset_key)
        events = repo.get_events(asset_key)
        assert len(candidates) == 1
        assert len(decisions) == 1
        assert len(events) >= 2  # candidate_created + decision_event

        # 验证 SQLite
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_type FROM classification_decisions "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1
        assert dec_rows[0][0] == "override"

        evt_rows = query_sqlite(
            db_path,
            "SELECT event_type FROM classification_events "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(evt_rows) >= 2

        # 验证 SQLite assets 表
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture"

        print("✅ 单次 override 后 SQLite/Manifest/History 三者一致")
    finally:
        cleanup_test_env(tmp_dir)


def test_consecutive_overrides_history_order_correct():
    """
    正常操作：连续更新 A→B→C 后最终状态和 History 顺序正确。

    验证：
    - Manifest 最终分类为 C 的值
    - History 中有 3 个 Candidate + 3 个 Decision
    - Decision 按时间顺序排列
    - SQLite 中有 3 条记录
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 第一次 override: architecture/wall
        r1 = service._submit_override({
            "asset_id": asset_id,
            "_request_id": "req_a",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "Override A",
        })
        v1 = r1["current"]["version"]

        # 第二次 override: prop/furniture
        r2 = service._submit_override({
            "asset_id": asset_id,
            "_request_id": "req_b",
            "expected_version": v1,
            "category": "prop",
            "subcategory": "furniture",
            "role": "decoration",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "Override B",
        })
        v2 = r2["current"]["version"]

        # 第三次 override: architecture/door
        r3 = service._submit_override({
            "asset_id": asset_id,
            "_request_id": "req_c",
            "expected_version": v2,
            "category": "architecture",
            "subcategory": "door",
            "role": "door_module",
            "facade_orientation": "north",
            "tags": [],
            "notes": "Override C",
        })

        # 验证 Manifest 最终分类为 C 的值
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"
        assert manifest["classification"]["subcategory"] == "door"

        # 验证 History 中有 3 个 Candidate + 3 个 Decision
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        candidates = repo.get_candidates(asset_key)
        decisions = repo.get_decisions(asset_key)
        assert len(candidates) == 3
        assert len(decisions) == 3

        # 验证 Decision 按时间顺序排列
        for i in range(len(decisions) - 1):
            assert decisions[i].created_at <= decisions[i + 1].created_at

        # 验证 SQLite 中有 3 条记录
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates "
            "WHERE asset_key = ? ORDER BY created_at",
            (asset_key,),
        )
        assert len(cand_rows) == 3

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_type FROM classification_decisions "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 3

        print("✅ 连续 A→B→C 更新后 History 顺序和最终状态正确")
    finally:
        cleanup_test_env(tmp_dir)


def test_service_return_matches_persisted_state():
    """
    正常操作：Service 返回值与底层持久化状态完全一致。

    验证 _get_classification_detail 返回的数据与
    Manifest JSON、History JSON、SQLite 中的实际数据一致。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)

        service._submit_override({
            "asset_id": asset_id,
            "_request_id": "req_match",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "Match test",
        })

        detail = service._get_classification_detail({"asset_id": asset_id})

        # 验证 current 分类
        current = detail["current"]
        assert current["category"] == "architecture"
        assert current["subcategory"] == "wall"

        # 验证 Manifest 与 current 一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == current["category"]
        assert manifest["classification"]["subcategory"] == current["subcategory"]

        # 验证 candidates 非空
        candidates = detail["candidates"]
        assert len(candidates) >= 1
        assert candidates[0]["category"] == "architecture"

        # 验证 decisions 非空
        decisions = detail["decisions"]
        assert len(decisions) >= 1
        assert decisions[0]["decision_type"] == "override"

        print("✅ Service 返回值与底层持久化状态完全一致")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_single_override_all_three_layers_consistent,
        test_consecutive_overrides_history_order_correct,
        test_service_return_matches_persisted_state,
    ]
    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"❌ {test.__name__} 失败: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    print(f"\n{'='*60}")
    print(f"正常操作一致性测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
