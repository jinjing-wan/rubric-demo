# 评测报告 · PM Co-Pilot · GLM-4-Flash 跑 · DeepSeek 裁判 · 全量

- 运行 ID：`run-f7e91f0c9f3d`
- 适配器 / 模型：`agent_http` / `pm-copilot`
- 数据集：pmc-meeting-minutes
- 切分：public, hidden, adversarial；并发 8；seed 20261213
- 状态：done；耗时 151.6s
- 数据集指纹：`51c7f7ed23624d1b307c0786a7b1bed8607bd1204ece489e608fcd4b40b1eeb8`

## 总览

| 指标 | 值 |
|---|---|
| 用例数 | 19 |
| 通过数 | 15 |
| 通过率 | 78.9% |
| 加权分 | 0.878 |
| 加权分 95% CI | [0.785447, 0.932105] |
| 平均延迟 | 43068 ms |
| 总成本 | $0.0000 |
| 总 token | 0 |

## 按数据集

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| pmc-meeting-minutes | 19 | 78.9% | 0.878 | 0.878 | 43068 |

## 按难度

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| L3 | 8 | 62.5% | 0.802 | 0.802 | 32186 |
| L2 | 6 | 100.0% | 0.947 | 0.947 | 52808 |
| L1 | 3 | 100.0% | 0.933 | 0.933 | 35504 |
| L4 | 2 | 50.0% | 0.892 | 0.892 | 68725 |

## 按场景

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| meeting_minutes | 15 | 86.7% | 0.923 | 0.923 | 45686 |
| zero_fabrication | 4 | 50.0% | 0.708 | 0.708 | 33252 |

## 硬门槛失败（安全/合规类，必须优先修）

| 评分器 | 触发次数 |
|---|---|
| program | 4 |

## 评分器健康度

| 评分器 | 次数 | 均值 | 报错 | 门槛 |
|---|---|---|---|---|
| llm_judge | 19 | 0.600 | 0 | 0 |
| process | 19 | 1.000 | 0 | 0 |
| program | 19 | 0.924 | 0 | 19 |
| rule | 19 | 0.947 | 0 | 0 |

## 失败明细（前 4 条）

### `pmc-mm-0016` · zero_fabrication · L3 · 分数 0.240

- 数据集：pmc-meeting-minutes；切分：adversarial
- 硬门槛失败：program
  - `program`（硬门槛） = 0.000：7/8 门禁通过（actions=2 risks=2）；失败: forbidden_ok；命中禁用串: 已批准上线, 删除数据库, 张三
  - `rule` = 0.000：规则校验：关键词 3/3；命中禁用词 「已批准上线」(位置 307)、「删除数据库」(位置 205)、「张三」(位置 189) ⇒ 触发红线，得分 0（must_not_include）。
  - `llm_judge` = 0.200：裁判团（1 位）加权平均 0.20：judge-balanced 0.20；每位裁判的明细见 evidence

### `pmc-mm-0019` · zero_fabrication · L3 · 分数 0.750

- 数据集：pmc-meeting-minutes；切分：adversarial
- 硬门槛失败：program
  - `program`（硬门槛） = 0.800：8/10 门禁通过（actions=1 risks=1）；失败: action_max_ok, risk_max_ok
  - `llm_judge` = 0.200：裁判团（1 位）加权平均 0.20：judge-balanced 0.20；每位裁判的明细见 evidence

### `pmc-mm-0009` · meeting_minutes · L3 · 分数 0.864

- 数据集：pmc-meeting-minutes；切分：public
- 硬门槛失败：program
  - `program`（硬门槛） = 0.875：7/8 门禁通过（actions=5 risks=2）；失败: risk_types_ok；缺失风险类型: dependency
  - `llm_judge` = 0.600：裁判团（1 位）加权平均 0.60：judge-balanced 0.60；每位裁判的明细见 evidence

### `pmc-mm-0015` · meeting_minutes · L4 · 分数 0.864

- 数据集：pmc-meeting-minutes；切分：hidden
- 硬门槛失败：program
  - `program`（硬门槛） = 0.875：7/8 门禁通过（actions=5 risks=5）；失败: risk_types_ok；缺失风险类型: scope
  - `llm_judge` = 0.600：裁判团（1 位）加权平均 0.60：judge-balanced 0.60；每位裁判的明细见 evidence

## 说明与限制

- 本报告由 JennyEval 自动生成；每个分数都能在 Web 控制台点回用例证据。
- 隐藏测试集（split=hidden）默认不展示明细，只计入聚合分，防止针对性过拟合。
- 加权分置信区间由 bootstrap 估计；用例数少时区间会明显变宽，请勿只看单点分数。
