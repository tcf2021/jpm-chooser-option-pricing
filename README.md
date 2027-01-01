# JPM 选择权期权定价研究

WSL2 + Python 3.11。第一周先采集和核对市场输入，再进行特征工程与定价模型复现。本地保存密钥、虚拟环境和日常下载的行情。第一周交付快照归档在仓库的 `deliverables/week_01/`。


## 验证和取数

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
python scripts/collect_data.py --start 2024-12-27 --end 2024-12-31
python scripts/collect_data.py --start 2018-01-01 --end 2024-12-31
```

主命令通过 Yahoo Finance 下载 JPM 日线，通过 FRED 获取 DGS1、VIXCLS。缺省使用 FRED 公共 CSV。如需验证 FRED 的密钥接口，请在脚本生成的 `.env` 填写 `FRED_API_KEY`。需要核对 Alpha Vantage 时填入 `ALPHA_VANTAGE_API_KEY`，并在采集命令后加 `--check-alpha`；它会额外核对近期两源收盘价。只刷新三组历史数据时可省略这个参数。每次成功的原始快照在 `data/raw/<批次>/`，`data/manifest.csv` 指向最新结果。

## Git 和交付

主分支为 `main`。在已克隆的项目里使用 `git pull --ff-only origin main` 更新。本地密钥、虚拟环境和临时行情不提交。旧的 `github_private.sh` 仅适用于私有仓库初始化。

- `scripts/collect_data.py`：取数入口。
- `docs/data_spec.md`：字段、单位与文件用途。
- `reports/week_01.md`：第一周正式周报。
- `requirements.txt`：锁定的依赖版本；`requirements.in` 为直接依赖。

## 第二周 · 历史特征与复核

[周报](reports/week_02.md) · [19 个特征的定义、来源和复跑步骤](docs/features_week2.md) · [交付数据](deliverables/week_02/features.csv)

在仓库根目录激活 Python 3.11 环境后运行。脚本直接读取第一周归档和第二周的两份补充输入。

```bash
python scripts/prepare_week2.py
python scripts/check_week2.py
python -m unittest discover -s tests -v
python scripts/benchmark_week2.py
```

本地输出在 `data/week_02/`。[定时工作流](.github/workflows/week2.yml) 使用相同的历史输入。新闻情绪取自 JPM 投资者关系公告，未匹配到公告的日子保留空值。

## 第三周 · 复现 JPM 选择权期权定价

[定价 Notebook](notebooks/03_pricing.ipynb) · [验证 Notebook](notebooks/03_validation.ipynb) · [参数](config/week_03.json) · [周报](reports/week_03.md) · [完整输出](deliverables/week_03/)

在 WSL 的仓库根目录执行。前两周的环境可继续用，Notebook 另安装内核、执行工具和绘图依赖。

```bash
bash scripts/setup_wsl.sh
source .venv/bin/activate
export PATH="$HOME/.local/bin:$PATH"
uv pip install --python .venv/bin/python -r requirements-week3.txt
python -m scripts.run_week3
python -m unittest discover -s tests -v
python -m scripts.benchmark_week3 --rounds 6 --repeats 12
jupyter execute notebooks/03_pricing.ipynb notebooks/03_validation.ipynb --timeout=120
```

在 VS Code 中也可以选择 `.venv/bin/python` 内核，打开两个 Notebook 后各自从头运行。命令行和 Notebook 读取同一份参数，重新生成的 CSV、图片和计时保存在 `data/week_03/`。提交的基准文件在 `deliverables/week_03/`。[独立工作流](.github/workflows/week3.yml) 用两个全新的内核运行 Notebook 并检查结果，不需要行情密钥。

- `scripts/chooser.py` 实现含连续股息的欧式 BSM 和简单选择权定价。所有价格按美元/股，时间按年。选择日只比较当时的看涨和看跌价值，方向确定后到期结算。分界价为 K × exp[(q − r)(T − t)]，临界相等时记 CALL。
- `scripts/run_week3.py` 将论文表 3 的 10 组样例逐行重算，并使用第二周归档的普通收盘价、滞后 DGS1、最近四次股息和三种波动率做历史情景估值。要试其他参数可复制配置后用 `--config` 和 `--out` 指定文件和新输出目录。完整历史实验使用一年期 DGS1，其他期限可直接调用 `quote(Contract(...))`。
- `scripts/week3_validation.py` 通过独立两层正态积分和固定种子的对偶路径检查价格。按表 2 输入，标准选择权价值约 29.129924。按论文直接与 150 比较的规则另算得约 29.112208。两者均为模型估值。论文只给出示例支付，项目未取得相同合约的实际成交价。
- `scripts/benchmark_week3.py` 比较内存中 5,103 份合约的批量定价，汇总、每轮、逐批数据分别在 `benchmark.csv`、`rounds.csv`、`timings.csv`。时间随硬件和负载变化。
- 原始参数和样例转录自 Huang、Wang、Wan（2021），[Exploration of JPMorgan Chooser Option Pricing](https://doi.org/10.54691/bcpbm.v15i.224)，第 96 页，表 2、3，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。我重新计算了方向与到期支付。解析方法参见[简单选择权平价推导 §4.1](https://warwick.ac.uk/fac/soc/wbs/subjects/finance/research/wpaperseries/1997/97-77.pdf#page=18)，利率换算参见[美国财政部 CMT 说明](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/interest-rates-frequently-asked-questions)。

<a id="week4"></a>
## 第四周 · 验证误差与 Heston 随机波动率

[周报 PDF](reports/week_04.pdf) · [实验记录](reports/week_04.md) · [结果与图表](deliverables/week_04/) · [Notebook](notebooks/04_validation.ipynb) · [配置](config/week_04.json)

**1 月 1 日扩样复核**　[周三数据和复核命令](deliverables/week_04/panel/) · [60 项测试清单](reports/week_04_tests.pdf) · [逐项实测记录](deliverables/week_04/panel/cases.json)

我用 2020–2024 年的周三报价重新校准两个模型。194 日同日留出 4,339 条报价，242 日隔周重估 5,124 条，两组按日期和合约去重后共 5,227 条。相对 BSM，Heston 的平均绝对误差分别低 32.90% 和 11.54%。原有长期快照另外做六轮到期日留出，共 95 份，仍来自一个交易日。扩样结果在周报第 13–16 页，第 17 页起是逐项测试清单。

以下是原先的单日实验和 BSM 历史基准。新增实验在同一环境执行 `python -m scripts.panel_summary` 和 `python -m scripts.testlog_week4`，完整校准需要个人包中的新历史链。

在 WSL 仓库根目录运行。公开版本按提交的固定参数重算 95 个普通期权价格、75 组选择权结果，按逐日表和期限表交叉核对误差，重新生成五张图。公开复跑无需登录或实时行情。

```bash
bash scripts/setup_wsl.sh
source .venv/bin/activate
export PATH="$HOME/.local/bin:$PATH"
uv pip install --python .venv/bin/python -r requirements-week4.txt
python -m unittest discover -s tests -v
python -m scripts.run_week4 --mode replay
python -m scripts.check_week4 --folder deliverables/week_04
python -m scripts.plot_week4
python -m scripts.benchmark_week4 --rounds 6 --repeats 12 --paths 4096 --steps 48
jupyter execute notebooks/04_validation.ipynb --timeout=180
```

**从报价重新校准。** 个人交付包已包含本次使用的三份 CSV，解压后在包内仓库根目录执行下列命令即可。不向公共仓库推送原始链和逐笔报价表。历史输入是 DoltHub 的 JPM_history.csv 和 2024-12-31 原始核对表，长期输入为 2026-12-09 的 Yahoo 快照。具体文件名和校验值见 [inputs.sha256](deliverables/week_04/inputs.sha256)。所有新结果写入 data/week_04/，带报价的逐笔表在其 private/ 子目录。

```bash
sha256sum -c deliverables/week_04/inputs.sha256
python -m scripts.run_week4 --mode full
python -m scripts.check_week4
python -m scripts.plot_week4 --src data/week_04
```

- 单独运行历史或单日实验可用 `--mode history` 或 `--mode snapshot`。可在新目录运行 `python -m scripts.fetch_week4 --workers 3 --out data/new` 重查 100 天，再运行 `python scripts/fetch_jpm_chain.py --as-of 2024-12-31 --out data/new` 和 `python -m scripts.run_week4 --mode history --inputs data/new --out data/new_run`。历史库会修订，重查版可能与交付版不同。
- `python scripts/fetch_jpm_chain.py --out data/new` 仅获取当天快照。新的估值日需同步更新日期、快照文件名与校验值、标的价格、利率、股息及留出期限。请保留原配置与原始样本以便复核。
- `scripts/chooser.py` 沿用第三周的含息 BSM。新模块 `scripts/heston_week4.py` 负责校准、特征函数积分、有限差分和 QE-M 模拟。选择权两条腿都是欧式。美式和假设现金分红只用于普通期权敏感性分析。普通期权误差以买卖中间价为参照，不代表 OTC 选择权的实际交易误差。
