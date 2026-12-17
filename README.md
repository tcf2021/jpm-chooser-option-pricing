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

主分支为 `main`。首次同步可在 WSL 运行 `bash scripts/github_private.sh`，按提示用自己的 GitHub 账号登录。脚本核对账号和私有可见性后推送，若遇到不兼容的远端历史会由 Git 拒绝。后续在这个目录使用常规的 `git status`、`git add`、`git commit` 及 `git push`。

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
