# OSHC Agent · 留学生保险与预约助手

A bilingual assistant for international students in Australia. It retrieves policy clauses with citations, searches public GP directories and lets a demo patient review a booking before confirming it. Django rechecks availability in a MySQL transaction when two patients select the same slot.

**Independent prototype with simulated policies, claims and bookings.** No connection to Bupa production systems. Use demo data only.

[Quick start](#quick-start) · [架构](#当前架构与技术栈) · [测试](#测试与验证)

澳洲留学生在就医前常遇到三个相连的问题。“我的计划有哪些保障？附近哪位 GP 有空？我提交的理赔到哪一步了？”本项目将条款检索、个人业务查询和需确认的操作放在同一双语界面，验证 Agent 能否在不同数据来源和权限边界之间协作。

项目受悉尼大学与 Bupa 校企合作研究启发，由个人独立开发。所有保单、保障规则、预约和理赔均为模拟内容。未接入 Bupa 或真实医疗机构的生产系统，不提供医疗诊断。请勿输入真实患者资料。

[运行与排障](docs/operations.md) · [后端说明](backend/README.md)

首页可直接以访客身份提问，发送后会进入对话页并显示查询进度。也可点击右上角的「模拟登录」进入个人中心。登录后可在侧栏「附近查询 · 位置授权」中选择悉尼地点或授权定位。

![OSHC Assistant 访客首页，提供保险、全科医生和理赔快捷提问](docs/oshc-home.png)

## 体验流程

1. 按[快速启动与模拟数据](#快速启动与模拟数据)运行服务并初始化演示账户。
2. 配置对话密钥后，在访客首页选择「Plus 计划看 GP 怎么报销？」，查看回答和引用的模拟条款。
3. 使用模拟账号登录，在侧栏选择悉尼地点，询问「帮我找明天下午有空的 GP」。有可选时段时，点击时段查看预约预览，确认前不会提交预约。
4. 在会员中心查看模拟保单、预约和理赔。浏览这些记录无需对话密钥。

## 当前架构与技术栈

Python 3.12、uv、Streamlit、LangChain ReAct、Qwen、Chroma、Django REST Framework、JWT、MySQL InnoDB、Docker Compose、pytest 和 pytest-django。Agent 与 Streamlit 同进程，Django 作为独立服务运行。

```mermaid
flowchart TD
    U[模拟患者] --> UI[Streamlit]
    UI --> A[LangChain ReAct]
    A <--> L[Qwen 对话模型]
    A --> T[业务 Tools]
    T -->|写操作预览| G[会话确认对象]
    UI -->|用户点击确认| G
    G -->|一次性重调绑定工具| T
    T -->|预约查询或已确认提交| P[MockBookingProvider]
    P --> H[MedicalAPI HTTP Client]
    T -->|保单与理赔| H
    UI -->|个人中心| H
    H --> D[Django REST API + JWT]
    D --> S[Services 与查询逻辑]
    S --> O[Django ORM]
    O --> M[(MySQL)]
    A --> K[search_insurance_knowledge]
    K --> Q[查询规范化与计划过滤]
    Q --> C[(Chroma)]
    C -->|计划与共享文档| B[BM25 与本地语义投影]
    C -->|相似度检索| V[向量候选]
    B --> F[RRF 排名融合]
    V --> F
    F -->|章节证据经 ToolMessage 回传| A
    A -->|回答与引用| UI
```

[Agent 入口](agent/react_agent.py) 将工具结果送回模型。卡片和写入回执由应用从结构化结果渲染。个人中心直接调用 HTTP 客户端。知识链路中，[Chroma 提供检索候选](rag/rag_service.py)，RRF 在召回之后融合排名。默认使用本地向量，可另配 DashScope Embedding。

## 数据库 ER 图

```mermaid
erDiagram
    AuthUser ||--o| User : extends
    AuthUser ||--o{ Receipt : commands
    AuthUser o|--o{ ClaimEvent : reviews
    User ||--o| DoctorProfile : practices
    Clinic ||--o{ DoctorProfile : employs
    Clinic ||--o{ Room : has
    Room ||--o{ Schedule : hosts
    DoctorProfile ||--o{ Schedule : offers
    Schedule ||--o{ Appointment : history
    User ||--o{ Appointment : books
    Clinic ||--o{ ClinicInsurance : participates
    InsurancePlan ||--o{ ClinicInsurance : partners
    InsurancePlan ||--o{ Benefit : defines
    InsurancePlan ||--o{ Policy : covers
    User ||--o{ Policy : holds
    Policy ||--o{ Claim : receives
    Claim ||--o{ ClaimEvent : tracks
```

User 通过多表继承扩展 Django 认证账号。排班可对应多条取消历史，同一时刻最多保留一条占用记录。预约通过排班追溯医生与诊所。Receipt 按操作人和幂等键保存响应。理赔关联保单，无需绑定本地预约。

## 项目目录

```text
app.py · ui/                      Streamlit 登录、聊天、预约与个人中心
agent/
  react_agent.py · booking_context.py   工具循环与多轮状态
  tools/medical.py                业务和知识工具
  clients/                        HTTP、预约适配器、确认机制
  telemetry.py                    调用追踪
rag/ · data/oshc/                 索引、混合检索与模拟文档
model/ · config/ · prompts/       模型工厂、配置与提示词
backend/
  core/ · common/                 设置、路由、异常、日志和初始化命令
  accounts/ · clinics/ · doctors/ 身份、诊所和医生
  schedules/ · appointments/      排班与预约事务
  insurance/ · claims/            保障、保单、理赔与审核
tests/ · backend/*/tests/         单元、HTTP、界面和数据库测试
Dockerfile · compose.yaml         镜像与服务编排
docs/                             运行说明与界面截图
```

## Quick start

Install Docker Desktop or Docker Engine with Compose. Copy the two example files below. In `backend/.env`, set separate random values for `DJANGO_SECRET_KEY`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` and `DEMO_PASSWORD` (at least 16 characters). Run the Compose and seed commands, open [the app](http://localhost:8501) and sign in as `demo_patient_001` with your demo password.

The member portal works without API keys. Chat requires `DASHSCOPE_API_KEY` and access to the model in [config/rag.yml](config/rag.yml). Local retrieval works without Ollama. Optional Geoapify and Tavily lookups use provider quotas.

## 快速启动与模拟数据

从项目根目录运行。首次创建配置文件，已有配置请保留。默认使用本地词法向量，首次启动无需安装 Ollama。

```bash
cp -n backend/.env.example backend/.env
cp -n .env.example .env
```

在 backend/.env 填写独立随机的 DJANGO_SECRET_KEY、MYSQL_PASSWORD、MYSQL_ROOT_PASSWORD 和至少 16 字符的 DEMO_PASSWORD。根目录 .env 填写 DASHSCOPE_API_KEY 启用在线聊天，可选 DASHSCOPE_BASE_URL 和 OSHC_HTTP_TIMEOUT。没有模型密钥时仍可使用个人中心。请勿提交环境文件。

```bash
docker compose --env-file .env --env-file backend/.env up -d --build --wait
docker compose --env-file .env --env-file backend/.env exec django-backend python manage.py seed_demo_data
curl -fsS http://127.0.0.1:8000/api/health/
curl -fsS http://127.0.0.1:8501/_stcore/health
```

打开 [Streamlit](http://127.0.0.1:8501)，使用 **demo_patient_001** 与初始化时的 DEMO_PASSWORD。初始化脚本仅为编号 001 的患者设置可用登录密码，重复运行不会重置已有密码。初始化命令按固定种子生成 20 家诊所、100 位医生、50 位患者、两种计划和未来 30 天范围内的排班，含模拟保单、预约与理赔。可重复运行，不默认清库。Compose 自动迁移，MySQL 和 Chroma 分别挂载持久卷。WSL 使用 Windows 客户端时替换为 docker.exe。

## 当前 API 清单

下表路径统一加 `/api/v1/`，另有 `GET /api/health/`。可查看 [Swagger](http://127.0.0.1:8000/api/v1/docs/) 与 [OpenAPI](http://127.0.0.1:8000/api/v1/schema/)。花括号表示资源主键。

| 方法 | 相对路径 | 用途 |
|---|---|---|
| GET | health/、schema/、docs/ | 健康与接口文档 |
| POST | auth/token/、auth/token/refresh/ | 登录与刷新 |
| GET | me/ | 当前账号 |
| GET | clinics/、clinics/nearby/ | 诊所与距离筛选 |
| GET | doctors/、doctors/{id}/、schedules/available/ | 医生与可约排班 |
| GET | appointments/、appointments/{id}/ | 可见预约与详情 |
| POST | appointments/ | 创建模拟预约 |
| POST | appointments/{id}/cancel/、appointments/{id}/reschedule/ | 取消与改期 |
| POST | appointments/{id}/accept/、appointments/{id}/complete/ | 接受与完成 |
| GET | policies/、policies/{id}/ | 保单列表与详情 |
| GET | policies/{id}/coverage/、policies/{id}/eligibility/ | 保障额度与资格 |
| GET | claims/、claims/{id}/、claims/{id}/status/ | 理赔与进度 |
| POST | claims/、claims/{id}/review/ | 申请与管理员模拟审核 |

## 并发控制、权限与安全

- [权限类](backend/appointments/permissions.py) 根据 request.user 控制角色和对象范围。患者管理本人的预约，医生仅能查看及接受、取消、完成自己的相关预约。预约管理权限还要求 admin 角色及 staff 或 superuser 标志。个人保单和理赔由后端限定归属。
- [确认机制](agent/clients/confirmation.py) 把动作、参数、会话、一次性键和五分钟期限绑定。聊天文本无法直接批准。已认证 API 客户端仍须受信任，confirm 字段不能独立证明有人点击。
- [预约服务](backend/appointments/services.py) 在 atomic 内锁操作账号、相关预约和患者，按主键顺序锁排班，复核悉尼时间、服务状态和占用情况。改期同时释放旧时段、占用新时段并回到 pending。取消释放，完成保留占用。数据库以排班和生成列 occupied 的唯一约束兜底。
- 预约写入需要 Idempotency-Key。同账号同键同参数重放原回执，参数不同返回 409。理赔通过保单和发票号约束防重。模型无审批权限。未确认 Direct Billing 时提示可能需要先付款，保障资格另查保单。
- 日志按 Request ID 关联 API、工具和模型耗时，模型返回用量时记录 Token 数。避免记录原始请求体和认证头。服务端密钥不进入模型工具参数。

## 测试与验证

本次发布验证通过 64 项测试和 36 个子测试。另在断网容器中验证了 Agent 初始化和本地保单检索。

默认测试使用 Python 3.12、pytest-django 和独立 MySQL 8.4 测试库。对话工具链采用脚本模型，在线服务另行验证。

使用隔离的真实 MySQL 测试库。先按[运行说明](docs/operations.md)配置 MYSQL_TEST_USER 与 MYSQL_TEST_PASSWORD，账号仅需独立测试库的建库、迁移和删除权限。pytest 会删除测试库。

```bash
uv sync --locked --group backend
uv run --locked --group backend python -m pytest -q --tb=short
```

### 主要测试场景

| 步骤 | 验收证据 |
|---|---|
| 1 患者登录 | AppTest 输入模拟账号并登录，另测错误凭据返回 401 |
| 2 查询保险规则 | Plus GP 理赔材料问题经知识工具返回引用，另测 10 道固定题首条来源和章节均正确 |
| 3 查询个人保单 | get_my_policy 取得本人保单，My Policy 显示 DEMO-P0001 |
| 4 搜附近 OSHC GP | 无授权时要求补位置，授权后按有效计划与 GP 筛选 |
| 5 查可用排班 | 测试日期下午返回至少两个候选，校验日期与起始时间 |
| 6 确认预约 | 预览含费用，提交前记录数不变，跨会话、已被替换的旧键和重复确认被拒绝 |
| 7 创建预约 | 确认后界面编号与数据库主键一致 |
| 8 核对 MySQL | ORM 回读患者、排班外键及不可用标记 |
| 9 防止重复占用 | 两患者并发只有一条有效预约，同键并发得到相同回执，注入插入失败后排班与回执回滚 |
| 10 改期 | 新旧排班占用标记互换，目标冲突时原占用保留 |
| 11 取消 | 状态改为 cancelled，释放时段后可再次预约 |
| 12 模拟理赔 | 工具确认后写入，按返回编号查得 submitted，界面另测已有理赔查询 |

可复核 [Agent 与界面测试](backend/appointments/tests/test_agent.py)、[并发 HTTP 测试](backend/appointments/tests/test_http.py)、[故障回滚](backend/appointments/tests/test_safety.py) 和 [混合检索](tests/test_hybrid.py)。

### 已知限制

- Qwen 在线对话和可选 DashScope Embedding 已有接入代码。本次未使用在线模型自主完成全流程，未验证实时答案质量或远程向量效果。可选 tests/live_routing.py 只检查简化工具选择，不计入上述结果。
- AppTest 未覆盖浏览器视觉效果。真实网络中断、长期压力、生产安全和合规性未验收。检索题参与了开发，不能外推线上准确率。
- 附近 GP 组合工具只展开前几家诊所和部分医生，依赖明确位置和单一有效计划。没有空位时需换时间。会话确认状态保存在内存，单实例使用本地 Chroma。访客 SQLite 示例与登录后的 MySQL 记录相互独立。

### 仅设计或预留

[RealBookingProvider](agent/clients/booking.py) 仍是抽象接口。未来先获得合作授权、测试环境和数据处理许可，再在后端代理第三方认证，将 query 与 commit 映射到经核准的接口，统一时区、外部编号、错误及幂等语义。需要补充沙箱契约测试、超时对账和审计，再考虑启用。现有外链和 DEMO 回执均不会在真实机构创建预约。

## 悉尼 GP 搜索

登录患者账号后可直接输入“Chatswood 附近会说中文的 GP”“2067”“明天下午悉尼大学附近 5 公里的 GP”，也可从侧栏选择地点。优先匹配[本地地点表](agent/sydney.py)。Broadway、Waterloo 和 Mascot 可直接切换。未收录的悉尼英文城区可输入「Zetland 附近的 GP」或「GP near Wolli Creek」。配置根目录 `GEOAPIFY_API_KEY` 后，应用会向 Geoapify 发送提取的地名，使用近似中心点查询模拟排班。坐标只做悉尼演示窗口校验，未使用行政边界。

访客查 Broadway 时直接使用本地目录的两家诊所。其他动态城区按中心点在 7 公里内通过 [Geoapify Places](https://apidocs.geoapify.com/docs/places/) 查询全科诊所，最多列出最近六家。服务无结果时尝试 OpenStreetMap 和有邮编时的 Healthdirect。地图结果仅供筛选，请向诊所核实结算和空位。

### 诊所详情和资料来源

在根目录 `.env` 配置可选的 `TAVILY_API_KEY` 并重启服务。访客可试问「Chatswood 2067 附近有哪些会说普通话的 GP？请列出资料来源和 Bupa OSHC 结算说明」。对地图或 Healthdirect 返回的候选，应用并行检索最多 6 家诊所，每家执行一次基础检索，最多保留 3 个匹配页面。检索使用公开诊所名、城区或邮编、固定的语言和诊疗方向标签，不发送聊天原文或患者记录。使用 Tavily 会消耗搜索额度。

回复下方的「诊所资料来源」按分店展示对应网页。找到网页不代表确认了语言、收费或空位。无密钥或检索失败时仍可查看原始目录。已收录的本地诊所和登录后的模拟排班保持原有流程。

点击“使用我的位置”并允许浏览器定位，看到 GPS 后输入“帮我找附近的 GP”。请用 localhost 或 HTTPS，嵌入式浏览器拒绝定位时可改用独立浏览器。定位结果仅作为当前会话搜索中心，手动切换地点会覆盖原位置，侧栏可清除。聊天中的“附近”沿用界面显示的中心。默认 10 公里，未指定日期和历史日期时依次查悉尼当天起 7 天内首个有匹配空位的日期。语言和日期偏好随会话保留，可输入“不限语言”清除语言筛选。

明确地点的查询直接调用只读 find_gp_options 工具。后台遇到 401 时会尝试使用会话刷新令牌续期一次，失败请重新登录。浏览器定位仅在点击后申请，不要在演示系统输入私人住宅门牌或医疗隐私。

## 示例对话与本地开发

登录后先问“Plus 计划的 GP 理赔需要哪些材料？”，查看来源和章节。再问“我的保单何时到期？”，以个人接口为准。继续按以下步骤体验预约。

1. 点击右上角「模拟登录」，输入 demo_patient_001，使用初始化时设置的 DEMO_PASSWORD。令牌过期时退出并重新登录。登录前保留离线客服示例。
2. 在侧栏填写经纬度并授权本次会话查询。悉尼模拟示例为 -33.870 和 151.207。可随时清除。
3. 询问“我明天下午有空，帮我找附近支持 OSHC 的 GP”。find_gp_options 按 Australia/Sydney 解析今天或明天，查询有效保单、合作诊所、医生、结算和可用时段。遇到周末或无排班时可换工作日。多个有效计划时可指定计划并使用单项查询工具。
4. 选择具体排班，核对模拟诊所、医生、时间与操作参数，点击界面确认或放弃。预约编号以 Django 回执为准。取消、改期和模拟理赔同样需要按钮确认。聊天中的文字不会执行提交。新一轮对话、切换位置或退出会撤销当前待确认操作，确认有效期五分钟。
5. MockBookingProvider 只访问本地 Django 模拟系统。RealBookingProvider 保持抽象，公开诊所外链不产生本地或外部真实预约。Chroma 用于一般保险知识，登录业务记录仅从会话绑定的 Django 接口查询。

只读请求遇到传输故障或临时服务错误最多尝试三次。预约提交使用相同 Idempotency-Key 最多尝试两次，理赔提交只尝试一次。结果 unknown 时应先查询记录。工具状态还包括 success、insufficient_data、confirmation_required、conflict、failure。

## Streamlit 患者演示平台

首页提供模拟患者登录及访客问答。选择 Assistant 可切换中文、英文或自动模式。查询期间显示当前任务，回复后可点击「查看执行过程」逐步查看结果。找到候选诊所或预约链接时，仍需另行核实时段。回答下方可展开条款来源与章节。历史消息随当前 Streamlit 会话保留，退出后清除。不要输入真实个人资料。

使用侧栏位置授权查询附近医生。模拟医生卡片展示 Django 返回的医生、诊所、专业、距离、咨询费、结算提示与悉尼时段。没有姓名的模拟账号使用其编号生成 Dr. Demo 显示名。未授权位置时距离显示未知。选时段后点“预约”进入核对页，点击“确认创建预约”后才向 Django 提交。卡片只保留最近查询的可操作结果。

- My Policy 提供保单有效期、分项额度和等待期。
- My Appointments 提供详情、同医生改期及取消。先核对原、新排班，再确认提交。
- My Claims 可按完整理赔编号查询进度、审核时间和金额。

三个会员页面独立于在线对话模型，通过登录会话读取 Django API。模拟预约回执只表示本地演示系统中的状态。

## 回复语言

- **中文 / English**：固定回复语言，和提问语言无关。可以点击聊天界面控件，也可以发送「请切换成英文模式」或 “Please respond in Chinese.”
- **Auto**（默认）：根据当前输入选择中英文。单独发送理赔编号时沿用最近一条有语言信息的用户消息。发送「恢复自动语言模式」可返回此模式。

语言设置仅在当前会话内生效。切换后可继续之前的理赔对话。英文咨询会使用中文检索词查找资料，引用保留原始中文文档名和章节。

## 模拟知识库和多轮预约

知识库位于 data/oshc，按 Markdown 二级标题“第 N 节”切分。essential.md 同时使用 Standard 和 Essential 名称，数据库标识仍为 essential。plus.md 对应 Plus。guide.md、appointment.md、billing.md、faq.md 是共享的理赔、预约、直接结算与常见问题指南。每段记录 plan、source、title、section、section_id、simulated。服务启动时同步索引，按计划和内容去重，先添加变化的片段再移除旧 ID。索引锁仅在同一进程有效。

[检索配置](config/chroma.yml) 默认使用 `local_lexical`，结合本地词法向量和 TF-IDF 投影。可选 `dashscope` 或 `ollama`。使用 Ollama 时先运行 `ollama pull qwen3-embedding:0.6b` 并保持服务运行。可用 `OLLAMA_BASE_URL` 修改本机地址，容器使用 `OLLAMA_DOCKER_URL`。修改配置后请重新构建镜像。

k 为最终返回上限，candidate_k 为每路候选深度，rrf_constant 为倒数排名融合常数。检索先规范化英中术语，从 Chroma 取当前计划及共享资料。BM25 采用中文双字词和英文缩写。RRF 还纳入本计划条款的词法排名。只返回有词法证据的章节，缺少证据时提示人工核实。没有额外重排模型或在线改写请求。

每个登录会话独立保存预约上下文，发送给模型的位置状态仅表示是否已授权。切换查询条件会清除旧候选，新的时间范围按悉尼日期解析。重新查询结果由应用直接展示。历史摘要与工具内容按不可信资料处理，已知注入指令会被拦截。敏感写入仍要求独立的界面确认。紧急情况与诊断请求有中英文提示，关键词检测不能覆盖所有表达。

## 本地分进程启动

此方式仅需先启动 MySQL，避免与完整 Compose 的 8000 和 8501 端口冲突。

使用 Python 3.12 和 uv。MySQL、后端环境文件和测试用户见 [后端说明](backend/README.md)。项目根目录 .env 可设置以下参数，Django 的密码只放在 backend/.env。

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

## 访客与独立目录示例

以下流程仅用于旧版访客演示，回答为预期示例。登录后请使用 My Claims 中的实际模拟编号。

1. 输入「我昨天看了 GP，接下来怎么申请理赔？」。客服先确认计划。
2. 回复「远航计划」。客服应列出发票、付款凭证和就诊摘要，并引用《南湾 OSHC 远航计划模拟保单》第 2 节。也可另开会话选择启航计划，对比材料要求。
3. 输入「我已经提交了，帮我查一下进度。」。客服会询问理赔编号。
4. 回复「CLM-1001」。客服应显示「待补充材料」，提示在原理赔记录上传付款凭证。

演示会话固定使用会员 `DEMO-001`。SQLite 在会话初始化时从 `data/oshc/claims.sql` 载入模拟记录。
`CLM-1002` 为「处理中」。`CLM-9999` 未知。属于另一模拟会员的 `CLM-2001` 会与未知编号得到相同的提示。

## GP 预约跟进 Skill 和本地 MCP Server

Streamlit 客服在 GP 约满、时段被约走或需要换医生时，可调用 `load_gp_booking_followup` 读取项目中的 `.agents/skills/gp-booking-followup/SKILL.md`。客户端负责从会话传入条件和累计排除名单，目录工具返回公开资料及预约入口。

MCP 客户端可以通过 stdio 启动相同的 GP 目录查询。WSL 中的客户端可使用以下启动配置（路径随项目位置调整）：

```json
{
  "command": "uv",
  "args": ["--directory", "/path/to/Agent", "run", "--locked", "python", "-m", "agent.gp_mcp_server"]
}
```

调用 `tools/list` 可发现 `find_oshc_gp_appointments`；使用 `prompts/get` 读取 `gp-booking-followup`。例如以 `{"location":"2017","consultation_language":"Mandarin"}` 查询，再把不想重复推荐的医生传入 `excluded_doctors`。MCP 目录服务可独立于 Streamlit、聊天模型和会员数据库运行。

## Windows 桌面启动

本机双击桌面上的 **OSHC Agent**。程序位于 `%LOCALAPPDATA%\OSHC-Agent\OSHC Agent.exe`，用 WebView2 显示本地 Streamlit 界面。启动器检查 Docker Desktop，通过现有 Compose 配置启动服务，检查 8000 和 8501 端口后打开窗口。关闭窗口后容器继续运行。运行期间不要移动 WSL 项目或删除环境文件。

源代码在 desktop/，适配当前 Windows x64、按用户安装的 Docker Desktop、WSL 和默认端口。重新编译前关闭助手。在 Windows PowerShell 的项目根目录运行 `.\desktop\build.ps1`。若 WSL 网络路径受脚本签名限制，将两个源码文件复制到本地目录，在该目录运行脚本并通过 -ProjectRoot 指定原项目的完整 Windows 路径。安装脚本在本机编译、检查登录页面并创建快捷方式。应用依赖同目录的 WebView2 库，不支持只复制 EXE 到另一台电脑。
