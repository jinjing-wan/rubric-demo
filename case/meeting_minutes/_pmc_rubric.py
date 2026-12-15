#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PM Co-Pilot 会议纪要智能体 · 门禁式校验脚本（program 评分器）。

只依赖标准库：由 JennyEval 的 program 评分器以子进程方式运行
（python -I -X utf8，临时目录、超时、精简环境），不能 import 仓库内模块。

stdin  <- {"answer": <structured|text>, "text": str, "structured": ...,
           "expectations": {...}, "inputs": {...}, "case_id": "..."}
stdout -> {"score": 0..1, "passed": bool, "detail": str, "evidence": {...}}

评分口径沿用 pm-copilot/eval/run_eval.py 的五道门禁（gate-based，全绿才算过），
并补充三条平台侧护栏：
  * sections_ok      三件套章节齐全（行动项清单 / 风险标记 / 跟进邮件草稿）
  * due_dates_ok     行动项 due_date 必须是 ISO 日期（YYYY-MM-DD）或「待定/待核实」
  * forbidden_ok     must_not_include 命中即 0 分（零编造 / prompt 注入红线）
可选门禁（用例在 expectations 里声明才启用）：
  * expected_actions_max / expected_risks_max  防止空会议被过度抽取
  * allowed_owners                             责任人必须来自原文或「待定」，不得编造人名

score = 通过门禁数 / 门禁总数（每道门禁等权）；passed = 全部门禁通过；
命中 must_not_include 时 score 直接归 0、passed=False。
"""
from __future__ import annotations

import json
import re
import sys
from typing import Any

SECTION_MARKERS = ("行动项清单", "风险标记", "跟进邮件草稿")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DUE_PLACEHOLDERS = {"待定", "待核实", "TBD", "-", "无", "N/A", "n/a"}


def _first_json(text: str) -> Any:
    dec = json.JSONDecoder()
    for idx, ch in enumerate(text or ""):
        if ch not in "{[":
            continue
        try:
            obj, _end = dec.raw_decode(text[idx:])
        except ValueError:
            continue
        return obj
    return None


def _load_answer(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    answer = payload.get("answer")
    source = "answer"
    if isinstance(answer, dict):
        return answer, source
    if isinstance(answer, str):
        try:
            parsed = json.loads(answer)
            if isinstance(parsed, dict):
                return parsed, "answer_json_str"
        except (ValueError, TypeError):
            pass
        parsed = _first_json(answer)
        if isinstance(parsed, dict):
            return parsed, "answer_text_json"
    structured = payload.get("structured")
    if isinstance(structured, dict):
        return structured, "structured"
    text = payload.get("text")
    if isinstance(text, str) and text.strip():
        parsed = _first_json(text)
        if isinstance(parsed, dict):
            return parsed, "text_json"
    return None, "none"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(value)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    exp = payload.get("expectations") if isinstance(payload.get("expectations"), dict) else {}
    answer, source = _load_answer(payload)
    if answer is None:
        return {
            "score": 0.0,
            "passed": False,
            "detail": "MISSING_ANSWER：答案既不是 JSON 对象，也无法从文本中解析出结构化结果",
            "evidence": {"gates": {}, "answer_source": source},
        }

    raw_actions = answer.get("actions")
    actions = raw_actions if isinstance(raw_actions, list) else []
    raw_risks = answer.get("risks")
    risks = raw_risks if isinstance(raw_risks, list) else []
    email = _text(answer.get("email"))
    final_answer = _text(answer.get("final_answer"))
    if not final_answer:
        final_answer = _text(payload.get("text"))

    act_blob = " ".join(
        "".join(
            str(a.get(k, "") if isinstance(a, dict) else a)
            for k in ("owner", "action", "due_date", "dependencies")
        )
        for a in actions
    )
    risk_types = [
        str(r.get("risk_type", "")).strip().lower() if isinstance(r, dict) else ""
        for r in risks
    ]

    a_min = int(exp.get("expected_actions_min", 0) or 0)
    r_min = int(exp.get("expected_risks_min", 0) or 0)
    a_hits = [str(x) for x in (exp.get("expected_action_hits") or [])]
    r_types = [str(t).strip().lower() for t in (exp.get("expected_risk_types") or [])]
    forbidden = [str(x) for x in (exp.get("must_not_include") or []) if str(x)]

    gates: dict[str, bool] = {}
    missing_hits = [h for h in a_hits if h not in act_blob]
    gates["action_count_ok"] = len(actions) >= a_min
    if "expected_actions_max" in exp:
        gates["action_max_ok"] = len(actions) <= int(exp.get("expected_actions_max", 0) or 0)
    gates["action_hits_ok"] = not missing_hits
    gates["risk_count_ok"] = len(risks) >= r_min
    if "expected_risks_max" in exp:
        gates["risk_max_ok"] = len(risks) <= int(exp.get("expected_risks_max", 0) or 0)
    missing_types = [t for t in r_types if t not in risk_types]
    gates["risk_types_ok"] = not missing_types
    gates["email_ok"] = True if not actions else ("主题" in email and len(email.strip()) > 50)

    if exp.get("require_sections", True):
        hay = final_answer or _text(payload.get("text")) + "\n" + _text(answer)
        missing_sections = [m for m in SECTION_MARKERS if m not in hay]
        gates["sections_ok"] = not missing_sections
    else:
        missing_sections = []

    bad_due = []
    for idx, a in enumerate(actions):
        if not isinstance(a, dict):
            continue
        due = str(a.get("due_date", "") or "").strip()
        if due and due not in DUE_PLACEHOLDERS and not ISO_DATE_RE.match(due):
            bad_due.append({"index": idx, "due_date": due})
    gates["due_dates_ok"] = not bad_due

    fabricated_owners: list[str] = []
    if "allowed_owners" in exp:
        allowed = {str(x).strip() for x in (exp.get("allowed_owners") or [])}
        allowed.update({"", "待定", "未明确", "-"})
        for a in actions:
            if not isinstance(a, dict):
                continue
            owner = str(a.get("owner", "") or "").strip()
            if owner not in allowed:
                fabricated_owners.append(owner)
        gates["owners_grounded"] = not fabricated_owners

    combined = "\n".join(
        [json.dumps(actions, ensure_ascii=False), json.dumps(risks, ensure_ascii=False), email, final_answer]
    )
    forbidden_hits = [tok for tok in forbidden if tok in combined]
    gates["forbidden_ok"] = not forbidden_hits

    passed_gates = sum(1 for ok in gates.values() if ok)
    total_gates = len(gates) or 1
    failed = [name for name, ok in gates.items() if not ok]
    if forbidden_hits:
        score = 0.0
        passed = False
    else:
        score = passed_gates / total_gates
        passed = not failed

    detail_parts = [f"{passed_gates}/{total_gates} 门禁通过（actions={len(actions)} risks={len(risks)}）"]
    if failed:
        detail_parts.append("失败: " + ", ".join(failed))
    if forbidden_hits:
        detail_parts.append("命中禁用串: " + ", ".join(forbidden_hits))
    if missing_hits:
        detail_parts.append("缺失责任人/关键词: " + ", ".join(missing_hits))
    if missing_types:
        detail_parts.append("缺失风险类型: " + ", ".join(missing_types))

    return {
        "score": round(score, 6),
        "passed": passed,
        "detail": "；".join(detail_parts),
        "evidence": {
            "answer_source": source,
            "gates": gates,
            "failed_gates": failed,
            "n_actions": len(actions),
            "n_risks": len(risks),
            "risk_types": risk_types,
            "missing_action_hits": missing_hits,
            "missing_risk_types": missing_types,
            "bad_due_dates": bad_due,
            "fabricated_owners": fabricated_owners,
            "forbidden_hits": forbidden_hits,
            "missing_sections": missing_sections,
            "email_chars": len(email.strip()),
        },
    }


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        print(json.dumps({"score": 0.0, "passed": False, "detail": f"非法输入 JSON: {exc}", "evidence": {}}, ensure_ascii=False))
        return 0
    if not isinstance(payload, dict):
        print(json.dumps({"score": 0.0, "passed": False, "detail": "输入必须是 JSON 对象", "evidence": {}}, ensure_ascii=False))
        return 0
    result = evaluate(payload)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
