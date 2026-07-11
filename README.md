# 可控浏览器 AI 执行原型

这个项目提供了一个可测试的"可控浏览器 + 本地命令执行"方案，核心思路是：

- 通过浏览器控件（Playwright）打开你常用的 AI 网页（如豆包、DeepSeek、腾讯元宝等）
- 把任务发送到 AI 聊天框
- 从 AI 回复中自动识别出要执行的命令（Markdown 代码块优先，支持 bash/sh/shell/powershell/cmd 等）
- 把命令在本机 PowerShell / CMD / SSH 中执行
- 将执行结果自动发回 AI 聊天框
- 循环上述步骤直到任务完成

## 文件结构

```
c:\code\浏览器\
├── browser_agent.py       # 主程序
├── config.json            # 浏览器地址、输入框选择器、执行模式配置
├── default_prompt.txt     # 推荐给 AI 的默认提示词
├── free_ai_tools.md       # 免费版 AI 工具清单与建议
├── README.md              # 本文档
├── tests/
│   ├── __init__.py
│   └── test_browser_agent.py   # 42 个测试用例，覆盖全部核心函数
└── 需求说明.md
```

## 快速开始

### 1. 安装依赖

```bash
pip install playwright
playwright install chromium
```

### 2. 运行测试（确认环境正常）

```bash
python -m unittest discover -s tests -v
```

预期输出：`Ran 42 tests in ...s — OK`

### 3. 运行程序

```bash
python browser_agent.py
```

程序会打开一个 Chromium 浏览器窗口，跳转到你配置的 AI 网站。

### 4. 登录并使用

- 在浏览器中手动登录你的 AI 网站（DeepSeek / 豆包 / 元宝 等）
- 回到终端，输入你希望 AI 通过命令完成的任务
- 程序会自动：发送消息 → 等待回复 → 提取命令 → 执行 → 返回结果

## 测试覆盖说明

测试套件覆盖了 4 个模块、42 个用例：

| 模块 | 测试类 | 覆盖内容 |
|---|---|---|
| `normalize_command` | `NormalizeCommandTests` | 空白/空字符串、引号剥离、中英文前缀、列表标记、嵌套前缀 |
| `extract_commands` | `ExtractCommandsTests` | 空输入、各种代码块语言、DeepSeek/ChatGPT/元宝回复风格、纯文本命令、PowerShell/SSH/curl/git/python、NO_COMMAND、URL/注释过滤 |
| `execute_command` | `ExecuteCommandTests` | Shell/PowerShell/SSH 模式、超时异常、文件不存在、SSH 缺目标 |
| 集成测试 | `FullPipelineTests` | 完整"回复→提取→执行→输出"管道、多命令场景、无命令场景 |

## 核心架构

```
用户输入任务
    ↓
send_message_to_chat()  →  浏览器输入框
    ↓
read_latest_reply()     ←  浏览器回复
    ↓
extract_commands()      →  提取命令列表
    ↓
execute_command()       →  shell / powershell / ssh
    ↓
send_message_to_chat()  →  结果发回 AI
    ↓
          循环直到任务完成
```

## 默认提示词（建议）

使用 `default_prompt.txt` 中的提示词，让 AI 只输出可解析的下一条命令：

```text
你只回复接下来要执行的命令，不要解释，不要输出多余内容。
请使用 Markdown 代码块包裹命令。
如果没有命令，请回复：NO_COMMAND。
```

## 自定义配置

编辑 `config.json`：

```json
{
  "default_url": "https://chat.deepseek.com",
  "default_mode": "powershell",
  "ssh_target": "user@your-server",
  "chat_input_selector": "textarea, [contenteditable='true']",
  "reply_selectors": [
    ".assistant-message",
    ".message-content",
    "[data-role='assistant']"
  ]
}
```

- **default_url**: 默认打开的 AI 网页地址
- **default_mode**: `shell`（CMD/bash）、`powershell`、`ssh`
- **ssh_target**: SSH 目标（如 `user@host`），仅在 `ssh` 模式下使用
- **chat_input_selector**: 聊天输入框的 CSS 选择器
- **reply_selectors**: 助手回复区域的 CSS 选择器列表（按优先级尝试）

## 支持的 AI 工具

见 [free_ai_tools.md](free_ai_tools.md) 详细清单。推荐优先使用 DeepSeek 或豆包。
