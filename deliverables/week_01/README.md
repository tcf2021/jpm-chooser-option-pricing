# 第一周交付 · 2018–2024 年 JPM 市场数据

[第一周周报](../../reports/week_01.md)记录了截至 2026 年 12 月 9 日的进度。[数据字典](../../docs/data_spec.md)说明各字段的来源、单位和缺失值含义。

| 文件 | 核对内容 |
| --- | --- |
| [data/manifest.csv](data/manifest.csv) | 三个原始 CSV 的相对路径、来源、抓取时间、行数、有效日期范围 |
| [checks/annual_coverage.csv](checks/annual_coverage.csv) | 2018–2024 各年覆盖情况、空值和重复日期 |
| [checks/calendar_and_missing.csv](checks/calendar_and_missing.csv) | 按纽约证券交易所交易日区分缺口 |
| [checks/spot_checks.csv](checks/spot_checks.csv) | 三个指定交易日的 JPM 普通收盘价、DGS1 利率与 VIX |
| [checks/large_close_moves.csv](checks/large_close_moves.csv) | 普通收盘价日涨跌幅绝对值至少 10% 的记录 |
| [checks/rerun_comparison.csv](checks/rerun_comparison.csv) | 两次独立下载的逐字段差异 |
| [checks/unit_tests.txt](checks/unit_tests.txt)、[checks/alpha_demo.json](checks/alpha_demo.json) | 单元测试和 Alpha Vantage 公开 demo 的实测记录 |

在仓库根目录运行以下命令，校验已交付的快照并从原始记录复核最后一个交易日。

```bash
(cd deliverables/week_01 && sha256sum -c checks/SHA256SUMS)
grep '^2024-12-31,' deliverables/week_01/data/raw/*/{jpm,dgs1,vixcls}.csv
```

原始 JPM 日线共 1,761 条。2024-12-31 的普通收盘价为 239.71 美元/股，DGS1 为 4.16%，VIX 为 17.35 点。三项都有有效值的交易日共 1,748 天。

在 WSL 仓库根目录重新取数：

```bash
bash scripts/setup_wsl.sh
source .venv/bin/activate
python scripts/collect_data.py --start 2018-01-01 --end 2024-12-31 --output data/rerun
```

正式接口验证需要在本地 .env 配置 FRED_API_KEY 和 ALPHA_VANTAGE_API_KEY。使用 --check-alpha 会额外下载两家来源的近期 JPM 普通收盘价用于交叉核对。

用与交付时相同的交易日历在独立环境重算质量表：

```bash
uv run --isolated --no-project --python 3.11 --with exchange-calendars==4.13.4 --with pandas==3.1.2 python scripts/audit_week1.py --data deliverables/week_01/data --out data/checks-rerun
```
