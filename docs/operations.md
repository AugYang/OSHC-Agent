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
```

完成初始化后打开[本地网页](http://127.0.0.1:8501)，点击「模拟登录」，使用 `demo_patient_001` 和首次设置的 `DEMO_PASSWORD`。密码至少 16 位。重复初始化不会重置已有密码。

根目录 `.env` 中的 `DASHSCOPE_API_KEY` 用于对话，账号需可访问[所选模型](../config/rag.yml)。地图查询使用 `GEOAPIFY_API_KEY`，诊所详情检索使用 `TAVILY_API_KEY`。这些服务可能产生费用。

停止服务可执行 `docker compose --env-file .env --env-file backend/.env stop`。

## 自动化测试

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

## 模拟知识库和多轮预约

知识库位于 data/oshc，按 Markdown 二级标题“第 N 节”切分。essential.md 同时使用 Standard 和 Essential 名称，数据库标识仍为 essential。plus.md 对应 Plus。guide.md、appointment.md、billing.md、faq.md 是共享的理赔、预约、直接结算与常见问题指南。每段记录 plan、source、title、section、section_id、simulated。服务启动时同步索引，按计划和内容去重，先添加变化的片段再移除旧 ID。索引锁仅在同一进程有效。

[检索配置](../config/chroma.yml) 默认使用 `local_lexical`，结合本地词法向量和 TF-IDF 投影。可选 `dashscope` 或 `ollama`。使用 Ollama 时先运行 `ollama pull qwen3-embedding:0.6b` 并保持服务运行。可用 `OLLAMA_BASE_URL` 修改本机地址，容器使用 `OLLAMA_DOCKER_URL`。修改配置后请重新构建镜像。

k 为最终返回上限，candidate_k 为每路候选深度，rrf_constant 为倒数排名融合常数。检索先规范化英中术语，从 Chroma 取当前计划及共享资料。BM25 采用中文双字词和英文缩写。RRF 还纳入本计划条款的词法排名。只返回有词法证据的章节，缺少证据时提示人工核实。没有额外重排模型或在线改写请求。

每个登录会话独立保存预约上下文，发送给模型的位置状态仅表示是否已授权。切换查询条件会清除旧候选，新的时间范围按悉尼日期解析。重新查询结果由应用直接展示。历史摘要与工具内容按不可信资料处理，已知注入指令会被拦截。敏感写入仍要求独立的界面确认。紧急情况与诊断请求有中英文提示，关键词检测不能覆盖所有表达。

## 本地分进程启动

此方式仅需先启动 MySQL，避免与完整 Compose 的 8000 和 8501 端口冲突。

使用 Python 3.12 和 uv。MySQL、后端环境文件和测试用户见 [后端说明](../backend/README.md)。项目根目录 .env 可设置以下参数，Django 的密码只放在 backend/.env。

```dotenv
OSHC_API_URL=http://127.0.0.1:8000/api/v1
OSHC_HTTP_TIMEOUT=10
```

在根目录执行以下命令。两个服务使用不同终端，均带 backend 依赖组以共用虚拟环境。

```bash
uv run --group backend python backend/manage.py migrate
uv run --group backend python backend/manage.py seed_demo_data
uv run --group backend python backend/manage.py runserver
```

```bash
uv run --env-file .env --group backend streamlit run app.py
```

## GP 预约跟进 Skill 和本地 MCP Server

Streamlit 客服在 GP 约满、时段被约走或需要换医生时，可调用 `load_gp_booking_followup` 读取项目中的 `.agents/skills/gp-booking-followup/SKILL.md`。客户端负责从会话传入条件和累计排除名单，目录工具返回公开资料及预约入口。

MCP 客户端可以通过 stdio 启动相同的 GP 目录查询。WSL 中的客户端可使用以下启动配置（路径随项目位置调整）：

```json
{
  "command": "uv",
  "args": ["--directory", "/path/to/OSHC-Agent", "run", "--locked", "python", "-m", "agent.gp_mcp_server"]
}
```

调用 `tools/list` 可发现 `find_oshc_gp_appointments`；使用 `prompts/get` 读取 `gp-booking-followup`。例如以 `{"location":"2017","consultation_language":"Mandarin"}` 查询，再把不想重复推荐的医生传入 `excluded_doctors`。MCP 目录服务可独立于 Streamlit、聊天模型和会员数据库运行。
