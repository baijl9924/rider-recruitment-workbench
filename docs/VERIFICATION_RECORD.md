# AC #0 – AC #7 可复现验证记录（Verification Record）

> 本文档记录「骑手招聘 Agent 化信息收集平台 · 任务 3/5：招聘工作台与业务服务」对全部 8 项验收标准（AC #0–#7）的实测命令、输入、期望输出与实际结果。所有测试与演示均使用 **100% 合成数据**，在干净机器上可一条命令完整复现。

---

## 环境与总览

- **后端**：Python 3.11 / 3.12 + FastAPI 0.168.5 + SQLAlchemy 2.1 (Async) + PostgreSQL 16 (`pgvector/pgvector:pg16`) / 本地零配置 SQLite + Redis 7.2
- **前端**：React 18 + TypeScript 5.7 + Vite 6.4 + Ant Design 5.24
- **依赖许可与漏洞审计**：PyPI 35 个包（0 GPL/AGPL）、npm 187 个包（0 GPL/AGPL）、OSV.dev 已知高危 CVE **0 个**（详见 [`docs/DEPENDENCY_AUDIT.md`](DEPENDENCY_AUDIT.md)）
- **自动化测试总数**：**86 passed, 0 failed, 0 warnings**（单命令 `pytest` 全绿）

---

## 逐项验收证据

### AC #0 — 成果优先（可运行源码仓库 + Docker Compose + 启动说明）

- **验证命令**：
  ```bash
  docker compose config -q && echo "DOCKER_COMPOSE_CONFIG_OK"
  cd frontend && npm run build
  uvicorn app.main:app --host 127.0.0.1 --port 8000
  python scripts/smoke_test_live.py --base-url http://127.0.0.1:8000
  ```
- **期望输出**：Compose 配置合法，前端 TypeScript + Vite 零错误构建，后端 `/healthz`、`OpenAPI 3.1`、SPA 首页与核心接口全部返回 `200 OK`。
- **实测输出**：
  ```text
  ✓ built in 32.52s (tsc --noEmit && vite build, 0 errors)
  DOCKER_COMPOSE_CONFIG_OK
  PASS live smoke test against http://127.0.0.1:8016: healthz, OpenAPI 3.1, SPA HTML, JWT, masked candidates, Haversine recommend, schedules OK!
  ```

---

### AC #1 — 100 条合成线索批量导入（含重复）、`phone_token` 去重与分配规则生效

- **输入数据**：随仓提供 100 条合成线索 [`data/synthetic_leads_100.csv`](../data/synthetic_leads_100.csv) 及 [`data/synthetic_leads_100.xlsx`](../data/synthetic_leads_100.xlsx)（80 条唯一 + 20 条故意构造的重复号码，覆盖连字符 `139-0001-xxxx`、空格与 `+86` 前缀格式变体）。
- **验证命令**：
  ```bash
  pytest tests/test_leads_import_routing.py
  python scripts/import_demo_leads.py --base-url http://127.0.0.1:8000
  ```
- **期望输出**：`total_rows == 100`，`imported_count == 80`，`duplicate_count == 20`，`invalid_count == 0`；三种分配策略（`by_station` 20 条、`by_region` 40 条、`round_robin` 20 条）全部命中；重复上传同一批 `.xlsx` 返回 `imported_count == 0, duplicate_count == 100`。
- **实测输出**：
  ```json
  {
    "batch_id": "batch_7c08c8161bdd",
    "total_rows": 100,
    "imported_count": 80,
    "duplicate_count": 20,
    "invalid_count": 0,
    "strategy_breakdown": {
      "by_station": 20,
      "by_region": 40,
      "round_robin": 20
    },
    "recruiter_breakdown": {
      "recruiter_lin": 27,
      "recruiter_zhou": 27,
      "recruiter_wu": 26
    }
  }
  PASS AC #1: total=100, imported=80, deduped=20, strategies={'by_station': 20, 'by_region': 40, 'round_robin': 20}
  ```

---

### AC #2 — 候选人 8 态状态机（覆盖全部 `8 × 8 = 64` 状态对）

- **状态集合**：`new | collecting | complete | booked | interviewed | hired | rejected | handoff`（共 21 条合法流转，43 条非法流转；非法流转统一返回 `409 INVALID_STATE_TRANSITION`，`rejected` 缺理由返回 `422 REASON_REQUIRED`，`hired` 未人工确认返回 `422 HUMAN_CONFIRMATION_REQUIRED`）。
- **验证命令**：
  ```bash
  pytest tests/test_state_machine.py
  ```
- **实测输出**：
  ```text
  68 passed (64 parameterized state-pair assertions + pair-count check + reject reason guard + human-confirm hire guard + full lifecycle HTTP API test)
  ```

---

### AC #3 — 并发 50 个预约抢同一站点最后 5 个名额（零超卖压测）

- **防超卖机制**：PostgreSQL 模式使用行级排他锁 `SELECT ... FOR UPDATE` + 原子条件扣减 `UPDATE stations SET open_quota = open_quota - 1 WHERE id = :id AND open_quota > 0`；本地 SQLite 模式叠加进程内 `asyncio.Lock` + 跨进程 `fcntl.flock` 文件锁与原子条件扣减。
- **验证命令**：
  ```bash
  pytest tests/test_booking_concurrency.py
  python scripts/stress_test_booking.py --base-url http://127.0.0.1:8000 --concurrency 50 --quota 5
  ```
- **实测输出（真实 HTTP 50 并发压测）**：
  ```json
  {
    "station_id": "st_stress_c5711a",
    "concurrency": 50,
    "initial_quota": 5,
    "elapsed_ms": 1965.9,
    "http_201_created": 5,
    "http_409_quota_exhausted": 45,
    "other_errors": [],
    "final_open_quota": 0,
    "final_active_bookings": 5,
    "oversell_count": 0,
    "passed": true
  }
  ```

---

### AC #4 — 状态变更 Outbox 事件 + HMAC-SHA256 签名 + 指数退避重试 + 重复投递幂等

- **验证命令**：
  ```bash
  pytest tests/test_outbox_webhooks.py
  ```
- **实测验证点**：
  1. 全生命周期变更完整产生全部 6 类契约事件：`candidate.created`、`candidate.updated`、`candidate.completed`、`booking.created`、`booking.cancelled`、`handoff.requested`。
  2. Webhook 请求携带 `X-Signature-256` / `X-Webhook-Signature`（`sha256=HMAC(secret, "<ts>.<body>")`）、`X-Webhook-Timestamp`、`X-Event-Id`、`X-Idempotency-Key`、`X-Delivery-Attempt`。
  3. 接收端首次返回 `503` 时自动转入 `retrying` 并按指数退避延后 `next_retry_at`；退避窗口内跳过投递；窗口到期后重试收到 `200` 标记为 `delivered`。
  4. 内置 `/api/v1/webhooks/mock-receiver` 对非法签名返回 `401 INVALID_WEBHOOK_SIGNATURE`，对重复投递的相同 `X-Idempotency-Key` 返回 `200 {"duplicate": true}` 且不重复消费。

---

### AC #5 — 列表默认掩码、查看完整手机号填理由走保险箱审计、「标记不合适」必填理由

- **验证命令**：
  ```bash
  pytest tests/test_candidates_workbench.py
  WORKBENCH_URL=http://127.0.0.1:8000 node scripts/capture_screenshots.mjs
  ```
- **实测输出**：
  - 列表与详情接口响应文本均不含明文手机号（`13800008001` 未泄露），仅展示 `138****8001` 与 `phone_token`。
  - 查看完整手机号：空理由拒绝 `422 REASON_REQUIRED`，审计员角色越权拒绝 `403 DETOKENIZE_FORBIDDEN`，合法专员填理由后通过保险箱 Mock `detokenize` 返回一次性明文并附带 `Cache-Control: no-store`，全部允许/拒绝均写入 `/api/v1/vault/audit`。前端仅在抽屉临时内存状态展示 60 秒倒计时，关闭即销毁，不落 `localStorage`/`sessionStorage`。
  - 「标记不合适」：前端未填理由时确认按钮 `disabled=true`（`Reject empty-reason disabled check: true`），后端空理由请求同步拒绝 `422 REASON_REQUIRED`。

---

### AC #6 — 页面个人防泄密水印（姓名 · 工号 · 日期）与无头 Chrome 实测截图

- **验证命令**：
  ```bash
  WORKBENCH_URL=http://127.0.0.1:8000 node scripts/capture_screenshots.mjs
  ```
- **实测结果**：Headless Chrome 1440×920 @2x 完整走查登录、列表、抽屉、拒绝理由弹窗、保险箱明文回查、周视图日程、站点推荐、100 条线索一键导入，**`Console errors: 0`、`Page errors: 0`**，DOM 验证 `hasWatermarkHeader: true`、`watermarkBg: true`。
- **随仓截图**：
  - [我的候选人列表 + 全局个人水印](screenshots/01_candidates_list_watermark.png)
  - [候选人详情抽屉（AI 字段可改 + 留痕 + 初筛 ✓/! + 对话摘要）](screenshots/02_candidate_detail_drawer.png)
  - [「标记不合适」空理由禁交校验弹窗](screenshots/03_reject_reason_guard_modal.png)
  - [填写理由经保险箱 detokenize 一次性展示明文手机号](screenshots/04_vault_detokenize_reveal_once.png)
  - [面试日程周视图 + 个人水印](screenshots/05_interview_schedule_watermark.png)
  - [站点名额管理 + Haversine 智能推荐](screenshots/06_stations_quota_recommend.png)
  - [100 条合成线索批量导入 + phone_token 去重结果](screenshots/07_leads_batch_import_100.png)

---

### AC #7 — OpenAPI 3.1 契约文档 + 契约测试 + 单命令全绿

- **验证命令**：
  ```bash
  python scripts/export_openapi.py
  pytest
  ```
- **实测输出**：
  ```text
  Exported OpenAPI 3.1.0 with 38 paths -> docs/openapi.json
  ============================= 86 passed in 16.21s ==============================
  ```
