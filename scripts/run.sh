#!/bin/zsh
# launchd から毎日呼ばれる。前回の更新から 28 日たっていなければ何もしない（実質、月 1 回の更新）。
# 電源が切れていて予定の日を逃しても、次に Mac を使った日に追いつく。
# 途中で失敗したら印を付けないので、翌日にやり直す。
set -euo pipefail
export PATH=/opt/homebrew/bin:/usr/bin:/bin

cd "${0:A:h}/.."
STAMP=${PROFILE_LANGS_STAMP:-~/Library/Caches/profile-langs/last-publish}
INTERVAL=$((28 * 24 * 3600))

if [[ "${1:-}" != "--force" && -f $STAMP ]] && (( $(date +%s) - $(stat -f %m $STAMP) < INTERVAL )); then
  exit 0
fi

echo "== $(date '+%Y-%m-%d %H:%M')"
/usr/bin/python3 scripts/build.py

git add README.md assets
if ! git diff --cached --quiet; then
  git commit -q -m "Update language stats"
  # gh のログインで push する
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -q origin main
fi
mkdir -p "${STAMP:h}"
touch $STAMP
