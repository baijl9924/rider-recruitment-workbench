"""Contract v1 Task 1 Mock Agent service (POST /agent/sessions & /messages)."""

from __future__ import annotations

import datetime
import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models import MockAgentSession, utcnow
from app.schemas.contracts import AgentActionType, AgentMessageResponse, AgentProgress

SEVEN_FIELDS = [
    "birth_ym",
    "area_text",
    "job_type",
    "has_ebike",
    "start_text",
    "experience_text",
    "health_cert",
]


async def create_agent_session(session: AsyncSession, *, candidate_id: str | None = None) -> MockAgentSession:
    rec = MockAgentSession(candidate_id=candidate_id, messages_json="[]", extracted_json="{}")
    session.add(rec)
    await session.commit()
    await session.refresh(rec)
    return rec


async def process_agent_message(
    session: AsyncSession,
    *,
    session_id: str,
    text: str,
) -> AgentMessageResponse:
    rec = await session.get(MockAgentSession, session_id)
    if rec is None:
        raise AppError(404, "AGENT_SESSION_NOT_FOUND", f"Agent session '{session_id}' not found.")

    messages: list[dict[str, str]] = json.loads(rec.messages_json or "[]")
    extracted: dict[str, Any] = json.loads(rec.extracted_json or "{}")
    messages.append({"role": "user", "text": text})

    actions: list[AgentActionType] = []

    # Rule-based extraction for deterministic local Contract v1 mock
    m_birth = re.search(r"(19\d{2}|20\d{2})[-年./](0?[1-9]|1[0-2])", text)
    if m_birth:
        yr, mo = int(m_birth.group(1)), int(m_birth.group(2))
        extracted["birth_ym"] = f"{yr:04d}-{mo:02d}"
        age = datetime.date.today().year - yr
        if age < 18:
            actions.append("end_minor")

    if any(k in text for k in ("浦东", "徐汇", "闵行", "静安", "张江", "漕河泾", "莘庄", "陆家嘴")):
        extracted["area_text"] = text[:32]
    if "全职" in text or "专送" in text:
        extracted["job_type"] = "fulltime"
    elif "兼职" in text or "众包" in text:
        extracted["job_type"] = "parttime"
    if any(k in text for k in ("有电瓶车", "有电动车", "自带电动车", "自带电瓶车", "自带车", "有车")):
        extracted["has_ebike"] = True
    elif any(k in text for k in ("没车", "无车", "没有电动车", "租车")):
        extracted["has_ebike"] = False
    if any(k in text for k in ("马上", "随时", "明天", "本周", "下周", "立马上岗")):
        extracted["start_text"] = text[:24]
    if any(k in text for k in ("外卖", "快递", "配送", "干过", "新手", "经验")):
        extracted["experience_text"] = text[:40]
    if any(k in text for k in ("有健康证", "持证")):
        extracted["health_cert"] = "holding"
    elif "办理中" in text:
        extracted["health_cert"] = "processing"
    elif "没有健康证" in text or "无健康证" in text:
        extracted["health_cert"] = "none"

    if any(k in text for k in ("人工", "转人工", "投诉", "专员")):
        actions.append("handoff")
    if any(k in text for k in ("确认预约", "预约好了")):
        actions.append("booking_confirmed")

    done_fields = [f for f in SEVEN_FIELDS if f in extracted]
    if "end_minor" in actions:
        reply = "非常抱歉，根据平台合规与劳动法规要求，未满 18 周岁无法应聘骑手岗位，本次报名将自动终止并清理记录。"
        quick_replies: list[str] = []
    elif "handoff" in actions:
        reply = "已为您登记转接人工招聘专员，请稍候，工作台专员将在 10 分钟内与您联系。"
        quick_replies = ["查看附近站点"]
    elif len(done_fields) >= len(SEVEN_FIELDS):
        actions.append("show_stations")
        reply = "太好了！您的 7 项报名信息已全部收集完成，系统已为您推荐附近有名额的站点，请选择面试时段。"
        quick_replies = ["查看附近站点", "预约明天上午"]
    else:
        missing = [f for f in SEVEN_FIELDS if f not in extracted]
        prompts = {
            "birth_ym": "请问您的出生年月是？（例如 1996-05）",
            "area_text": "您期望在哪个区域/街道跑单？（例如 浦东张江 / 徐汇漕河泾）",
            "job_type": "您计划做全职专送还是兼职众包？",
            "has_ebike": "您目前有自备合规电动车吗？",
            "start_text": "您最快什么时候可以到岗？",
            "experience_text": "之前有外卖或同城配送经验吗？",
            "health_cert": "目前是否持有有效健康证？",
        }
        reply = f"已记录您的信息（当前进度 {len(done_fields)}/7）。{prompts[missing[0]]}"
        quick_replies = ["全职专送", "自带电动车", "有健康证", "转人工咨询"]

    messages.append({"role": "assistant", "text": reply})
    rec.messages_json = json.dumps(messages, ensure_ascii=False)
    rec.extracted_json = json.dumps(extracted, ensure_ascii=False)
    rec.summary = f"Mock AI 对话已采集 {len(done_fields)}/7 项字段：{', '.join(done_fields) or '暂无'}。"
    rec.updated_at = utcnow()
    await session.commit()

    return AgentMessageResponse(
        reply=reply,
        quick_replies=quick_replies,
        progress=AgentProgress(done=len(done_fields), total=len(SEVEN_FIELDS), fields=done_fields),
        actions=actions,
    )
