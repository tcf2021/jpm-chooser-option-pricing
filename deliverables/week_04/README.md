# 第四周｜JPM 普通期权验证与选择权估值

[周报](../../reports/week_04.md) · [PDF](../../reports/week_04.pdf) · [验证 Notebook](../../notebooks/04_validation.ipynb) · [输入参数](../../config/week_04.json) · [复跑步骤](../../README.md#week4)

金额均为美元/股。报价误差按模型减普通期权买卖中间价计算，排序只适用于本次样本。选择权单列两种模型的价差，没有同合约的 OTC 成交标签。

## 1　按日期核对第三周的 BSM

我在 2019–2024 年取每月第一个交易日、每周首次前日 VIX ≥ 40 的交易日、相邻两次有效公告情绪分数变动至少 0.10 的交易日，以及 2024-12-31。共 100 个不同日期。[DoltHub](https://www.dolthub.com/repositories/post-no-preference/options) 返回其中 54 天的 6,400 条报价。按双边价、剩余 14–60 天、K/S 在 0.9–1.1、相对价差不超过 25%、虚值方向筛选，余 905 条。涨跌都用第三周日表的普通收盘价、滞后利率、已除息的四季股息及当日历史波动率。日线和报价只有日期对齐，不能推断逐笔时刻相同。

| 文件位置 | 文件功能 |
|---|---|
| [calendar.csv](calendar.csv) | 抽样标志、原始条数、筛后条数、股票及历史特征。原始条数 0 表示本次未取到。 |
| [screen_history.csv](screen_history.csv)、[screen_chain.csv](screen_chain.csv) | 各步筛选前后的笔数。报价倒挂、零买价与缺失值不参与估值。 |
| [bsm_baseline.csv](bsm_baseline.csv)、[by_day.csv](by_day.csv) | 按合约等权统计各窗口和分组，另列逐日指标。bias 为有符号均差，pct_mae 为每笔绝对误差除以股价后取均值再乘 100，inside 为模型价在买卖区间内的比例。 |
| [contrasts.csv](contrasts.csv) | 每日等权的组间差。按组有放回重抽 5,000 次，种子 401。新闻对照为未触发大幅变化的月初样本，包含无公告日。限制对照还限定同一组年份和 VIX < 30。 |

![按前日 VIX 比较三种窗口](regime.png)
![按日抽样，圆点为差值，横线为分位区间](contrasts.png)

## 2　单日留出两个到期日

使用已保存的 2026-12-09 [JPM 快照](https://finance.yahoo.com/quote/JPM/options/)。股票 313.77，标的时间 16:09:27 UTC。年利率按 [DGS1](https://fred.stlouisfed.org/series/DGS1) 前日 4.71% 换为连续年率，年股息率近似为 [已宣布的季度股息](https://www.jpmorganchase.com/ir/news/2026/jpmc-declares-common-stock-dividend-12-08) 1.65 × 4 / 313.77。报价按 60–420 天、K/S 在 0.8–1.2、相对价差 ≤ 25%、成交量 ≥ 1、持仓量 ≥ 10 及虚值方向筛选。只用 4 个期限合计 63 条报价作等权价格最小二乘。完整保留 2027-06-17 和 2027-12-17 两个期限的 32 条作为测试，期限用实际天数除以 365。

| 文件位置 | 文件功能 |
|---|---|
| [parameters.csv](parameters.csv)、[starts.csv](starts.csv) | BSM 常数波动率与 Heston 五参数，三组起点的迭代次数及训练误差。 |
| [mesh.csv](mesh.csv) | 合约期限、方向、执行价、样本用途与两种模型价格。 |
| [validation.csv](validation.csv)、[paired.csv](paired.csv) | 拟合、测试、方向及期限的误差和两模型逐笔比较。 |
| [fd_check.csv](fd_check.csv) | 两种有限差分网格的最大差及切换行权、股息假设后的平均变化。 |

![同样本下的留出误差](holdout.png)
![模型参数固定，考察行权与股息处理](exercise.png)

## 3　选择权与运行记录

[chooser.csv](chooser.csv) 含五档执行价、五个选择日、三种步数。每档步数模拟 12 万条 Heston 路径，重复使用相同路径比较合约。gap 为 Heston 积分减 BSM，mc_error 为模拟减积分，call_share 是风险中性路径中选择看涨的比例。价差不是成交误差。K = 150 超出本次拟合范围，只作原论文执行价下的外推检查。

![选择时间的影响](t1.png)

[benchmark.csv](benchmark.csv) · [rounds.csv](rounds.csv) · [timings.csv](timings.csv) · [tests.txt](tests.txt)。计时涵盖生成股票与方差路径、锁定方向、折现和求均值，不含网络请求、磁盘、拟合和等待线程调度的时间。吞吐量按整轮墙钟时间计。
