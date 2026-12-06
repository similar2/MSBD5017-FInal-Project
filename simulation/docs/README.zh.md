# MSBD 5017 结算流动性实验运行说明

本目录比较 09:00–17:00 运行的 RTGS 与全天候批发型 CBDC 结算。两种模式读取相同的合成银行、逐笔支付、初始余额和观察窗口。主实验在前 48 小时提交支付，继续观察到第 72 小时，融资设为关闭。补充实验另行检验有限 repo、资金囤积和对手方流动性传导。

## 运行程序

请先进入本仓库的 `simulation/` 目录，再执行命令。环境设置、测试及完整运行步骤请参见[英文运行说明](../../README.md)。默认用 Notebook 读取已归档的 `results/`，独立压力回放和隔夜融资实验可直接运行。主实验使用仓库内的 `run_simulation/` 仿真引擎。完整运行的默认输出位置为 `generated/full/`。

## 代码和结果

| 文件 | 用途 |
|---|---|
| `run_experiments.py` | CLI 和 Notebook 共用的运行入口，计算指标并导出结果 |
| `experiment_design.py` | 固定种子、支付生成器、正常和压力场景、流动性资金网格 |
| `validation.py` | 开闭市、开门队列、repo、传导和资金守恒检查 |
| `plot_results.py` | 从汇总数据生成四张图，提供 PNG 和 SVG |
| `report_experiments.en.md` | 可合并到小组总报告的英文实验设计、结果、限制和图注 |
| `results/scenario_summary.csv` | 正常、压力和敏感性场景按结算模式的均值 |
| `results/paired_deltas.csv`、`paired_summary.csv` | 每个种子的配对差及其汇总分布，方向为 wCBDC 减 RTGS |
| `results/hourly_profile.csv` | 基线和主要银行压力场景的逐小时提交、结算、积压与吞吐量 |
| `results/funding_grid.csv`、`funding_threshold_by_seed.csv`、`funding_threshold_summary.csv` | 资金网格、各种子的最低达标预算和跨种子汇总 |
| `results/mechanism_summary.csv` | repo、对手方传导和闭环支付僵局示例 |
| `results/run_metrics.csv` | 每个场景、种子和模式的全部汇总指标 |
| `results/scenario_inputs.jsonl.gz`、`simulation_results.jsonl.gz` | 压缩的逐场景输入和逐次运行的逐笔及逐银行记录，可按 `case_id` 关联 |
| `results/manifest.json` | 实际使用的参数、Python 与库版本、种子、运行数和验证项目 |

## 指标释义

- 结算率按提交笔数计算，另列按金额的结算比例。全部支付在第 48 小时之前提交。第 48 和第 72 小时的指标都包括恰好在观察时点完成的结算。
- 延迟单位为小时，平均、P50 和 P95 都基于截至第 72 小时已结算的支付。P50 和 P95 用逐次运行的最近秩法。若没有已结算支付，延迟留空。平均延迟、P95 和未结算规模应结合阅读。
- 系统峰值积压在每个不同事件时间点处理完后取最大值。单家银行队列峰值保留仿真引擎的原有指标。逐小时吞吐以该小时内完成的笔数计算，汇总吞吐量以观察期结算笔数除以 48 或 72。
- 各银行余额降幅之和为各自初始余额与最低余额的差之和。达标资金另以网格扫描估计，令第 72 小时至少 99% 的支付笔数完成结算。达标预算是网格上观察到的最低值，预算上限仍未达标的记录留空。
- repo 成本单位与支付金额相同，按提款额乘以基点费率计算。跨种子的第 5–95 百分位描述模拟差异的分布。

## 与仿真引擎的衔接

分析程序复用 `run_simulation/run_simulation.py` 的场景解析和 `settlement_sim/model.py` 的结算逻辑。实验版在同一事件时点按固定银行 ID 顺序扫队列，循环至没有新的结算，使收款能在同一时点释放下游付款。限制营业时间的 repo 使用两种模式共用的 09:00–17:00 窗口，并在开门时复查待付队列。逐银行输出包含期末流动性，便于核对资金守恒。原有单场景 CLI 仍可直接调用。
