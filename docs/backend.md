# OSHC 独立业务服务

在项目根目录执行。后端使用根目录 uv.lock 的 backend 依赖组。每次使用 uv run 时带上该组。Agent 的根目录 .env 和 Chroma 独立使用。

## 配置与启动

首次安装在 backend/.env 不存在时执行 `cp -n backend/.env.example backend/.env`。分别用 `python3 -c "import secrets; print(secrets.token_hex(32))"` 生成三个不同的随机值，填入 DJANGO_SECRET_KEY、MYSQL_PASSWORD 和 MYSQL_ROOT_PASSWORD。已有配置可直接使用。进程环境变量优先，避免在外部设置同名变量。

```bash
uv sync --locked --group backend
docker compose -f backend/compose.yaml --env-file backend/.env up -d --wait mysql
uv run --group backend python backend/manage.py check
uv run --group backend python backend/manage.py migrate
uv run --group backend python backend/manage.py runserver 127.0.0.1:8000
```

WSL 使用 Windows Docker Desktop 客户端时，将 docker 换成 docker.exe。MySQL 8.4 仅映射本机 3307，命名卷保存数据。初始化账号密码仅在空卷生效。停止服务用 `docker compose -f backend/compose.yaml --env-file backend/.env stop mysql`。

## 接口

- GET /api/health/ 与 GET /api/v1/health/ 访问 MySQL，成功返回 200，连接故障返回 503。
- GET /api/v1/docs/ 打开 Swagger UI，浏览器需能访问 Swagger CDN。GET /api/v1/schema/ 下载 OpenAPI。
- 使用 `uv run --group backend python backend/manage.py createsuperuser` 交互创建本地开发账号。POST /api/v1/auth/token/ 提交 username、password，返回 access 和 refresh。POST /api/v1/auth/token/refresh/ 提交 refresh 获取新 access。
- GET /api/v1/me/ 通过 Authorization 请求头传 Bearer 加空格和 access，仅返回本人 id 和 username。新增 DRF 视图默认要求 JWT。错误格式为 `{"error":{"status":401,"details":{...}}}`，details 可为字符串或结构化信息。
- CORS_ALLOWED_ORIGINS 以逗号分隔，示例仅启用本机 Streamlit 来源。默认关闭 DEBUG。



## 检查

```bash
uv run --group backend python backend/manage.py test common
uv run --group backend python backend/manage.py spectacular --validate --fail-on-warn --file /dev/null
uv run --locked --group backend python -m pytest tests -q
curl -fsS http://127.0.0.1:8000/api/health/
```

common 测试模拟数据库故障。迁移和启动后的健康检查用于验证真实数据库连接。

## 演示数据初始化

从项目根执行。首次使用时在 backend/.env 设置至少 16 位的随机 DEMO_PASSWORD。该值只用于首次创建 demo_patient_001 和 demo_doctor_001，其他模拟账户禁用密码。重复运行保留已有密码与业务变更。JWT 登录仍用 username 和 password，me 返回角色。Django auth_user 存储凭据，accounts.User 多表继承扩展角色，旧的普通账号无角色，超级用户为 admin。角色权限类 HasRole 按视图 allowed_roles 判断，后续业务接口还需按归属过滤。

```bash
uv run --group backend python backend/manage.py migrate
uv run --group backend python backend/manage.py seed_demo_data
```

固定种子 42，按 DEMO 唯一键增补，后续日期运行时补齐悉尼明日起 30 个自然日，保留旧排班。排班日期和时间表示悉尼墙上时间，时间戳启用时区支持。Room 按诊所区分同号房间，Schedule.room_number 读取房间号。每个时段 30 分钟，is_available 表示是否开放，查询空位还需排除 occupied=True 的预约。取消令生成列 occupied 为 NULL，释放唯一占用。改期更新原预约的 schedule。预约服务是内部函数，调用方必须先认证、授权和获得明确确认。预约接口见下节。

## 预约接口

在 /api/v1/docs/ 查看自动生成的 Swagger，/api/v1/schema/ 下载 OpenAPI。下表路径均在 /api/v1/ 下，使用 Bearer JWT。列表每页 50 条，通过 page 翻页。

| 请求 | 说明 |
|---|---|
| GET clinics/、clinics/nearby/ | 营业诊所，附近查询要求 latitude、longitude，radius_km 默认 10，按 Haversine 距离由近及远 |
| GET doctors/、doctors/{id}/ | 可服务医生与详情 |
| GET schedules/available/ | 未来开放且未占用时段，按悉尼日期和时间排序 |
| GET appointments/、appointments/{id}/ | 患者本人、当前接诊医生或经授权管理员可查 |
| POST appointments/ | 患者提交 schedule_id、confirm=true 和可选 symptoms，返回 201、id、schedule_id、pending 和结算提示 |
| POST appointments/{id}/reschedule/ | 患者或管理员提交目标 schedule_id、confirm=true。pending 或 accepted 改期后回到 pending |
| POST appointments/{id}/cancel/ | 本人、接诊医生或管理员取消 pending 或 accepted，释放原号 |
| POST appointments/{id}/accept/ | 接诊医生或管理员将 pending 转为 accepted |
| POST appointments/{id}/complete/ | 接诊医生或管理员将 accepted 转为 completed |

目录筛选示例为 doctors/?specialization=GP&language=English&insurance_plan=plus&direct_billing=true&available=true。语言按 JSON 中的标签精确匹配。以 insurance_plan 指定计划 rule_key；省略计划时 direct_billing 匹配任一有效合作。支持 clinic_id、doctor_id、经纬度和半径、date、start_time、end_time。时间窗口要求整个时段落在范围内。目录 available=false 查无空位，available 排班接口只返回空位。

每次写操作要求用户明确确认，JSON 包含 {"confirm":true}，请求头 Idempotency-Key 使用每次动作独立的随机 UUID。网络重试使用相同键、路径和请求体，返回首次成功回执。修改参数或执行新操作应换键。Receipt 保存账号、键摘要、参数摘要和最小回执。若用户当天有效 OSHC 保单与诊所没有可核实的直接结算合作，允许预约并提示可能先行付款，保障依保单核实。

管理员要求超级用户，或 admin 角色同时具有 is_staff。错误状态有 400 参数、401 认证、403 角色、404 资源缺失或越权、409 状态或占用冲突。管理员管理已有预约，新增预约身份始终来自患者 JWT。

使用具备独立测试库创建权限的本地测试账号执行 uv run --group backend python backend/manage.py test appointments common。LiveServerTestCase 通过真实 HTTP 和独立 MySQL 测试库验证查询、鉴权、重复提交、状态机和双患者并发。

## 模拟保单与理赔

所有数值、资格结果、记录和操作均为独立 DEMO，金额单位 AUD。Django 使用悉尼日期。项目根目录执行以下命令，在已有库上 migrate 会补齐演示规则和历史。

```bash
uv run --group backend python backend/manage.py migrate
uv run --group backend python backend/manage.py seed_demo_data
uv run --group backend python backend/manage.py runserver
```

另开终端执行 `uv run --locked --group backend --env-file .env streamlit run app.py`。点击右上角「模拟登录」，使用 demo_patient_001 和 backend/.env 中的 DEMO_PASSWORD 登录。OSHC_API_URL 默认为 http://127.0.0.1:8000/api/v1。访问令牌到期后退出再登录。登录与退出清空旧对话。离线模式保留原 SQLite 样例，已登录查询失败时显示错误。个人数据通过 Django 获取，Chroma 只提供一般条款和指南。

| 模拟计划与项目 | 给付比例 | 每次上限 | 每保单期额度 | 等待期 |
|---|---:|---:|---:|---:|
| Essential GP | 80% | 60 | 600 | 0 天 |
| Plus GP | 90% | 90 | 900 | 0 天 |
| Plus specialist | 80% | 100 | 500 | 30 天，需有效转诊 |

额度和等待期是新增演示参数。按保单起始日加等待天数确定首个合格日期，起止日均包含。资格按指定就诊日期判断，余额为查询时该保单期该项目额度减去所有已批准金额。历史模拟记录以提交日补齐缺失就诊日，原批准金额保留。历史状态由提交时间和当前状态更新时间回填，历史审核人未知。新申请仅接受已全额先付的单项诊察费，同一保单同一发票标识只能申请一次。

下列路径均以 /api/v1/ 为前缀，使用 JWT。

- GET policies/、policies/{id}/ 查看本人的计划、保单和 active。
- GET policies/{id}/coverage/ 查看项目、限额、等待期和剩余额度。专科资格需要另行提供转诊条件。
- GET policies/{id}/eligibility/?date=2026-12-20&treatment_type=specialist&referral=true 查询指定日期资格。默认今天、GP、无转诊。
- POST claims/ 提交示例见下方，替换为本人保单 ID 和有效就诊日期。
- GET claims/ 支持 claim_number 精确过滤。GET claims/{id}/ 和 claims/{id}/status/ 返回本人记录与 history。
- POST claims/{id}/review/ 仅允许超级用户或具有 is_staff 的 admin 角色，提交 {"decision":"approved","approved_amount":"50.00","confirm":true} 或 {"decision":"rejected","confirm":true}。管理员只能操作待审核申请。重复审核返回 409。审核接口不提供给 Agent。

```json
{
  "policy_id": 1,
  "invoice_reference": "DEMO-INVOICE-001",
  "treatment_type": "GP",
  "treatment_date": "2026-12-10",
  "claim_amount": "100.00",
  "paid_in_full": true,
  "confirm": true
}
```

具备测试库创建权限的本地账号可运行 `uv run --group backend python backend/manage.py test claims appointments common`。测试在独立数据库中执行。

## 数据库关系图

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
