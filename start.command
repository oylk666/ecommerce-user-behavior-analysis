#!/bin/bash
# Double-click on macOS (or run on Linux): installs what is needed once, then starts the dashboard.
cd "$(dirname "$0")" || exit 1

fail() {
  echo
  echo "$1"
  echo "$2"
  read -r -p "按回车键关闭 / Press Enter to close "
  exit 1
}

python=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    python="$candidate"
    break
  fi
done
[ -n "$python" ] || fail "需要 Python 3.11 或更新的版本，请从 https://www.python.org/downloads/ 安装后重试。" \
  "Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/ and try again."

if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "第一次运行，正在安装依赖，需要几分钟…  /  First run: installing packages, this takes a few minutes…"
  "$python" -m venv .venv || fail "无法创建运行环境。" "Could not create the environment."
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt ||
    .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple ||
    fail "安装失败，请检查网络后重试。" "Installation failed. Check the network and try again."
  cp requirements.txt .venv/installed.txt
fi

.venv/bin/python -m ecom serve "$@" || fail "看板没有启动，原因见上方。" "The dashboard did not start; see the message above."
