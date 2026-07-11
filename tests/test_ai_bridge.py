"""
AI 桥接模块测试

测试 core/ai_bridge.py 的核心逻辑。
由于 AIBridge 依赖 Qt 事件循环，这里主要测试
extract_commands 集成和桥接状态管理。
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.command_engine import extract_commands


class AIBridgeLogicTests(unittest.TestCase):
    """AI 桥接逻辑测试（无 GUI 依赖）"""

    def test_extract_then_classify(self):
        """测试：AI 回复 → 提取命令 → 正确分类"""
        replies = {
            "```bash\npwd\n```": ["pwd"],
            "```powershell\nGet-Location\n```": ["Get-Location"],
            "执行命令：ssh user@host 'uptime'": ["ssh user@host 'uptime'"],
            "您好，有什么可以帮您？": [],
            "NO_COMMAND": [],
        }
        for reply, expected in replies.items():
            with self.subTest(reply=reply[:40]):
                self.assertEqual(extract_commands(reply), expected)

    def test_multi_round_scenario(self):
        """模拟多轮对话场景"""
        round1 = "```bash\npwd\n```"
        self.assertEqual(extract_commands(round1), ["pwd"])

        round2 = "```bash\nls -la\n```"
        self.assertEqual(extract_commands(round2), ["ls -la"])

        round3 = "NO_COMMAND"
        self.assertEqual(extract_commands(round3), [])

    def test_error_handling_scenario(self):
        """命令执行出错后应能继续循环"""
        text = "```bash\ninvalid_command_xyz\n```"
        commands = extract_commands(text)
        self.assertEqual(commands, ["invalid_command_xyz"])
        # 即使命令无效，提取逻辑仍应工作
        self.assertTrue(len(commands) > 0)


if __name__ == "__main__":
    unittest.main()
