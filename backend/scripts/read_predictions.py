#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : read_predictions.py
# @Path       : backend/scripts/read_predictions.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 10:10:00
# @Version    : v1.0.0
"""预测记录回读脚本：把 backend/predictions.jsonl 读成「每个职业被推了多少次」。

为什么需要它（收尾清单 M3 第 10 条）
------------------------------------
加分项二此前只做了一半：推荐成功时往 JSONL 追加一行，但没有任何东西把这个文件
读回来。落盘而不读，等于只写日志不看日志——M2 的漂移监控要拿它当输入，
答辩现场要说明"线上发生了什么"，两头都缺一个读数出口。

为什么按职业聚合，而不是原样打印每一行
--------------------------------------
一次请求 5 条推荐，20 次请求就是 100 行，逐行打印只证明"文件里有东西"。
按 occupation_id 汇总成曝光次数 / 平均分 / 首位次数，才能回答
"哪个职业总在兜底位被推上来"——这才是回流真正想看的数。

为什么统计逻辑放在 packages/service/prediction_log.py，不放在本脚本
------------------------------------------------------------------
行的结构是那个文件里的 build_record 定义的。读写各写一份，字段一改就两头对不上
（写的时候叫 match_score、读的时候找 score，两个文件各自都能跑，合起来没人对得上）。
而且 scripts/ 不在覆盖率统计范围（pyproject 的 coverage source 只含 backend/packages），
逻辑放这里等于永远不测。所以本脚本只负责三件事：取参数、排版、打印。

用法（仓库根目录）
------------------
    python backend/scripts/read_predictions.py            # 全部职业
    python backend/scripts/read_predictions.py --top 10   # 只看曝光最多的 10 个
    python backend/scripts/read_predictions.py --json     # 机器可读，给看板用
    python backend/scripts/read_predictions.py --path D:/tmp/p.jsonl

退出码：0 = 正常（包括"文件还没有"，那不是错误）；2 = 参数错误（argparse 默认）。
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path

# 列宽：职业 ID 形如 OCC-ONET-15-1252.00（19 字符），留到 24 够用
COL_ID = 24
COL_COUNT = 6
COL_SCORE = 9
COL_TOPN = 6


def _display_width(text: str) -> int:
    """按终端显示宽度算长度：中日韩全角字符占 2 列，ASCII 占 1 列。

    直接用 len() 会把"职业ID"算成 3 列（实际占 6 列），表头和数据行错开 3 格，
    打印出来歪得很难看——这种小事在答辩投屏时最显眼。
    """
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def _pad(text: str, width: int, align: str = "left") -> str:
    gap = max(width - _display_width(text), 0)
    return " " * gap + text if align == "right" else text + " " * gap


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="预测记录回读：按职业汇总曝光情况")
    parser.add_argument(
        "--path",
        default=None,
        help="预测记录文件路径，默认用 settings.predictions_path（backend/predictions.jsonl）",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        help="只显示曝光最多的前 N 个职业；0（默认）表示全部",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出 JSON，便于被看板或其它脚本消费",
    )
    return parser.parse_args(argv)


def _print_report(target: Path, record_count: int, broken: list[str], rows: list[dict]) -> None:
    print(f"文件：{target}")
    if not target.is_file():
        print("状态：还没有预测记录。发一次 POST /api/v1/recommendations 就会生成。")
        return

    print(f"记录：{record_count} 条，坏行 {len(broken)} 条")
    if broken:
        # 坏行不隐藏：静默跳过会让人以为"记录只有这么多"，真丢数据时查不出来
        print("坏行明细：")
        for item in broken:
            print(f"  - {item}")

    if not rows:
        print("没有可统计的推荐结果。")
        return

    print()
    print(
        _pad("职业ID", COL_ID)
        + _pad("曝光", COL_COUNT, "right")
        + _pad("平均分", COL_SCORE, "right")
        + _pad("最高分", COL_SCORE, "right")
        + _pad("首位", COL_TOPN, "right")
    )
    print("-" * (COL_ID + COL_COUNT + COL_SCORE * 2 + COL_TOPN))
    for row in rows:
        print(
            _pad(str(row["occupation_id"]), COL_ID)
            + _pad(str(row["exposures"]), COL_COUNT, "right")
            + _pad(f"{row['avg_score']:.4f}", COL_SCORE, "right")
            + _pad(f"{row['max_score']:.4f}", COL_SCORE, "right")
            + _pad(str(row["top1_count"]), COL_TOPN, "right")
        )
    print()
    print(f"合计：{len(rows)} 个职业出现过，共 {record_count} 次请求")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    # 脚本直跑时 sys.path[0] 是 backend/scripts，backend/ 不在路径上，
    # 直接 import packages.* 会 ModuleNotFoundError。补这一段再导入。
    backend_dir = Path(__file__).resolve().parents[1]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from packages.service.prediction_log import (
        PREDICTIONS_PATH,
        aggregate_by_occupation,
        read_records,
    )

    target = Path(args.path) if args.path else PREDICTIONS_PATH
    records, broken = read_records(target)
    rows = aggregate_by_occupation(records)
    if args.top > 0:
        rows = rows[: args.top]

    if args.json:
        print(
            json.dumps(
                {
                    "path": str(target),
                    "record_count": len(records),
                    "broken": broken,
                    "occupations": rows,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    _print_report(target, len(records), broken, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
