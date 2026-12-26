"""Eligibility screening rules (✓ / ! / ✕) and intent score computation."""

from __future__ import annotations

import datetime
from typing import Any


def compute_age_years(birth_ym: str | None, *, today: datetime.date | None = None) -> int | None:
    if not birth_ym:
        return None
    parts = birth_ym.strip().split("-")
    if len(parts) != 2:
        return None
    try:
        year, month = int(parts[0]), int(parts[1])
        if not (1940 <= year <= 2030 and 1 <= month <= 12):
            return None
    except ValueError:
        return None
    ref = today or datetime.date.today()
    age = ref.year - year - (1 if ref.month < month else 0)
    return age


def evaluate_eligibility(
    *,
    birth_ym: str | None,
    has_ebike: bool | None,
    health_cert: str | None,
    area_text: str | None,
    job_type: str | None,
    start_text: str | None,
    experience_text: str | None,
    today: datetime.date | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return (eligibility_checks, intent_score 0-100).

    Check status values:
      - 'pass' (✓): satisfies standard onboarding requirement
      - 'warn' (!): needs recruiter follow-up or clarification
      - 'fail' (✕): hard blocker (e.g. minor < 18)
    """
    checks: list[dict[str, Any]] = []
    score = 35

    # 1. Age screening
    age = compute_age_years(birth_ym, today=today)
    if age is None:
        checks.append(
            {
                "code": "age",
                "label": "年龄核验",
                "status": "warn",
                "symbol": "!",
                "detail": "尚未填写出生年月，请核实是否年满 18 周岁",
            }
        )
    elif age < 18:
        checks.append(
            {
                "code": "age",
                "label": "年龄核验",
                "status": "fail",
                "symbol": "!",
                "detail": f"当前约 {age} 岁（未满 18 周岁），严禁录用并须按合规要求停止收集",
            }
        )
        score -= 30
    elif age <= 55:
        checks.append(
            {
                "code": "age",
                "label": "年龄核验",
                "status": "pass",
                "symbol": "✓",
                "detail": f"约 {age} 岁，符合骑手法定上岗年龄（18–55 岁）",
            }
        )
        score += 15
    else:
        checks.append(
            {
                "code": "age",
                "label": "年龄核验",
                "status": "warn",
                "symbol": "!",
                "detail": f"约 {age} 岁（超 55 岁），需站长面谈确认体力及安全条件",
            }
        )
        score += 5

    # 2. E-bike availability
    if has_ebike is True:
        checks.append(
            {
                "code": "ebike",
                "label": "电动车条件",
                "status": "pass",
                "symbol": "✓",
                "detail": "自带合规电动自行车，可即刻安排试跑",
            }
        )
        score += 15
    elif has_ebike is False:
        checks.append(
            {
                "code": "ebike",
                "label": "电动车条件",
                "status": "warn",
                "symbol": "!",
                "detail": "无自备车，到站面试需说明站点租车/换电政策",
            }
        )
        score += 5
    else:
        checks.append(
            {
                "code": "ebike",
                "label": "电动车条件",
                "status": "warn",
                "symbol": "!",
                "detail": "暂未确认是否有电动车",
            }
        )

    # 3. Health certificate
    hc = (health_cert or "unknown").lower()
    if hc == "holding":
        checks.append(
            {
                "code": "health_cert",
                "label": "健康证状态",
                "status": "pass",
                "symbol": "✓",
                "detail": "已持有有效食品健康证，满足上岗要求",
            }
        )
        score += 15
    elif hc == "processing":
        checks.append(
            {
                "code": "health_cert",
                "label": "健康证状态",
                "status": "warn",
                "symbol": "!",
                "detail": "健康证办理中，面试时需核验回执单",
            }
        )
        score += 8
    else:
        checks.append(
            {
                "code": "health_cert",
                "label": "健康证状态",
                "status": "warn",
                "symbol": "!",
                "detail": "暂无健康证，需引导到定点医院体检办理",
            }
        )

    # 4. Work area coverage
    if area_text and area_text.strip():
        checks.append(
            {
                "code": "area",
                "label": "意向区域",
                "status": "pass",
                "symbol": "✓",
                "detail": f"意向片区明确：{area_text.strip()}",
            }
        )
        score += 8
    else:
        checks.append(
            {
                "code": "area",
                "label": "意向区域",
                "status": "warn",
                "symbol": "!",
                "detail": "未填写具体街道/片区",
            }
        )

    # 5. Start readiness & job type
    if start_text and any(k in start_text for k in ("立", "马", "明", "本周", "三天", "随时", "1周")):
        checks.append(
            {
                "code": "start_time",
                "label": "到岗时间",
                "status": "pass",
                "symbol": "✓",
                "detail": f"近期可快速到岗（{start_text.strip()}）",
            }
        )
        score += 10
    elif start_text and start_text.strip():
        checks.append(
            {
                "code": "start_time",
                "label": "到岗时间",
                "status": "warn",
                "symbol": "!",
                "detail": f"到岗时间：{start_text.strip()}，建议确认排班预期",
            }
        )
        score += 5
    else:
        checks.append(
            {
                "code": "start_time",
                "label": "到岗时间",
                "status": "warn",
                "symbol": "!",
                "detail": "待确认期望到岗时间",
            }
        )

    if job_type == "fulltime":
        score += 7
    elif job_type == "parttime":
        score += 4

    if experience_text and any(k in experience_text for k in ("外卖", "配送", "快递", "骑手", "闪送", "众包", "专送", "年", "个月")):
        checks.append(
            {
                "code": "experience",
                "label": "配送经验",
                "status": "pass",
                "symbol": "✓",
                "detail": f"具备相关配送经验：{experience_text.strip()}",
            }
        )
        score += 5

    clamped = max(5, min(99, score))
    return checks, clamped
