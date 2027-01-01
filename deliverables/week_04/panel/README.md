# 第四周增补 · 2027 年 1 月 1 日

[完整周报](../../../reports/week_04.pdf) · [测试清单 PDF](../../../reports/week_04_tests.pdf) · [用例实测记录](cases.json) · [测试日志](tests.txt)

我从 [DoltHub](https://www.dolthub.com/repositories/post-no-preference/options) 分 54 批查询 2020 至 2024 年每个开市的周三。258 日里 251 日有返回，30,398 条 JPM 报价按原短期规则筛后剩 5,260 条。保留 14–60 天、执行价与现价之比 0.9–1.1、相对价差至多 25% 且买卖价有效的虚值侧，平值只选看涨。2020-03-18 有 52 条原始报价，全部未通过筛选。全程使用美元/股，按两种模型相对普通期权买卖中间价的误差计分。

| 检验 | 测试日 | 报价 | 不同合约 | BSM MAE | Heston MAE | Heston 误差更小 |
|---|---:|---:|---:|---:|---:|---:|
| weekly 同日轮流留出整个到期日 | 194 | 4,339 | 3,215 | 0.2751 | 0.1846 | 2,971 |
| lag7 沿用 7 日前的模型参数 | 242 | 5,124 | 3,765 | 0.3741 | 0.3309 | 2,992 |
| long 2026 年 12 月 9 日长期快照轮换 6 个期限 | 1 | 95 | 95 | 1.5520 | 0.3065 | 89 |

报价键为报价日、到期日、执行价和方向。合同去重时去掉报价日。两组历史检验共享 4,236 条报价，去重后有 5,227 条、3,811 份不同合约。long 包含原 32 份长期合约，仍然只有一个报价日。全部为欧式连续股息近似。单日美式敏感性结果保留在上级目录。没有同合约场外选择权成交标签。

![逐年误差](annual.png)

## 如何核对

- [coverage.csv](coverage.csv) 和 [screens.csv](screens.csv) 分别是日期覆盖与逐步筛选量。原始输入摘要在 [panel.sha256](panel.sha256)。
- [fits.csv](fits.csv) 中 held 为留出的到期日，all 表示校准当日全部合约以供隔周使用。每次训练最少 10 份合约且至少 2 个期限。共 951 项候选，123 项不足，828 项拟合成功。训练用三组初值，按拟合误差选择成功解，测试报价不参与选择。bound 表示至少一个 Heston 参数距优化边界不超过 1e-5，574 组同日短期拟合中 501 组触边。
- [prices.csv](prices.csv) 是两种模型的输入和估值。lag7 仅用一周前的波动率参数，更新当日股价、利率、股息和剩余期限。最后一周或缺失目标日的拟合不计分。
- [summary.csv](summary.csv) 按报价等权，matched 仅取两组相同的报价。b 和 h 分别指 BSM 与 Heston。wins 仅计 Heston 严格胜出。bias 按模型价减中间价计算，inside 为买卖区间内占比。
- [daily.csv](daily.csv) 和 [uncertainty.csv](uncertainty.csv) 按天等权。日差取 BSM MAE 减 Heston MAE，按相邻 4 个可用日期循环分块，固定种子 104 重抽 5,000 次。单日长期样本不计算跨日区间。
- [cases.json](cases.json) 逐条记录输入、边界、预期、实测、测试方法、耗时和状态。P-01 至 P-15 为新增测试。计时随环境变化，清单采集时有额外记录开销。

## WSL 复核

在仓库根目录的 Python 3.11 环境运行。公开版本可以逐条还原两种模型的 9,558 行估值，从日表核对分组指标，并输出清单。

```bash
source .venv/bin/activate
uv pip install --python .venv/bin/python -r requirements-week4.txt
python -m scripts.panel_summary
python -m unittest discover -s tests -v
python -m scripts.testlog_week4
PYTHONPATH=tests python -m unittest test_panel_week4.PanelTests.test_quote_blind -v
```

个人交付包另含原始报价和逐份结果，可从原始输入重新校准。完整重估需要数分钟。只想复核每份合约的报价误差，可在第二条命令末尾加 `--frozen deliverables/week_04/panel/fits.csv`。

```bash
sha256sum -c deliverables/week_04/panel/panel.sha256
python -m scripts.panel_week4 --workers 5 --cache data/extra/fitted
python -m scripts.panel_summary --src data/panel
```

原始周三数据位于 `data/extra/JPM_wednesdays.csv`，长期快照位于 `data/options/`，含报价的估值表位于 `data/panel/private/predictions.csv`。需要重新取数时用 `python -m scripts.fetch_panel --workers 3 --out data/new` 写入新目录。历史库可能修订，请保留原文件。
