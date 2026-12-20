#!/usr/bin/env bash
# No force, no stale rebases, no arbitrary staging, no local credentials.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${GITHUB_REPOSITORY:-}" == BIue-Rabbit/fred-data &&
   "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" == schedule ]] || exit 3
[[ -n "${GH_TOKEN:-}" ]] || exit 4
repo=https://github.com/BIue-Rabbit/fred-data
url="$(git remote get-url origin)"
[[ "$url" == "$repo" || "$url" == "$repo.git" ]] || exit 4
[[ "$(git remote get-url --push --all origin)" == "$url" ]] || exit 4
files=(fred.json calendar.json chess.json badminton_rankings.json badminton_recent.json sports_health.json)
# Only the scheduled checkout can be the parent. Never rebase prepared bytes.
[[ "$(git rev-parse HEAD)" == "${GITHUB_SHA:-}" ]] || exit 5
git ls-files --error-unmatch -- manual_events.json "${files[@]}" >/dev/null || exit 5
git diff --cached --quiet || exit 5
git diff --quiet || exit 6
for file in "${files[@]}"; do
  [[ -f "$1/$file" && ! -L "$1/$file" && ! -L "$file" ]] || exit 7
done
env -u GH_TOKEN python3 -B scripts/fred_public/run.py --check-output --out "$1"
for file in "${files[@]}"; do cp "$1/$file" "$file"; done
git add -- "${files[@]}"
if git diff --cached --quiet; then echo 'No data change'; exit 0; fi
git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m 'Refresh validated public sports snapshot' -- "${files[@]}"
export GIT_TERMINAL_PROMPT=0
git -c credential.helper= -c 'credential.helper=!f() { if [ "$1" = get ]; then printf "username=x-access-token\npassword=%s\n" "$GH_TOKEN"; fi; }; f' push origin HEAD:refs/heads/main || {
  echo '::error::Push refused. Discard this output and recompute from the new checkout on the next scheduled run.'
  exit 8
}
