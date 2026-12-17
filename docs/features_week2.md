# 第二周特征定义与复现

每行对应 JPM 的一个交易日，计算时点为当日收盘后。研究区间为 2018-01-01 至 2024-12-31，共 1,761 行。估值日的股票价格用普通收盘价 `close`。下表的 P 是复权收盘价 `adj_close`，用于计算历史收益。所有窗口按 JPM 交易日计数。

## 输入

- [第一周数据清单](../deliverables/week_01/data/manifest.csv)记录 Yahoo Finance 的 JPM 日线及 FRED 的 DGS1、VIXCLS。程序按清单读取三个原始文件，检查重复日期、记录数、价格范围与成交量。以 JPM 的日期为基准连接两条 FRED 序列。2018–2024 年这批归档已按纽约证券交易所日历核对。
- [普通股分红表](../deliverables/week_02/inputs/dividends.csv)记录 2017–2024 年 32 次除息日和每股现金股息，单位为美元。2017 年只用于计算首年的同比值。2017–2023 年依据 [StockScan](https://stockscan.io/stocks/JPM/dividend-history)，2024 年依据 [Stock Analysis](https://stockanalysis.com/stocks/jpm/dividend/)。金额另对照了 [JPM 2024 年 9 月公告](https://www.jpmorganchase.com/ir/news/2024/jpmc-declares-increased-common-stock-dividend-9-17)。
- [公告输入](../deliverables/week_02/inputs/news.csv)来自 [JPM 投资者关系新闻稿](https://www.jpmorganchase.com/ir/news)。在[站点地图](https://www.jpmorganchase.com/sitemap.xml)中筛选路径为 `/ir/news/2018/` 到 `/ir/news/2024/` 的页面，读取页面标注的日期、标题和首段。去掉同日内容相同的记录后有 287 条。保存日期、原始链接、规范化文本的 SHA-256 和正负词数。样本只覆盖公司公告，未纳入独立媒体报道。

## 19 个特征

代码中的 `FEATURES` 列出了全部特征。表中收益率、波动率、增长率均用小数表示，0.10 表示 10%。窗口未满时保留空值。

| 字段 | 计算方法 | 有效行数 |
| --- | --- | ---: |
| `ret_1d` | P(t) / P(t−1) − 1 | 1,760 |
| `log_ret_1d` | ln P(t) − ln P(t−1) | 1,760 |
| `ret_5d` | P(t) / P(t−5) − 1 | 1,756 |
| `ret_20d` | P(t) / P(t−20) − 1 | 1,741 |
| `vol_5d` | 近 5 个日对数收益的样本标准差 × √252 | 1,756 |
| `vol_20d` | 同上，窗口为 20 日 | 1,741 |
| `vol_60d` | 同上，窗口为 60 日 | 1,701 |
| `intraday_range` | 当日最高价与最低价之差 / 当日普通收盘价 | 1,761 |
| `volume_ratio_20d` | 当日成交量 / 此前 20 日平均成交量，分母为 0 时留空 | 1,741 |
| `drawdown_60d` | P(t) / 含当日在内近 60 日最高复权收盘价 − 1 | 1,702 |
| `vix_prev` | 上一交易日的 VIX 收盘点位 | 1,760 |
| `corr_vix_20d` | 截至上一交易日的 20 对 JPM 简单日收益与 VIX 日变化率的 Pearson 相关系数 | 1,740 |
| `corr_vix_60d` | 同上，窗口为 60 日 | 1,700 |
| `rate_decimal` | 上一交易日补齐后的 DGS1 百分数 / 100。模型输入前仍需按期限和计息方式转换 | 1,760 |
| `rate_mom_5d_bp` | 当前与 5 个交易日前的 rate_decimal 之差 × 10,000，单位为基点 | 1,755 |
| `rate_mom_20d_bp` | 同上，间隔 20 个交易日 | 1,740 |
| `div_growth_yoy` | 最近一次已除息的季度每股股息 / 上年同季度每股股息 − 1。按除息日生效，缺少可比期则留空 | 1,759 |
| `news_count` | 对应到本交易日的去重公告数，未匹配到记 0 | 1,761 |
| `news_sentiment` | 本交易日全部匹配公告的平均得分，范围 0–1，未匹配到留空 | 258 |

## 缺失、异常和时间

- 归档中的 FRED 日期是观测日期。为减少误用尚未发布数值的风险，我把两条序列都滞后一个交易日。这里使用本次下载的历史值，无法还原历史修订前的每个版本。原始值在 `dgs1_raw_pct` 和 `vix_raw`，仅用于复核。
- DGS1 在 13 个股票交易日缺值。对每个缺口只沿用此前有效值，最多连续 3 个交易日，禁止向后查找未来的利率。记录补齐当日的 `rate_filled`、`dgs1_filled_pct` 和滞后后实际使用的 `rate_source_date`。VIX 在股票交易日无缺失。股价和公告情绪保留原始缺口。
- 用当日之前最多 252 个日收益计算 Q1 和 Q3，至少需要 60 个有效收益。IQR = Q3 − Q1。低于 Q1 − 1.5 × IQR 或高于 Q3 + 1.5 × IQR 时 `iqr_flag=1`，上下限见 `iqr_low`、`iqr_high`。前 61 行标记留空。原始涨跌均保留。
- 股息表按除息日向后匹配。公告只有发布日期，所以周五、周六和周日发布的公告都计入此后第一个交易日。词典见 [score_releases.py](../scripts/score_releases.py)，按英文单词完整匹配。若一条公告命中 p 次正词和 n 次负词，则得分为 (1+p)/(2+p+n)。2024-09-17 的增派股息公告命中 2 次正词，次日得分 0.75。0.5 表示正负计数相同，包含两者都未命中的情况。分数只描述词典匹配结果。
- `features.csv` 保留全部 1,761 行。除情绪分数以外的 18 个特征同时有效的有 1,700 行。若强制 19 列都非空，只剩 250 行。后面比较模型时应记录样本交集，并对是否使用情绪做单独对照。

## 复跑

在 WSL 的仓库根目录执行以下命令。输出写入本地 `data/week_02/`，交付快照存放在 [deliverables/week_02](../deliverables/week_02/)。

```bash
bash scripts/setup_wsl.sh
source .venv/bin/activate
(cd deliverables/week_01 && sha256sum -c checks/SHA256SUMS)
python scripts/prepare_week2.py
python scripts/check_week2.py
python -m unittest discover -s tests -v
python scripts/benchmark_week2.py
cmp data/week_02/features.csv deliverables/week_02/features.csv
```

如需联网重取公告，在本地运行下列命令。网页可能在归档后发生修订，可以按 URL 和内容哈希核对。默认预处理直接读取已保存的词数。

```bash
python scripts/score_releases.py --out data/ir_input/news.csv
cp deliverables/week_02/inputs/dividends.csv data/ir_input/
python scripts/prepare_week2.py --inputs data/ir_input --out data/rebuilt/features.csv
```

[GitHub Actions 配置](../.github/workflows/week2.yml)设为每周二至周六 02:17 UTC 运行，并支持手动触发。每次校验原始归档、运行测试、重建历史特征和核查表，最后上传到该次运行的 Artifacts。任务固定使用 2018–2024 年归档，可在不同运行之间核对结果。基准测试独立运行，详见[第二周周报](../reports/week_02.md)。
