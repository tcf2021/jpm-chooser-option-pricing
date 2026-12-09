# 第一周数据字典

研究日期为 2018-01-01 至 2024-12-31，起止日都包含在内。每个数据源保留自己的观测日，原始层不填补休市日或缺失值。

| 文件 | 原始单位和字段 | 用途 |
| --- | --- | --- |
| jpm.csv | date 为美股交易日。open、high、low、close、adj_close 为美元/股，volume 为股数 | 用 close 查估值日的收盘价，用 adj_close 计算复权收益率。 |
| dgs1.csv | date、value；1 年期美国国债收益率，百分数，4.25 表示 4.25% | 无风险利率参考。定价时另行转换单位和计息方式。 |
| vixcls.csv | date、value；VIX 收盘指数点位 | 市场波动环境，与 JPM 个股波动率分别记录。 |
| recent_jpm_check.csv（可选） | date、alpha_close、yahoo_close、difference_usd，价格单位为美元/股 | 按重叠日期比较两家数据源近期未复权收盘价，差额为 Alpha 减 Yahoo。 |

每次成功运行会生成独立的原始快照。`data/manifest.csv` 指向最近一次成功结果，文件路径相对于 data/。清单包括来源、下载时间、实际行数、有效行数和首末有效日期。新闻情绪数据留待后续接入，需记录来源、标题、发布时间及时区、相关标的。
