"""
P1.1 Path Policy - 安全路径检查、允许根目录和递归文件扫描

确保所有扫描路径在允许的根目录内，防止路径遍历攻击。
"""

import os
import pathlib
from typing import List, Set, Tuple


SUPPORTED_EXTENSIONS = {".glb", ".gltf", ".fbx", ".obj"}


class PathPolicyError(Exception):
    """路径策略违规异常"""
    pass


class PathPolicy:
    """安全路径策略管理器"""

    def __init__(self, allowed_roots: List[str]):
        self.allowed_roots: List[pathlib.Path] = []
        for root in allowed_roots:
            root_path = pathlib.Path(root).resolve()
            if not root_path.exists():
                raise PathPolicyError(f"Allowed root does not exist: {root}")
            if not root_path.is_dir():
                raise PathPolicyError(f"Allowed root is not a directory: {root}")
            self.allowed_roots.append(root_path)

    def is_path_safe(self, file_path: str) -> bool:
        """检查路径是否在允许的根目录内"""
        resolved = pathlib.Path(file_path).resolve()
        for root in self.allowed_roots:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    def get_relative_path(self, file_path: str) -> str:
        """获取相对于允许根目录的规范化相对路径"""
        resolved = pathlib.Path(file_path).resolve()
        for root in self.allowed_roots:
            try:
                rel = resolved.relative_to(root)
                return str(rel).replace("\\", "/")
            except ValueError:
                continue
        raise PathPolicyError(f"Path outside allowed roots: {file_path}")

    def get_library_id(self, file_path: str) -> str:
        """获取路径所属的库 ID（根目录名）"""
        resolved = pathlib.Path(file_path).resolve()
        for root in self.allowed_roots:
            try:
                resolved.relative_to(root)
                return root.name
            except ValueError:
                continue
        raise PathPolicyError(f"Path outside allowed roots: {file_path}")

    def scan_directory(self, root_dir: str, extensions: Set[str] = None) -> List[str]:
        """
        递归扫描目录，返回支持的模型文件列表。

        Args:
            root_dir: 要扫描的根目录
            extensions: 支持的文件扩展名集合

        Returns:
            排序后的文件路径列表
        """
        if extensions is None:
            extensions = SUPPORTED_EXTENSIONS

        if not self.is_path_safe(root_dir):
            raise PathPolicyError(f"Scan root outside allowed roots: {root_dir}")

        root_path = pathlib.Path(root_dir).resolve()
        results: List[str] = []

        for dirpath, dirnames, filenames in os.walk(root_path):
            # 跳过隐藏目录
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]

            for filename in filenames:
                ext = pathlib.Path(filename).suffix.lower()
                if ext in extensions:
                    full_path = os.path.join(dirpath, filename)
                    # 再次验证路径安全
                    if self.is_path_safe(full_path):
                        results.append(full_path)

        results.sort()
        return results

    def validate_no_symlink_escape(self, file_path: str) -> bool:
        """验证路径不是符号链接或不在允许根目录外"""
        resolved = pathlib.Path(file_path).resolve()
        if resolved.is_symlink():
            # 检查符号链接目标是否在允许根目录内
            target = pathlib.Path(os.readlink(file_path)).resolve()
            return self.is_path_safe(str(target))
        return self.is_path_safe(file_path)
