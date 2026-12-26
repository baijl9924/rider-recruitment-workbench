"""Idempotent synthetic seed data for local & Docker Compose startup (100% fictional PII)."""

from __future__ import annotations

import datetime
import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.eligibility import evaluate_eligibility
from app.db.models import (
    Booking,
    Candidate,
    CandidateFieldEdit,
    Recruiter,
    RoutingRule,
    Station,
    utcnow,
)
from app.services.outbox_service import enqueue_outbox_event
from app.services.vault_client import VaultClient

SEED_STATIONS = [
    {
        "id": "st_pudong_01",
        "name": "浦东张江集散站",
        "city": "上海市",
        "district": "浦东新区",
        "address": "上海市浦东新区张江高科科苑路 88 号（合成示例地址）",
        "lat": 31.2047,
        "lng": 121.6024,
        "open_quota": 12,
        "daily_slot_capacity": 6,
    },
    {
        "id": "st_xuhui_02",
        "name": "徐汇漕河泾中心站",
        "city": "上海市",
        "district": "徐汇区",
        "address": "上海市徐汇区宜山路 700 号（合成示例地址）",
        "lat": 31.1704,
        "lng": 121.4095,
        "open_quota": 9,
        "daily_slot_capacity": 5,
    },
    {
        "id": "st_minhang_03",
        "name": "闵行莘庄枢纽站",
        "city": "上海市",
        "district": "闵行区",
        "address": "上海市闵行区莘建东路 218 号（合成示例地址）",
        "lat": 31.1128,
        "lng": 121.3852,
        "open_quota": 15,
        "daily_slot_capacity": 6,
    },
    {
        "id": "st_jingan_04",
        "name": "静安大宁配送站",
        "city": "上海市",
        "district": "静安区",
        "address": "上海市静安区广中西路 555 号（合成示例地址）",
        "lat": 31.2794,
        "lng": 121.4488,
        "open_quota": 6,
        "daily_slot_capacity": 4,
    },
]

SEED_RECRUITERS = [
    {
        "id": "recruiter_lin",
        "name": "林招聘",
        "emp_no": "EMP-1001",
        "role": "recruiter",
        "city": "上海市",
        "region": "浦东新区",
        "station_id": "st_pudong_01",
    },
    {
        "id": "recruiter_zhou",
        "name": "周专员",
        "emp_no": "EMP-1002",
        "role": "recruiter",
        "city": "上海市",
        "region": "徐汇区",
        "station_id": "st_xuhui_02",
    },
    {
        "id": "recruiter_wu",
        "name": "吴顾问",
        "emp_no": "EMP-1003",
        "role": "recruiter",
        "city": "上海市",
        "region": "闵行区",
        "station_id": "st_minhang_03",
    },
    {
        "id": "manager_chen",
        "name": "陈站长",
        "emp_no": "EMP-2001",
        "role": "station_manager",
        "city": "上海市",
        "region": "静安区",
        "station_id": "st_jingan_04",
    },
]

SEED_ROUTING_RULES = [
    {
        "id": "rule_station_pudong",
        "name": "按站点分配 · 浦东张江集散站",
        "strategy": "by_station",
        "priority": 10,
        "station_id": "st_pudong_01",
        "region": None,
        "recruiter_ids": ["recruiter_lin"],
    },
    {
        "id": "rule_region_xuhui",
        "name": "按区域分配 · 徐汇区",
        "strategy": "by_region",
        "priority": 20,
        "station_id": None,
        "region": "徐汇区",
        "recruiter_ids": ["recruiter_zhou"],
    },
    {
        "id": "rule_region_minhang",
        "name": "按区域分配 · 闵行区",
        "strategy": "by_region",
        "priority": 30,
        "station_id": None,
        "region": "闵行区",
        "recruiter_ids": ["recruiter_wu"],
    },
    {
        "id": "rule_default_rr",
        "name": "默认轮询池 · 全市招聘专员",
        "strategy": "round_robin",
        "priority": 100,
        "station_id": None,
        "region": None,
        "recruiter_ids": ["recruiter_lin", "recruiter_zhou", "recruiter_wu"],
    },
]

SEED_CANDIDATES = [
    {
        "name": "王明远",
        "phone": "13800008001",
        "birth_ym": "1995-04",
        "area_text": "浦东新区张江镇广兰路片区",
        "job_type": "fulltime",
        "has_ebike": True,
        "start_text": "明天即可到岗",
        "experience_text": "2 年专送外卖经验，熟悉写字楼与商圈路线",
        "health_cert": "holding",
        "source_channel": "qr_scan",
        "station_id": "st_pudong_01",
        "status": "booked",
        "assigned_recruiter_id": "recruiter_lin",
        "ai_summary": "AI 建档完成（7/7）：全职专送意向强烈，自带合规电动车并持有有效健康证，有 2 年外卖配送经验，已预约浦东张江集散站面试。",
        "dialog_highlights": [
            {"q": "您计划做全职还是兼职？", "a": "全职专送，想稳定多跑单。"},
            {"q": "目前有电动车和健康证吗？", "a": "都有，车是今年新买的国标车，健康证还在有效期内。"},
            {"q": "最快什么时候可以到岗？", "a": "面试通过明天就能试跑。"},
        ],
    },
    {
        "name": "李志强",
        "phone": "13800008002",
        "birth_ym": "1992-11",
        "area_text": "徐汇区漕河泾街道宜山路周边",
        "job_type": "fulltime",
        "has_ebike": False,
        "start_text": "本周内到岗",
        "experience_text": "1 年同城闪送经验",
        "health_cert": "processing",
        "source_channel": "wechat_h5",
        "station_id": "st_xuhui_02",
        "status": "complete",
        "assigned_recruiter_id": "recruiter_zhou",
        "ai_summary": "AI 建档完成（7/7）：有 1 年闪送经验，期望全职；暂无自备车且健康证办理中，需专员说明站点租车/换电补贴政策并确认面试时段。",
        "dialog_highlights": [
            {"q": "是否有自备电动车？", "a": "刚来上海还没买车，想了解站点租车费用。"},
            {"q": "健康证情况？", "a": "昨天刚去体检，预计后天出证。"},
        ],
    },
    {
        "name": "张伟华",
        "phone": "13800008003",
        "birth_ym": "1989-07",
        "area_text": "闵行区莘庄镇沁春路片区",
        "job_type": "fulltime",
        "has_ebike": True,
        "start_text": "随时上岗",
        "experience_text": "3 年生鲜即时配送站长助理经验",
        "health_cert": "holding",
        "source_channel": "referral",
        "station_id": "st_minhang_03",
        "status": "interviewed",
        "assigned_recruiter_id": "recruiter_wu",
        "ai_summary": "老骑手内推，已完成到站面试；具备 3 年生鲜即时配送经验、自备车、持证上岗，待招聘专员人工确认录用。",
        "dialog_highlights": [
            {"q": "之前配送经验？", "a": "做过 3 年生鲜配送，熟悉早高峰多单并发路径规划。"},
        ],
    },
    {
        "name": "赵思敏",
        "phone": "13800008004",
        "birth_ym": "1998-02",
        "area_text": "浦东新区北蔡镇莲溪路",
        "job_type": "parttime",
        "has_ebike": True,
        "start_text": "本周末开始",
        "experience_text": "新手，熟悉周边小区地形",
        "health_cert": "none",
        "source_channel": "douyin_ad",
        "station_id": "st_pudong_01",
        "status": "handoff",
        "assigned_recruiter_id": "recruiter_lin",
        "handoff_reason": "候选人询问兼职排班灵活度及健康证报销细则，触发转人工跟进",
        "ai_summary": "抖音广告进线，期望午晚高峰兼职跑单；询问健康证补贴与弹性排班细则后主动请求转人工专员解答。",
        "dialog_highlights": [
            {"q": "有什么政策问题需要确认？", "a": "我白天有其他兼职，只想跑午晚高峰，想找专员确认保底和健康证报销。"},
        ],
    },
    {
        "name": "陈建国",
        "phone": "13800008005",
        "birth_ym": "1968-05",
        "area_text": "静安区大宁路街道",
        "job_type": "parttime",
        "has_ebike": True,
        "start_text": "下周一",
        "experience_text": "2 年快递派件经验",
        "health_cert": "holding",
        "source_channel": "58_job",
        "station_id": "st_jingan_04",
        "status": "complete",
        "assigned_recruiter_id": "recruiter_lin",
        "ai_summary": "58 渠道报名，有快递派件经验且持健康证；出生年月 1968-05（年龄超 55 岁），初筛提示需站长面谈复核体力条件。",
        "dialog_highlights": [
            {"q": "年龄与身体条件确认", "a": "平时一直送快递，体力没问题，想就近在静安跑兼职。"},
        ],
    },
    {
        "name": "刘晓东",
        "phone": "13800008006",
        "birth_ym": "2000-09",
        "area_text": "徐汇区枫林路街道",
        "job_type": "fulltime",
        "has_ebike": True,
        "start_text": "立马上岗",
        "experience_text": "1 年外卖众包经验",
        "health_cert": "holding",
        "source_channel": "qr_scan",
        "station_id": "st_xuhui_02",
        "status": "booked",
        "assigned_recruiter_id": "recruiter_zhou",
        "ai_summary": "扫码自助建档完成，自带车持健康证，已预约徐汇漕河泾中心站面试。",
        "dialog_highlights": [
            {"q": "意向站点", "a": "离徐汇漕河泾很近，预约明天上午去面试。"},
        ],
    },
    {
        "name": "孙浩然",
        "phone": "13800008007",
        "birth_ym": "1997-06",
        "area_text": "浦东新区金桥镇",
        "job_type": "undecided",
        "has_ebike": None,
        "start_text": None,
        "experience_text": None,
        "health_cert": "unknown",
        "source_channel": "wechat_h5",
        "station_id": "st_pudong_01",
        "status": "collecting",
        "assigned_recruiter_id": "recruiter_lin",
        "ai_summary": "AI 助手正在对话收集中（已完成 2/7 项），待补充电动车、健康证及到岗时间。",
        "dialog_highlights": [
            {"q": "意向区域", "a": "我在浦东金桥附近住。"},
        ],
    },
    {
        "name": "周海涛",
        "phone": "13800008008",
        "birth_ym": "1994-03",
        "area_text": "闵行区七宝镇",
        "job_type": "fulltime",
        "has_ebike": True,
        "start_text": "三天内到岗",
        "experience_text": "4 年专送骑手，零重大差评",
        "health_cert": "holding",
        "source_channel": "referral",
        "station_id": "st_minhang_03",
        "status": "hired",
        "assigned_recruiter_id": "recruiter_wu",
        "hired_confirmed_by": "吴顾问 (EMP-1003)",
        "ai_summary": "资深专送骑手，已完成到站试跑与人工确认录用。",
        "dialog_highlights": [
            {"q": "过往配送记录", "a": "之前连续 4 年专送，熟悉七宝与莘庄路线。"},
        ],
    },
]


async def seed_demo_data(session: AsyncSession, *, vault: VaultClient) -> None:
    """Populate initial stations, recruiters, routing rules, and synthetic candidates if DB is empty."""
    station_count = int((await session.execute(select(func.count(Station.id)))).scalar_one() or 0)
    if station_count > 0:
        return

    for st in SEED_STATIONS:
        session.add(
            Station(
                id=st["id"],
                name=st["name"],
                city=st["city"],
                district=st["district"],
                address=st["address"],
                lat=st["lat"],
                lng=st["lng"],
                open_quota=st["open_quota"],
                daily_slot_capacity=st["daily_slot_capacity"],
            )
        )
    await session.flush()

    for r in SEED_RECRUITERS:
        session.add(Recruiter(**r))
    await session.flush()

    for rule in SEED_ROUTING_RULES:
        session.add(
            RoutingRule(
                id=rule["id"],
                name=rule["name"],
                strategy=rule["strategy"],
                priority=rule["priority"],
                station_id=rule["station_id"],
                region=rule["region"],
                recruiter_ids_json=json.dumps(rule["recruiter_ids"], ensure_ascii=False),
                is_active=True,
            )
        )
    await session.flush()

    now = utcnow()
    today = datetime.date.today()
    booked_candidates: list[Candidate] = []

    for item in SEED_CANDIDATES:
        n_tok = await vault.tokenize(session, pii_type="name", value=item["name"])
        p_tok = await vault.tokenize(session, pii_type="phone", value=item["phone"])
        _, score = evaluate_eligibility(
            birth_ym=item["birth_ym"],
            has_ebike=item["has_ebike"],
            health_cert=item["health_cert"],
            area_text=item["area_text"],
            job_type=item["job_type"],
            start_text=item["start_text"],
            experience_text=item["experience_text"],
        )
        cand = Candidate(
            name_token=n_tok.token,
            phone_token=p_tok.token,
            name_masked=n_tok.masked,
            phone_masked=p_tok.masked,
            birth_ym=item["birth_ym"],
            area_text=item["area_text"],
            job_type=item["job_type"],
            has_ebike=item["has_ebike"],
            start_text=item["start_text"],
            experience_text=item["experience_text"],
            health_cert=item["health_cert"],
            source_channel=item["source_channel"],
            city="上海市",
            station_id=item["station_id"],
            status=item["status"],
            consent_version="v1.0",
            consent_at=now - datetime.timedelta(hours=4),
            retention_until=now + datetime.timedelta(days=90),
            assigned_recruiter_id=item["assigned_recruiter_id"],
            intent_score=score,
            ai_summary=item["ai_summary"],
            dialog_highlights_json=json.dumps(item["dialog_highlights"], ensure_ascii=False),
            handoff_reason=item.get("handoff_reason"),
            hired_confirmed_by=item.get("hired_confirmed_by"),
        )
        session.add(cand)
        await session.flush()

        await enqueue_outbox_event(
            session,
            event_type="candidate.created",
            aggregate_type="candidate",
            aggregate_id=cand.id,
            payload={"candidate_id": cand.id, "status": cand.status, "source_channel": cand.source_channel},
        )
        if cand.status == "handoff":
            await enqueue_outbox_event(
                session,
                event_type="handoff.requested",
                aggregate_type="candidate",
                aggregate_id=cand.id,
                payload={"candidate_id": cand.id, "reason": cand.handoff_reason},
            )
        if cand.status == "booked":
            booked_candidates.append(cand)

    # Seed realistic bookings across today & tomorrow for Interview Schedule Day/Week view
    slot_offsets = [
        (0, 10, 0, "AI 自助预约，已确认带车到站试跑"),
        (0, 14, 0, "专员电话二次确认到站路线"),
    ]
    for idx, cand in enumerate(booked_candidates):
        d_off, hr, mn, note = slot_offsets[idx % len(slot_offsets)]
        slot_day = today + datetime.timedelta(days=d_off)
        s_start = datetime.datetime(slot_day.year, slot_day.month, slot_day.day, hr, mn, tzinfo=datetime.timezone.utc)
        s_end = s_start + datetime.timedelta(minutes=30)
        b = Booking(
            candidate_id=cand.id,
            station_id=cand.station_id or "st_pudong_01",
            slot_start=s_start,
            slot_end=s_end,
            status="booked",
            notes=note,
            created_by="recruiter_lin",
        )
        session.add(b)
        await session.flush()
        await enqueue_outbox_event(
            session,
            event_type="booking.created",
            aggregate_type="booking",
            aggregate_id=b.id,
            payload={
                "booking_id": b.id,
                "candidate_id": cand.id,
                "station_id": b.station_id,
                "slot_start": s_start.isoformat(),
            },
        )

    # Add one field edit trail sample on first booked candidate
    if booked_candidates:
        session.add(
            CandidateFieldEdit(
                candidate_id=booked_candidates[0].id,
                field_name="start_text",
                old_value="本周内",
                new_value="明天即可到岗",
                editor_id="recruiter_lin",
                editor_name="林招聘",
                editor_emp_no="EMP-1001",
                edit_reason="电话回访确认可次日试跑",
            )
        )

    await session.commit()
