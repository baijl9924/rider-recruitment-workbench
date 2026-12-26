"""Generate 100 synthetic rider leads (80 unique + 20 intentional duplicates, 100% fictional) in CSV & XLSX."""

from __future__ import annotations

import csv
from pathlib import Path
from openpyxl import Workbook

SURNAMES = ["王", "李", "张", "刘", "陈", "杨", "黄", "赵", "周", "吴", "徐", "孙", "马", "朱", "胡", "郭"]
GIVEN_NAMES = ["建国", "明远", "志强", "浩然", "子轩", "宇航", "海涛", "晓东", "思敏", "文博", "家豪", "俊杰"]
CHANNELS = ["qr_scan", "wechat_h5", "douyin_ad", "58_job", "referral", "boss_zhipin"]

REGIONS_AND_AREAS = [
    ("浦东新区", "浦东新区张江镇广兰路", "st_pudong_01"),
    ("徐汇区", "徐汇区漕河泾街道宜山路", ""),
    ("闵行区", "闵行区莘庄镇沁春路", ""),
    ("静安区", "静安区大宁路街道广中西路", ""),
]


def build_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    # 80 unique synthetic leads using reserved test phone prefix 13900010001..13900010080
    for i in range(80):
        surname = SURNAMES[i % len(SURNAMES)]
        given = GIVEN_NAMES[(i // len(SURNAMES) + i) % len(GIVEN_NAMES)]
        phone = f"1390001{i + 1:04d}"
        region, area, target_st = REGIONS_AND_AREAS[i % len(REGIONS_AND_AREAS)]
        year = 1986 + (i % 17)
        month = (i % 12) + 1
        rows.append(
            {
                "name": f"{surname}{given}",
                "phone": phone,
                "source_channel": CHANNELS[i % len(CHANNELS)],
                "city": "上海市",
                "region": region,
                "area_text": f"{area}{10 + i}号附近",
                "target_station_id": target_st,
                "birth_ym": f"{year:04d}-{month:02d}",
                "job_type": "fulltime" if i % 3 != 0 else "parttime",
                "has_ebike": "true" if i % 4 != 0 else "false",
                "health_cert": ["holding", "processing", "none", "unknown"][i % 4],
                "start_text": ["明天到岗", "本周内", "随时上岗", "下周一"][i % 4],
                "experience_text": "1年外卖配送经验" if i % 2 == 0 else "新手，熟悉本地路况",
                "note": f"合成批量测试线索 #{i + 1:03d}",
            }
        )

    # 20 intentional duplicates (including whitespace, hyphen, and +86 formatting variants!)
    for j in range(20):
        base = dict(rows[j * 4])
        raw = base["phone"]
        if j % 3 == 0:
            base["phone"] = f"{raw[:3]}-{raw[3:7]}-{raw[7:]}"
        elif j % 3 == 1:
            base["phone"] = f"+86 {raw[:3]} {raw[3:7]} {raw[7:]}"
        base["note"] = f"故意构造重复线索（应按 phone_token 去重） #{j + 1:02d}"
        rows.append(base)

    assert len(rows) == 100
    return rows


def main() -> None:
    out_dir = Path(__file__).resolve().parents[1] / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    headers = list(rows[0].keys())

    csv_path = out_dir / "synthetic_leads_100.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    xlsx_path = out_dir / "synthetic_leads_100.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "leads_100"
    ws.append(headers)
    for row in rows:
        ws.append([row[h] for h in headers])
    wb.save(xlsx_path)

    print(f"Generated {len(rows)} synthetic rows (80 unique + 20 duplicates) -> {csv_path} & {xlsx_path}")


if __name__ == "__main__":
    main()
