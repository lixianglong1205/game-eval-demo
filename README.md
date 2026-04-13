# 移动端休闲游戏评测系统 Demo

基于 Google Play 数据 + LLM 智能评估，快速了解一款游戏"好不好玩"以及"对谁好玩"。

## 技术栈

- **后端**: Python + FastAPI + Jinja2 模板
- **前端**: TailwindCSS (CDN) + ECharts (图表)
- **数据采集**: `google-play-scraper`
- **评估引擎**: OpenAI / DeepSeek API
- **数据存储**: SQLite (缓存)
- **依赖管理**: uv

## 快速开始

### 1) 安装依赖

```bash
cd game-eval-demo
uv sync
```

### 2) 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY 或 DEEPSEEK_API_KEY
```

### 3) 启动服务

```bash
uv run uvicorn app.main:app --reload
```

浏览器访问 `http://127.0.0.1:8000/`。

## 功能页面

| 页面 | 路径 | 说明 |
|------|------|------|
| 首页 | `/` | 三种分析模式入口：单游戏分析、多游戏对比、关键词搜索 |
| 单游戏报告 | `/report?game_id=xxx` | Fun Score 仪表盘、五维雷达图、亮点/槽点、玩家画像卡片 |
| 对比报告 | `/compare?game_ids=a,b,c` | 评分排名柱状图、雷达图叠加对比、评分明细表、画像对比矩阵 |
| 对比报告(搜索) | `/compare?search=关键词&top_n=5` | 按关键词搜索 Top N 游戏并自动对比 |

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/analyze` | 单游戏分析（body: `{ "game_id": "com.xxx" }`） |
| `POST` | `/api/compare` | 多游戏对比（body: `{ "game_ids": ["a", "b"] }`） |
| `POST` | `/api/search-analyze` | 关键词搜索 + 分析（body: `{ "query": "...", "top_n": 5 }`） |
| `GET` | `/api/search?q=xxx&n=10` | 仅搜索，不评估 |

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

## 项目结构

```
game-eval-demo/
  pyproject.toml
  .env / .env.example
  app/
    main.py              # FastAPI 入口 + 页面路由
    config.py            # 配置管理
    models.py            # Pydantic 数据模型
    routers/game.py      # API 路由
    services/
      scraper.py         # Google Play 数据采集
      evaluator.py       # LLM 评估引擎
      report.py          # 报告生成
    db/
      database.py        # SQLite 连接
      cache.py           # 缓存逻辑
    templates/           # Jinja2 模板
      base.html          # 基础布局（导航栏 + TailwindCSS/ECharts CDN）
      index.html         # 首页（三模式 Tab 切换）
      report.html        # 单游戏报告页
      compare.html       # 对比报告页
    static/style.css     # 自定义样式
  tests/
    conftest.py          # 测试 fixtures（FastAPI TestClient）
    test_integration.py  # 端到端集成测试
```
