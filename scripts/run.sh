#!/bin/zsh
# launchd から毎日呼ばれる。今月すでに更新していれば何もしない（毎月 1 日に、先月末までの分へ更新される）。
# 電源が切れていて 1 日を逃しても、その月に次に Mac を使った日に追いつく。
# 途中で失敗したら印を付けないので、翌日にやり直す。
set -euo pipefail
export PATH=/opt/homebrew/bin:/usr/bin:/bin

cd "${0:A:h}/.."
STAMP=${PROFILE_LANGS_STAMP:-~/Library/Caches/profile-langs/last-publish}

if [[ "${1:-}" != "--force" && -f $STAMP && "$(stat -f %Sm -t %Y-%m $STAMP)" == "$(date +%Y-%m)" ]]; then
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
