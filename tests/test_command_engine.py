"""
命令引擎测试

覆盖 core/command_engine.py 中三个核心函数：
- normalize_command
- extract_commands
- execute_command
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.command_engine import (
    CommandEngineError,
    extract_commands,
    execute_command,
    normalize_command,
)


# ═══════════════════════════════════════════════════════════
# normalize_command
# ═══════════════════════════════════════════════════════════

class NormalizeCommandTests(unittest.TestCase):

    def test_empty(self):
        self.assertEqual(normalize_command(""), "")
        self.assertEqual(normalize_command("   "), "")

    def test_strip_whitespace(self):
        self.assertEqual(normalize_command("  ls -la  "), "ls -la")

    def test_strip_quotes(self):
        self.assertEqual(normalize_command('"pwd"'), "pwd")
        self.assertEqual(normalize_command("'ls -la'"), "ls -la")
        self.assertEqual(normalize_command("`echo hi`"), "echo hi")

    def test_remove_command_prefixes(self):
        cases = [
            ("command: ls", "ls"),
            ("cmd: whoami", "whoami"),
            ("run: pytest", "pytest"),
            ("execute: git status", "git status"),
            ("执行： pwd", "pwd"),
            ("执行命令: dir", "dir"),
            ("命令: ipconfig", "ipconfig"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_command(raw), expected)

    def test_remove_chinese_prefixes(self):
        cases = [
            ("请执行以下命令：ls -la", "ls -la"),
            ("请执行: pwd", "pwd"),
            ("请运行 whoami", "whoami"),
            ("执行以下命令 dir", "dir"),
            ("请 ls -la", "ls -la"),
            ("下面: pwd", "pwd"),
            ("接下来执行 Get-Process", "Get-Process"),
            ("然后 ls", "ls"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_command(raw), expected)

    def test_nested_prefixes(self):
        """多层嵌套前缀循环剥离"""
        self.assertEqual(normalize_command("请执行命令： ls -la"), "ls -la")
        self.assertEqual(normalize_command("请执行: pwd"), "pwd")
        self.assertEqual(normalize_command("请执行以下命令：dir"), "dir")

    def test_list_markers(self):
        self.assertEqual(normalize_command("- ls -la"), "ls -la")
        self.assertEqual(normalize_command("* whoami"), "whoami")

    def test_no_command_keyword(self):
        """NO_COMMAND 类消息不应被误识别为命令前缀"""
        self.assertEqual(normalize_command("NO_COMMAND"), "NO_COMMAND")
        self.assertEqual(normalize_command("no command"), "no command")


# ═══════════════════════════════════════════════════════════
# extract_commands
# ═══════════════════════════════════════════════════════════

class ExtractCommandsTests(unittest.TestCase):

    def test_empty(self):
        self.assertEqual(extract_commands(""), [])
        self.assertEqual(extract_commands(None), [])

    # ── 代码块提取 ──

    def test_fenced_simple(self):
        text = "```bash\npwd\nls\n```"
        self.assertEqual(extract_commands(text), ["pwd", "ls"])

    def test_fenced_various_languages(self):
        cases = {
            "```sh\necho hello\n```": ["echo hello"],
            "```shell\nwhoami\n```": ["whoami"],
            "```powershell\nGet-Location\n```": ["Get-Location"],
            "```cmd\ndir\n```": ["dir"],
            "```ps1\nGet-Process\n```": ["Get-Process"],
            "```\nls\n```": ["ls"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text[:40]):
                self.assertEqual(extract_commands(text), expected)

    def test_fenced_with_surrounding(self):
        text = "以下是命令：\n```bash\npwd\nls -la\n```\n请执行。"
        self.assertEqual(extract_commands(text), ["pwd", "ls -la"])

    def test_fenced_with_empty_lines(self):
        text = "```bash\n\npwd\n\nls\n\n```"
        self.assertEqual(extract_commands(text), ["pwd", "ls"])

    # ── NO_COMMAND ──

    def test_no_command_signal(self):
        for text in ["NO_COMMAND", "no_command", "no command",
                      "no-command", "无命令", "无需执行"]:
            with self.subTest(text=text):
                self.assertEqual(extract_commands(text), [])

    # ── 纯文本命令 ──

    def test_plain_powershell(self):
        text = "请执行: powershell -NoProfile -Command Get-Location"
        self.assertEqual(extract_commands(text),
                         ["powershell -NoProfile -Command Get-Location"])

    def test_plain_ssh(self):
        text = "执行命令：ssh user@host 'uptime'"
        self.assertEqual(extract_commands(text), ["ssh user@host 'uptime'"])

    def test_plain_common(self):
        cases = [
            ("请执行 ls -la", ["ls -la"]),
            ("请执行 git status", ["git status"]),
            ("执行 curl https://example.com", ["curl https://example.com"]),
            ("请运行 pip install requests", ["pip install requests"]),
            ("接下来执行 Get-Process", ["Get-Process"]),
            ("然后执行 Set-Location /tmp", ["Set-Location /tmp"]),
        ]
        for text, expected in cases:
            with self.subTest(text=text[:40]):
                self.assertEqual(extract_commands(text), expected)

    def test_plain_python(self):
        text = '请执行 python -c "print(\'hello\')"'
        self.assertEqual(extract_commands(text),
                         ["python -c \"print('hello')\""])

    def test_multi_line_list(self):
        text = "第一步：\n- ls -la\n- pwd\n- echo done"
        self.assertEqual(len(extract_commands(text)), 3)

    def test_urls_and_comments_skipped(self):
        text = "参考：https://example.com\n# 注释\nls -la"
        self.assertEqual(extract_commands(text), ["ls -la"])

    # ── 优先级 ──

    def test_fenced_preferred(self):
        text = "```bash\npwd\n```\n散文本: ls -la"
        self.assertEqual(extract_commands(text), ["pwd"])

    # ── AI 风格模拟 ──

    def test_deepseek_style(self):
        text = """好的，我来执行以下命令：

```bash
echo "Hello World"
whoami
```

请继续指示。"""
        self.assertEqual(extract_commands(text),
                         ['echo "Hello World"', "whoami"])

    def test_openai_style(self):
        text = """I'll run the following commands:

```bash
pwd
ls -la
```"""
        self.assertEqual(extract_commands(text), ["pwd", "ls -la"])

    def test_yuanbao_style(self):
        text = """以下是你要执行的命令：

```bash
cd /home/user
ls
```"""
        self.assertEqual(extract_commands(text), ["cd /home/user", "ls"])

    def test_mixed_markdown_blocks(self):
        text = "先：```bash\npwd\n```\n再：```powershell\nGet-Location\n```"
        self.assertEqual(extract_commands(text), ["pwd", "Get-Location"])

    def test_no_command_in_reply(self):
        text = "您好！我是AI助手，请问有什么可以帮您？"
        self.assertEqual(extract_commands(text), [])

    def test_empty_fenced_block(self):
        text = "```bash\n```"
        self.assertEqual(extract_commands(text), [])


# ═══════════════════════════════════════════════════════════
# execute_command
# ═══════════════════════════════════════════════════════════

class ExecuteCommandTests(unittest.TestCase):

    @patch("core.command_engine.subprocess.run")
    def test_shell_mode(self, mock_run):
        mock_run.return_value = MagicMock(stdout="hello\n", stderr="", returncode=0)
        with patch("os.name", "nt"):
            result = execute_command("echo hello")
        self.assertEqual(result["stdout"], "hello")
        self.assertEqual(result["returncode"], "0")
        args, kwargs = mock_run.call_args
        self.assertIn("cmd.exe", args[0])

    @patch("core.command_engine.subprocess.run")
    def test_powershell_mode(self, mock_run):
        mock_run.return_value = MagicMock(stdout="C:\\\n", stderr="", returncode=0)
        with patch("os.name", "nt"):
            result = execute_command("Get-Location", mode="powershell")
        self.assertEqual(result["stdout"], "C:\\")
        args, kwargs = mock_run.call_args
        self.assertIn("powershell", args[0])

    @patch("core.command_engine.subprocess.run")
    def test_ssh_mode(self, mock_run):
        mock_run.return_value = MagicMock(stdout="Linux\n", stderr="", returncode=0)
        result = execute_command("uname", mode="ssh", ssh_target="user@host")
        self.assertEqual(result["stdout"], "Linux")
        args, kwargs = mock_run.call_args
        self.assertIn("ssh", args[0])
        self.assertIn("user@host", args[0])

    def test_ssh_no_target(self):
        result = execute_command("uname", mode="ssh", ssh_target="")
        self.assertEqual(result["returncode"], "1")
        self.assertIn("SSH", result["stderr"])

    @patch("core.command_engine.subprocess.run")
    def test_timeout(self, mock_run):
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="sleep", timeout=120)
        result = execute_command("sleep 999")
        self.assertEqual(result["returncode"], "124")
        self.assertIn("超时", result["stderr"])

    @patch("core.command_engine.subprocess.run")
    def test_file_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError("no such file")
        result = execute_command("nonsense_tool")
        self.assertEqual(result["returncode"], "127")
        self.assertIn("找不到", result["stderr"])

    @patch("core.command_engine.subprocess.run")
    def test_real_command_integration(self, mock_run):
        """集成：模拟完整命令执行管道"""
        mock_run.return_value = MagicMock(stdout="hello world\n", stderr="", returncode=0)

        text = "```bash\necho hello world\n```"
        commands = extract_commands(text)
        self.assertEqual(commands, ["echo hello world"])

        result = execute_command(commands[0])
        self.assertEqual(result["stdout"], "hello world")


if __name__ == "__main__":
    unittest.main()
