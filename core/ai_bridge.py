"""
AI 桥接模块

在浏览器面板和终端面板之间建立自动循环：
1. 定时读取 AI 最新回复
2. 提取命令
3. 在终端执行
4. 将结果发送回 AI 聊天输入框
5. 循环直到 NO_COMMAND
"""

from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal

from core.command_engine import extract_commands


class AIBridge(QObject):
    """AI 桥接器：浏览器回复 → 提取命令 → 终端执行 → 结果回填"""

    monitoring_started = Signal()
    monitoring_stopped = Signal()
    reply_detected = Signal(str)
    commands_found = Signal(list)
    result_sent = Signal(str)
    loop_completed = Signal(str)

    def __init__(self, browser_panel, terminal_panel,
                 parent: Optional[QObject] = None):
        super().__init__(parent)
        self._browser = browser_panel
        self._terminal = terminal_panel

        # 状态
        self._running = False
        self._busy = False           # 执行锁：防止 timer 重叠执行
        self._last_reply = ""        # 上次处理的回复（去重）
        self._last_reply_len = 0     # 上次回复长度（流式保护）
        self._loop_count = 0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)

    # ── 公开接口 ──────────────────────────────────────────

    def start(self, poll_interval_ms: int = 3000) -> None:
        if self._running:
            return
        self._running = True
        self._busy = False
        self._last_reply = ""
        self._last_reply_len = 0
        self._loop_count = 0
        self._timer.start(poll_interval_ms)
        self.monitoring_started.emit()

    def stop(self) -> None:
        self._running = False
        self._busy = False
        self._timer.stop()
        self.monitoring_stopped.emit()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def loop_count(self) -> int:
        return self._loop_count

    # ── 内部轮询 ──────────────────────────────────────────

    def _poll(self) -> None:
        """定时轮询：满足条件时读取 AI 最新回复"""
        if not self._running:
            return
        if self._busy:
            # 上一轮命令尚未执行完，跳过本次轮询
            return
        self._browser.read_latest_reply(self._on_reply)

    def _on_reply(self, reply_text: Optional[str]) -> None:
        """处理 AI 回复回调"""
        if not self._running or self._busy:
            return

        text = (reply_text or "").strip()
        if not text:
            return

        # ── 保护 1：内容重复检查 ──
        if text == self._last_reply:
            return

        # ── 保护 2：流式未完成检查 ──
        # AI 流式输出时 DOM 会逐步更新，
        # 如果新内容长度比上次记录突然缩短很多，说明正在流式输出中间态
        curr_len = len(text)
        if self._last_reply_len > 50 and curr_len < self._last_reply_len * 0.6:
            # 长度突变减小 → 跳过本次（等待完整回复）
            return
        self._last_reply = text
        self._last_reply_len = curr_len

        self.reply_detected.emit(text)
        commands = extract_commands(text)

        if not commands:
            # 检查 NO_COMMAND 标记
            upper = text.upper().strip()
            if upper in {"NO_COMMAND", "NO COMMAND", "NO-COMMAND",
                          "无命令", "无需执行"}:
                self._terminal.write_system(
                    "\n[AI] 任务完成标记，停止循环。\n")
                self.stop()
            return

        # ── 锁定：开始执行命令序列 ──
        self._busy = True
        self._loop_count += 1
        self.commands_found.emit(commands)

        outputs = []
        try:
            for cmd in commands:
                self._terminal.write_system(f"\n[自动执行] {cmd}\n")
                output = self._terminal.execute(cmd)
                outputs.append(f"命令: {cmd}\n{output}")

            aggregated = "\n\n".join(outputs) if outputs else "<无输出>"
            result_msg = f"执行结果:\n{aggregated}"
            self._browser.send_to_chat(result_msg)
            self.result_sent.emit(result_msg)
            self.loop_completed.emit(result_msg)
        finally:
            # ── 解锁 ──
            self._busy = False
