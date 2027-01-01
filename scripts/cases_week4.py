"""Inputs, acceptance criteria and measured values from the methods in tests/."""

import numpy as np

from scripts.check_week4 import validate
from scripts.chooser import european, quote
from scripts.fetch_week4 import ROOT
from scripts.heston_week4 import reference

CASES = {}


def case(short, title, inputs, boundary, expected, observed=lambda t: t.self.observed):
    if short in CASES:
        raise ValueError("Duplicate test description")
    CASES["test_" + short] = (title, inputs, boundary, expected, observed)


case(
    "yahoo_inclusive_end_and_unadjusted_prices",
    "收盘价和结束日期",
    "模拟 2024-12-30 至 31 日请求，31 日收盘 11、复权价 10.5。",
    "接口右端不包含结束日，关闭自动复权。",
    "请求截止 1 月 1 日，返回 12 月 31 日，复权价 10.5。",
    lambda t: f"返回 {t.result.iloc[0].date}，复权价 {t.result.iloc[0].adj_close}",
)
case(
    "manifest_survives_failed_refresh",
    "更新失败时保留旧文件",
    "股价 10，宏观序列缺失、4，先成功保存再让 FRED 抛错。",
    "第二次请求中途失败。",
    "首轮 3 份有效计数均为 1，重试报 ValueError，清单字节不变。",
    lambda t: (
        f"首轮 {t.result.valid.tolist()}，清单 {len(t.stored)} 字节，失败后比对相同"
    ),
)
case(
    "alpha_compares_matching_dates_and_plain_close",
    "跨来源核价",
    "两日价格为 10.50、11，另一来源只返回首日 10.50。",
    "日期部分重合，只按普通收盘价。",
    "只留下 1 日，价差 0。",
    lambda t: f"差额序列 {t.result.difference_usd.tolist()}",
)
case(
    "expected_features_and_calendar",
    "特征和日期完整性",
    "读归档日线并计算全量特征。",
    "剔除预热缺失后检查有限值，交易日不可重复。",
    "1,761 日有序，至少 10 个不同特征，利率补值 13 次。",
    lambda t: (
        f"{len(t.self.panel)} 日，补值 {t.self.panel.rate_filled.sum()} 次，日期唯一"
    ),
)
case(
    "rates_look_back_only_and_stop_after_three_gaps",
    "利率缺口限制",
    "利率百分数 [空,2,空,空,空,空,8,9]，滞后一期。",
    "首日空缺和连续第 4 个缺失值。",
    "小数为 [空,空,.02,.02,.02,.02,空,.08]，只补 3 次。",
    lambda t: str(t.sample.rate_decimal.round(3).tolist()),
)
case(
    "log_volatility_has_full_window",
    "波动率最短窗口",
    "前 21 个复权收盘价取对数，20 个差分，样本标准差乘 √252。",
    "只有 20 个价格时少一条收益率。",
    "前 20 行为空，第 21 行与手算一致至 7 位小数。",
    lambda t: f"首个 20 日波动率 {t.self.panel.vol_20d.iloc[20]:.9f}",
)
case(
    "prefix_does_not_use_future_rows",
    "历史截断",
    "分别用全表和前 950 行构造市场、股息和新闻特征。",
    "删除第 951 行及之后所有观测。",
    "两份结果前 950 行逐列一致。",
    lambda t: f"前 {len(t.early)} 行 × {len(t.early.columns)} 列一致",
)
case(
    "iqr_uses_prior_returns_and_retains_large_moves",
    "异常行情保留",
    "核对 large_close_moves.csv，手算 2020-03-16 前 252 日的四分位距。",
    "当日收益不参与阈值计算。",
    "全部大幅变动日标记为 1，收盘不修改，下限等于 Q1−1.5×IQR。",
    lambda t: (
        f"{len(t.moves)} 日命中，示例下限 {t.self.panel.at[t.day, 'iqr_low']:.6f}"
    ),
)
case(
    "dividends_take_effect_on_ex_date",
    "除息日切换",
    "对比 2024-10-03、10-04 两行股息。",
    "除息前一天不提前使用新数据。",
    "前日 1.15，当天同比 1.25 / 1.05 − 1。",
    lambda t: (
        f"{t.self.panel.at['2024-10-03', 'dividend_usd']:.2f}，同比 {t.self.panel.at['2024-10-04', 'div_growth_yoy']:.4%}"
    ),
)
case(
    "news_after_weekend_and_duplicate_rejection",
    "公告归属和重复记录",
    "12 月 27 日正向、29 日负向各 1 条，随后重复写入后一条。",
    "周末和没有公告的交易日。",
    "计数 [0,2,0]，首日空，中间日情绪 0.5，重复报错。",
    lambda t: (
        f"{t.df.news_count.tolist()}，第二日 {t.df.news_sentiment.iloc[1]}，重复被拒绝"
    ),
)
case(
    "repeated_writes_are_identical",
    "重复运行结果",
    "用同一归档构造并连续两次写出 features.csv。",
    "第二次重新构建，逐字节比较。",
    "两次输出完全一致。",
    lambda t: f"{len(t.first):,} 字节一致",
)

case(
    "paper_reference_parameters_and_replay",
    "论文表格复现",
    "股价 156.7，K=150，r=.0015，q=.0233，σ=.282，半年选、一年到期。",
    "含到期无支付样例。",
    "10 个方向对应论文，分币误差为 0，3 份无支付。",
    lambda t: (
        f"{len(t.table)} 份，零支付 {sum(t.table.calculated_payoff == 0)}，绝对误差 {t.table.error_cents.abs().sum()} 分"
    ),
)
case(
    "vanilla_known_price_and_parity",
    "普通期权基准",
    "S=K=100，T=1，r=5%，q=0，σ=20%。再用 3 组利率核对平价。",
    "含负利率和股息率高于利率。",
    "看涨 10.4505835722，看跌 5.5735260223，平价差符合贴现公式。",
    lambda t: "基准复算 {:.10f} / {:.10f}".format(*european(100, 100, 1, 0.05, 0, 0.2)),
)
case(
    "invalid_parameters",
    "非法合约",
    "依次设置 S=0、K=−1、r=NaN、σ=−0.1、T₁=1.1 或 −0.1、T₂=0、q=∞。",
    "额外传入 future 规则和 other 方向。",
    "8 种数值、2 种类别输入都抛出 ValueError。",
    lambda t: "10 处异常断言均通过",
)
case(
    "choice_and_tie",
    "方向临界值",
    "论文参数取 S₁=151，再对 3 组利率各取 4 个股价。",
    "恰好等于分界价或执行价时取看涨。",
    "151 按论文选涨，按平价选跌，12 次判断均等于两侧较大者。",
    lambda t: f"平价分界 {t.c.boundary:.6f}，两条规则方向相反，12 组一致",
)
case(
    "no_reselection_at_maturity",
    "到期不能改选",
    "K=150，160→120、140→180，再测试看跌 110 和看涨 190。",
    "选择后股价反向越过执行价。",
    "四个到期支付为 0、0、40、40。",
    lambda t: "四项支付相等断言通过，0 / 0 / 40 / 40",
)
case(
    "instant_choice_and_expiry",
    "选择时间端点",
    "S 依次 70、150、200，比较 T₁=0 和 T₁=1。",
    "立即选择和到期才选择。",
    "立即选取两价较大者，到期选取两价之和。",
    lambda t: f"S=200 时两端为 {t.now['chooser']:.6f} / {t.late['chooser']:.6f}",
)
case(
    "deterministic_case",
    "确定性价格",
    "论文参数把 σ 设为 0，另用 S=160、K=150、剩余时间 0。",
    "分母可能为零。",
    "选择权等于贴现资产和贴现执行价之差的绝对值。零期限支付为 10 和 0。",
    lambda t: f"选择权 {quote(t.c)['chooser']:.7f}，到期断言 10 / 0 通过",
)
case(
    "independent_integration",
    "独立数值积分",
    "论文基准，另测 r=−1%、T₁=.15 和 σ=.75、T₁=.9、S=103。",
    "补测利率等于股息率。",
    "积分和复制价格相符至 9 位小数，最优规则不低于论文规则，平息差时两者相等。",
    lambda t: (
        f"末组差 {abs(t.value['optimal'] - quote(t.c)['chooser']):.2g}，平息差时差 {abs(t.equal['paper'] - t.equal['optimal']):.2g}"
    ),
)
case(
    "seed_and_paired_statistics",
    "对偶路径统计",
    "种子 61，1,000 和 20,000 对路径，重复模拟并算配对价差。",
    "相同输入重跑，另测 r=q。",
    "误差小于 5 个标准误，路径数是配对数的 2 倍，r=q 时价差标准误为 0。",
    lambda t: (
        f"{t.optimal['paths']} 条，估值 {t.optimal['estimate']:.5f}，标准误 {t.optimal['se']:.5f}"
    ),
)
case(
    "sensitivity_directions",
    "敏感性方向",
    "单独提高 σ、K、r、q，比较相邻点两腿价格。",
    "每个相邻点都要求严格增减。",
    "看涨方向 + − + −，看跌方向 + + − +。",
    lambda t: f"{len(t.data)} 个情景，8 组方向断言通过",
)
case(
    "historical_inputs",
    "历史输入时点",
    "重建历史日表，每天取 5、20、60 日窗口。",
    "利率严格早于估值日，除息日期允许同日。",
    "5,103 行，末日 S=239.71，四季股息 4.60，利率由 4.17% 换算。",
    lambda t: (
        f"{len(t.d)} 行，S={t.end.spot:.2f}，股息 {t.end.cash4:.2f}，连续利率 {t.end.rate:.5%}"
    ),
)
case(
    "bounds_and_replication_for_every_quote",
    "复制公式与上下界",
    "逐行核对历史选择权估值，比较看涨、看跌和复制组合。",
    "上下界允许舍入差，绝对容差 1e−10。",
    "价值介于两腿较大值与两腿之和，选择增值非负。",
    lambda t: (
        f"最大复制差 {abs(t.frame.chooser - (t.frame.call + t.frame.scaled_put)).max():.3g}，最小增值 {t.frame.flexibility.min():.3g}"
    ),
)
case(
    "same_day_annual_volatility",
    "年度波动率衔接",
    "按同日逐项替换论文参数，最后加入年度波动率。",
    "各项变动必须加回总变动。",
    "末项波动率 .272589487026，变动合计等于首尾差。",
    lambda t: f"σ={t.bridge.iloc[-1].sigma:.12f}，合计 {t.bridge.change.sum():.6f}",
)
case(
    "endpoints_and_six_month_price",
    "逐月选择时间",
    "T₁ 从第 0 至第 12 个月，单独取原半年合约。",
    "首月、末月和第 6 个月。",
    "共 13 点，端点符合立即选择和到期选择恒等式，半年价与原合约一致。",
    lambda t: (
        "0 / 6 / 12 月 "
        + " / ".join(f"{x:.4f}" for x in t.self.v.value.iloc[[0, 6, 12]])
    ),
)
case(
    "decision_rule_switch_and_gain",
    "选择方向切换",
    "固定股价 151，按月比较两条规则的选择结果和价值。",
    "第 8 和 9 个月跨过临界点。",
    "先看跌后看涨，分界逐月下降，价格逐月上升，最优规则增值不小于 −1e−10。",
    lambda t: (
        f"{t.self.v.at_151[8]} → {t.self.v.at_151[9]}，最小增值 {t.self.v.rule_gap.min():.2g}"
    ),
)
case(
    "numerical_check_at_all_interior_dates",
    "积分与模拟交叉验证",
    "11 个中间月份做积分，全部 13 个月用 20,000 对路径。",
    "端点只做适用的模拟检查。",
    "积分差小于 1e−9，模拟差小于 5 个标准误。",
    lambda t: (
        f"最大积分差 {t.self.v.abs_error.iloc[1:12].max():.3g}，最大模拟偏差 {((t.self.v.mc - t.self.v.value).abs() / t.self.v.mc_se).max():.3f} 个标准误"
    ),
)
case(
    "common_path_differences_and_replicates",
    "共用路径和种子",
    "以第 6 个月为基期，每月重复 20 个种子，每次 300 对路径，另复跑 40 对。",
    "基期与自身之差。",
    "价差等于均值之差，基期标准误为零，重复同种子结果一致。",
    lambda t: (
        f"每月最少 {t.self.out['t1_repeats'].groupby('month').seed.nunique().min()} 个种子，基准标准误 {t.self.v.gap_mc_se[6]}"
    ),
)
case(
    "history_and_both_payoff_legs",
    "论文股价和到期图",
    "读 2020-01-02 至 2021-09-02 收盘表，K=150，计算到期两侧支付。",
    "S=K 时两腿都为零。",
    "422 个交易日，看涨减看跌等于 S−K。",
    lambda t: (
        f"{len(t.daily)} 日，支付恒等式最大差 {(t.cf.call - t.cf.put - t.cf.terminal + 150).abs().max():.2g}"
    ),
)
case(
    "figure_range_and_anchor_conversion",
    "原图读数和曲线方向",
    "检查图 3 至 6 的 644 个网格点及 12 个读图锚点。",
    "逐点检查相邻差分和像素换算。",
    "看涨/看跌方向依次 ++、−+、+−、−+，第 9 个看涨读数 28.6，三像素误差均为正。",
    lambda t: (
        f"{len(t.df)} 点，{len(t.readings)} 个锚点，第 9 项 {t.readings.loc[8, 'read_call']:.1f}"
    ),
)
case(
    "financials_and_pre_provision_identity",
    "财报对照",
    "读 2018 至 2020 年 JPM 和论文对应指标。",
    "逐年对账，包含拨备前利润。",
    "表格 10 行 6 列，收入减非利息开支等于拨备前利润，三年数字逐项一致。",
    lambda t: f"形状 {t.frame.shape}，三年对账通过",
)

case(
    "event_dates",
    "历史抽样日期",
    "读取月初、前日高 VIX、情绪变化及年末的并集。",
    "跨组日期不可重复，利率来源早于当日。",
    "月初 72、压力 10、情绪 19，去重后 100 日，54 日有价，6,400 条筛后 905 条。",
    lambda t: (
        f"{len(t.d)} 日，{sum(t.c.raw > 0)} 日有价，{t.c.raw.sum()} → {t.c.kept.sum()} 条"
    ),
)
case(
    "aggregate",
    "分组指标回算",
    "从逐日表、到期日表和日期表重算 4 组对照，每组抽样 5,000 次。",
    "RMSE 先平方加权，区间与均值的绝对、相对容差均 1e−9。",
    "重算表各列与归档一致。",
    lambda t: f"{len(validate(ROOT / 'deliverables/week_04'))} 行，全部列通过容差检验",
)
case(
    "whole_maturities_left_out",
    "原样本留出完整期限",
    "读取 95 条长期合约，留出 2027-06-17 和 2027-12-17 到期日。",
    "同一天到期的合约必须在同一侧，公开表不含买卖价或中间价。",
    "拟合 63、测试 32，期限交集为空。",
    lambda t: (
        f"拟合 {sum(t.x.split == 'fit')}，留出 {sum(t.x.split == 'test')}，{t.x.expiration.nunique()} 个期限"
    ),
)
case(
    "batch_reproducibility",
    "并发结果复核",
    "读原 1、2、4 线程各 6 轮 × 12 批计时记录，每批 4,096 路径。",
    "相同种子在不同线程下结果不得漂移。",
    "三档各 72 批，每个种子只对应一个价格。",
    lambda t: (
        f"{len(t.t)} 批，{t.t.seed.nunique()} 个种子，每种子最多 {t.t.groupby('seed').price.nunique().max()} 个价格"
    ),
)
case(
    "bad_quotes",
    "报价清洗",
    "8 条测试报价，包含 0 买价、倒挂、宽价差、实值、零成交和低持仓。",
    "拼接同一份报价两次，再测合约键冲突。",
    "只保留 K=310、325，首个中间价为 2.05，重复时报错。",
    lambda t: (
        f"保留 {t.x.strike.tolist()}，首个中间价 {t.x.mid.iloc[0]:.2f}，剔除 {len(t.d) - len(t.x)} 条"
    ),
)
case(
    "metrics_by_hand",
    "手算误差",
    "模型价 [1,6]，中间价 [2,4]，买卖区间 [1,3]、[3,5]。",
    "首价刚好等于买价，计为区间内。",
    "均差 .5，MAE 1.5，RMSE √2.5，区间内 50%。",
    lambda t: (
        f"均差 {t.row['bias']}，MAE {t.row['mae']}，RMSE {t.row['rmse']:.6f}，区间内 {t.row['inside']:.0%}"
    ),
)
case(
    "fourier_vs_engine",
    "Heston 两种积分",
    "从 95 份合约每隔 7 条抽一份，比较特征函数反演与 QuantLib 定价。",
    "看涨和看跌同检，仅允许绝对误差。",
    "最大绝对差不超过 1e−7 美元。",
    lambda t: f"{len(t.x)} 份，最大绝对差 {np.max(np.abs(t.a - np.array(t.b))):.3g}",
)
case(
    "static_endpoints",
    "随机波动下的时间端点",
    "K=310，一年到期，T₁=0、.25、.5、.75、1。",
    "首尾直接验证支付恒等式。",
    "首点较大腿、末点两腿之和，容许 8 位小数舍入，5 点严格上升。",
    lambda t: " → ".join(f"{x:.4f}" for x in t.v),
)
case(
    "lock_at_choice",
    "模拟中锁定方向",
    "K=100，半年价格 105 / 95。到期先取 80 / 120，再换为 120 / 80。",
    "股价反转不得事后择优。",
    "看涨占 50%，支付先 [0,0] 后 [20,20]。",
    lambda t: f"{t.ratio:.0%} 选涨，反转支付 {t.p.tolist()}，顺向支付断言通过",
)
case(
    "qe_martingale_and_mc",
    "折现均值与模拟误差",
    "K=310，半年选，一年到期，48 步，30,000 条路径，种子 4141。",
    "所有价格为正且有限，以样本标准差除 √n 计标准误。",
    "折现股价和选择权均值距理论值均小于各自 5 个标准误。",
    lambda t: (
        f"折现股价 {t.stock.mean():.5f}，模拟价 {t.pv.mean():.5f}，积分 {reference(t.c, t.self.m):.5f}"
    ),
)
case(
    "seed_and_high_variance_branch",
    "高波动分支和固定种子",
    "参数 (.01,1,.02,1.4,−.6)，S=100，r=.03，q=.01，12 步，500 路径，种子 41。",
    "方差接近零且波动较大。",
    "全部有限，完全相同的种子重跑逐元素相等。",
    lambda t: f"矩阵 {t.x.shape}，有限值 {np.isfinite(t.x).sum()}，重复一致",
)
case(
    "synthetic_calibration",
    "合成链参数拟合",
    "从 63 个训练合约每 3 个抽 1 个，用已知模型生成无噪声价格，3 组起点。",
    "可能有多组近似参数，只按价格误差验收。",
    "BSM 波动率为正，重估价最大绝对差 ≤ 2e−5。",
    lambda t: (
        f"{len(t.x)} 份，{len(t.attempts)} 组初值，最大差 {np.max(np.abs(t.x.mid - t.pred)):.3g}"
    ),
)
case(
    "cash_fd_no_exercise_loss",
    "提前行权价值下界",
    "留出集每 8 条取 1 份，分红为 0，网格参数 80，比较美式价与欧式价。",
    "数值离散可能略低于下界。",
    "两种模型的美式减欧式均不低于 −0.035 美元。",
    lambda t: (
        f"最小差 BSM {np.min(t.b - np.array(t.bs)):.6f}，Heston {np.min(t.h - t.eu):.6f}"
    ),
)
case(
    "parameters_and_invalid_grid",
    "相关系数与步数异常",
    "先令 ρ=−1，其余参数为 .04、1、.04、.2。再传 11 步、2 路径、种子 7。",
    "相关系数在开区间，步数必须能按季度分割。",
    "两次均抛出 ValueError。",
    lambda t: "2 项 ValueError 断言通过",
)

case(
    "calendar",
    "固定周三抽样",
    "从第三周日表取 2020 至 2024 年的周三。",
    "跳过休市日，不能补造交易日。",
    "258 日，递增、无重复、星期值均为 2。",
)
case(
    "date_guard",
    "拦截错误日期",
    "把标准合约的报价日改成周四 2024-01-04。",
    "真实交易日也必须符合周三规则。",
    "抛出含 calendar 的 ValueError。",
)
case(
    "screen_endpoints",
    "期限与执行价边界",
    "四笔剩余 13、14、60、61 天，K=94、90、110、104，S=100。",
    "天数两端与 K/S=.9、1.1 均取等。",
    "只留 14、60 天，对应 K=90、110。",
)
case(
    "spread_and_atm",
    "相对价差和方向",
    "买价 3.5，卖价 4.5 或 4.51，K=94、97、100，平值放入两侧。",
    "等于 25% 保留，平值只取看涨。",
    "保留 94 看跌和 100 看涨，4.51 的记录剔除。",
)
case(
    "fold_split",
    "逐个期限轮换",
    "三个到期日各 5 份，循环整组留出。",
    "不允许同一到期日跨拟合和测试。",
    "每折 10 拟合、5 测试，每条恰好测试一次。",
)
case(
    "thin_training",
    "最少拟合条数",
    "比较 10 条双期限、9 条双期限、15 条单期限。",
    "两个条件必须同时成立。",
    "仅第一组可以拟合。",
)
case(
    "bad_split",
    "拒绝错误分组",
    "标准样本依次追加重复行、另一日期、仅保留第 1 个期限。",
    "第三组请求留出不存在的第 2 个期限。",
    "三组都报 ValueError。",
)
case(
    "quote_blind",
    "测试价格隔离",
    "固定参数，5 条测试中间价从 4 改为 400，买卖价同比放大。",
    "合约和现货输入不变，仅改测试标签。",
    "两模型所有价格变化为 0，保留的标签必须变化。",
)
case(
    "lag7",
    "严格跨周间隔",
    "目标日 2024-01-03，拟合日先用 12 月 27 日，再用 26、28 日及当日、未来。",
    "只允许往前 7 个自然日。",
    "正确组返回 15 个有限价格，其余 4 组报错。",
)
case(
    "duplicate_fit",
    "防止重复计数",
    "重复提交同一拟合日和留出期限的参数行。",
    "重复键不能累计进测试集。",
    "在汇总前报 Duplicate fit。",
)
case(
    "counts",
    "合约、报价和并列",
    "两天三条报价、两份合约。中间价均 4，BSM=[3,5,4]，Heston=[4,5,6]。",
    "相同合约隔周重复，误差打平不计胜。",
    "天、条、合约、胜、平为 [2,3,2,1,1]，MAE 为 2/3 和 1。",
)
case(
    "blocks",
    "分块重采样",
    "四个 .25、三个 .25 和八个 [1,1,2,2,3,3,4,4]，固定种子 104。",
    "区块长 4，少 1 日必须拒绝。",
    "常量区间两端为 .25，短序列报错，同种子重跑一致。",
)
case(
    "clock_reset",
    "估值日异常恢复",
    "将 QuantLib 估值日临时设成 2024-01-03，并主动抛出异常。",
    "退出上下文时即使发生异常也要恢复。",
    "外部读到原日期，异常仍向上传播。",
)
case(
    "published_coverage",
    "归档覆盖量检查",
    "逐日核对原始、筛后、同日留出和隔周重估的条数。",
    "两实验分别计数，不得超过当日筛后数量。",
    "日期与日历一致，两组各超过 50 日且超过 1,000 条。",
)
case(
    "public_replay",
    "公开数据离线复算",
    "使用各折参数和合约网格逐条重算，并从每日统计重建汇总和区间。",
    "排除买卖报价，按组核对去重数和日期差。",
    "最大价格差 ≤ 1e−7，样本计数及汇总指标复核通过。",
)
