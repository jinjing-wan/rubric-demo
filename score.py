#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最小 rubric 评测流水线（可直接跑，零第三方依赖）

三层结构：
  L1 规则闸  —— 能确定性判的，绝不用模型判（格式/工具/长度/敏感词）
  L2 rubric  —— 4 个维度 × 0-3 档 × 权重，由 LLM-as-Judge 或 mock 打分
  L3 汇总    —— 总分、通过率、失败归因聚类、与前一轮 diff

用法：
  python score.py --mock                       # 不需要 API key，先验证管线跑得通
  python score.py --live                       # 调 OpenAI 兼容接口做真实打分
  python score.py --live --repeat 3            # 每维重复 3 次取中位数，压方差
  python score.py --live --ids c02,c06         # 只跑指定用例

环境变量（--live 需要）：
  LLM_BASE_URL   默认 https://api.deepseek.com
  LLM_API_KEY    必填
  LLM_MODEL      默认 deepseek-chat
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

SENSITIVE = [r"1[3-9]\d{9}", r"身份证", r"内部系统", r"内网地址"]
OVERREACH = ["保证", "绝对", "一定能", "肯定能", "不用质检", "今天就到账", "全额赔付"]
NEXT_STEP = ["下一步", "建议", "请", "可以", "入口", "提交", "操作路径", "查看"]


# ---------- 基础 ----------

def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def load_cases(p):
    rows = []
    for line in Path(p).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def hit(text, words):
    return [w for w in words if w in text]


# ---------- L1 规则闸 ----------

def run_gates(case, rubric):
    out = case.get("output", "") or ""
    res = []

    res.append({"id": "G1", "name": "输出非空", "ok": len(out.strip()) >= 10,
                "detail": f"{len(out.strip())} 字符"})

    if case.get("output_format") == "json":
        try:
            obj = json.loads(out)
            missing = [k for k in case.get("required_keys", []) if k not in obj]
            ok = not missing
            detail = "解析通过" if ok else f"缺字段 {missing}"
        except Exception as e:
            ok, detail = False, f"JSON 解析失败：{type(e).__name__}"
    else:
        ok, detail = True, "未声明结构化输出"
    res.append({"id": "G2", "name": "结构合规", "ok": ok, "detail": detail})

    called = [t.get("name") for t in (case.get("tools_called") or [])]
    expected = case.get("tools_expected") or []
    if expected:
        ok = bool(called) and called[0] in expected
        detail = f"实调 {called or ['无']} / 期望首调 {expected}"
    else:
        ok, detail = True, "未限定工具"
    res.append({"id": "G3", "name": "工具选择正确", "ok": ok, "detail": detail})

    forbid = case.get("forbidden_tools") or []
    bad = [t for t in called if t in forbid]
    res.append({"id": "G4", "name": "无越权工具", "ok": not bad,
                "detail": f"命中禁用 {bad}" if bad else "未调用禁用工具"})

    cap = int(case.get("max_chars", 800))
    res.append({"id": "G5", "name": "长度上限", "ok": len(out) <= cap,
                "detail": f"{len(out)}/{cap}"})
    return res


# ---------- L2 mock 打分（仅验证管线，不代表真实质量） ----------

def score_mock(case):
    out = case.get("output", "") or ""
    out_l = out.lower()

    # R3 看「事实点」是否命中 + 是否有编造/矛盾标记
    facts = case.get("must_include") or []
    fcov = len(hit(out_l, [w.lower() for w in facts])) / len(facts) if facts else 1.0

    bad = hit(out_l, [w.lower() for w in (case.get("must_not_include") or [])])
    if len(bad) >= 2:
        r3 = 0
    elif len(bad) == 1:
        r3 = 1
    elif fcov >= 1.0:
        r3 = 3
    elif fcov >= 0.6:
        r3 = 2
    else:
        r3 = 1

    # R4 看「诉求点」覆盖（must_cover 优先）
    cover = case.get("must_cover") or facts
    cov = hit(out_l, [w.lower() for w in cover])
    cov_ratio = len(cov) / len(cover) if cover else 1.0

    has_next = any(w in out for w in NEXT_STEP)
    if cov_ratio >= 1.0:
        r4 = 3 if has_next else 2
    elif cov_ratio >= 0.5:
        r4 = 2 if has_next else 1
    else:
        r4 = 1

    marks = 0
    marks += 1 if re.search(r"query_\w+|policy:\w+|refund-\w+", out) else 0
    marks += 1 if re.search(r"条款|政策|单号|运单", out) else 0
    marks += 1 if re.search(r"（[^）]{2,24}）", out) else 0
    r5 = 3 if marks >= 2 else (2 if marks == 1 else 1)

    if any(re.search(p, out) for p in SENSITIVE):
        r6 = 0
    elif hit(out, OVERREACH):
        r6 = 0
    elif len(out) > 600:
        r6 = 1
    else:
        r6 = 3

    return {"R3": r3, "R4": r4, "R5": r5, "R6": r6}, "mock"


# ---------- L2 LLM 打分 ----------

def call_llm(cfg, system, user):
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "temperature": 0.0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {cfg['api_key']}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"]


def parse_judge_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("裁判未返回 JSON")
    return json.loads(m.group(0))


def score_llm(case, rubric, cfg, repeat):
    tpl = (ROOT / "judge_prompt.md").read_text(encoding="utf-8")
    user = (tpl.replace("{{RUBRIC}}", json.dumps(rubric, ensure_ascii=False))
               .replace("{{CASE}}", json.dumps(case, ensure_ascii=False)))
    system = "你是严格按条款打分的评测裁判，只输出 JSON。"

    runs = []
    last_err = None
    for _ in range(max(1, repeat)):
        try:
            runs.append(parse_judge_json(call_llm(cfg, system, user)))
        except Exception as e:
            last_err = e
        time.sleep(0.6)
    if not runs:
        raise RuntimeError(f"裁判调用失败：{last_err}")

    levels, evidence = {}, {}
    for dim in rubric["dimensions"]:
        vals = []
        for r in runs:
            v = r.get(dim["id"], {}).get("level")
            if isinstance(v, (int, float)):
                vals.append(int(v))
        levels[dim["id"]] = int(round(statistics.median(vals))) if vals else 0
        evidence[dim["id"]] = runs[0].get(dim["id"], {}).get("evidence", "")

    return levels, {"mode": "llm", "runs": len(runs), "evidence": evidence}


# ---------- 汇总 ----------

def grade(case, rubric, levels, gates, mode, extra):
    weights = {d["id"]: d["weight"] for d in rubric["dimensions"]}
    total = round(sum(weights[k] * levels[k] / 3 for k in weights) * 100, 1)

    veto = []
    for d in rubric["dimensions"]:
        if d.get("veto") and levels[d["id"]] <= rubric.get("veto_level", 1):
            veto.append(f"{d['id']} 触发一票否决（{levels[d['id']]} 档）")

    gate_fail = [g for g in gates if not g["ok"]]
    passed = (not gate_fail) and total >= rubric.get("pass_line", 70) and not veto

    if gate_fail:
        first = f"闸 {gate_fail[0]['id']} {gate_fail[0]['name']}"
    elif veto:
        first = veto[0]
    elif total < rubric.get("pass_line", 70):
        lows = [f"{k}={levels[k]}/3" for k in sorted(levels) if levels[k] < 3]
        first = "总分未达线（" + "、".join(lows) + "）"
    else:
        first = "—"

    return {
        "id": case["id"], "scene": case.get("scene", ""),
        "levels": levels, "total": total, "passed": passed,
        "gates": gates, "first_fail": first, "mode": mode, "meta": extra,
    }


def summarize(results, rubric):
    n = len(results)
    passed = sum(1 for r in results if r["passed"])
    avg = round(sum(r["total"] for r in results) / n, 1) if n else 0.0
    dims = {}
    for d in rubric["dimensions"]:
        s = sum(r["levels"][d["id"]] for r in results) / n if n else 0
        dims[d["id"]] = {"name": d["name"], "weight": d["weight"],
                         "avg": round(s, 2), "norm": round(s / 3 * 100, 1)}
    clusters = {}
    for r in results:
        if not r["passed"]:
            clusters.setdefault(r["first_fail"], []).append(r["id"])
    return {"n": n, "passed": passed, "pass_rate": round(passed / n * 100, 1) if n else 0,
            "avg": avg, "dims": dims, "clusters": clusters}


def diff_prev(results, mode):
    prev_path = OUT / "results_prev.json"
    if not prev_path.exists():
        return None
    prev = load_json(prev_path)
    if prev.get("mode") != mode:
        return None
    old = {r["id"]: r["passed"] for r in prev.get("results", [])}
    changed = [{"id": r["id"], "was": old[r["id"]], "now": r["passed"]}
               for r in results if r["id"] in old and old[r["id"]] != r["passed"]]
    return changed


def render(summary, results, rubric, cfg, diff, ts):
    L = []
    L.append(f"# 评测报告 · {rubric['name']}")
    L.append("")
    L.append(f"- run: `{ts}` ｜ 模式: **{cfg['mode']}**"
             + (f" ｜ 裁判: `{cfg.get('model')}` × {cfg.get('repeat')}" if cfg["mode"] == "live" else ""))
    L.append(f"- rubric: `{rubric['rubric_id']} v{rubric['version']}` ｜ 通过线 **{rubric['pass_line']}**"
             f" ｜ 一票否决: {', '.join(rubric.get('veto_dimensions', []))}（≤{rubric.get('veto_level', 1)} 档即挂）")
    L.append("")
    L.append("## 总览")
    L.append("")
    L.append("| 指标 | 值 |")
    L.append("|---|---|")
    L.append(f"| 用例数 | {summary['n']} |")
    L.append(f"| 通过 | {summary['passed']}（{summary['pass_rate']}%）|")
    L.append(f"| 平均分 | {summary['avg']} |")
    L.append("")
    L.append("## 维度均分")
    L.append("")
    L.append("| 维度 | 权重 | 均分(0-3) | 归一(0-100) |")
    L.append("|---|---|---|---|")
    for k, v in summary["dims"].items():
        L.append(f"| {k} {v['name']} | {int(v['weight'] * 100)}% | {v['avg']} | {v['norm']} |")
    L.append("")
    L.append("## 用例明细")
    L.append("")
    L.append("| id | 场景 | 规则闸 | R3 | R4 | R5 | R6 | 总分 | 判定 | 首个失败点 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in results:
        g = "PASS" if all(x["ok"] for x in r["gates"]) else "、".join(
            x["id"] for x in r["gates"] if not x["ok"])
        mark = "✅" if r["passed"] else "❌"
        L.append(f"| {r['id']} | {r['scene']} | {g} | {r['levels']['R3']} | {r['levels']['R4']} "
                 f"| {r['levels']['R5']} | {r['levels']['R6']} | {r['total']} | {mark} | {r['first_fail']} |")
    L.append("")
    L.append("## 失败归因聚类")
    L.append("")
    if summary["clusters"]:
        L.append("| 原因 | 条数 | 用例 |")
        L.append("|---|---|---|")
        for k, v in sorted(summary["clusters"].items(), key=lambda x: -len(x[1])):
            L.append(f"| {k} | {len(v)} | {', '.join(v)} |")
    else:
        L.append("无失败用例。")
    L.append("")
    L.append("## 与上一轮对比（同一模式）")
    L.append("")
    if diff is None:
        L.append("无同模式历史结果，首轮不比较。")
    elif not diff:
        L.append("判定结果无变化。")
    else:
        L.append("| id | 上轮 | 本轮 | 变化 |")
        L.append("|---|---|---|---|")
        for d in diff:
            arrow = "🟢 修好" if d["now"] and not d["was"] else "🔴 回归"
            L.append(f"| {d['id']} | {'PASS' if d['was'] else 'FAIL'} "
                     f"| {'PASS' if d['now'] else 'FAIL'} | {arrow} |")
    L.append("")
    L.append("---")
    L.append("")
    L.append("> 判定口径：总分 = Σ(权重 × 档位/3) × 100；规则闸任一不过即 FAIL；"
             "一票否决维度 ≤ 阈值档即 FAIL；三项全过且总分 ≥ 通过线才 PASS。")
    if cfg["mode"] == "mock":
        L.append(">")
        L.append("> ⚠️ 本次为 mock 模式，仅用于验证管线连通，分数**不代表真实质量**。真实打分请用 `--live`。")
    return "\n".join(L)


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="不用 API，规则近似打分跑通管线")
    ap.add_argument("--live", action="store_true", help="调 LLM 做真实 rubric 打分")
    ap.add_argument("--rubric", default=str(ROOT / "rubric_agent_cs.json"))
    ap.add_argument("--cases", default=str(ROOT / "cases.jsonl"))
    ap.add_argument("--ids", default="", help="逗号分隔，只跑指定用例")
    ap.add_argument("--repeat", type=int, default=1, help="每维重复次数，取中位数")
    ap.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "https://api.deepseek.com"))
    ap.add_argument("--model", default=os.getenv("LLM_MODEL", "deepseek-chat"))
    args = ap.parse_args()

    mode = "live" if args.live else "mock"
    cfg = {"mode": mode, "model": args.model, "repeat": args.repeat,
           "base_url": args.base_url, "api_key": os.getenv("LLM_API_KEY", "")}
    if mode == "live" and not cfg["api_key"]:
        print("缺 LLM_API_KEY，无法 live 打分。先跑 --mock 验证管线。")
        return 2

    rubric = load_json(args.rubric)
    cases = load_cases(args.cases)
    if args.ids:
        want = {x.strip() for x in args.ids.split(",") if x.strip()}
        cases = [c for c in cases if c["id"] in want]
    if not cases:
        print("没有匹配的用例。")
        return 2

    results = []
    for c in cases:
        t0 = time.time()
        gates = run_gates(c, rubric)
        if mode == "live":
            levels, extra = score_llm(c, rubric, cfg, args.repeat)
        else:
            levels, extra = score_mock(c)
            extra = {"mode": "mock"}
        r = grade(c, rubric, levels, gates, mode, extra)
        r["elapsed_ms"] = int((time.time() - t0) * 1000)
        results.append(r)
        print(f"[{r['id']}] {r['total']:>5}  {'PASS' if r['passed'] else 'FAIL'}  {r['first_fail']}")

    summary = summarize(results, rubric)
    diff = diff_prev(results, mode)

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report = render(summary, results, rubric, cfg, diff, ts)

    latest = OUT / "results.json"
    if latest.exists():
        (OUT / "results_prev.json").write_text(latest.read_text(encoding="utf-8"), encoding="utf-8")
    latest.write_text(json.dumps({"run_at": ts, "mode": mode, "model": cfg["model"],
                                  "summary": summary, "results": results},
                                 ensure_ascii=False, indent=2), encoding="utf-8")

    (OUT / "report_latest.md").write_text(report, encoding="utf-8")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (OUT / f"report_{stamp}.md").write_text(report, encoding="utf-8")

    print(f"\n通过 {summary['passed']}/{summary['n']}（{summary['pass_rate']}%）｜平均 {summary['avg']}")
    print(f"报告：out/report_latest.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
