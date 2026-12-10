# JPM 选择权期权定价研究

WSL2 + Python 3.11。第一周先采集和核对市场输入，再进行特征工程与定价模型复现。代码仓库设为私有，本地保存密钥、虚拟环境和日常下载的行情。第一周交付快照在私有仓库内单独归档。

## 第一周交付

[第一周交付目录与核对命令](deliverables/week_01/README.md) · [第一周周报](reports/week_01.md) · [数据清单](deliverables/week_01/data/manifest.csv) · [质量核查脚本](scripts/audit_week1.py)

## 在 WSL 中开发

首次安装可使用开发包里的 Windows 启动器。项目默认在 `~/projects/jpm-chooser-option-pricing`。若已有本仓库的克隆，在 WSL 中进入项目根目录后运行：

```bash
bash scripts/setup_wsl.sh
code .
```

Windows 上需安装 VS Code（安装时加入 PATH）及 Microsoft WSL 扩展。首次在远程窗口安装推荐的 Python 扩展。左下角应显示 WSL 发行版，Python 解释器应为项目的 `.venv/bin/python`。若工作区曾选过其他解释器，可用 **Python: Select Interpreter** 重新选择。按 F5 可启动第一周的历史数据采集。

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
