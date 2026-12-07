#!/usr/bin/env bash
# 신호 성적표 기록(hist/history.json)을 data 브랜치에 저장해요
set -e
[ -f hist/history.json ] || exit 0
cd hist
git config --global user.name "stocksi-bot"
git config --global user.email "41898282+github-actions[bot]@users.noreply.github.com"
if ! git rev-parse --git-dir >/dev/null 2>&1 || [ "$(git rev-parse --show-toplevel)" != "$PWD" ]; then
  git init -q -b data
  git remote add origin "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
fi
git add history.json
git commit -qm "성적표 기록 $(date -u +%F_%H%M)" || exit 0
git push -q origin HEAD:data || (git pull -q --rebase origin data && git push -q origin HEAD:data)
