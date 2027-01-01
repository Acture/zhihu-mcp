# zhihu-mcp

MCP for 知乎/zhihu.com。

让 AI Agent 能够搜索知乎内容、阅读问题和回答、分析评论区、追踪用户动态 — 通过标准 MCP 协议接入任何 AI 客户端。

## 项目简介

**主要功能**

<details>
<summary><b>1. 搜索知乎内容</b></summary>

按关键词搜索知乎，支持按相关性、时间、热度排序，可过滤内容类型（问题/回答/文章）。

基于知乎内部 API，比 DOM 抓取更稳定可靠。

</details>

<details>
<summary><b>2. 获取问题详情</b></summary>

获取知乎问题的完整信息：
- 问题标题、描述、话题标签
- 关注数、浏览数、回答数
- Top 10 高赞回答列表（含作者、摘要、点赞数、链接）

</details>

<details>
<summary><b>3. 阅读回答全文</b></summary>

获取指定回答的完整内容：
- 作者名称和简介
- 回答正文（图片替换为 `[图片]` 标记）
- 点赞数、评论数
- 发布/编辑时间

</details>

<details>
<summary><b>4. 阅读专栏文章</b></summary>

获取知乎专栏（zhuanlan.zhihu.com）文章全文，包括作者、点赞数、评论数。

</details>

<details>
<summary><b>5. 获取评论区</b></summary>

获取回答或文章的评论列表，包括评论内容和作者。支持自定义加载数量。

</details>

<details>
<summary><b>6. 查看用户资料</b></summary>

获取知乎用户主页信息：昵称、简介、关注数、粉丝数、获赞数、回答数、文章数等。

</details>

<details>
<summary><b>7. 追踪用户动态</b></summary>

实时抓取用户最近的活动（回答问题、发表文章、赞同内容等），自动存入本地 SQLite 数据库，支持历史查询。

</details>

**风险说明**

本项目使用 Playwright 驱动无头浏览器访问知乎，注入 stealth 反检测脚本。正常使用频率下（不频繁大量请求），风险较低。建议：
- 使用已登录的 Cookie，避免频繁登录操作
- 控制调用频率，避免短时间内大量请求
- 本项目基于学习目的，禁止用于违法行为

## 1. 快速开始 / Quick start

需要 Python 3.10+。在本项目根目录安装，或把 `.` 替换为已构建的 wheel 文件。安装后可在任意目录运行。
Use Python 3.10+ and run the following from the project root, or replace `.` with a wheel path. The installed commands work outside the checkout.

```sh
uv tool install --python 3.12 --with-executables-from playwright .
playwright install chromium
```

如已备好匹配的浏览器，可直接执行 `uv tool install --python 3.12 .`，无需额外安装 Playwright 命令。
With a matching browser already installed, use `uv tool install --python 3.12 .` to expose just the two server commands.

第二步仅在需要抓取且缺少匹配版本的完整 Chromium 时执行。已有浏览器缓存可通过 `PLAYWRIGHT_BROWSERS_PATH` 指定，安装与运行时须保持一致。
Only install Chromium if the matching full browser is missing and you need browser tools. Keep `PLAYWRIGHT_BROWSERS_PATH` the same for installation and use. Importing the package, starting the server and listing tools do not open a browser or sign in.

Playwright 的持久化和备用浏览器均启用 Chromium 沙箱并校验证书。
Both persistent and fallback Playwright launches require Chromium sandbox support and verify HTTPS certificates.

### 本地状态 / Local state

- 两个命令均支持 `--state-dir`，优先于 `ZHIHU_MCP_STATE_DIR`。指定可写的绝对目录。默认使用系统用户状态目录。
  Both commands accept an absolute writable `--state-dir`, overriding `ZHIHU_MCP_STATE_DIR`. Defaults are `~/Library/Application Support/zhihu-mcp` on macOS, `%LOCALAPPDATA%\zhihu-mcp` on Windows and `$XDG_STATE_HOME/zhihu-mcp` (normally `~/.local/state/zhihu-mcp`) on Linux.
- 状态包括 `config.json`、Playwright 格式的 `cookies.json`、`zhihu-profile/`、`zhihu_activities.db` 和 stdio 日志 `mcp_server.log`。迁移时先停旧服务并备份，再指定原状态目录。不要让两个进程同时使用同一浏览器配置目录。
  Stop the previous server and back up these files before reusing its state directory. Never share an active profile between processes. Keep state private and separate from the installation.
- `ZHIHU_MCP_CONFIG` 可指定其他 JSON 配置文件。相对配置路径、`cookies_path` 和 `browser.user_data_dir` 均相对状态目录，绝对路径原样使用。默认无头，`HEADLESS=true|false` 优先于 `browser.headless`。
  Set `ZHIHU_MCP_CONFIG` to use another JSON file. Relative config, cookie and browser profile paths resolve under the state directory. Absolute paths are preserved. Set `HEADLESS=false` for a visible browser. The environment overrides `browser.headless`.

## 2. MCP 客户端接入 / Client setup

**stdio** — 将客户端命令设为 `zhihu-mcp`。如客户端找不到命令，可使用安装后可执行文件的绝对路径。
Set the client command to `zhihu-mcp` or its installed absolute path. The optional `--test` runs **live** requests. For an offline smoke test, initialize and list tools only.

**Streamable HTTP** — 单独运行服务，再将客户端指向 `http://127.0.0.1:8000/mcp`。以下示例使用默认值。
Run the server separately and connect the client to that URL. The example shows the defaults.

```sh
zhihu-mcp-serve --host 127.0.0.1 --port 8000
```

- 仅允许回环地址 `127.0.0.1`、`::1`、`localhost`。命令行参数优先于 `ZHIHU_MCP_HOST` 和 `ZHIHU_MCP_PORT`。此端点没有用户认证，请勿对外转发。
  Only loopback hosts are accepted. CLI options override the host and port environment variables. Do not expose this unauthenticated endpoint to other users.
- HTTP 端点使用无状态 JSON 响应，不分配 MCP 会话 ID。所有客户端共享该进程的浏览器和登录状态，工具调用串行执行。
  Streamable HTTP uses stateless JSON responses without a session ID or a persistent event stream. Clients share the server's browser and sign-in state. Tool calls run one at a time.
- 若希望登录失效时由 `check_login_status` 临时打开窗口，启动 HTTP 命令时加 `--interactive-login`。手动登录或验证后再次调用该工具即可恢复无头。
  Add `--interactive-login` to opt into a visible window when an HTTP login check needs user action. Complete verification manually and check again to resume headless operation.

## 3. 可用 MCP 工具

stdio 提供下列全部 12 个工具及 `zhihu://config`、`zhihu://cookies` 两个资源。HTTP 只提供内容搜索与浏览的 5 个工具、`user_profile` 和 `check_login_status`。
Stdio exposes all 12 tools and both resources. HTTP exposes the five content tools below plus `user_profile` and `check_login_status`.

`get_question_detail` 仅在回答自身元数据可确认时提供字符串 `answer_id`。若证据缺失或冲突，省略该字段和相应链接。
Answer IDs are decimal strings. Missing or conflicting metadata leaves the ID and permalink absent.

评论仅接受知乎问题、回答和专栏文章的完整 HTTPS 链接，可带查询参数和片段。
Use HTTPS URLs on www.zhihu.com or zhihu.com for questions and answers, and zhuanlan.zhihu.com/p/ for articles. Only the default HTTPS port is accepted.

### 内容搜索与浏览

| 工具 | 说明 | 关键参数 |
|------|------|----------|
| `search_content` | 搜索知乎内容 | `keyword`（必需）, `sort`（relevance/newest/most_upvoted）, `content_type`（all/question/article/answer）, `count` |
| `get_question_detail` | 获取问题详情 + Top 回答列表 | `question_id`（必需） |
| `get_answer_detail` | 获取回答完整内容 | `question_id`（必需）, `answer_id`（必需） |
| `get_article_detail` | 获取专栏文章全文 | `article_id`（必需） |
| `get_comments` | 获取评论列表 | `url`（必需，内容页完整 URL）, `count` |

### 用户相关

| 工具 | 说明 | 关键参数 |
|------|------|----------|
| `user_profile` | 获取用户主页信息 | `token`（必需，URL 中的用户标识，如 `jiayaosu`） |
| `get_activities` | 实时抓取用户动态（会启动浏览器） | `user`（必需）, `count` |
| `get_new_since` | 查询本地数据库中的历史动态（不爬取） | `hours`, `user` |
| `get_db_stats` | 数据库统计信息 | 无 |

### 认证管理

| 工具 | 说明 | 关键参数 |
|------|------|----------|
| `check_login_status` | 检查登录状态，返回用户名 | 无 |
| `cookie_status` | Cookie 文件状态检查 | 无 |
| `delete_cookies` | 删除 Cookie 文件，重置登录 | 无 |

## 4. OpenClaw Skills

预置的高级技能，将多个 MCP 工具组合成完整的工作流：

| Skill | 说明 |
|-------|------|
| [research-on-zhihu](skills/research-on-zhihu/SKILL.md) | 知乎话题研究 — 搜索 + 阅读高赞回答 + 分析评论 → 输出研究报告 |
| [analyze-zhihu-question](skills/analyze-zhihu-question/SKILL.md) | 问题深度分析 — 获取问题详情 + 逐个阅读回答 → 输出观点分布 |
| [analyze-zhihu-answer](skills/analyze-zhihu-answer/SKILL.md) | 回答深度分析 — 回答全文 + 评论区讨论 → 输出可信度评估 |
| [track-zhihu-user](skills/track-zhihu-user/SKILL.md) | 用户追踪 — 资料 + 动态抓取 → 输出用户画像和活跃领域 |

### 使用示例

```
帮我研究一下知乎上关于"大模型Agent"的讨论
```

```
分析这个知乎问题：https://www.zhihu.com/question/19550225
```

```
看看知乎用户 jiayaosu 最近在做什么
```

```
帮我看看这个回答的评论区怎么说：https://www.zhihu.com/question/19550225/answer/1992353258262504861
```

## 5. 架构

```
┌─────────────┐     MCP/stdio      ┌──────────────┐    Playwright     ┌──────────────┐
│   AI Agent   │◄──────────────────►│  mcp_server  │◄────────────────►│   Chromium    │
│              │                    │              │   (headless)      │  + stealth    │
│ Claude Code  │                    │   12 tools   │                   └──────┬───────┘
│ Cursor       │                    └──────┬───────┘                          │
│ OpenClaw     │                           │                                  ▼
│ ...          │                    ┌──────┴───────┐                  ┌──────────────┐
└─────────────┘                    │   SQLite DB   │                  │  zhihu.com   │
                                   │  (活动历史)    │                  └──────────────┘
                                   └──────────────┘
```

**工作原理：**
1. AI Agent 通过 MCP stdio 或 Streamable HTTP 协议调用工具
2. `mcp_server.py` 接收请求，驱动 Playwright 无头浏览器
3. 浏览器注入 stealth 反检测脚本，访问知乎页面
4. 搜索功能使用知乎内部 API（`/api/v4/search_v3`），更稳定
5. 其他功能通过 DOM 提取页面数据
6. 用户动态自动存入 SQLite，支持历史查询

## 6. 项目结构

```
zhihu-mcp/
├── mcp_server.py            # MCP 服务器入口（12 个工具定义）
├── zhihu_mcp/               # 核心包
│   ├── http_server.py       # Streamable HTTP 入口
│   ├── question.js          # 问题页 DOM 提取
│   ├── scraper.py           # 知乎页面抓取（DOM 提取 + 内部 API）
│   ├── config.py            # 配置管理
│   ├── storage.py           # SQLite 数据层
│   ├── errors.py            # 自定义异常
│   ├── browser/
│   │   ├── manager.py       # 浏览器生命周期管理
│   │   └── stealth.py       # 反检测 JS 脚本注入
│   ├── cookies/
│   │   └── manager.py       # Cookie 加载与持久化
│   └── backend/
│       └── pinchtab.py      # Pinchtab HTTP 后端（备用）
├── skills/                  # OpenClaw 高级技能
│   ├── research-on-zhihu/
│   ├── analyze-zhihu-question/
│   ├── analyze-zhihu-answer/
│   └── track-zhihu-user/
├── tests/                   # 单元测试
├── config.example.json      # 配置文件模板
├── requirements.txt         # Python 依赖
└── pyproject.toml           # 项目元数据与打包配置
```

## 7. 常见问题

**Q: Cookie 过期了怎么办？**

重新从浏览器导出 Cookie，替换 `cookies.json`。关键 cookie `z_c0` 通常有效期约 6 个月。

**Q: 搜索结果为空？**

搜索功能使用知乎内部 API，需要有效的登录 Cookie。请先用 `check_login_status` 确认登录状态。

**Q: 浏览器启动失败？**

确保已运行 `playwright install chromium` 安装浏览器。macOS 上如果遇到沙箱问题，设置环境变量 `TMPDIR=/tmp`。

**Q: 和 zhihu_monitor 项目的关系？**

zhihu-mcp 是 zhihu_monitor 的升级版，增加了搜索、内容详情、评论、用户资料等功能，并以标准 MCP 协议提供服务。

## 技术栈

- **Python 3.10+**
- **[Playwright](https://playwright.dev/python/)** — 浏览器自动化 + stealth 反检测
- **[FastMCP (mcp)](https://github.com/modelcontextprotocol/python-sdk)** — MCP 协议服务器框架
- **SQLite** — 本地数据持久化

## 致谢

本项目基于 [ay/zhihu-mcp](https://github.com/ay/zhihu-mcp)，沿用 MIT 许可和原作者署名。

本项目的开发受到以下开源项目的启发：

- **[xiaohongshu-mcp](https://github.com/xpzouying/xiaohongshu-mcp)** by [@xpzouying](https://github.com/xpzouying) — 小红书 MCP 服务器。本项目的架构设计、MCP 工具组织方式和 OpenClaw Skills 格式均参考了该项目。
- **[zhihu_monitor](https://github.com/shural/zhihu_monitor)** by [@shural](https://github.com/shural) — 知乎用户动态监控工具。本项目的知乎 stealth 反检测策略、DOM 选择器和 Cookie 管理逻辑源自该项目。

感谢这两个项目的作者和贡献者们的优秀工作。

## License

[MIT](LICENSE)
