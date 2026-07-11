"""
命令行终端面板

真实终端体验：输出和输入在同一个 QPlainTextEdit 中。
- 最下面是当前输入行，上面是历史输出
- Enter 执行当前输入的命令
- ↑↓ 浏览命令历史
- 不可编辑历史输出区域
"""

import os
import re
import subprocess
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QTextCursor,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)


# ── 终端控件（一体化输出+输入）────────────────────────────

class TerminalConsole(QPlainTextEdit):
    """一体化终端：输出和输入在同一个滚动区域"""

    returnPressed = Signal()        # 用户按 Enter
    historyUp = Signal()            # 用户按 ↑
    historyDown = Signal()          # 用户按 ↓

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._locked_position = 0   # 此位置之前的内容不可编辑

        self.setFont(QFont("Cascadia Code, Consolas, monospace", 11))
        self.setStyleSheet("""
            QPlainTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: none;
                padding: 6px;
            }
        """)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setUndoRedoEnabled(False)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setTabChangesFocus(False)

    # ── 键盘事件 ──────────────────────────────────────────

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        cursor = self.textCursor()
        pos = cursor.position()

        # 方向键：历史导航（仅当光标在输入区）
        if key == Qt.Key_Up:
            if pos >= self._locked_position:
                self.historyUp.emit()
                return
        if key == Qt.Key_Down:
            if pos >= self._locked_position:
                self.historyDown.emit()
                return

        # Enter：执行命令
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.returnPressed.emit()
            return

        # 退格/删除：仅允许在输入区操作
        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            if pos <= self._locked_position:
                return
            super().keyPressEvent(event)
            return

        # 左/Home：不允许移动到锁定区之前
        if key == Qt.Key_Left:
            if pos <= self._locked_position:
                return
            super().keyPressEvent(event)
            return
        if key == Qt.Key_Home:
            # Ctrl+Home 才到文档开头，Home 到行首
            if event.modifiers() & Qt.ControlModifier:
                cur = self.textCursor()
                cur.movePosition(QTextCursor.End)
                self.setTextCursor(cur)
                return
            super().keyPressEvent(event)
            # 如果移到了锁定区之前，拉回来
            if self.textCursor().position() < self._locked_position:
                cur = self.textCursor()
                cur.setPosition(self._locked_position)
                self.setTextCursor(cur)
            return

        # 普通输入：强制光标到输入区末尾再插入
        if pos < self._locked_position:
            self._move_cursor_to_end()
        super().keyPressEvent(event)

    # ── 鼠标事件 ──────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        # 如果点击位置在锁定区，把光标移到末尾
        if self.textCursor().position() < self._locked_position:
            self._move_cursor_to_end()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        super().mouseDoubleClickEvent(event)
        if self.textCursor().position() < self._locked_position:
            self._move_cursor_to_end()

    # ── 内部辅助 ──────────────────────────────────────────

    def _move_cursor_to_end(self) -> None:
        cur = self.textCursor()
        cur.movePosition(QTextCursor.End)
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    # ── 公开接口 ──────────────────────────────────────────

    def get_input_text(self) -> str:
        """获取当前输入行的文本（去掉提示符）"""
        text = self.toPlainText()
        input_part = text[self._locked_position:]
        # 去掉末尾的换行
        input_part = input_part.rstrip("\n")
        # 去掉提示符前缀
        for prompt_prefix in ["> ", "$ ", "# ", "PS> "]:
            if input_part.startswith(prompt_prefix):
                input_part = input_part[len(prompt_prefix):]
                break
        # 也处理 Windows 风格路径提示符如 "PS C:\> "
        if "> " in input_part:
            input_part = input_part.split("> ", 1)[-1]
        return input_part

    def replace_input_line(self, text: str) -> None:
        """替换当前输入行的内容（用于历史导航）"""
        cur = self.textCursor()
        cur.setPosition(self._locked_position)
        cur.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cur.removeSelectedText()
        # 重新插入提示符+文本
        # 提示符已经在锁定区之后，不需要再插入
        cur.insertText(text)

    def clear_input(self) -> None:
        """清空输入区"""
        cur = self.textCursor()
        cur.setPosition(self._locked_position)
        cur.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cur.removeSelectedText()

    def write(self, text: str, color: Optional[QColor] = None) -> None:
        """追加文本到终端（不锁定）"""
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        if color:
            fmt.setForeground(color)
        clean = _strip_ansi(text)
        cursor.insertText(clean, fmt)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def writeline(self, text: str = "",
                  color: Optional[QColor] = None) -> None:
        """追加一行文本"""
        self.write(text + "\n", color)

    def lock_prompt(self) -> None:
        """锁定当前位置为新的输入起始位置（在写入提示符后调用）"""
        self._locked_position = len(self.toPlainText())

    @property
    def locked_position(self) -> int:
        return self._locked_position


# ── ANSI 工具 ─────────────────────────────────────────────

def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", text)


# ── 终端面板 ──────────────────────────────────────────────

class TerminalPanel(QWidget):
    """命令行终端面板"""

    command_executed = Signal(str, str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._mode = "shell"
        self._ssh_target = ""
        self._history: List[str] = []
        self._history_index = -1
        self._prompt = self._default_prompt()

        self._setup_ui()

    # ── UI 搭建 ───────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 标题栏
        from PySide6.QtWidgets import QLabel
        title = QLabel("  终端 Terminal", self)
        title.setFont(QFont("Segoe UI", 9, QFont.Bold))
        title.setFixedHeight(28)
        title.setStyleSheet("""
            QLabel {
                background-color: #2d2d2d;
                color: #cccccc;
                border-bottom: 1px solid #3c3c3c;
                padding-left: 8px;
            }
        """)
        layout.addWidget(title)

        # 控制台（一体化输出+输入）
        self._console = TerminalConsole(self)
        self._console.returnPressed.connect(self._on_enter)
        self._console.historyUp.connect(self._on_history_up)
        self._console.historyDown.connect(self._on_history_down)
        layout.addWidget(self._console)

        self._print_welcome()

    def _print_welcome(self) -> None:
        self._write_color(
            "╔══════════════════════════════════════════╗\n"
            "║       可控浏览器 - 终端                  ║\n"
            "║       在底部提示符后输入命令              ║\n"
            "╚══════════════════════════════════════════╝\n",
            QColor("#4ec9b0"),
        )
        self._print_prompt()

    def _print_prompt(self) -> None:
        self._write_color(self._prompt, QColor("#6a9955"))
        self._console.lock_prompt()

    def _write(self, text: str) -> None:
        self._console.write(text, QColor("#d4d4d4"))

    def _write_color(self, text: str, color: QColor) -> None:
        self._console.write(text, color)

    @staticmethod
    def _default_prompt() -> str:
        if os.name == "nt":
            return "PS C:\\Users> "
        return "$ "

    # ── 公开接口 ──────────────────────────────────────────

    def configure(self, mode: str, ssh_target: str = "") -> None:
        self._mode = mode
        self._ssh_target = ssh_target
        prompts = {
            "powershell": "PS> ",
            "ssh": f"ssh@{ssh_target}$ " if ssh_target else "ssh> ",
        }
        self._prompt = prompts.get(mode, self._default_prompt())
        self._write_color(f"\n[切换到 {mode} 模式]\n", QColor("#4ec9b0"))
        self._print_prompt()

    def execute(self, command: str) -> str:
        """执行命令，输出实时显示到终端"""
        output_parts: List[str] = []

        try:
            if self._mode == "powershell":
                cmd_args = ["powershell", "-NoProfile", "-Command", command]
            elif self._mode == "ssh":
                if not self._ssh_target:
                    raise RuntimeError("SSH 目标未配置")
                cmd_args = ["ssh", self._ssh_target, command]
            else:
                if os.name == "nt":
                    cmd_args = ["cmd.exe", "/c", command]
                else:
                    cmd_args = ["/bin/bash", "-lc", command]

            proc = subprocess.run(
                cmd_args, capture_output=True, text=True, timeout=120
            )

            if proc.stdout:
                self._write(proc.stdout)
                output_parts.append(proc.stdout)
            if proc.stderr:
                self._write_color(proc.stderr, QColor("#f44747"))
                output_parts.append(proc.stderr)
            if not proc.stdout and not proc.stderr:
                done = "<命令执行完成，无输出>\n"
                self._write_color(done, QColor("#4ec9b0"))
                output_parts.append(done)

        except subprocess.TimeoutExpired:
            err = "错误: 命令执行超时（120秒）\n"
            self._write_color(err, QColor("#f44747"))
            output_parts.append(err)
        except FileNotFoundError as e:
            err = f"错误: 找不到可执行文件 - {e}\n"
            self._write_color(err, QColor("#f44747"))
            output_parts.append(err)
        except Exception as e:
            err = f"错误: {e}\n"
            self._write_color(err, QColor("#f44747"))
            output_parts.append(err)

        full = "".join(output_parts)
        self.command_executed.emit(command, full)
        return full

    def clear(self) -> None:
        self._console.clear()
        self._print_welcome()

    def focus_input(self) -> None:
        self._console.setFocus()
        self._console._move_cursor_to_end()

    # ── 键盘处理 ──────────────────────────────────────────

    def _on_enter(self) -> None:
        """用户按 Enter：提取命令并执行"""
        command = self._console.get_input_text().strip()

        # 先换行（把输入行和后续输出分开）
        self._console.write("\n")

        if not command:
            self._print_prompt()
            return

        self._history.append(command)
        self._history_index = len(self._history)
        self.execute(command)
        self._print_prompt()

    def _on_history_up(self) -> None:
        """用户按 ↑：上一条历史"""
        if not self._history:
            return
        if self._history_index > 0:
            self._history_index -= 1
        self._console.replace_input_line(self._history[self._history_index])

    def _on_history_down(self) -> None:
        """用户按 ↓：下一条历史"""
        if not self._history:
            return
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            self._console.replace_input_line(
                self._history[self._history_index])
        else:
            self._history_index = len(self._history)
            self._console.clear_input()

    @property
    def console(self) -> TerminalConsole:
        return self._console

    def write_system(self, text: str) -> None:
        """以系统色（青色）写入终端"""
        self._write_color(text, QColor("#4ec9b0"))
