import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Dict, Optional


class BrowserAgentError(RuntimeError):
    pass


def load_config(path: Optional[str] = None) -> Dict[str, object]:
    config_path = Path(path or "config.json")
    if not config_path.exists():
        raise BrowserAgentError(f"配置文件不存在: {config_path}")
    return json.loads(config_path.read_text(encoding="utf-8"))


def normalize_command(raw: str) -> str:
    line = raw.strip()
    if not line:
        return ""

    if len(line) >= 2 and line[0] == line[-1] and line[0] in {'"', "'", "`"}:
        line = line[1:-1].strip()

    # 反复剥离前缀，直到不再变化（注意：长模式必须排在短模式前）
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


def extract_commands(text: str) -> List[str]:
    if not text:
        return []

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
            r"^(?:echo|pwd|ls|dir|whoami|hostname|ipconfig|curl|git|python|py|pip|ssh|scp|powershell|pwsh|cmd\.exe|mkdir|copy|move|del|type|cat|findstr|where|set|netstat|tasklist|reg|ip|nslookup|apt|brew|npm|node|cd|touch|rm|mv|cp|chmod|chown|export|Get-|Set-)\b",
            candidate,
            flags=re.IGNORECASE,
        ):
            candidates.append(candidate)
            continue

        if re.search(
            r"\b(?:powershell|pwsh|cmd\.exe|ssh|scp|curl|git|python|py|pip|ls|dir|pwd|whoami|hostname|ipconfig|mkdir|copy|move|del|type|cat|findstr|where|set|netstat|tasklist|reg|ip|nslookup|Get-|Set-)\b",
            candidate,
            flags=re.IGNORECASE,
        ):
            candidates.append(candidate)
            continue

        if " -Command " in candidate:
            candidates.append(candidate)

    return [c for c in candidates if c]


def execute_command(command: str, config: Dict[str, object]) -> Dict[str, str]:
    mode = str(config.get("default_mode", "shell")).lower()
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
            target = str(config.get("ssh_target", "")).strip()
            if not target:
                raise BrowserAgentError("SSH 模式需要配置 ssh_target")
            proc = subprocess.run(
                ["ssh", target, command],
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
    except subprocess.TimeoutExpired as exc:
        return {"stdout": "", "stderr": f"命令执行超时（120秒）: {command}", "returncode": "124"}
    except FileNotFoundError as exc:
        return {"stdout": "", "stderr": f"找不到可执行文件: {exc}", "returncode": "127"}

    return {"stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(), "returncode": str(proc.returncode)}


def send_message_to_chat(page, selector: str, text: str) -> bool:
    try:
        input_loc = page.locator(selector).first
        if input_loc.count() == 0:
            return False
        input_loc.click()
        input_loc.fill("")
        input_loc.type(text, delay=12)
        input_loc.press("Enter")
        return True
    except Exception:
        return False


def read_latest_reply(page, selectors: List[str]) -> str:
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if locator.count() == 0:
                continue
            texts = [item.strip() for item in locator.all_text_contents() if item and item.strip()]
            if texts:
                return texts[-1]
        except Exception:
            continue
    return ""


def launch_browser(config: Dict[str, object]):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserAgentError("缺少 Playwright。请先安装：pip install playwright，并执行 playwright install chromium") from exc

    url = str(config.get("default_url", "https://chat.deepseek.com"))
    chat_selector = str(config.get("chat_input_selector", "textarea, [contenteditable='true']"))
    reply_selectors = list(config.get("reply_selectors", [".assistant-message", ".message-content", "div[data-testid*='message']"]))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1440, "height": 960})
        page = context.new_page()
        page.goto(url)
        print(f"已打开浏览器，地址: {url}")
        print("请在浏览器中登录你要使用的 AI 网站。")
        print("程序将自动读取最后一条助手回复中的命令并执行。")
        print("输入 exit 退出。")

        while True:
            task = input("请输入任务（或输入 exit 退出）: ").strip()
            if task.lower() in {"exit", "quit", "q"}:
                break

            if not send_message_to_chat(page, chat_selector, task):
                print("未找到聊天输入框，请在配置中调整 chat_input_selector")
                continue

            print("任务已发送，等待 AI 回复...")
            time.sleep(4)
            reply = read_latest_reply(page, reply_selectors)
            if not reply:
                print("没有读取到回复内容。请确认 reply_selectors 配置正确。")
                continue

            commands = extract_commands(reply)
            if not commands:
                print("没有从 AI 回复中识别到可执行命令。")
                continue

            print("识别到命令:")
            for item in commands:
                print(f"- {item}")

            outputs = []
            for command in commands:
                result = execute_command(command, config)
                output_text = result["stdout"] or result["stderr"] or "<无输出>"
                outputs.append(f"命令: {command}\n结果:\n{output_text}")

            aggregated = "\n\n".join(outputs)
            send_message_to_chat(page, chat_selector, f"执行结果:\n{aggregated}")
            print("执行结果已发回聊天。")

        browser.close()


def main() -> None:
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config.json"
    config = load_config(config_path)
    launch_browser(config)


if __name__ == "__main__":
    main()
