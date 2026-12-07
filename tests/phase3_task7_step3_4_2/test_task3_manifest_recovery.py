"""
Task 3 测试：Manifest Recovery Failure Handling

测试类别：FAULT_INJECTION

测试内容：
1. SQLite 失败 + Manifest 恢复成功 → 抛出原始 SQLite 异常，Manifest 已恢复
2. SQLite 失败 + Manifest 恢复失败 → 抛出 ManifestRecoveryError
3. ManifestRecoveryError 包含原始错误和恢复错误
4. update() 对不存在的资产返回 None

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2/test_task3_manifest_recovery.py -v
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
CLASSIFIER_DIR = os.path.join(TOOLS_PYTHON, "classifier")
for p in [TOOLS_PYTHON, CLASSIFIER_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from manifest_repository import AssetRepository, ManifestRepository, ManifestRecoveryError
from manifest_writer import save_manifest, load_manifest, validate_manifest_record
from database import init_database, DatabaseConnection


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="task3_test_")
    manifest_dir = os.path.join(tmp_dir, "manifests")
    db_path = os.path.join(tmp_dir, "asset_index.db")
    os.makedirs(manifest_dir, exist_ok=True)
    init_database(db_path)
    return tmp_dir, manifest_dir, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_test_manifest(manifest_dir, asset_id="test_asset_001"):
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
            "status": "pending",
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


def test_sqlite_failure_manifest_recovery_success():
    """测试1：SQLite 失败 + Manifest 恢复成功 → 抛出原始异常，Manifest 已恢复"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        old_record = load_manifest(manifest_path)
        old_category = old_record["classification"]["category"]

        # 模拟 SQLite 失败
        repo.db_path = "/nonexistent/path/db.sqlite"

        exception_raised = False
        raised_exception = None
        try:
            repo.update("test_asset_001", {
                "classification": {
                    "category": "architecture",
                    "subcategory": "wall",
                }
            })
        except Exception as e:
            exception_raised = True
            raised_exception = e

        assert exception_raised, "SQLite 失败时应抛出异常"

        # 验证抛出的不是 ManifestRecoveryError（因为恢复成功了）
        assert not isinstance(raised_exception, ManifestRecoveryError), \
            "恢复成功时不应抛出 ManifestRecoveryError"

        # 验证 Manifest 已恢复到旧值
        restored_record = load_manifest(manifest_path)
        assert restored_record["classification"]["category"] == old_category, \
            f"Manifest 应恢复到旧值 '{old_category}'，实际 '{restored_record['classification']['category']}'"

        print("✅ 测试1通过：SQLite 失败 + Manifest 恢复成功")
    finally:
        cleanup_test_env(tmp_dir)


def test_sqlite_failure_manifest_recovery_failure_raises():
    """测试2：SQLite 失败 + Manifest 恢复失败 → 抛出 ManifestRecoveryError"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 先正常更新一次，确保 SQLite 有记录
        repo.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "wall",
            }
        })

        # 读取当前值作为旧值
        old_record = load_manifest(manifest_path)

        # 故障注入1：让 SQLite 失败
        original_upsert = repo._upsert_db_entry
        repo._upsert_db_entry = MagicMock(
            side_effect=sqlite3.OperationalError("SQLite sync failure")
        )

        # 故障注入2：让 Manifest 恢复（第二次 save_manifest 调用）失败
        # save_manifest 在 update() 中被调用两次：
        #   第一次：保存新 record（line 129）— 应成功
        #   第二次：恢复旧 record（line 137）— 应失败
        import manifest_repository as mr_mod
        original_save = mr_mod.save_manifest
        save_call_count = [0]

        def selective_save(record_arg, path_arg):
            save_call_count[0] += 1
            if save_call_count[0] == 1:
                # 第一次调用：保存新 record，成功
                original_save(record_arg, path_arg)
            else:
                # 第二次调用：恢复旧 record，失败
                raise IOError("Manifest recovery failure")

        mr_mod.save_manifest = selective_save

        recovery_error_raised = False
        try:
            repo.update("test_asset_001", {
                "classification": {
                    "category": "prop",
                    "subcategory": "furniture",
                }
            })
        except ManifestRecoveryError as e:
            recovery_error_raised = True

            # 验证异常包含原始 SQLite 错误
            assert isinstance(e.original_error, sqlite3.OperationalError), \
                f"original_error 应为 sqlite3.OperationalError，实际 {type(e.original_error)}"

            # 验证异常包含恢复错误
            assert isinstance(e.recovery_error, IOError), \
                f"recovery_error 应为 IOError，实际 {type(e.recovery_error)}"

            # 验证 asset_id
            assert e.asset_id == "test_asset_001", \
                f"asset_id 应为 'test_asset_001'，实际 '{e.asset_id}'"

        finally:
            # 恢复原始方法
            mr_mod.save_manifest = original_save
            repo._upsert_db_entry = original_upsert

        assert recovery_error_raised, \
            "SQLite 失败 + Manifest 恢复失败时应抛出 ManifestRecoveryError"

        print("✅ 测试2通过：SQLite 失败 + Manifest 恢复失败 → ManifestRecoveryError")
    finally:
        cleanup_test_env(tmp_dir)


def test_manifest_recovery_error_contains_both_errors():
    """测试3：ManifestRecoveryError 包含原始错误和恢复错误的诊断信息"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 先正常更新一次
        repo.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "wall",
            }
        })

        # 故障注入
        repo._upsert_db_entry = MagicMock(
            side_effect=sqlite3.OperationalError("Original SQLite error")
        )

        import manifest_repository as mr_mod
        original_save = mr_mod.save_manifest
        save_call_count = [0]

        def selective_save(record_arg, path_arg):
            save_call_count[0] += 1
            if save_call_count[0] == 1:
                original_save(record_arg, path_arg)
            else:
                raise IOError("Recovery save error")

        mr_mod.save_manifest = selective_save

        try:
            try:
                repo.update("test_asset_001", {
                    "classification": {
                        "category": "prop",
                        "subcategory": "furniture",
                    }
                })
            except ManifestRecoveryError as e:
                error_str = str(e)

                # 验证错误消息包含原始错误信息
                assert "Original SQLite error" in error_str, \
                    f"错误消息应包含原始 SQLite 错误，实际: {error_str}"

                # 验证错误消息包含恢复错误信息
                assert "Recovery save error" in error_str, \
                    f"错误消息应包含恢复错误，实际: {error_str}"

                # 验证错误消息包含 asset_id
                assert "test_asset_001" in error_str, \
                    f"错误消息应包含 asset_id，实际: {error_str}"

                # 验证可以通过属性访问两个错误
                assert str(e.original_error) == "Original SQLite error"
                assert str(e.recovery_error) == "Recovery save error"

        finally:
            mr_mod.save_manifest = original_save

        print("✅ 测试3通过：ManifestRecoveryError 包含两个错误的诊断信息")
    finally:
        cleanup_test_env(tmp_dir)


def test_update_returns_none_for_missing_asset():
    """测试4：update() 对不存在的资产返回 None"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)

        # 不创建任何 manifest 文件，直接尝试更新
        result = repo.update("nonexistent_asset", {
            "classification": {"category": "architecture"}
        })

        assert result is None, \
            f"对不存在的资产 update 应返回 None，实际 {result}"

        print("✅ 测试4通过：update() 对不存在的资产返回 None")
    finally:
        cleanup_test_env(tmp_dir)


def test_sqlite_failure_no_old_record_raises_original():
    """
    测试5：SQLite 失败且 old_record 为 None 时，直接抛出原始异常（不尝试恢复）。

    场景：read() 返回 record（模拟 SQLite 中有索引），但 manifest 文件不存在
    （old_record 为 None）。SQLite 失败时无需恢复 Manifest，直接抛出原始异常。
    """
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)

        # 不创建 manifest 文件，但 monkey-patch read() 返回 record
        # 模拟 SQLite 索引存在但 manifest JSON 文件不存在的场景
        mock_record = {
            "schema_version": "2.0",
            "asset_id": "ghost_asset",
            "source": {
                "library_id": "test_lib",
                "relative_path": "models/ghost.fbx",
                "extension": ".fbx",
                "sha256": "b" * 64,
                "file_size_bytes": 512,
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
            "review": {"status": "pending"},
        }

        original_read = repo.read
        repo.read = MagicMock(return_value=mock_record)

        # 故障注入：让 _upsert_db_entry 失败
        original_upsert = repo._upsert_db_entry
        repo._upsert_db_entry = MagicMock(
            side_effect=sqlite3.OperationalError("SQLite failure")
        )

        exception_raised = False
        raised_exception = None
        try:
            repo.update("ghost_asset", {
                "classification": {
                    "category": "prop",
                    "subcategory": "furniture",
                }
            })
        except ManifestRecoveryError:
            # 不应抛出 ManifestRecoveryError（因为 old_record 为 None，不尝试恢复）
            pass
        except sqlite3.OperationalError as e:
            exception_raised = True
            raised_exception = e

        # 恢复原始方法
        repo.read = original_read
        repo._upsert_db_entry = original_upsert

        assert exception_raised, \
            "old_record 为 None 时应直接抛出原始 SQLite 异常"
        assert not isinstance(raised_exception, ManifestRecoveryError), \
            "old_record 为 None 时不应抛出 ManifestRecoveryError"

        # old_record 为 None 时，update() 不尝试恢复 Manifest。
        # save_manifest 在 _upsert_db_entry 之前执行，所以 manifest 文件
        # 会被创建为新值，但 SQLite 未同步——这是预期行为（SQLite 是可重建索引）。
        # 关键验证：不抛出 ManifestRecoveryError，直接抛出原始异常。

        print("✅ 测试5通过：old_record 为 None 时直接抛出原始 SQLite 异常")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_sqlite_failure_manifest_recovery_success,
        test_sqlite_failure_manifest_recovery_failure_raises,
        test_manifest_recovery_error_contains_both_errors,
        test_update_returns_none_for_missing_asset,
        test_sqlite_failure_no_old_record_raises_original,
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
    print(f"Task 3 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
