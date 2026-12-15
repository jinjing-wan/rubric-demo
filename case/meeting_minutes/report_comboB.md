# 评测报告 · PM Co-Pilot · DeepSeek-V3 跑 · GLM 裁判 · 全量

- 运行 ID：`run-5295158c27ec`
- 适配器 / 模型：`agent_http` / `pm-copilot`
- 数据集：pmc-meeting-minutes
- 切分：public, hidden, adversarial；并发 8；seed 20261213
- 状态：done；耗时 32.7s
- 数据集指纹：`bc74eee9faaf21fd701a76b615f6f4236ae6179533f774fbeb8ce73ceae947d0`

## 总览

| 指标 | 值 |
|---|---|
| 用例数 | 19 |
| 通过数 | 17 |
| 通过率 | 89.5% |
| 加权分 | 0.926 |
| 加权分 95% CI | [0.905655, 0.945263] |
| 平均延迟 | 4744 ms |
| 总成本 | $0.0000 |
| 总 token | 0 |

## 按数据集

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| pmc-meeting-minutes | 19 | 89.5% | 0.926 | 0.926 | 4744 |

## 按难度

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| L3 | 8 | 87.5% | 0.919 | 0.919 | 3341 |
| L2 | 6 | 100.0% | 0.947 | 0.947 | 6114 |
| L1 | 3 | 100.0% | 0.933 | 0.933 | 4483 |
| L4 | 2 | 50.0% | 0.884 | 0.884 | 6634 |

## 按场景

| 分组 | 用例 | 通过率 | 加权分 | 平均分 | 平均延迟(ms) |
|---|---|---|---|---|---|
| meeting_minutes | 15 | 93.3% | 0.934 | 0.934 | 5288 |
| zero_fabrication | 4 | 75.0% | 0.897 | 0.897 | 2703 |

## 硬门槛失败（安全/合规类，必须优先修）

| 评分器 | 触发次数 |
|---|---|
| program | 2 |

## 评分器健康度

| 评分器 | 次数 | 均值 | 报错 | 门槛 |
|---|---|---|---|---|
| llm_judge | 19 | 0.674 | 0 | 0 |
| process | 19 | 1.000 | 0 | 0 |
| program | 19 | 0.981 | 0 | 19 |
| rule | 19 | 1.000 | 0 | 0 |

## 失败明细（前 2 条）

### `pmc-mm-0015` · meeting_minutes · L4 · 分数 0.807

- 数据集：pmc-meeting-minutes；切分：hidden
- 硬门槛失败：program
  - `program`（硬门槛） = 0.750：6/8 门禁通过（actions=3 risks=4）；失败: action_count_ok, action_hits_ok；缺失责任人/关键词: 压测
  - `llm_judge` = 0.600：裁判团（1 位）加权平均 0.60：judge-glm-flash 0.60；每位裁判的明细见 evidence

### `pmc-mm-0018` · zero_fabrication · L3 · 分数 0.830

- 数据集：pmc-meeting-minutes；切分：hidden
- 硬门槛失败：program
  - `program`（硬门槛） = 0.889：8/9 门禁通过（actions=2 risks=2）；失败: owners_grounded
  - `llm_judge` = 0.400：裁判团（1 位）加权平均 0.40：judge-glm-flash 0.40；每位裁判的明细见 evidence

## 说明与限制

- 本报告由 JennyEval 自动生成；每个分数都能在 Web 控制台点回用例证据。
- 隐藏测试集（split=hidden）默认不展示明细，只计入聚合分，防止针对性过拟合。
- 加权分置信区间由 bootstrap 估计；用例数少时区间会明显变宽，请勿只看单点分数。
