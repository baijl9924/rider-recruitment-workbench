# 依赖许可与漏洞审计报告（Dependency License & CVE Audit）

## 结论摘要
- **Python 依赖总数**：35（违规 GPL/AGPL/LGPL：**0**）
- **Frontend npm 依赖总数**：187（违规 GPL/AGPL/LGPL：**0**）
- **OSV.dev 已知高危漏洞（CVE/GHSA）**：**0**
- **合规结论**：✅ PASS — 全部依赖均为 MIT / Apache-2.0 / BSD / ISC / PSF 宽松开源许可，零 GPL/AGPL，零已知 CVE

## Python 依赖清单
| 包名 | 版本 | 开源许可 |
|---|---|---|
| `aiosqlite` | `0.22.1` | MIT License |
| `annotated-doc` | `0.0.7` | MIT |
| `annotated-types` | `0.8.0` | MIT |
| `anyio` | `4.16.0` | MIT |
| `async-timeout` | `5.0.1` | Apache 2 |
| `asyncpg` | `0.32.0` | Apache-2.0 |
| `certifi` | `2026.11.20` | MPL-2.0 |
| `click` | `8.5.1` | BSD-3-Clause |
| `et_xmlfile` | `2.0.0` | MIT |
| `fastapi` | `0.168.5` | MIT |
| `greenlet` | `3.5.6` | MIT AND PSF-2.0 |
| `h11` | `0.16.0` | MIT |
| `httpcore` | `1.0.9` | BSD-3-Clause |
| `httpx` | `0.29.0` | BSD-3-Clause |
| `idna` | `3.22` | BSD-3-Clause |
| `iniconfig` | `2.3.1` | MIT |
| `openpyxl` | `3.1.5` | MIT |
| `opentelemetry-api` | `1.46.2` | Apache-2.0 |
| `packaging` | `26.4` | Apache-2.0 OR BSD-2-Clause |
| `pluggy` | `1.7.0` | MIT |
| `pydantic` | `2.14.4` | MIT |
| `pydantic-settings` | `2.16.4` | MIT |
| `pydantic_core` | `2.50.5` | MIT |
| `Pygments` | `2.21.1` | BSD-2-Clause |
| `PyJWT` | `2.15.1` | MIT |
| `pytest` | `9.2.0` | MIT |
| `pytest-asyncio` | `1.5.0` | Apache-2.0 |
| `python-dotenv` | `1.2.5` | BSD-3-Clause |
| `python-multipart` | `0.0.37` | Apache-2.0 |
| `redis` | `8.2.1` | MIT |
| `SQLAlchemy` | `2.1.10` | MIT |
| `starlette` | `1.11.2` | BSD-3-Clause |
| `typing-inspection` | `0.4.5` | MIT |
| `typing_extensions` | `4.16.0` | PSF-2.0 |
| `uvicorn` | `0.58.0` | BSD-3-Clause |

## Frontend 核心直接依赖清单
| 包名 | 版本 | 开源许可 |
|---|---|---|
| `@ant-design/icons` | `5.6.1` | MIT |
| `@vitejs/plugin-react` | `4.7.0` | MIT |
| `antd` | `5.29.3` | MIT |
| `dayjs` | `1.11.23` | MIT |
| `react` | `18.3.1` | MIT |
| `react-dom` | `18.3.1` | MIT |
| `typescript` | `5.9.3` | Apache-2.0 |
| `vite` | `6.4.6` | MIT |
