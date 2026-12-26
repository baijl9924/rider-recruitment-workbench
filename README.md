# Rider Recruitment Workbench — 骑手招聘 Agent 化信息收集平台 · 任务 3/5：招聘工作台与业务服务

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688.svg)](https://fastapi.tiangolo.com/)
[![React + Ant Design](https://img.shields.io/badge/React%2018-Ant%20Design%205-1677ff.svg)](https://ant.design/)
[![Tests: 86 Passed](https://img.shields.io/badge/pytest-86%20passed-brightgreen.svg)](docs/VERIFICATION_RECORD.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

面向「骑手招聘 Agent 化信息收集平台」的可运行、生产级 **招聘工作台与业务服务（任务 3/5）**，严格遵守 **「共用接口契约 v1」** 与全部 8 项验收标准（**AC #0–#7**）。

- **全栈可运行**：Python 3.12 + FastAPI 后端 + React 18 / TypeScript / Ant Design 5 PC 工作台 + PostgreSQL 16 (`pgvector`) + Redis 7.2（Docker Compose 一键启动，同时支持本地零外部库 SQLite 模式单命令启动）。
- **零合规风险**：前后端全部 222 个依赖（PyPI 35 + npm 187）均为 **MIT / Apache-2.0 / BSD / ISC / PSF** 宽松开源许可，**0 GPL/AGPL，0 已知 OSV CVE**（详见 [`docs/DEPENDENCY_AUDIT.md`](docs/DEPENDENCY_AUDIT.md)）；全部示例与测试均为 **100% 合成数据**。
- **跨任务契约对齐**：与同项目任务 5/5（[`rider-privacy-vault`](https://github.com/baijl9924/rider-privacy-vault)）及任务 1/5、任务 4/5 100% 共享「共用接口契约 v1」，内置可插拔 Task 5 保险箱（`VAULT_MODE=mock|http`）与 Task 1 Agent Mock，开箱独立运行亦可一键切至真实服务联调。

---

## 核心功能模块

| 模块 | 实现位置 | 关键能力 |
|---|---|---|
| **1. 候选人档案与 8 态严格状态机** | `app/core/state_machine.py`, `app/core/eligibility.py`, `app/services/candidate_service.py`, `app/api/candidates.py` | 完整实现契约 v1 `candidate` 全部字段与 8 态状态机（`new / collecting / complete / booked / interviewed / hired / rejected / handoff`）；**非法流转一律拒绝（`409 INVALID_STATE_TRANSITION`）**，单测全覆盖全部 `8×8 = 64` 状态对；AI 建档 7 项字段可改并写入**字段级修改留痕**（修改人、工号、旧值、新值、原因、时间）；实时生成资格初筛建议（`✓ / !`）与意向度；「标记不合适」强制填理由（`422 REASON_REQUIRED`），「确认录用」强制人工确认（`human_confirmed=true`）。 |
| **2. 线索池、分配规则与批量导入去重** | `app/services/lead_service.py`, `app/api/leads.py`, `data/synthetic_leads_100.{csv,xlsx}` | 支持 **CSV / Excel (`.xlsx`, openpyxl) / JSON** 批量导入；经保险箱统一标准化手机号并按 **`phone_token` 去重**（兼容空格、连字符、`+86` 格式变体）；优先级可配置的自动分配引擎（`by_station` 按站点 → `by_region` 按区域 → `round_robin` 轮询）。 |
| **3. 站点智能推荐与并发零超卖预约** | `app/services/booking_service.py`, `app/api/stations.py`, `app/api/bookings.py` | **Haversine 距离 + 剩余 `open_quota` 综合排序**并返回次日可约时段；支持预约 / 改约（跨站自动原子换扣名额）/ 取消（原子归还名额）/ 到站完成 / 爽约；PostgreSQL 使用行锁 `SELECT ... FOR UPDATE` + 原子条件 `UPDATE ... WHERE open_quota > 0`（SQLite 使用 `asyncio.Lock` + `fcntl.flock` + 原子扣减），**50 并发抢 5 名额实测成功恰好 5 个、0 超卖**。 |
| **4. Transactional Outbox + HMAC Webhook** | `app/services/outbox_service.py`, `app/api/webhooks.py` | 每次状态变更与预约/取消/转人工在同一数据库事务中写入 `outbox_events`（覆盖全部 6 类契约事件）；分发携带 `X-Signature-256`（HMAC-SHA256）、`X-Webhook-Timestamp`、`X-Idempotency-Key`；支持**指数退避重试**、死信标记及**内置幂等接收端** `/api/v1/webhooks/mock-receiver`。 |
| **5. PC 招聘工作台（React + Ant Design 5）** | `frontend/src/App.tsx`, `frontend/src/components/*` | ① **我的候选人**：默认掩码手机号（`138****8001`）、多维筛选搜索、详情抽屉（AI 字段编辑留痕、资格初筛 `✓ / !`、对话摘要、确认面试/转人工/录用/必填理由标记不合适）；② **查看完整手机号**：必填理由调用保险箱 `detokenize` 并审计，**仅在抽屉内存临时展示 60 秒、绝不写缓存**；③ **面试日程**：日 / 周视图、一键到站/改约/取消；④ **站点与名额管理 + 距离推荐器**；⑤ **线索批量导入与分配规则面板**；⑥ **全局个人水印**（`姓名 · 工号 · 日期`）。 |
| **6. 跨任务 Mock（契约 v1）** | `app/services/vault_client.py`, `app/api/mock_vault.py`, `app/api/mock_agent.py` | 完整实现 Task 5 保险箱（`/api/v1/vault/tokenize`、`/detokenize`、`/mask/{token}`、`/audit`）与 Task 1 Agent（`/api/v1/agent/sessions`、`/messages`含 `show_stations / booking_confirmed / handoff / end_minor` 动作）契约 Mock，设置 `VAULT_MODE=http` 可直接无缝接入真实 Task 5 服务。 |

---

## 工作台实测截图（含全局个人水印 · Headless Chrome 0 Console Errors）

### 1. 我的候选人列表（默认掩码手机号 + 全局个人水印 `林招聘 · EMP-1001 · 日期`）
![我的候选人列表与个人水印](docs/screenshots/01_candidates_list_watermark.png)

### 2. 候选人详情抽屉（填理由经保险箱 `detokenize` 一次性展示明文 + 初筛 `✓ / !` + 对话摘要）
![保险箱一次性展示完整手机号与初筛建议](docs/screenshots/04_vault_detokenize_reveal_once.png)

### 3. 「标记不合适」空理由禁交保护弹窗
![标记不合适必填理由校验](docs/screenshots/03_reject_reason_guard_modal.png)

### 4. 面试日程（周 / 日视图 + 个人水印）
![面试日程周视图](docs/screenshots/05_interview_schedule_watermark.png)

### 5. 站点名额管理与 Haversine 智能推荐 & 100 条合成线索批量导入去重
| 站点名额与 Haversine 推荐 | 100 条合成线索导入与 `phone_token` 去重 |
|---|---|
| ![站点推荐](docs/screenshots/06_stations_quota_recommend.png) | ![线索批量导入](docs/screenshots/07_leads_batch_import_100.png) |

---

## 一键启动（Quick Start）

### 方式 A：Docker Compose 一键启动（PostgreSQL 16 + pgvector + Redis 7.2 + FastAPI + Nginx 前端）

```bash
cp .env.example .env
docker compose up --build -d

# 1. 打开 PC 招聘工作台（Nginx 前端）或直连 FastAPI
#    - PC 工作台：http://127.0.0.1:3000  (或 http://127.0.0.1:8000)
#    - OpenAPI 3.1 文档：http://127.0.0.1:8000/docs
#    - 健康检查：curl http://127.0.0.1:8000/healthz
```

### 方式 B：本地零外部数据库一键启动（SQLite + 内置前端静态资源）

```bash
# 1. 安装后端依赖（Python 3.11 / 3.12）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. 构建前端（或直接 npm run dev 热重载）
cd frontend && npm install && npm run build && cd ..

# 3. 启动服务（自动建表并初始化合成演示数据）
uvicorn app.main:app --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000 即可使用完整 PC 工作台（自带一键演示员工登录）
```

---

## 一条命令全绿验证（Automated Verification）

```bash
# 1. 运行全部 86 项单元测试与契约/并发集成测试（含全部 64 状态对 & 50 并发零超卖）
pytest

# 2. 对运行中的服务执行 AC #1 100 条合成线索导入与去重验证
python scripts/import_demo_leads.py --base-url http://127.0.0.1:8000

# 3. 对运行中的服务执行 AC #3 并发 50 个预约抢 5 个名额压测（0 超卖）
python scripts/stress_test_booking.py --base-url http://127.0.0.1:8000 --concurrency 50 --quota 5

# 4. 运行端到端冒烟测试与依赖许可/漏洞审计
python scripts/smoke_test_live.py --base-url http://127.0.0.1:8000
python scripts/audit_dependencies.py

# 5. 无头 Chrome 交互验真与水印截图复现（0 console errors）
WORKBENCH_URL=http://127.0.0.1:8000 node scripts/capture_screenshots.mjs
```

---

## 核心 API 清单（前缀 `/api/v1`，统一 `{code, message}` 错误体，员工端 Bearer JWT）

- **认证与员工**：`GET /api/v1/auth/demo-staff`、`POST /api/v1/auth/staff/token`、`GET /api/v1/auth/me`、`POST /api/v1/auth/candidate/session`、`GET /api/v1/staff/recruiters`
- **候选人与工作台**：`GET /api/v1/workbench/summary`、`POST /api/v1/candidates`、`GET /api/v1/candidates`、`GET /api/v1/candidates/{id}`、`PATCH /api/v1/candidates/{id}`、`POST /api/v1/candidates/{id}/transition`、`POST /api/v1/candidates/{id}/reveal-phone`、`GET /api/v1/candidates/{id}/edits`
- **线索池与分配规则**：`GET /api/v1/leads`、`POST /api/v1/leads/import`（CSV/XLSX）、`POST /api/v1/leads/import-json`、`POST /api/v1/leads/import-demo`、`GET/POST /api/v1/routing-rules`、`PATCH /api/v1/routing-rules/{id}`
- **站点与推荐**：`GET/POST /api/v1/stations`、`PATCH /api/v1/stations/{id}/quota`、`GET /api/v1/stations/recommend`
- **预约与面试日程**：`GET/POST /api/v1/bookings`、`PATCH /api/v1/bookings/{id}/reschedule`、`POST /api/v1/bookings/{id}/cancel`、`POST /api/v1/bookings/{id}/complete`、`GET /api/v1/schedules`
- **Outbox & Webhook**：`GET/POST /api/v1/webhooks/subscriptions`、`DELETE /api/v1/webhooks/subscriptions/{id}`、`GET /api/v1/webhooks/outbox`、`POST /api/v1/webhooks/dispatch`、`POST /api/v1/webhooks/mock-receiver`、`GET /api/v1/webhooks/mock-receiver/events`
- **跨任务契约 Mock**：`POST /api/v1/vault/tokenize`、`POST /api/v1/vault/detokenize`、`GET /api/v1/vault/mask/{token}`、`GET /api/v1/vault/audit`、`POST /api/v1/agent/sessions`、`POST /api/v1/agent/sessions/{id}/messages`

---

## 随仓交付文档

- [OpenAPI 3.1 完整规范 (`docs/openapi.json`)](docs/openapi.json)
- [AC #0–#7 完整可复现验证记录 (`docs/VERIFICATION_RECORD.md`)](docs/VERIFICATION_RECORD.md)
- [依赖许可（0 GPL/AGPL）与 OSV CVE 漏洞审计报告 (`docs/DEPENDENCY_AUDIT.md`)](docs/DEPENDENCY_AUDIT.md)
- [100 条合成线索数据集（CSV / XLSX）](data/synthetic_leads_100.csv)
