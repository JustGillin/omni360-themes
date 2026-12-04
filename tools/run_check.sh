#!/usr/bin/env bash
# Fetches the issue's zip, checks it, and plans its publish, into work/.
# Needs ISSUE_BODY, ISSUE_NUMBER and SUBMITTER in the environment; NSFW=0
# skips the picture scan (publishing re-checks what was already reviewed).
set -u
rm -rf work
mkdir -p work

if python tools/issue.py fetch work/theme.zip > work/fetch.log 2> work/fetch.err; then
    UPDATE_ID="$(python tools/issue.py field "Updating a theme?")"
    extra=()
    if [ "${NSFW:-1}" = "0" ]; then extra+=(--no-nsfw); fi
    python tools/theme_check.py --zip work/theme.zip --out work/clean --review work/review \
        --report work/report.json --submitter "$SUBMITTER" --update-id "$UPDATE_ID" "${extra[@]}"
else
    python - <<'EOF'
import json
err = open('work/fetch.err', encoding='utf-8').read().strip() or "The zip couldn't be downloaded."
json.dump({'ok': False, 'errors': [err.splitlines()[-1]], 'notes': [], 'flags': [], 'meta': {}, 'files': [],
           'review': []}, open('work/report.json', 'w', encoding='utf-8'))
EOF
    mkdir -p work/clean work/review
fi

python tools/publish.py --clean work/clean --report work/report.json --issue "$ISSUE_NUMBER" --plan-only \
    > work/plan.json || true
cat work/plan.json
