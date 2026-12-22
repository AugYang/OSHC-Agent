# OSHC 模拟服务运行与验收

## 部署

在项目根目录执行。首次安装依次执行 `cp -n .env.example .env` 和 `cp -n backend/.env.example backend/.env`，填写三个独立随机密钥和 DEMO_PASSWORD。保留已有数据库的连接参数。根目录 .env 放 DASHSCOPE_API_KEY，可选 DASHSCOPE_BASE_URL 和 OSHC_HTTP_TIMEOUT。没有模型密钥时可用空的根目录 .env 运行会员中心。环境文件由 Git 和镜像上下文排除。不要将带插值凭据的 compose config 完整输出放进工单。

```bash
docker compose --env-file .env --env-file backend/.env config --quiet
docker compose --env-file .env --env-file backend/.env up -d --build --wait
docker compose --env-file .env --env-file backend/.env ps
curl -fsSi http://127.0.0.1:8000/api/health/
curl -fsS http://127.0.0.1:8501/_stcore/health
```

WSL 只连接 Windows Docker Desktop 客户端时将 docker 换成 docker.exe。Compose 沿用 oshc-backend 项目及 mysql-data 卷。MySQL 通过带认证的 SELECT 1 检查后，Django 执行迁移，再启动两个 Gunicorn worker。Django 的数据库就绪检查通过后才启动 Streamlit。Agent 与 Streamlit 同进程，每个登录会话单独持有凭据。保持一个 Streamlit 实例，本地 Chroma 将索引存入 chroma-data 卷，首次创建 RAG 实例时执行同步。健康端点验证 Web 进程，模型与向量查询需另行验证。

本机默认端口为 3307、8000 和 8501，仅绑定 127.0.0.1。可通过 MYSQL_PORT、API_PORT、UI_PORT 调整。首次需要演示数据时手动运行以下幂等命令。

```bash
docker compose --env-file .env --env-file backend/.env exec django-backend python manage.py seed_demo_data
docker compose --env-file .env --env-file backend/.env logs --tail 50 django-backend streamlit
docker compose --env-file .env --env-file backend/.env stop
```

## pytest

Python 3.12，uv 同步锁文件。运行 pytest 时配置 backend/.env 和真实 MySQL。测试账号使用 MYSQL_TEST_USER、MYSQL_TEST_PASSWORD，需对独立的 test_<MYSQL_DATABASE> 库具有建库、迁移和删库权限。请预留专用空库名。测试默认会删除测试库。测试账号无需访问日常业务表。后端和前端运行服务不会收到这两个测试变量。

```bash
uv sync --locked --group backend
uv run --locked --group backend python -m pytest -q
uv run --locked --group backend python -m pytest backend/appointments/tests/test_http.py backend/appointments/tests/test_safety.py -q
uv run --locked --group backend python -m pytest tests -q
```

默认套件包含真实 HTTP 并发、MySQL 故障回滚、脚本模型工具链、Streamlit AppTest 和本地 Chroma。pytest 子测试单独展示，不重复计入顶层用例。另有可选的在线探针，会使用模型配额，仅发送五道模拟题与独立编写的简化工具定义，检查首个调用名。它不加载系统提示词、不执行工具，不读取医疗记录。

```bash
uv run --locked --group backend python -m pytest tests/live_routing.py -q
```

## 排障与观测

- HTTP 响应提供 X-Request-ID。传入有效 UUID 时服务端将其规范化为 32 位十六进制，其余情况生成新 ID。会话一次对话中的模型、工具和业务 HTTP 调用共享关联 ID。界面点击确认会生成新的 ID，和预约幂等键用途不同。
- Django 控制台每次请求记录 event=api、route、method、status、category、duration_ms、request_id。分类涵盖认证、权限、参数错误、资源缺失、服务不可用及冲突。预约 409 可按 appointment_conflict 筛选。路由记录解析后的名称，不含原始 URL、查询条件、请求体或认证头。
- Agent 沿用现有控制台与文件日志。按 event=tool 或 llm、name、duration_ms、request_id 检索；模型提供 usage_metadata 或 token_usage 时记录实际输入、输出、总 Token 数。缺失表示供应方未报告。工具耗时可能包含模型及下游 API 耗时，不宜直接求和。测试中的脚本用量仅验证字段映射。
