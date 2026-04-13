# 移动端休闲游戏评测系统 Demo

基于 Google Play 数据 + LLM 智能评估，快速了解一款游戏"好不好玩"以及"对谁好玩"。

## 项目说明

本项目是一个 **服务端渲染（Jinja2）的一体化 Demo**：后端负责数据采集、缓存、LLM 评估与报告生成；前端用 TailwindCSS + ECharts 展示单游戏报告与多游戏对比报告。为了降低上手成本，默认使用 SQLite 存储（缓存/用户/历史）。

## 技术栈

- **后端**: Python + FastAPI + Jinja2 模板
- **前端**: TailwindCSS (CDN) + ECharts (图表)
- **数据采集**: `google-play-scraper`
- **评估引擎**: OpenAI / DeepSeek API
- **数据存储**: SQLite (缓存 + 用户数据 + 查询历史)
- **认证**: Session + Cookie (`passlib[bcrypt]` + `itsdangerous`)
- **依赖管理**: uv

## 架构图

```mermaid
flowchart LR
    subgraph frontend [前端-Jinja2]
        UI1["搜索/输入页"]
        UI2["单游戏报告页"]
        UI3["多游戏对比页"]
    end

    subgraph backend [后端-FastAPI]
        API["API 路由层"]
        Scraper["数据采集服务"]
        Evaluator["LLM评估引擎"]
        DB["SQLite缓存/数据"]
    end

    subgraph external [外部服务]
        GP["Google Play"]
        LLM["LLM API(OpenAI/DeepSeek)"]
    end

    UI1 -->|"游戏名/类型"| API
    API --> Scraper
    Scraper -->|"抓取"| GP
    Scraper --> DB
    DB --> Evaluator
    Evaluator -->|"评估请求"| LLM
    Evaluator --> API
    API --> UI2 & UI3
```

## 快速开始

### 1) 安装依赖

```bash
cd game-eval-demo
uv sync
```

### 2) 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY 或 DEEPSEEK_API_KEY（二选一即可）
```

#### 环境变量说明

- **`OPENAI_API_KEY`**: OpenAI 的 API Key（可选）
- **`DEEPSEEK_API_KEY`**: DeepSeek 的 API Key（可选）

> 说明：项目会使用你已配置的 Key。若两者都配置，具体优先级以代码实现为准（建议只配置一个，避免歧义）。

### 3) 启动服务

```bash
uv run uvicorn app.main:app --reload
```

浏览器访问 `http://127.0.0.1:8000/`。

## 使用指南

### 1) 单游戏分析（模式 I）

- **入口**：首页选择“单游戏分析”
- **输入**：Google Play 的 `game_id`（包名），例如 `com.kiloo.subwaysurf`
- **输出**：Fun Score、五维雷达图、亮点/槽点、玩家画像等

也可以直接访问报告页（需登录）：

- **`/report?game_id=com.kiloo.subwaysurf`**

### 2) 多游戏对比（模式 II）

- **入口**：首页选择“多游戏对比”
- **输入**：多个 `game_id`（逗号分隔或逐个输入）
- **输出**：评分排名、维度对比、画像对比矩阵

直达链接（需登录）：

- **`/compare?game_ids=a,b,c`**

### 3) 关键词搜索 Top N 并对比（模式 III）

- **入口**：首页选择“关键词搜索对比”
- **输入**：关键词 + Top N
- **输出**：先搜索再对比报告

直达链接（需登录）：

- **`/compare?search=keyword&top_n=5`**

## 功能页面

> 除登录/注册页外，所有页面均需登录后访问。未登录时自动跳转到登录页。

| 页面 | 路径 | 需登录 | 说明 |
|------|------|:------:|------|
| 首页 | `/` | ✔ | 三种分析模式入口：单游戏分析、多游戏对比、关键词搜索 |
| 单游戏报告 | `/report?game_id=xxx` | ✔ | Fun Score 仪表盘、五维雷达图、亮点/槽点、玩家画像卡片 |
| 对比报告 | `/compare?game_ids=a,b,c` | ✔ | 评分排名柱状图、雷达图叠加对比、评分明细表、画像对比矩阵 |
| 对比报告(搜索) | `/compare?search=关键词&top_n=5` | ✔ | 按关键词搜索 Top N 游戏并自动对比 |
| 登录 | `/auth/login` | ✘ | 用户登录页面 |
| 注册 | `/auth/register` | ✘ | 用户注册页面 |

## API 端点

> 所有 API 端点均需登录（通过 session cookie 认证）。未登录时返回 HTTP 401。

### 游戏分析（需登录）

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/analyze` | 单游戏分析（body: `{ "game_id": "com.xxx" }`） |
| `POST` | `/api/compare` | 多游戏对比（body: `{ "game_ids": ["a", "b"] }`） |
| `POST` | `/api/search-analyze` | 关键词搜索 + 分析（body: `{ "query": "...", "top_n": 5 }`） |
| `GET` | `/api/search?q=xxx&n=10` | 仅搜索，不评估 |

### 用户认证

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/auth/login` | 登录页面 |
| `POST` | `/auth/login` | 登录（创建 session，设置 cookie） |
| `GET` | `/auth/register` | 注册页面 |
| `POST` | `/auth/register` | 注册新用户 |
| `POST` | `/auth/logout` | 注销（删除 session） |

### 查询历史管理（需登录）

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/history` | 获取当前用户的所有查询历史（含文件夹结构） |
| `POST` | `/api/history` | 保存一条查询历史 |
| `PATCH` | `/api/history/{id}` | 修改历史项（重命名 / 移动文件夹 / 置顶） |
| `DELETE` | `/api/history/{id}` | 删除历史项 |
| `POST` | `/api/folders` | 新建文件夹 |
| `PATCH` | `/api/folders/{id}` | 重命名 / 置顶文件夹 |
| `DELETE` | `/api/folders/{id}` | 删除文件夹（历史项移至根级） |

## 集成测试

使用 Subway Surfers、Candy Crush Saga、Temple Run 2 三款已知游戏进行端到端流程验证。

### 安装测试依赖

```bash
uv sync --extra test
```

### 运行测试

```bash
uv run pytest tests/test_integration.py -m integration -v -s
```

测试覆盖：
- **单游戏分析**：分别分析 3 款游戏，验证报告结构完整性（详情、评论、FunScore 五维打分、玩家画像）
- **多游戏对比**：2 款和 3 款游戏的对比报告，验证排名、维度对比、画像对比数据
- **报告质量**：验证知名游戏评分在合理区间（≥40）、fun_score 与加权分数偏差在 ±25 以内
- **异常处理**：无效游戏 ID 应返回错误状态码

> 注意：集成测试调用真实的 Google Play 抓取和 LLM API，首次运行耗时约 3-5 分钟，后续运行因缓存会更快。

## 用户认证与查询历史

### 认证机制

采用 Session + Cookie 方案（适合服务端渲染架构）：

- 密码使用 `bcrypt` 哈希存储
- Session token 通过 `itsdangerous.URLSafeTimedSerializer` 签名（salt: `game-eval-demo-session`），存储在 SQLite `sessions` 表
- 浏览器通过 signed cookie（`session_token`）关联 session，cookie 有效期与 session 一致（默认 7 天）
- 签名/验签使用统一的序列化器和 salt，验签时通过 `max_age` 自动拒绝过期 token

### 访问控制

- **页面路由**（`/`、`/report`、`/compare`）：未登录时 303 重定向至 `/auth/login`
- **API 路由**（`/api/*`）：未登录时返回 HTTP 401
- **公开路径**：`/auth/login`、`/auth/register`、`/static/*` 无需登录

### 查询历史管理

登录用户可通过侧边栏管理查询历史：

- **自动保存**：每次游戏分析完成后自动记录到查询历史
- **文件夹分组**：支持创建文件夹对历史记录分类整理
- **置顶**：重要的查询项或文件夹可置顶显示
- **右键菜单**：支持重命名、删除、移动到文件夹等操作
- **快速回看**：点击历史项可直接加载对应的分析报告

### 数据库表

| 表名 | 用途 |
|------|------|
| `users` | 用户信息（用户名、邮箱、密码哈希） |
| `sessions` | 登录会话管理 |
| `folders` | 查询历史的分组文件夹 |
| `query_history` | 查询记录（类型、参数、结果快照） |

## 项目结构

```
game-eval-demo/
  pyproject.toml
  .env / .env.example
  app/
    main.py              # FastAPI 入口 + 页面路由
    config.py            # 配置管理
    models.py            # Pydantic 数据模型
    auth.py              # Session 管理、密码哈希、用户认证依赖注入
    routers/
      game.py            # 游戏分析 API 路由
      auth.py            # 注册 / 登录 / 登出路由
      history.py         # 查询历史 + 文件夹 CRUD API
    services/
      scraper.py         # Google Play 数据采集
      evaluator.py       # LLM 评估引擎
      report.py          # 报告生成
    db/
      database.py        # SQLite 连接 + 表结构
      cache.py           # 缓存逻辑
    templates/           # Jinja2 模板
      base.html          # 基础布局（导航栏 + 侧边栏 + TailwindCSS/ECharts CDN）
      index.html         # 首页（三模式 Tab 切换）
      report.html        # 单游戏报告页
      compare.html       # 对比报告页
      login.html         # 登录页
      register.html      # 注册页
    static/style.css     # 自定义样式（含侧边栏、右键菜单）
  tests/
    conftest.py          # 测试 fixtures（FastAPI TestClient）
    test_integration.py  # 端到端集成测试
```

## 常见问题（FAQ）

### 1) 没有配置任何 API Key 会怎样？

LLM 评估步骤无法执行，分析接口会报错或返回失败（取决于当前实现）。请至少配置 `OPENAI_API_KEY` 或 `DEEPSEEK_API_KEY` 之一。

### 2) 为什么需要登录？

该 Demo 采用服务端渲染 + Session Cookie，登录主要用于：保存查询历史、侧边栏管理、避免公共环境的混用数据。
