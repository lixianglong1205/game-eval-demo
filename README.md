## 运行

建议使用 `uv` 管理依赖与运行环境。

### 1) 安装依赖

```bash
uv sync
```

### 2) 启动服务

```bash
uv run uvicorn app.main:app --reload
```

浏览器访问 `http://127.0.0.1:8000/`。

## 环境变量

- `OPENAI_API_KEY`: 用于后续 LLM 评估（当前仅初始化结构）
## 游戏评测系统 Demo（game-eval-demo）

### 环境与依赖

本项目使用 `uv` 管理依赖与虚拟环境。

```bash
cd game-eval-demo
uv sync
```

### 配置

复制环境变量示例文件并填入 Key：

```bash
cp .env.example .env
```

### 启动（后续会补齐 FastAPI 入口）

```bash
uv run uvicorn app.main:app --reload
```
