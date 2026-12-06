# 结算流动性仿真

本项目是小组项目中成员1负责的仿真模块，用于比较 RTGS 式结算与 24/7 批发型央行数字货币（wCBDC）结算。模型使用合成银行和支付数据，不处理真实资金、身份或机密数据。

## 环境要求

- Python 3.10 或更高版本
- 仅使用 Python 标准库，无需安装第三方依赖

## 运行仿真

在项目根目录打开 PowerShell，运行以下命令：

```powershell
# 基线：RTGS
python run_simulation.py scenarios/baseline.json --output output/baseline_rtgs.json

# 基线：24/7 wCBDC
python run_simulation.py scenarios/baseline.json --mode cbdc_24_7 --output output/baseline_cbdc.json

# 流动性囤积压力场景：RTGS 与 24/7 wCBDC
python run_simulation.py scenarios/stress_liquidity_hoarding.json --output output/stress_rtgs.json
python run_simulation.py scenarios/stress_liquidity_hoarding.json --mode cbdc_24_7 --output output/stress_cbdc.json

# 有限 repo 融资场景
python run_simulation.py scenarios/repo_funding.json --output output/repo_100bps.json

# 对手方流动性级联场景
python run_simulation.py scenarios/contagion.json --output output/contagion.json
```

运行后，终端会显示主要指标摘要。指定 `--output` 时，还会保存完整 JSON 结果，包括逐笔支付记录和逐银行指标，可供实验 Notebook 读取。

比较 repo 利率时，复制 `scenarios/repo_funding.json`，修改 `funding.cost_bps`（例如分别设置为 100 和 500），再用 `--output` 指定不同结果文件运行。repo 融资金额和成本会列在输出指标中。

## 场景配置

场景文件使用 JSON 格式。可以复制现有文件，调整参数来创建新场景。

| 配置项 | 含义 |
| --- | --- |
| `mode` | 结算模式：`rtgs` 或 `cbdc_24_7` |
| `horizon_hours` | 仿真时长，单位为小时 |
| `banks` | 参与银行及各银行初始流动性 |
| `payments` | 支付列表；`timestamp` 为仿真开始后的小时数，包含付款方、收款方和金额 |
| `opening_hour` / `closing_hour` | RTGS 的营业时间窗口；24/7 wCBDC 模式不受此窗口限制 |
| `queue_retry_hours` | 支付队列的重试间隔 |
| `funding.enabled` | 是否启用私人 repo 融资 |
| `funding.limit_per_bank` | 单家银行的 repo 融资上限 |
| `funding.lender_pool` | repo 放款资金池总量 |
| `funding.cost_bps` | 融资成本，单位为基点（bps） |
| `funding.business_hours_only` | repo 融资是否仅限营业时间 |
| `funding.overnight_access` | 是否允许隔夜获取 repo 流动性；基线设为 `false` |
| `funding.hoarding_banks` | 囤积流动性的银行名单；这些银行停止向 repo 资金池供给流动性 |
| `funding.lender_banks` | 可选的放款银行名单，用于限制 repo 资金池的比例计算范围 |

若不设置 `initial_available_repo_pool`，可用 repo 资金池将按非囤积放款银行的初始流动性比例缩减。启用 `funding` 后，系统仍会遵守营业时间和隔夜融资规则。

支付时间表是确定性的：相同配置重复运行会产生相同结果。仿真事件按照时间戳、支付优先级和插入顺序处理。

## 输出指标

结果包含以下指标：

- 结算支付数量、未结算支付数量、结算率和已结算金额
- 平均结算延迟、P95 结算延迟、队列最大长度和每小时吞吐量
- 峰值流动性需求、repo 融资金额、融资成本和资金池剩余量
- 每笔支付的状态、排队原因、尝试次数及结算时间
- 每家银行的最低流动性、收付数量、排队和未结算数量
- `contagion_events`：银行在仍有待收款项时因流动性不足而排队的次数，用于观察支付延迟的对手方溢出

`contagion.json` 提供一个独立的级联示例：一家银行的流动性短缺延迟其出账，继而使交易对手的待收款无法及时到账，导致对手方自己的支付也进入队列。该指标用于展示一阶流动性传导，不代表银行违约。

## 模型假设与限制

支付结算时，付款银行流动性扣减与收款银行流动性增加同时发生。RTGS 在营业时间外不处理支付，支付会排队；营业时间内若付款银行流动性不足，支付会等待并按配置的间隔重试。24/7 wCBDC 持续处理支付，但仍受银行可用流动性约束，并不假设流动性无限。

模型未详细刻画抵押品资格、央行日间信贷、支付报文、法律最终性和内生支付生成机制。因此，本模型用于不同结算安排的可复现实验比较，不应用于实际运营风险评估或政策参数校准。
