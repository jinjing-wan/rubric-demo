#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公开切分可复跑校验：用 _pmc_rubric.py 检查 9 条 public 用例的 gold 答案，
并附带一条「人为劣化」样例，展示门禁是怎么把问题落成证据的。

只用标准库；不依赖 JennyEval 平台代码（检查器契约与平台 program 评分器一致：
子进程 python -I -X utf8，stdin 传 payload，stdout 拿 {score, passed, detail, evidence}）。

用法：
  python check_public.py                       # 9 条 gold + 1 条劣化样例
  python check_public.py --case pmc-mm-0001    # 看单条完整 evidence
  python check_public.py --json                # 机器可读输出
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKER = os.path.join(HERE, "_pmc_rubric.py")
CASES = os.path.join(HERE, "public_cases.jsonl")


def load_cases():
    with open(CASES, "r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def run_checker(payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", CHECKER],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"score": 0.0, "passed": False, "detail": f"checker 异常: {proc.stderr[:200]}", "evidence": {}}
    return json.loads(proc.stdout)


def check_gold(case: dict) -> dict:
    payload = {
        "answer": case["expectations"]["answer"],
        "expectations": case["expectations"],
        "inputs": case["inputs"],
        "case_id": case["id"],
    }
    return run_checker(payload)


def degraded_sample(case: dict) -> dict:
    """把 gold 答案人为劣化：丢掉邮件、风险类型写错、日期写成相对日期、删掉一条行动项。"""
    gold = json.loads(json.dumps(case["expectations"]["answer"], ensure_ascii=False))
    gold["email"] = ""
    actions = gold.get("actions") or []
    if actions:
        actions[0]["due_date"] = "这周五"
        actions.pop()
        if len(actions) < 2:
            actions.append({"owner": "张三", "action": "跟进", "due_date": "下周", "priority": "P1"})
    risks = gold.get("risks") or []
    if risks:
        risks[0]["risk_type"] = "unknown"
    else:
        risks.append({"risk_type": "unknown", "severity": "low", "description": "占位", "mitigation_suggestion": ""})
    gold["risks"] = risks
    gold["final_answer"] = "（劣化样例：缺少三件套章节）"
    payload = {
        "answer": gold,
        "expectations": case["expectations"],
        "inputs": case["inputs"],
        "case_id": case["id"],
    }
    return run_checker(payload)


def main() -> int:
    ap = argparse.ArgumentParser(description="PM Co-Pilot 公开切分确定性校验复跑")
    ap.add_argument("--case", help="只看某一条用例（输出完整 evidence）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    cases = load_cases()
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
        if not cases:
            print(f"未找到公开用例：{args.case}", file=sys.stderr)
            return 2

    rows = []
    for case in cases:
        res = check_gold(case)
        rows.append({"id": case["id"], "kind": "gold", "score": res["score"], "passed": res["passed"],
                     "detail": res["detail"], "evidence": res.get("evidence", {})})
        if args.case:
            deg = degraded_sample(case)
            rows.append({"id": case["id"], "kind": "degraded", "score": deg["score"], "passed": deg["passed"],
                         "detail": deg["detail"], "evidence": deg.get("evidence", {})})

    if not args.case and cases:
        deg = degraded_sample(cases[0])
        rows.append({"id": cases[0]["id"], "kind": "degraded", "score": deg["score"], "passed": deg["passed"],
                     "detail": deg["detail"], "evidence": deg.get("evidence", {})})

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    gold = [r for r in rows if r["kind"] == "gold"]
    gold_ok = sum(1 for r in gold if r["passed"])
    print(f"公开切分 gold 校验：{gold_ok}/{len(gold)} 通过")
    print(f"{'id':<14}{'score':<8}{'passed':<8}detail")
    for r in rows:
        print(f"{r['id']:<14}{r['score']:<8}{str(r['passed']):<8}{r['detail']}")

    if args.case:
        print("\n--- evidence ---")
        print(json.dumps(rows[-1]["evidence"], ensure_ascii=False, indent=2))
        print("\n--- gold evidence ---")
        print(json.dumps(rows[0]["evidence"], ensure_ascii=False, indent=2))
    return 0 if gold_ok == len(gold) else 1


if __name__ == "__main__":
    raise SystemExit(main())
