#!/usr/bin/env bash
# Puts work/review's pictures on the `review` branch under issue-<n>/, so the
# check's comment can show them - or, with "remove", takes that folder away.
# Two checks can push at once: each try starts again from the branch's tip.
set -u
N="$ISSUE_NUMBER"
MODE="${1:-}"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

attempt() {
    local dir
    dir="$(mktemp -d)"
    if git ls-remote --exit-code --heads origin review > /dev/null; then
        git fetch -q --depth 1 origin review || return 1
        git worktree add -q --detach "$dir" FETCH_HEAD || return 1
    else
        git worktree add -q --orphan -b "review-$RANDOM" "$dir" || return 1
    fi
    rm -rf "$dir/issue-$N"
    if [ "$MODE" != "remove" ] && ls work/review/*.jpg > /dev/null 2>&1; then
        mkdir -p "$dir/issue-$N"
        cp work/review/*.jpg "$dir/issue-$N/"
    fi
    git -C "$dir" add -A
    if git -C "$dir" diff --cached --quiet; then
        echo "review: nothing to change"
        git worktree remove --force "$dir"
        return 0
    fi
    git -C "$dir" commit -q -m "Review pictures for #$N"
    if git -C "$dir" push -q origin HEAD:refs/heads/review; then
        git worktree remove --force "$dir"
        return 0
    fi
    git worktree remove --force "$dir"
    return 1
}

for i in 1 2 3 4 5; do
    if attempt; then exit 0; fi
    sleep $((i * 3))
done
echo "review: couldn't push" >&2
exit 1
