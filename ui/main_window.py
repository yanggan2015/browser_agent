"""
主窗口

左右分栏布局：
- 左侧 60%：嵌入式浏览器面板
- 右侧 40%：命令行终端面板
- 顶部工具栏：启动/停止监听、设置、模式切换
- 底部状态栏：显示当前状态
"""

import json
import os
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStatusBar,
    QToolBar,
)

from core.ai_bridge import AIBridge
from ui.browser_panel import BrowserPanel
from ui.terminal_panel import TerminalPanel


CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


def load_config() -> dict:
    """加载配置文件"""
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return {
        "default_url": "https://chat.deepseek.com",
        "default_mode": "powershell",
        "ssh_target": "",
        "auto_scroll": True,
        "font_size": 12,
        "split_ratio": 60,
        "poll_interval_ms": 3000,
        "chat_input_selector": "textarea, [contenteditable='true']",
        "reply_selectors": [
            ".assistant-message",
            ".message-content",
            "[data-role='assistant']",
        ],
    }


class MainWindow(QMainWindow):
    """主窗口"""

    def __init__(self):
        super().__init__()
        self._config = load_config()
        self._bridge: Optional[AIBridge] = None
        self._setup_window()
        self._create_panels()
        self._create_statusbar()
        self._create_toolbar()
        self._setup_bridge()
        self._apply_styles()

    # ── 窗口初始化 ────────────────────────────────────────

    def _setup_window(self) -> None:
        self.setWindowTitle("可控浏览器 - AI 命令执行助手")
        self.resize(1400, 920)
        self.setMinimumSize(900, 600)

    def _create_panels(self) -> None:
        # 左侧浏览器
        self._browser = BrowserPanel(self)

        # 右侧终端
        self._terminal = TerminalPanel(self)

        # 分割器
        splitter = QSplitter(Qt.Horizontal, self)
        splitter.addWidget(self._browser)
        splitter.addWidget(self._terminal)
        ratio = self._config.get("split_ratio", 60)
        splitter.setSizes([ratio * 10, (100 - ratio) * 10])
        splitter.setStretchFactor(0, ratio)
        splitter.setStretchFactor(1, 100 - ratio)

        self.setCentralWidget(splitter)

    def _create_toolbar(self) -> None:
        toolbar = QToolBar("控制栏", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        # 加载默认网址
        url = self._config.get("default_url", "https://chat.deepseek.com")

        self._btn_url = QPushButton(f"🌐 {url}", self)
        self._btn_url.setToolTip("点击重新加载当前页面")
        self._btn_url.clicked.connect(lambda: self._browser.load_url(url))
        toolbar.addWidget(self._btn_url)

        toolbar.addSeparator()

        # 开始监听按钮
        self._btn_start = QPushButton("▶ 开始监听", self)
        self._btn_start.setToolTip("开始自动监听 AI 回复并执行命令")
        self._btn_start.setCheckable(True)
        self._btn_start.clicked.connect(self._toggle_monitoring)
        toolbar.addWidget(self._btn_start)

        # 模式切换
        self._mode_label = QLabel("  模式: ", self)
        toolbar.addWidget(self._mode_label)

        self._btn_shell = QPushButton("Shell", self)
        self._btn_shell.setCheckable(True)
        self._btn_shell.setChecked(True)
        self._btn_shell.clicked.connect(lambda: self._switch_mode("shell"))
        toolbar.addWidget(self._btn_shell)

        self._btn_pwsh = QPushButton("PowerShell", self)
        self._btn_pwsh.setCheckable(True)
        self._btn_pwsh.clicked.connect(lambda: self._switch_mode("powershell"))
        toolbar.addWidget(self._btn_pwsh)

        self._btn_ssh = QPushButton("SSH", self)
        self._btn_ssh.setCheckable(True)
        self._btn_ssh.clicked.connect(lambda: self._switch_mode("ssh"))
        toolbar.addWidget(self._btn_ssh)

        toolbar.addSeparator()

        # 清空终端
        btn_clear = QPushButton("🗑 清空终端", self)
        btn_clear.clicked.connect(self._terminal.clear)
        toolbar.addWidget(btn_clear)

        # 应用初始模式
        self._switch_mode(self._config.get("default_mode", "shell"))

    def _create_statusbar(self) -> None:
        status = QStatusBar(self)
        self._status_label = QLabel("就绪 — 在左侧浏览器中登录 AI 网站")
        status.addWidget(self._status_label, 1)

        self._loop_label = QLabel("循环: 0")
        status.addPermanentWidget(self._loop_label)

        self._mode_status = QLabel("shell")
        status.addPermanentWidget(self._mode_status)

        self.setStatusBar(status)

    def _setup_bridge(self) -> None:
        self._bridge = AIBridge(self._browser, self._terminal, self)
        self._bridge.monitoring_started.connect(self._on_monitoring_started)
        self._bridge.monitoring_stopped.connect(self._on_monitoring_stopped)
        self._bridge.reply_detected.connect(self._on_reply_detected)
        self._bridge.commands_found.connect(self._on_commands_found)
        self._bridge.result_sent.connect(self._on_result_sent)

    def _apply_styles(self) -> None:
        qss_path = Path(__file__).resolve().parent / "resources" / "style.qss"
        if qss_path.exists():
            self.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    # ── 窗口显示后自动聚焦终端输入框 ──

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._terminal.focus_input()

    # ── 窗口关闭 ──────────────────────────────────────────

    def closeEvent(self, event) -> None:
        if self._bridge and self._bridge.is_running:
            self._bridge.stop()
        event.accept()

    # ── 槽函数 ────────────────────────────────────────────

    def _toggle_monitoring(self) -> None:
        if not self._bridge:
            return
        if self._btn_start.isChecked():
            interval = self._config.get("poll_interval_ms", 3000)
            self._bridge.start(interval)
        else:
            self._bridge.stop()

    def _switch_mode(self, mode: str) -> None:
        for btn, m in [(self._btn_shell, "shell"),
                       (self._btn_pwsh, "powershell"),
                       (self._btn_ssh, "ssh")]:
            btn.setChecked(m == mode)

        ssh_target = self._config.get("ssh_target", "")
        self._terminal.configure(mode, ssh_target)
        self._mode_status.setText(mode)
        self._status_label.setText(f"模式: {mode} — 在左侧浏览器中操作")

    def _on_monitoring_started(self) -> None:
        self._btn_start.setText("⏹ 停止监听")
        self._btn_start.setChecked(True)
        self._status_label.setText("监听中 — 等待 AI 回复...")
        self._loop_label.setText("循环: 0")
        self._terminal.write_system("\n[系统] 开始监听 AI 回复...\n")
        self._terminal.focus_input()

    def _on_monitoring_stopped(self) -> None:
        self._btn_start.setText("▶ 开始监听")
        self._btn_start.setChecked(False)
        self._status_label.setText("已停止 — 在左侧浏览器中操作")
        self._terminal.write_system("\n[系统] 监听已停止。\n")

    def _on_reply_detected(self, text: str) -> None:
        preview = text[:80].replace("\n", " ")
        self._status_label.setText(f"检测到 AI 回复: {preview}...")

    def _on_commands_found(self, commands: list) -> None:
        count = len(commands)
        self._loop_label.setText(f"循环: {self._bridge.loop_count}")
        self._status_label.setText(f"发现 {count} 条命令，正在执行...")

    def _on_result_sent(self, result: str) -> None:
        preview = result[:60].replace("\n", " ")
        self._status_label.setText(f"结果已发送: {preview}...")

    def _on_error(self, msg: str) -> None:
        self._status_label.setText(f"错误: {msg}")
