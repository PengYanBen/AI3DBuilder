"""
P0-2 测试：Manifest 更新后的部分成功问题修复验证

测试内容：
1. Manifest JSON 保存成功但 SQLite 更新失败时，Manifest JSON 恢复到旧值
2. Manifest JSON 保存失败时，不更新 SQLite
3. 正常更新时 Manifest 和 SQLite 都成功
4. SQLite 失败后 Manifest 内容与旧值一致
5. 故障注入：模拟各种失败场景检查三者一致性

执行命令：
    python test_p0_2_manifest_partial_success.py
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

# 添加项目路径
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
CLASSIFIER_DIR = os.path.join(TOOLS_PYTHON, "classifier")
for p in [TOOLS_PYTHON, CLASSIFIER_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from manifest_repository import AssetRepository, ManifestRepository
from manifest_writer import save_manifest, load_manifest, validate_manifest_record
from database import init_database, DatabaseConnection


def setup_test_env():
    """创建临时测试环境"""
    tmp_dir = tempfile.mkdtemp(prefix="p0_2_test_")
    manifest_dir = os.path.join(tmp_dir, "manifests")
    db_path = os.path.join(tmp_dir, "asset_index.db")
    os.makedirs(manifest_dir, exist_ok=True)
    init_database(db_path)
    return tmp_dir, manifest_dir, db_path


def cleanup_test_env(tmp_dir):
    """清理临时测试环境"""
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_test_manifest(manifest_dir, asset_id="test_asset_001"):
    """创建测试用 Manifest JSON"""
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
    """查询 SQLite 并返回结果"""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(sql, params)
        return cursor.fetchall()
    finally:
        conn.close()


def test_sqlite_failure_restores_manifest():
    """测试1：SQLite 更新失败时 Manifest JSON 恢复到旧值"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 读取旧值
        old_record = load_manifest(manifest_path)
        old_category = old_record["classification"]["category"]

        # 使用无效 db_path 模拟 SQLite 失败
        repo.db_path = "/nonexistent/path/db.sqlite"

        # 尝试更新
        exception_raised = False
        try:
            repo.update("test_asset_001", {
                "classification": {
                    "category": "architecture",
                    "subcategory": "residential",
                }
            })
        except Exception:
            exception_raised = True

        assert exception_raised, "SQLite 失败时应抛出异常"

        # 验证 Manifest JSON 已恢复到旧值
        restored_record = load_manifest(manifest_path)
        assert restored_record["classification"]["category"] == old_category, \
            f"Manifest 应恢复到旧值 '{old_category}'，实际 '{restored_record['classification']['category']}'"

        print("✅ 测试1通过：SQLite 失败时 Manifest JSON 恢复到旧值")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_manifest_save_failure_no_sqlite_update():
    """测试2：Manifest JSON 保存失败时不更新 SQLite"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 先正常更新一次，确保 SQLite 有记录
        repo.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "residential",
            }
        })

        # 验证 SQLite 中有更新后的值
        rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            ("test_asset_001",),
        )
        assert rows[0][0] == "architecture", "SQLite 中应有更新后的分类"

        # 模拟 Manifest 保存失败：将 manifest_dir 设为不可写
        # 通过将 manifest_path 设为只读目录来模拟
        original_save = save_manifest
        import manifest_writer

        def failing_save(record, path):
            raise IOError("Simulated manifest save failure")

        # 替换 save_manifest
        manifest_repository_mod = sys.modules["manifest_repository"]
        original_imported_save = manifest_repository_mod.save_manifest
        manifest_repository_mod.save_manifest = failing_save

        try:
            exception_raised = False
            try:
                repo.update("test_asset_001", {
                    "classification": {
                        "category": "prop",
                    }
                })
            except IOError:
                exception_raised = True

            assert exception_raised, "Manifest 保存失败时应抛出异常"

            # 验证 SQLite 中仍然是上一次成功的值
            rows = query_sqlite(
                db_path,
                "SELECT category FROM assets WHERE asset_id = ?",
                ("test_asset_001",),
            )
            assert rows[0][0] == "architecture", \
                f"SQLite 应保持上次成功的值 'architecture'，实际 '{rows[0][0]}'"
        finally:
            manifest_repository_mod.save_manifest = original_imported_save

        print("✅ 测试2通过：Manifest 保存失败时不更新 SQLite")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_normal_update_both_succeed():
    """测试3：正常更新时 Manifest 和 SQLite 都成功"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 正常更新
        result = repo.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "residential",
                "role": "structure",
            },
            "review": {
                "status": "reviewed",
                "reviewed_at": "2026-01-01T00:00:00Z",
            },
        })

        assert result is not None, "正常更新应返回 record"

        # 验证 Manifest JSON 已更新
        updated_record = load_manifest(manifest_path)
        assert updated_record["classification"]["category"] == "architecture"
        assert updated_record["review"]["status"] == "reviewed"

        # 验证 SQLite 已更新
        rows = query_sqlite(
            db_path,
            "SELECT category, subcategory FROM assets WHERE asset_id = ?",
            ("test_asset_001",),
        )
        assert rows[0][0] == "architecture", \
            f"SQLite category 应为 'architecture'，实际 '{rows[0][0]}'"
        assert rows[0][1] == "residential", \
            f"SQLite subcategory 应为 'residential'，实际 '{rows[0][1]}'"

        print("✅ 测试3通过：正常更新时 Manifest 和 SQLite 都成功")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_sqlite_failure_manifest_unchanged_content():
    """测试4：SQLite 失败后 Manifest 内容与旧值完全一致"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = AssetRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 先正常更新一次
        repo.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "residential",
            }
        })

        # 读取当前值作为"旧值"
        old_record = load_manifest(manifest_path)
        old_record_json = json.dumps(old_record, sort_keys=True)

        # 模拟 SQLite 失败
        repo.db_path = "/nonexistent/path/db.sqlite"

        # 尝试更新（应该失败并恢复）
        try:
            repo.update("test_asset_001", {
                "classification": {
                    "category": "furniture",
                    "subcategory": "chair",
                }
            })
        except Exception:
            pass

        # 验证 Manifest JSON 完全恢复
        restored_record = load_manifest(manifest_path)
        restored_record_json = json.dumps(restored_record, sort_keys=True)
        assert restored_record_json == old_record_json, \
            "Manifest JSON 应完全恢复到旧值"

        print("✅ 测试4通过：SQLite 失败后 Manifest 内容与旧值完全一致")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_after_partial_failure():
    """测试5：部分失败后 reconcile 恢复 SQLite 与 Manifest 一致"""
    tmp_dir, manifest_dir, db_path = setup_test_env()
    try:
        repo = ManifestRepository(manifest_dir, db_path)
        record, manifest_path = create_test_manifest(manifest_dir)

        # 正常更新一次
        repo.crud.update("test_asset_001", {
            "classification": {
                "category": "architecture",
                "subcategory": "residential",
            }
        })

        # 模拟 SQLite 损坏：清空 assets 表
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM assets")
        conn.commit()
        conn.close()

        # 验证 SQLite 已清空
        rows = query_sqlite(db_path, "SELECT count(*) FROM assets")
        assert rows[0][0] == 0, "SQLite assets 表应已清空"

        # 执行 reconcile 重建
        result = repo.reconcile()
        assert result["synced"] >= 1, f"reconcile 应同步 >=1 个文件，实际 {result['synced']}"

        # 验证 SQLite 已从 Manifest JSON 重建
        rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            ("test_asset_001",),
        )
        assert len(rows) == 1, f"SQLite 应有 1 条记录，实际 {len(rows)}"
        assert rows[0][0] == "architecture", \
            f"SQLite category 应为 'architecture'，实际 '{rows[0][0]}'"

        print("✅ 测试5通过：部分失败后 reconcile 恢复 SQLite 与 Manifest 一致")
        return True
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_sqlite_failure_restores_manifest,
        test_manifest_save_failure_no_sqlite_update,
        test_normal_update_both_succeed,
        test_sqlite_failure_manifest_unchanged_content,
        test_reconcile_after_partial_failure,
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
    print(f"P0-2 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
