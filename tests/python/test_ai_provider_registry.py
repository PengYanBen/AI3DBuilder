"""
Phase 3 Task 4 — Provider Registry Tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.provider_registry import ProviderRegistry
from ai.mock_provider import MockAIClassifierProvider
from ai.base import AIClassifierProvider
from ai.exceptions import AIClassifierError


class TestProviderRegistry(unittest.TestCase):

    def setUp(self):
        self.registry = ProviderRegistry()
        self.provider = MockAIClassifierProvider()

    def test_normal_register(self):
        """正常注册"""
        self.registry.register(self.provider)
        self.assertTrue(self.registry.has_provider("mock"))

    def test_normal_get(self):
        """正常获取"""
        self.registry.register(self.provider)
        p = self.registry.get("mock")
        self.assertIs(p, self.provider)

    def test_unknown_provider(self):
        """获取未注册的 Provider"""
        with self.assertRaises(AIClassifierError):
            self.registry.get("nonexistent")

    def test_duplicate_register(self):
        """重复注册报错"""
        self.registry.register(self.provider)
        with self.assertRaises(AIClassifierError):
            self.registry.register(MockAIClassifierProvider())

    def test_normal_unregister(self):
        """正常注销"""
        self.registry.register(self.provider)
        self.registry.unregister("mock")
        self.assertFalse(self.registry.has_provider("mock"))

    def test_unregister_then_get_fails(self):
        """注销后获取失败"""
        self.registry.register(self.provider)
        self.registry.unregister("mock")
        with self.assertRaises(AIClassifierError):
            self.registry.get("mock")

    def test_provider_list(self):
        """Provider 名称列表正确"""
        self.registry.register(self.provider)
        names = self.registry.list_providers()
        self.assertEqual(names, ["mock"])

    def test_register_non_provider_raises(self):
        """注册非 AIClassifierProvider 对象报错"""
        with self.assertRaises(AIClassifierError):
            self.registry.register("not a provider")

    def test_unregister_unknown_raises(self):
        """注销未注册的 Provider 报错"""
        with self.assertRaises(AIClassifierError):
            self.registry.unregister("nonexistent")


if __name__ == "__main__":
    unittest.main()
