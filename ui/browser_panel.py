"""
嵌入式浏览器面板

使用 QWebEngineView 嵌入 Chromium 浏览器，提供：
- 加载网页
- 向聊天输入框填入文本
- 读取最后一条助手回复
- JavaScript 注入支持
"""

from typing import List, Optional

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget


class BrowserPanel(QWidget):
    """嵌入式浏览器面板"""

    url_changed = Signal(str)
    page_loaded = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._chat_selector = "textarea, [contenteditable='true']"
        self._reply_selectors: List[str] = [
            ".assistant-message",
            ".message-content",
            "[data-role='assistant']",
        ]
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._view = QWebEngineView(self)
        self._view.titleChanged.connect(lambda t: self.url_changed.emit(t))
        self._view.loadFinished.connect(self.page_loaded.emit)
        layout.addWidget(self._view)

    # ── 公开接口 ──────────────────────────────────────────

    @property
    def view(self) -> QWebEngineView:
        return self._view

    def load_url(self, url: str) -> None:
        """加载指定 URL"""
        self._view.load(QUrl(url))

    def configure(self, chat_selector: str,
                  reply_selectors: List[str]) -> None:
        """配置选择器"""
        self._chat_selector = chat_selector
        self._reply_selectors = reply_selectors

    def send_to_chat(self, text: str) -> None:
        """向聊天输入框填入文本并发送"""
        js = self._build_send_script(text)
        self._view.page().runJavaScript(js)

    def read_latest_reply(self, callback) -> None:
        """读取最后一条助手回复（异步回调）"""
        js = self._build_read_script()
        self._view.page().runJavaScript(js, callback)

    def is_ready(self) -> bool:
        """页面是否已加载完成"""
        return self._view.page() is not None

    # ── JavaScript 辅助 ───────────────────────────────────

    def _build_send_script(self, text: str) -> str:
        """生成向输入框填入文本并发送的 JS 脚本"""
        # 转义特殊字符防止 JS 注入
        safe = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
        return f"""
(function() {{
    const selectors = {self._chat_selector!r}.split(',').map(s => s.trim());
    let input = null;
    for (const sel of selectors) {{
        const el = document.querySelector(sel);
        if (el) {{ input = el; break; }}
    }}
    if (!input) return false;

    // 聚焦并清空
    input.focus();
    if (input.tagName === 'TEXTAREA' || input.tagName === 'INPUT') {{
        input.value = '{safe}';
        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
    }} else if (input.isContentEditable) {{
        input.innerHTML = '{safe}';
        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
    }}

    // 发送（按 Enter）
    const enterEvent = new KeyboardEvent('keydown', {{
        key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
        bubbles: true, cancelable: true
    }});
    input.dispatchEvent(enterEvent);

    // 兜底：查找发送按钮并点击
    setTimeout(() => {{
        const btns = document.querySelectorAll(
            'button[type=submit], button.send-btn, [aria-label*=\"发送\"]'
        );
        for (const btn of btns) {{
            if (btn.offsetParent !== null) {{ btn.click(); break; }}
        }}
    }}, 200);

    return true;
}})();
"""

    def _build_read_script(self) -> str:
        """生成读取最后一条助手回复的 JS 脚本"""
        selectors_json = str(self._reply_selectors)
        return f"""
(function() {{
    const selectors = {selectors_json};
    for (const sel of selectors) {{
        const elements = document.querySelectorAll(sel);
        if (elements.length > 0) {{
            return elements[elements.length - 1].innerText.trim();
        }}
    }}
    // 通用兜底：找包含消息内容的区域
    const all = document.querySelectorAll('[class*=\"message\"], [class*=\"reply\"], '
        + '[class*=\"assistant\"], [data-testid*=\"message\"]');
    if (all.length > 0) {{
        return all[all.length - 1].innerText.trim();
    }}
    return '';
}})();
"""
