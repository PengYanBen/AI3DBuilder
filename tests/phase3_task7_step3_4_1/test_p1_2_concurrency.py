"""
P1-2 测试：真实并发测试

使用两个独立 Python 子进程，同时对同一个 asset_id 提交相同 expected_version。
验证：
- 只有一个请求成功
- 另一个返回 CONFLICT
- 不允许产生两个有效覆盖决策
- Manifest 最终分类与成功请求一致
- History 与 SQLite 一致

执行命令：
    python test_p1_2_concurrency.py
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
PYTHON_EXE = sys.executable

for p in [TOOLS_PYTHON, os.path.join(TOOLS_PYTHON, "classifier")]:
    if p not in sys.path:
        sys.path.insert(0, p)

from manifest_repository import ManifestRepository
from manifest_writer import save_manifest, load_manifest
from database import init_database, generate_asset_key


def make_env():
    """创建包含 PYTHONPATH 的环境变量"""
    env = os.environ.copy()
    python_path = os.pathsep.join([TOOLS_PYTHON, os.path.join(TOOLS_PYTHON, "classifier")])
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = python_path + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = python_path
    return env


def setup_test_env():
    """创建临时测试项目环境"""
    tmp_dir = tempfile.mkdtemp(prefix="p1_2_concurrent_")

    data_dir = os.path.join(tmp_dir, "data")
    manifest_dir = os.path.join(data_dir, "manifests")
    history_dir = os.path.join(data_dir, "classification_history")
    lock_dir = os.path.join(data_dir, "tmp", "classification_locks")
    request_dir = os.path.join(data_dir, "tmp", "classification_requests")
    schemas_dir = os.path.join(tmp_dir, "schemas")

    for d in [manifest_dir, history_dir, lock_dir, request_dir, schemas_dir]:
        os.makedirs(d, exist_ok=True)

    db_path = os.path.join(data_dir, "asset_index.db")
    init_database(db_path)

    # 复制 taxonomy schema
    src_taxonomy = os.path.join(PROJECT_ROOT, "schemas", "classification_taxonomy_v1_data.json")
    dst_taxonomy = os.path.join(schemas_dir, "classification_taxonomy_v1_data.json")
    shutil.copy2(src_taxonomy, dst_taxonomy)

    # 创建测试 Manifest
    asset_id = "concurrent_test_001"
    record = {
        "schema_version": "2.0",
        "asset_id": asset_id,
        "source": {
            "library_id": "test_lib",
            "relative_path": "models/concurrent_test.fbx",
            "extension": ".fbx",
            "sha256": "b" * 64,
            "file_size_bytes": 2048,
        },
        "analysis": {
            "mesh_count": 1,
            "node_count": 1,
            "status": "analyzed",
            "analyzer_version": "1.0",
            "source_root_transform": {},
            "bounds": {"min": [0, 0, 0], "max": [1, 1, 1], "dimensions": [1, 1, 1]},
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
        },
    }
    manifest_path = os.path.join(manifest_dir, f"{asset_id}.json")
    save_manifest(record, manifest_path)

    # 同步到 SQLite
    repo = ManifestRepository(manifest_dir, db_path)
    repo.crud._upsert_db_entry(record, manifest_path)

    return tmp_dir, asset_id, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_request_file(request_dir, request_id, asset_id, expected_version,
                        category="architecture", subcategory="building",
                        role="structural_wall_segment"):
    """创建请求 JSON 文件"""
    request = {
        "request_id": request_id,
        "action": "submit_override",
        "params": {
            "asset_id": asset_id,
            "expected_version": expected_version,
            "category": category,
            "subcategory": subcategory,
            "role": role,
            "facade_orientation": "north",
            "tags": [],
            "notes": f"Concurrent test {request_id}",
        }
    }
    request_path = os.path.join(request_dir, f"{request_id}.json")
    with open(request_path, "w", encoding="utf-8") as f:
        json.dump(request, f)
    return request_path


def run_concurrent_requests(tmp_dir, req1_path, req2_path):
    """同时启动两个子进程，返回 (resp1, resp2)"""
    service_path = os.path.join(TOOLS_PYTHON, "classification_ui_service.py")
    env = make_env()

    proc1 = subprocess.Popen(
        [PYTHON_EXE, service_path, "--request-file", req1_path, "--project-root", tmp_dir],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env
    )
    proc2 = subprocess.Popen(
        [PYTHON_EXE, service_path, "--request-file", req2_path, "--project-root", tmp_dir],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env
    )

    stdout1, stderr1 = proc1.communicate(timeout=30)
    stdout2, stderr2 = proc2.communicate(timeout=30)

    resp1 = json.loads(stdout1) if stdout1 else {}
    resp2 = json.loads(stdout2) if stdout2 else {}

    return resp1, resp2, stderr1, stderr2


def query_sqlite(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(sql, params)
        return cursor.fetchall()
    finally:
        conn.close()


def test_concurrent_submit_only_one_succeeds():
    """测试1：两个并发请求只有一个成功，另一个返回 CONFLICT"""
    tmp_dir, asset_id, db_path = setup_test_env()
    try:
        request_dir = os.path.join(tmp_dir, "data", "tmp", "classification_requests")
        current_version = "2026-01-01T00:00:00Z"

        req1_path = create_request_file(
            request_dir, "concurrent_req_1", asset_id, current_version,
            category="architecture", subcategory="building"
        )
        req2_path = create_request_file(
            request_dir, "concurrent_req_2", asset_id, current_version,
            category="prop", subcategory="furniture", role="decoration"
        )

        resp1, resp2, stderr1, stderr2 = run_concurrent_requests(tmp_dir, req1_path, req2_path)

        ok_count = sum(1 for r in [resp1, resp2] if r.get("status") == "ok")
        conflict_count = sum(1 for r in [resp1, resp2] if r.get("error_code") == "CONFLICT")

        if ok_count == 0:
            print(f"  DEBUG: resp1={json.dumps(resp1)[:200]}")
            print(f"  DEBUG: resp2={json.dumps(resp2)[:200]}")
            print(f"  DEBUG: stderr1={stderr1[:500]}")
            print(f"  DEBUG: stderr2={stderr2[:500]}")

        assert ok_count == 1, \
            f"应有 1 个请求成功，实际 {ok_count}"
        assert conflict_count == 1, \
            f"应有 1 个请求返回 CONFLICT，实际 {conflict_count}"

        print("✅ 测试1通过：两个并发请求只有一个成功，另一个返回 CONFLICT")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_no_two_valid_override_decisions():
    """测试2：不允许产生两个有效覆盖决策"""
    tmp_dir, asset_id, db_path = setup_test_env()
    try:
        request_dir = os.path.join(tmp_dir, "data", "tmp", "classification_requests")
        current_version = "2026-01-01T00:00:00Z"

        req1_path = create_request_file(
            request_dir, "concurrent_req_1", asset_id, current_version,
            category="architecture", subcategory="building"
        )
        req2_path = create_request_file(
            request_dir, "concurrent_req_2", asset_id, current_version,
            category="prop", subcategory="furniture", role="decoration"
        )

        resp1, resp2, _, _ = run_concurrent_requests(tmp_dir, req1_path, req2_path)

        asset_key = generate_asset_key("test_lib", "models/concurrent_test.fbx")
        history_path = os.path.join(tmp_dir, "data", "classification_history", f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)

            override_decisions = [
                d for d in history.get("decisions", [])
                if d.get("decision_type") == "override"
            ]
            assert len(override_decisions) <= 1, \
                f"History 中不应有超过 1 个 OVERRIDE decision，实际 {len(override_decisions)}"

        print("✅ 测试2通过：不允许产生两个有效覆盖决策")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_manifest_final_classification_matches_success():
    """测试3：Manifest 最终分类与成功请求一致"""
    tmp_dir, asset_id, db_path = setup_test_env()
    try:
        request_dir = os.path.join(tmp_dir, "data", "tmp", "classification_requests")
        current_version = "2026-01-01T00:00:00Z"

        req1_path = create_request_file(
            request_dir, "concurrent_req_1", asset_id, current_version,
            category="architecture", subcategory="building"
        )
        req2_path = create_request_file(
            request_dir, "concurrent_req_2", asset_id, current_version,
            category="prop", subcategory="furniture", role="decoration"
        )

        resp1, resp2, _, _ = run_concurrent_requests(tmp_dir, req1_path, req2_path)

        success_resp = resp1 if resp1.get("status") == "ok" else resp2
        success_category = success_resp.get("data", {}).get("current", {}).get("category", "")

        manifest_path = os.path.join(tmp_dir, "data", "manifests", f"{asset_id}.json")
        final_manifest = load_manifest(manifest_path)
        final_category = final_manifest.get("classification", {}).get("category", "")

        assert final_category == success_category, \
            f"Manifest 分类 '{final_category}' 应与成功请求的分类 '{success_category}' 一致"

        print("✅ 测试3通过：Manifest 最终分类与成功请求一致")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_history_sqlite_consistency_after_concurrency():
    """测试4：并发后 History 与 SQLite 一致"""
    tmp_dir, asset_id, db_path = setup_test_env()
    try:
        request_dir = os.path.join(tmp_dir, "data", "tmp", "classification_requests")
        current_version = "2026-01-01T00:00:00Z"

        req1_path = create_request_file(
            request_dir, "concurrent_req_1", asset_id, current_version,
            category="architecture", subcategory="building"
        )
        req2_path = create_request_file(
            request_dir, "concurrent_req_2", asset_id, current_version,
            category="prop", subcategory="furniture", role="decoration"
        )

        run_concurrent_requests(tmp_dir, req1_path, req2_path)

        asset_key = generate_asset_key("test_lib", "models/concurrent_test.fbx")
        history_path = os.path.join(tmp_dir, "data", "classification_history", f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)

            json_candidate_ids = {c["candidate_id"] for c in history.get("candidates", [])}
            json_decision_ids = {d["decision_id"] for d in history.get("decisions", [])}

            sqlite_candidates = query_sqlite(
                db_path,
                "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
                (asset_key,),
            )
            sqlite_candidate_ids = {row[0] for row in sqlite_candidates}

            sqlite_decisions = query_sqlite(
                db_path,
                "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
                (asset_key,),
            )
            sqlite_decision_ids = {row[0] for row in sqlite_decisions}

            assert json_candidate_ids == sqlite_candidate_ids, \
                f"JSON candidates {json_candidate_ids} != SQLite candidates {sqlite_candidate_ids}"
            assert json_decision_ids == sqlite_decision_ids, \
                f"JSON decisions {json_decision_ids} != SQLite decisions {sqlite_decision_ids}"

        print("✅ 测试4通过：并发后 History 与 SQLite 一致")
        return True
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_concurrent_submit_only_one_succeeds,
        test_no_two_valid_override_decisions,
        test_manifest_final_classification_matches_success,
        test_history_sqlite_consistency_after_concurrency,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            if test():
                passed += 1
        except Exception as e:
            print(f"❌ {test.__name__} 失败: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"P1-2 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
