#!/usr/bin/env bash
set -euo pipefail

if [[ $GITHUB_EVENT_NAME != pull_request_target ||
      ! $BASE =~ ^[0-9a-f]{40}$ || ! $HEAD_SHA =~ ^[0-9a-f]{40}$ ||
      ! $PR_NUMBER =~ ^[1-9][0-9]*$ ]]; then
    echo "pull-request mode needs a pull_request_target event with both commits" >&2
    exit 2
fi

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
repo="$scratch/objects.git"
git init --quiet --bare "$repo"
# Only the base repository receives the read token. Never persist credentials.
auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')
unset GH_TOKEN
AUTH_HEADER="Authorization: Basic $auth" git -C "$repo" \
    --config-env=http.extraHeader=AUTH_HEADER -c http.followRedirects=false \
    fetch --quiet --no-tags --no-recurse-submodules \
    "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY.git" "$BASE" "refs/pull/$PR_NUMBER/head:refs/heads/pr"
if [[ $(git -C "$repo" rev-parse refs/heads/pr) != "$HEAD_SHA" ]]; then
    echo "The pull request changed since this event. Check the latest run." >&2
    exit 2
fi
git -C "$repo" symbolic-ref HEAD refs/heads/pr
git -C "$repo" cat-file blob "$BASE:$CONFIG" > "$scratch/gates.yml"
python -I -m jev_gate --config "$scratch/gates.yml" --mode diff --committed \
    --base "$BASE" --root "$repo" --jobs "$JOBS"
