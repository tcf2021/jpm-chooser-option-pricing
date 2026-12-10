# 第一周数据字典

研究日期为 2018-01-01 至 2024-12-31，起止日都包含在内。每个数据源保留自己的观测日，原始层不填补休市日或缺失值。

| 文件 | 原始单位和字段 | 用途 |
| --- | --- | --- |
| jpm.csv | date 为美股交易日。open、high、low、close、adj_close 为美元/股，volume 为股数 | 用 close 查估值日的收盘价，用 adj_close 计算复权收益率。 |
| dgs1.csv | date、value；1 年期美国国债收益率，百分数，4.25 表示 4.25% | 无风险利率参考。定价时另行转换单位和计息方式。 |
| vixcls.csv | date、value；VIX 收盘指数点位 | 市场波动环境，与 JPM 个股波动率分别记录。 |
| recent_jpm_check.csv（可选） | date、alpha_close、yahoo_close、difference_usd，价格单位为美元/股 | 按重叠日期比较两家数据源近期未复权收盘价，差额为 Alpha 减 Yahoo。 |

每次成功运行会生成独立的原始快照。`data/manifest.csv` 指向最近一次成功结果，文件路径相对于 data/。清单包括来源、下载时间、实际行数、有效行数和首末有效日期。新闻情绪数据留待后续接入，需记录来源、标题、发布时间及时区、相关标的。

## 接口与时间口径

| 提供方 | 接口与请求范围 | 记录口径 |
| --- | --- | --- |
| Yahoo Finance | yfinance.download，symbol=JPM，interval=1d，auto_adjust=False，start=2018-01-01，end=2025-01-01（排他） | 字段 date 是交易日；原始快照同时保存普通收盘价和复权收盘价。 |
| FRED 公共 CSV | fredgraph.csv，id=DGS1 或 VIXCLS，cosd=2018-01-01，coed=2024-12-31 | date 是该序列的观测日；来源空值原样保留为 CSV 空字段。 |
| FRED 带密钥 API | fred/series/observations，参数 series_id、observation_start、observation_end、file_type=json | 代码已实现，正式密钥实测待补。历史取数和质量核查使用上行公共 CSV。 |
| Alpha Vantage | TIME_SERIES_DAILY，symbol=JPM，outputsize=compact | 准备从近期窗口按交易日对齐普通收盘价；demo 探测结果见 checks/alpha_demo.json。 |

## 新闻情绪数据需求

拟记录 source、published_at_utc、original_timezone、title、symbol、article_id 或 URL，用来去重并确定估值时点前能够看到的新闻。时间缺失的记录单独标记，不用于时点对齐。计划按美国东部时间确定交易日和收盘后归属，并记录入库时间，以便区分发布时间与可获得时间。历史数据权限待确认：NewsAPI 的免费开发方案只支持检索近一个月，2018–2024 全段需另行确认历史新闻档案或导师提供的数据。第一周交付字段设计，第二周再开始计算情绪特征。[NewsAPI 方案](https://newsapi.org/pricing)

## 第 4 周校准所需的 JPM 期权链（计划字段，尚未采集）

导师确认本项目无法取得目标场外选择权期权的成交记录。下一步先取一个估值日的上市普通期权链样例，核对同一天能否取得多个执行价、多个到期日的有效双边报价。若需在 2018–2024 年回测，应取得各历史估值日当时可见的快照，并单独登记实际可用日期。

| 需记录的字段 | 用途 |
| --- | --- |
| 报价时间、时区、行情来源、合约代码、标的和同一时点的 JPM 股价 | 明确每条市场报价属于哪份合约和哪个估值时点。 |
| 看涨或看跌、执行价、到期日、行权方式、合约乘数及调整标记 | 区分合约条款，核对标准或经调整合约，统一每股报价口径。 |
| 买价、卖价、成交量及可得的持仓量 | 两侧报价有效时用中点作为校准目标；保留价差以判断模型价格偏离的大小，标记倒挂或陈旧报价。 |
| 估值时点的分红信息、利率及期限 | 处理远期价格和折现；校准定价器应考虑普通股票期权的美式提前行权特征及分红影响。[OCC 股票期权规格](https://www.theocc.com/clearance-and-settlement/clearing/equity-options-product-specifications) |

校准记录拟保存合约的拟合或留出标记、市场报价、模型价格和残差。普通期权留出样本可以计算对市场中间价的 MAE、RMSE。选择权期权记录模型名称、校准日期、合约条款、理论估值、模拟路径数和抽样标准误。后续若用这种理论估值训练直接定价模型，相应结果应报告为对基准模型的近似误差。
