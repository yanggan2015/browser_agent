"""
命令提取与执行引擎

从 AI 回复文本中提取可执行命令，并在本机执行。
"""

import os
import re
import subprocess
from typing import Dict, List, Optional


class CommandEngineError(RuntimeError):
    """命令引擎异常"""
    pass


def normalize_command(raw: str) -> str:
    """规范化单条命令文本：去除前缀、引号、列表标记等"""
    line = raw.strip()
    if not line:
        return ""

    if len(line) >= 2 and line[0] == line[-1] and line[0] in {'"', "'", "`"}:
        line = line[1:-1].strip()

    # 反复剥离前缀，直到不再变化
    _prefix_re = re.compile(
        r"^(?:"
        r"请执行以下命令|执行以下命令|执行命令|"
        r"请执行|请运行|"
        r"command|cmd|run|execute|"
        r"执行|命令|"
        r"接下来|然后|下面|请"
        r")\s*[:：]?\s*",
        re.IGNORECASE,
    )
    while True:
        new_line = _prefix_re.sub("", line).strip()
        if new_line == line:
            break
        line = new_line

    if line.startswith(("- ", "* ")):
        line = line[2:].strip()
    return line


def extract_commands(text: Optional[str]) -> List[str]:
    """从 AI 回复文本中提取可执行命令列表"""
    if not text:
        return []

    # 1. 优先提取 Markdown 代码块
    fenced_blocks = re.findall(r"```(?:\w+)?\s*(.*?)```", text, flags=re.DOTALL)
    if fenced_blocks:
        commands: List[str] = []
        for block in fenced_blocks:
            for line in block.splitlines():
                cmd = normalize_command(line)
                if cmd:
                    commands.append(cmd)
        if commands:
            return commands

    # 2. 无代码块时逐行匹配常见命令
    candidates: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("```"):
            continue
        if stripped.lower() in {"no_command", "no command", "no-command", "无命令", "无需执行"}:
            continue
        if stripped.startswith(("#", "/", "http://", "https://")):
            continue

        candidate = normalize_command(stripped)
        if not candidate:
            continue

        if re.match(
            r"^(?:echo|pwd|ls|dir|whoami|hostname|ipconfig|curl|git|python|py|pip|"
            r"ssh|scp|powershell|pwsh|cmd\.exe|mkdir|copy|move|del|type|cat|findstr|"
            r"where|set|netstat|tasklist|reg|ip|nslookup|apt|brew|npm|node|cd|touch|"
            r"rm|mv|cp|chmod|chown|export|Get-|Set-)\b",
            candidate,
            flags=re.IGNORECASE,
        ):
            candidates.append(candidate)
            continue

        if re.search(
            r"\b(?:powershell|pwsh|cmd\.exe|ssh|scp|curl|git|python|py|pip|"
            r"ls|dir|pwd|whoami|hostname|ipconfig|mkdir|copy|move|del|type|cat|"
            r"findstr|where|set|netstat|tasklist|reg|ip|nslookup|Get-|Set-)\b",
            candidate,
            flags=re.IGNORECASE,
        ):
            candidates.append(candidate)
            continue

        if " -Command " in candidate:
            candidates.append(candidate)

    return [c for c in candidates if c]


def execute_command(command: str, mode: str = "shell",
                    ssh_target: str = "") -> Dict[str, str]:
    """执行单条命令，返回结构化结果"""
    mode = mode.lower()
    try:
        if mode == "powershell":
            if os.name == "nt":
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", command],
                    capture_output=True, text=True, timeout=120
                )
            else:
                proc = subprocess.run(
                    ["pwsh", "-NoProfile", "-Command", command],
                    capture_output=True, text=True, timeout=120
                )
        elif mode == "ssh":
            if not ssh_target:
                return {"stdout": "", "stderr": "SSH 模式需要配置目标地址",
                        "returncode": "1"}
            proc = subprocess.run(
                ["ssh", ssh_target, command],
                capture_output=True, text=True, timeout=120
            )
        else:
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd.exe", "/c", command],
                    capture_output=True, text=True, timeout=120
                )
            else:
                proc = subprocess.run(
                    ["/bin/bash", "-lc", command],
                    capture_output=True, text=True, timeout=120
                )
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": f"命令执行超时（120秒）: {command}",
                "returncode": "124"}
    except FileNotFoundError as e:
        return {"stdout": "", "stderr": f"找不到可执行文件: {e}",
                "returncode": "127"}

    return {
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "returncode": str(proc.returncode),
    }
