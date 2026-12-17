#!/usr/bin/env bash
# Run from the site repository root on a GitHub-hosted Ubuntu runner.
set -euo pipefail
mode=${1:?Specify rehearse or publish}
[[ "$mode" == rehearse || "$mode" == publish ]]
[[ "$GITHUB_REPOSITORY" == Project-VIC-International/cacontology.projectvic.org ]]
[[ "$ACTUAL" =~ ^[0-9a-f]{64}$ && "$ACTUAL" == "$EXPECTED" ]]
api="repos/$GITHUB_REPOSITORY"
previous=$(gh api "$api/git/ref/heads/gh-pages" --jq .object.sha)
gh api "$api/pages" --jq '[.build_type,.source.branch,.source.path,.cname] | join(" ")' |
  grep -Fx "legacy gh-pages / cacontology.projectvic.org"
echo "Previous Pages source commit: $previous"
echo "Previous Pages source commit: $previous" >> "$GITHUB_STEP_SUMMARY"

git -C docs init -q -b gh-pages
git -C docs config user.name 'github-actions[bot]'
git -C docs config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git -C docs add -f --all
git -C docs commit -q -m "Deploy documentation from $GITHUB_SHA"
snapshot=$(git -C docs rev-parse HEAD)
staged=$(mktemp -d "$RUNNER_TEMP/snapshot.XXXXXXXX")
git -C docs archive HEAD | tar -x -C "$staged"
test "$(cd "$staged" && find . -type f ! -name build-manifest.json -print0 | LC_ALL=C sort -z |
  xargs -0 sha256sum | sha256sum | cut -d ' ' -f 1)" = "$EXPECTED"
cmp docs/build-manifest.json "$staged/build-manifest.json"
python scripts/verify_pages.py "$staged"
if [[ "$mode" == rehearse ]]; then
  gh api "$api/pages/builds/latest" --jq '{commit,status}'
  echo 'Rehearsal complete. No push or Pages build request.'
  exit 0
fi

[[ "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_EVENT_NAME" == push || "$GITHUB_EVENT_NAME" == workflow_dispatch ]]
test "$(gh api "$api/commits/main" --jq .sha)" = "$GITHUB_SHA"
git -C docs remote add origin "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY.git"
git -C docs -c credential.helper='!gh auth git-credential' push \
  --force-with-lease="refs/heads/gh-pages:$previous" origin HEAD:refs/heads/gh-pages
# GITHUB_TOKEN pushes do not reliably start a branch-based Pages build.
sleep 15
if [[ "$(gh api "$api/pages/builds/latest" --jq .commit)" != "$snapshot" ]]; then
  gh api --method POST "$api/pages/builds"
fi
for attempt in {1..45}; do
  if gh api "$api/pages/builds/latest" | jq -e --arg sha "$snapshot" \
       '.commit == $sha and .status == "built"' >/dev/null &&
     curl --connect-timeout 5 --max-time 15 -fsS \
       "https://cacontology.projectvic.org/build-manifest.json?rev=$GITHUB_SHA" |
       jq -e --arg sha "$GITHUB_SHA" '.generator_commit == $sha' >/dev/null &&
     python scripts/verify_pages.py "$staged" --live; then
    echo "Verified live deployment $snapshot from $GITHUB_SHA"
    exit 0
  fi
  sleep 10
done
echo "Check Pages and the rollback instructions in README.md. Previous snapshot $previous" >&2
exit 1
