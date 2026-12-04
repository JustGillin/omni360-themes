#!/usr/bin/env bash
# The check's comment on the issue: one comment, edited each time the check
# runs again, so a fixed theme doesn't leave a trail of old results.
set -eu
FILE="$1"
id="$(gh api "repos/$GITHUB_REPOSITORY/issues/$ISSUE_NUMBER/comments" --paginate \
      --jq '.[] | select(.user.login == "github-actions[bot]") | select(.body | contains("<!-- omni360-theme-check -->")) | .id' \
      | head -n 1)"
if [ -n "$id" ]; then
    gh api -X PATCH "repos/$GITHUB_REPOSITORY/issues/comments/$id" -F "body=@$FILE" > /dev/null
else
    gh issue comment "$ISSUE_NUMBER" --repo "$GITHUB_REPOSITORY" --body-file "$FILE"
fi
