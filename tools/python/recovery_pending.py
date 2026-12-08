"""
Recovery Pending — 恢复标记文件读写模块。

当 Manifest 恢复失败时（ManifestRecoveryError），创建恢复标记文件记录
操作未完成的信息，以便后续 Reconcile 或实例重建后识别和处理。

恢复标记文件路径：{data_dir}/tmp/classification_recovery/{asset_key}.json
"""

import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple


class RecoveryPendingCorruptedError(Exception):
    """恢复标记文件损坏异常，携带文件路径和错误原因"""

    def __init__(self, file_path: str, asset_key: str, error: str):
        self.file_path = file_path
        self.asset_key = asset_key
        self.error = error
        super().__init__(
            f"Recovery pending file corrupted: {file_path} "
            f"(asset_key={asset_key}): {error}"
        )


def _get_recovery_dir(data_dir: str) -> str:
    """获取恢复标记文件目录"""
    return os.path.join(data_dir, "tmp", "classification_recovery")


def create_recovery_pending(
    data_dir: str,
    asset_key: str,
    asset_id: str,
    manifest_path: str,
    old_classification: Dict,
    new_classification: Dict,
    error: Exception,
) -> str:
    """
    创建恢复标记文件。

    当 ManifestRecoveryError 发生时调用，记录操作未完成的信息。

    Returns:
        恢复标记文件路径
    """
    recovery_dir = _get_recovery_dir(data_dir)
    os.makedirs(recovery_dir, exist_ok=True)
    recovery_file = os.path.join(recovery_dir, f"{asset_key}.json")

    recovery_info = {
        "asset_key": asset_key,
        "asset_id": asset_id,
        "manifest_path": manifest_path,
        "old_classification": old_classification,
        "new_classification": new_classification,
        "error": str(error),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    # 原子写入：先写临时文件，flush+fsync 后 os.replace 替换目标文件
    tmp_file = recovery_file + ".tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(recovery_info, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, recovery_file)
    except Exception:
        # 写入失败时清理临时文件，不影响原有标记
        if os.path.isfile(tmp_file):
            try:
                os.remove(tmp_file)
            except OSError:
                pass
        raise

    return recovery_file


def _validate_recovery_pending_structure(data, file_path: str, asset_key: str) -> Dict:
    """
    验证 Recovery Pending 数据的结构。

    JSON 解析成功后调用，验证必需字段存在且类型正确。

    Raises:
        RecoveryPendingCorruptedError: 如果结构验证失败。
    """
    if not isinstance(data, dict):
        raise RecoveryPendingCorruptedError(
            file_path, asset_key,
            f"Expected dict, got {type(data).__name__}"
        )

    required_fields = {
        "asset_key": str,
        "asset_id": str,
        "manifest_path": str,
        "old_classification": dict,
        "new_classification": dict,
        "error": str,
        "created_at": str,
    }

    for field, expected_type in required_fields.items():
        if field not in data:
            raise RecoveryPendingCorruptedError(
                file_path, asset_key,
                f"Missing required field: {field}"
            )
        if not isinstance(data[field], expected_type):
            raise RecoveryPendingCorruptedError(
                file_path, asset_key,
                f"Field '{field}' expected {expected_type.__name__}, "
                f"got {type(data[field]).__name__}"
            )

    return data


def get_recovery_pending(data_dir: str, asset_key: str) -> Optional[Dict]:
    """
    读取恢复标记文件。

    Returns:
        恢复信息字典，如果不存在则返回 None。
        如果文件损坏（JSON 语法错误或结构不合法）则抛出 RecoveryPendingCorruptedError。
    """
    recovery_dir = _get_recovery_dir(data_dir)
    recovery_file = os.path.join(recovery_dir, f"{asset_key}.json")

    if not os.path.isfile(recovery_file):
        return None

    try:
        with open(recovery_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        raise RecoveryPendingCorruptedError(
            recovery_file, asset_key, f"JSON syntax error: {e}"
        ) from e

    # 结构验证
    _validate_recovery_pending_structure(data, recovery_file, asset_key)

    return data


def delete_recovery_pending(data_dir: str, asset_key: str) -> bool:
    """
    删除恢复标记文件（恢复完成后调用）。

    Returns:
        True 如果文件已删除，False 如果文件不存在
    """
    recovery_dir = _get_recovery_dir(data_dir)
    recovery_file = os.path.join(recovery_dir, f"{asset_key}.json")

    if os.path.isfile(recovery_file):
        os.remove(recovery_file)
        return True
    return False


def get_all_recovery_pending(
    data_dir: str,
) -> Tuple[List[Dict], List[Dict]]:
    """
    获取所有恢复标记文件。

    用于 Reconcile 批量处理和实例重建后扫描。

    Returns:
        (valid_list, corrupted_list) 元组：
        - valid_list: 有效恢复信息字典列表
        - corrupted_list: 损坏文件信息列表，每项包含 file_path, asset_key, error
    """
    recovery_dir = _get_recovery_dir(data_dir)

    if not os.path.isdir(recovery_dir):
        return [], []

    valid_list = []
    corrupted_list = []
    for filename in os.listdir(recovery_dir):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(recovery_dir, filename)
        # 从文件名提取 asset_key（去掉 .json 后缀）
        asset_key_from_name = filename[:-5]
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            # 结构验证
            _validate_recovery_pending_structure(data, path, asset_key_from_name)
            valid_list.append(data)
        except (json.JSONDecodeError, IOError) as e:
            corrupted_list.append({
                "file_path": path,
                "asset_key": asset_key_from_name,
                "error": f"JSON syntax error: {e}",
            })
        except RecoveryPendingCorruptedError as e:
            corrupted_list.append({
                "file_path": path,
                "asset_key": asset_key_from_name,
                "error": f"Structure error: {e.error}",
            })

    return valid_list, corrupted_list
