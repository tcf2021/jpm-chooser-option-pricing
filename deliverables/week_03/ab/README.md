# 选择日实验与论文逐图对照

固定表 2 的输入和一年到期日，选择日从 0 到 12 个月。第 0 个月和第 12 个月是检验定价公式的两个极限。三个月、半年、九个月的期初价格分别为 25.6445、29.1299、31.8073 美元/股。半年时的分界价是 151.6439 美元。假设选择日看到的股价都是 151 美元，第 8 个月选看跌，第 9 个月选看涨。

![期初价格与多等一个月带来的增量](t1.png)

在仓库根目录安装 requirements-week3.txt 后运行以下命令。新结果在 data/week_03/ab/。也可以从头运行 [验证 Notebook](../../../notebooks/03_validation.ipynb)，第 7、8 节包含本次补充实验。

~~~bash
python -m scripts.compare_week3
python -m unittest discover -s tests -v
~~~

[t1.csv](t1.csv) 记录每个月的解析解、按执行价选的对照、按价值选的独立检验、模拟均值、标准误与区间。每条模拟路径按月更新股价，各月份使用同一条路径的到期股价，方向只取决于选择日所见的信息。种子 20261224，共 50 万个独立对偶样本。gap_mc 是本月减第 6 个月的折现支付差均值，按对计算标准误。单次区间为均值上下各 1.96 个标准误。

[t1_repeats.csv](t1_repeats.csv) 用 SeedSequence(20261225) 派生 20 个随机种子，每组 10 万条路径。repeat_gap 和 repeat_se 为这 20 个独立价差均值的平均值及其标准误。各月共用同一个半年基准，月份间的模拟误差相关。

## 图 1 至图 6

A 栏裁自 Ziheng Huang、Xinyu Wang、Wenbin Wan（2021），[Exploration of JPMorgan Chooser Option Pricing](https://doi.org/10.54691/bcpbm.v15i.224)，第 95、97–100 页，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。仅截取图区，保留原刻度。B 栏为本项目重算。金额均为美元/股，橙色为看涨，黄色为看跌。

| A · 论文原图 | B · 本次复现 |
|---|---|
| ![原图 1](paper1.png) | ![图 1 重画](fig1.png) |
| ![原图 2](paper2.png) | ![图 2 重画](fig2.png) |
| ![原图 3](paper3.png) | ![图 3 重画](fig3.png) |
| ![原图 4](paper4.png) | ![图 4 重画](fig4.png) |
| ![原图 5](paper5.png) | ![图 5 重画](fig5.png) |
| ![原图 6](paper6.png) | ![图 6 重画](fig6.png) |

| 图号 | 期刊页 | 原图截取范围（宽×高，左、上） | 重算范围 |
|---|---|---|---|
| 1 | 95 | 195×122，174、73 | 横轴可见的 2020-01-02 至 2021-09-02，422 个交易日的普通收盘价 |
| 2 | 97 | 192×115，175、203 | 到期股价 50 至 410，步长 1，空心圆标出表 3 的 10 个样例，部分重叠 |
| 3 | 98 | 191×117，173、227 | 波动率 10% 至 90%，步长 1 个百分点 |
| 4 | 98 | 203×131，170、576 | 执行价 50 至 450，步长 1 |
| 5 | 99 | 201×126，177、504 | 利率 0% 至 8%，步长 0.1 个百分点 |
| 6 | 100 | 205×145，169、333 | 股息率 0% 至 8%，步长 0.1 个百分点 |

裁图以 543×768 的原文页面左上角为原点。图 2 的全部散点及图 3 至图 6 的逐点输入均未列出，重算网格按图示范围自行设置。图 3 至图 6 是一年期普通看涨与看跌的对照，选择权另存于 chooser 列。

[anchors.csv](anchors.csv) 保存了图 3 至图 6 的 12 组人工读图位置。以每张裁图的左上角为原点，纵轴朝下。估值约为 (zero_y − y) × top_usd / (zero_y − top_y)。[readings.csv](readings.csv) 记录估读、重算、重算减估读的差和纵向三像素的金额。三像素仅说明图的读数精度，不能用于判定统计显著性。图 5、6 的数值差异保留，未调参贴合。

[financials.csv](financials.csv) 对照论文表 1 与 [JPMorgan Chase 2020 年报 Financial Highlights](https://www.jpmorganchase.com/content/dam/jpmc/jpmorgan-chase-and-co/investor-relations/documents/annualreport-2020.pdf#page=2)。前五项为百万美元，后五项为美元/股。表 2 和表 3 对照分别见 [配置](../../../config/week_03.json) 和 [样例结果](../paper_replay.csv)。完整分析见 [第三周周报](../../../reports/week_03.md)。
