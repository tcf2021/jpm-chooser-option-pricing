#!/usr/bin/env bash
# Creates the requested private upstream on first use; never force-pushes.
set -euo pipefail
cd "$(dirname "$0")/.."
slug=tcf2021/jpm-chooser-option-pricing
remote_url="https://github.com/$slug.git"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v gh >/dev/null; then
  case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64) arch=arm64 ;;
    *) echo '请先安装 GitHub CLI (gh)，再重跑此脚本。' >&2; exit 1 ;;
  esac
  version=2.65.0
  asset="gh_${version}_linux_${arch}.tar.gz"
  base="https://github.com/cli/cli/releases/download/v$version"
  temp="$(mktemp -d)"
  trap 'rm -rf "$temp"' EXIT
  curl -fsSL --retry 2 "$base/$asset" -o "$temp/$asset"
  curl -fsSL --retry 2 "$base/gh_${version}_checksums.txt" -o "$temp/checksums.txt"
  (cd "$temp"; awk -v file="$asset" '$2 == file' checksums.txt > selected.sha256; test -s selected.sha256; sha256sum -c selected.sha256)
  tar -xzf "$temp/$asset" -C "$temp" "gh_${version}_linux_${arch}/bin/gh"
  install -Dm755 "$temp/gh_${version}_linux_${arch}/bin/gh" "$HOME/.local/bin/gh"
fi
if ! gh auth status --hostname github.com >/dev/null 2>&1; then
  gh auth login --hostname github.com --git-protocol https --web
fi
account="$(gh api --hostname github.com user --jq .login)"
[[ "$account" == tcf2021 ]] || { echo "当前账号是 $account，请切换到 tcf2021。" >&2; exit 1; }
present="$(git remote get-url origin 2>/dev/null || true)"
if [[ -n "$present" && "$present" != "$remote_url" && "$present" != "${remote_url%.git}" ]]; then
  echo '已有其他 origin，请检查 git remote -v；已保留现有设置。' >&2
  exit 1
fi
if ! gh repo view "github.com/$slug" --json visibility >/dev/null 2>&1; then
  GH_HOST=github.com gh repo create "$slug" --private
fi
visibility="$(gh repo view "github.com/$slug" --json visibility --jq .visibility)"
[[ "$visibility" == PRIVATE ]] || { echo '远程仓库不是私有，已停止推送。' >&2; exit 1; }
if [[ -z "$present" ]]; then git remote add origin "$remote_url"; fi
git config --local credential.https://github.com.helper "!\"$(command -v gh)\" auth git-credential"
git push -u origin main
echo "已同步私有仓库 https://github.com/$slug"
