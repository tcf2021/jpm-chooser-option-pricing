#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv_bin="$(command -v uv || true)"
if [[ -z "$uv_bin" && -x "$HOME/.local/bin/uv" ]]; then uv_bin="$HOME/.local/bin/uv"; fi
if [[ -z "$uv_bin" ]]; then
  command -v curl >/dev/null || { echo "缺少 curl。请在 Ubuntu 运行 sudo apt install curl 后重试。" >&2; exit 1; }
  installer="$(mktemp)"
  trap 'rm -f "$installer"' EXIT
  curl -fsSL --retry 2 https://astral.sh/uv/install.sh -o "$installer"
  UV_UNMANAGED_INSTALL="$HOME/.local/bin" sh "$installer"
  uv_bin="$HOME/.local/bin/uv"
fi
if [[ ! -e .venv ]]; then
  "$uv_bin" venv --python 3.11 .venv
fi
.venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 11), "项目需要 Python 3.11，请检查现有 .venv"'
"$uv_bin" pip install --python .venv/bin/python -r requirements.txt
if [[ ! -e .env ]]; then (umask 077; cp -n .env.example .env); fi
.venv/bin/python -m unittest discover -s tests -v
