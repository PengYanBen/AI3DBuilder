"""
Task 3 回归测试：Service 层处理 update() 返回 None

测试内容：
当 manifest_repo.crud.update() 返回 None（Manifest 不存在）时，
_submit_override() 应：
1. 回滚已添加的 Decision
2. 回滚已添加的 Candidate
3. 抛出 ValueError（不返回成功响应）

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2/test_task3_service_update_none.py -v
"""

import os
import shutil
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
    """创建临时项目目录结构"""
    tmp_dir = tempfile.mkdtemp(prefix="task3_service_test_")

    data_dir = os.path.join(tmp_dir, "data")
    manifest_dir = os.path.join(data_dir, "manifests")
    history_dir = os.path.join(data_dir, "classification_history")
    lock_dir = os.path.join(data_dir, "tmp", "classification_locks")
    schema_dir = os.path.join(tmp_dir, "schemas")

    for d in [data_dir, manifest_dir, history_dir, lock_dir, schema_dir]:
        os.makedirs(d, exist_ok=True)

    # 复制 taxonomy 文件
    taxonomy_src = os.path.join(
        PROJECT_ROOT, "schemas", "classification_taxonomy_v1_data.json"
    )
    taxonomy_dst = os.path.join(schema_dir, "classification_taxonomy_v1_data.json")
    shutil.copy(taxonomy_src, taxonomy_dst)

    # 初始化 database
    db_path = os.path.join(data_dir, "asset_index.db")
    init_database(db_path)

    return tmp_dir, manifest_dir, history_dir, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_test_manifest(manifest_dir, asset_id="test_asset_001"):
    """创建测试 manifest 文件，review.reviewed_at 有值以提供 version"""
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


def test_submit_override_update_returns_none_rolls_back_and_raises():
    """
    回归测试：当 manifest_repo.crud.update() 返回 None 时，
    _submit_override() 应回滚 History 并抛出 ValueError。

    场景：
    1. Manifest 存在，read() 正常返回 record
    2. Candidate 和 Decision 成功添加到 History
    3. update() 返回 None（Manifest 在 update 时不存在）
    4. _submit_override() 回滚 Decision 和 Candidate
    5. 抛出 ValueError
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        # 创建 manifest 文件
        record, manifest_path = create_test_manifest(manifest_dir)
        asset_id = "test_asset_001"

        # 初始化 Service
        service = ClassificationUIService(tmp_dir)

        # Monkey-patch update() 返回 None
        original_update = service.manifest_repo.crud.update
        service.manifest_repo.crud.update = MagicMock(return_value=None)

        # 调用 _submit_override
        params = {
            "asset_id": asset_id,
            "_request_id": "test_req_001",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "Test override",
        }

        value_error_raised = False
        try:
            service._submit_override(params)
        except ValueError as e:
            value_error_raised = True
            assert "Manifest not found" in str(e), \
                f"ValueError 应包含 'Manifest not found'，实际: {e}"
            assert asset_id in str(e), \
                f"ValueError 应包含 asset_id，实际: {e}"

        # 恢复原始方法
        service.manifest_repo.crud.update = original_update

        assert value_error_raised, \
            "update() 返回 None 时应抛出 ValueError"

        # 验证 History JSON 中没有 candidate（已回滚）
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = service._get_asset_key(asset_id)

        candidates = repo.get_candidates(asset_key)
        assert len(candidates) == 0, \
            f"History 中不应有 candidate（已回滚），实际 {len(candidates)}"

        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 0, \
            f"History 中不应有 decision（已回滚），实际 {len(decisions)}"

        # 验证 Manifest 未被修改（update 返回 None，没有写入新值）
        from manifest_writer import load_manifest
        restored = load_manifest(manifest_path)
        assert restored["classification"]["category"] == "other", \
            "Manifest classification 应保持原值 'other'"

        print("✅ 回归测试通过：update() 返回 None 时回滚 History 并抛出 ValueError")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_submit_override_update_returns_none_rolls_back_and_raises,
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
    print(f"Task 3 Service 回归测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
