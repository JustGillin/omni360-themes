"""The submission issue's side of the workflows.

    python tools/issue.py fetch <zip path>          the form's zip, downloaded (ISSUE_BODY in the environment)
    python tools/issue.py field <heading>           one answer from the form
    python tools/issue.py comment <report> <plan> <out.md>   the bot's comment

The issue body is someone else's text: it's read from the environment, never
put on a command line, and the zip is only fetched from GitHub's own hosts.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

import themestore as ts

MARKER = '<!-- omni360-theme-check -->'
MAX_ZIP = 20 * 1024 * 1024
ALLOWED_HOSTS = {'github.com', 'objects.githubusercontent.com', 'user-images.githubusercontent.com',
                 'private-user-images.githubusercontent.com', 'release-assets.githubusercontent.com'}


def fields(body):
    """{heading: answer} from an issue form's body."""
    out = {}
    for part in re.split(r'(?m)^### ', body or ''):
        if not part.strip():
            continue
        head, _, rest = part.partition('\n')
        answer = rest.strip()
        out[head.strip().lower()] = '' if answer == '_No response_' else answer
    return out


def zip_urls(body):
    """Every zip from GitHub anywhere in the issue, in order, each once. Anywhere, not only under its
    heading: editing an issue can drop a new zip above it, next to the old one."""
    out = []
    for url in re.findall(r'https://[^\s)\]>"]+', body or ''):
        u = urllib.parse.urlparse(url)
        if u.hostname in ALLOWED_HOSTS and url.lower().split('?')[0].endswith('.zip') and url not in out:
            out.append(url)
    return out


class OnlyGitHub(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(newurl).hostname not in ALLOWED_HOSTS:
            raise urllib.error.HTTPError(newurl, code, 'redirect off GitHub refused', headers, fp)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlparse(newurl).hostname != 'github.com':
            new.headers.pop('Authorization', None)  # the token only goes to github.com
        return new


def fetch(path):
    urls = zip_urls(os.environ.get('ISSUE_BODY', ''))
    if not urls:
        print('No zip from GitHub in the issue: drag the .zip into "Your theme\'s zip".', file=sys.stderr)
        return 1
    if len(urls) > 1:
        # Which one is meant is the submitter's to say, not the check's to guess.
        print('There are %d zips in this issue: edit it and delete the old one, so only the zip to check is '
              'left.' % len(urls), file=sys.stderr)
        return 1
    url = urls[0]
    req = urllib.request.Request(url, headers={'User-Agent': 'omni360-themes-check'})
    token = os.environ.get('GITHUB_TOKEN')
    if token and urllib.parse.urlparse(url).hostname == 'github.com':
        req.add_header('Authorization', 'Bearer ' + token)
    opener = urllib.request.build_opener(OnlyGitHub)
    got = 0
    with opener.open(req, timeout=60) as r, open(path, 'wb') as f:
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            got += len(chunk)
            if got > MAX_ZIP:
                print('The zip is over 20 MB.', file=sys.stderr)
                return 1
            f.write(chunk)
    print(url)
    return 0


def comment(report_path, plan_path, out_path):
    with open(report_path, encoding='utf-8') as f:
        r = json.load(f)
    plan = {}
    if plan_path and os.path.exists(plan_path):
        with open(plan_path, encoding='utf-8') as f:
            text = f.read().strip()
        plan = json.loads(text) if text else {}
    meta = r.get('meta', {})
    issue = os.environ.get('ISSUE_NUMBER', '0')
    run = os.environ.get('GITHUB_RUN_ID', '0')
    lines = [MARKER]
    if r['ok'] and plan.get('ok', True):
        lines.append('### ✅ Checks passed')
    else:
        lines.append('### ❌ Needs changes')
    if meta.get('name'):
        def cell(text):
            # The submitter's text, kept inside its table cell and shown as written.
            return str(text).replace('\\', '\\\\').replace('|', '\\|').replace('<', '&lt;').replace('\n', ' ')
        tags = ', '.join(meta.get('tags') or []) or '(none)'
        lines += ['', '| | |', '|---|---|',
                  '| Name | %s |' % cell(meta['name']), '| Author | %s |' % cell(meta.get('author', '')),
                  '| Version | %s |' % cell(meta.get('version', '')),
                  '| Description | %s |' % cell(meta.get('description') or '(none)'),
                  '| Tags | %s |' % cell(tags), '| Size | %.1f MB |' % (meta.get('size', 0) / 1048576.0)]
        if plan.get('id'):
            lines.append('| Will publish as | `%s` (%s) |' % (plan['id'], 'update' if plan.get('update') else 'new'))
    plan_error = plan.get('error') if r['ok'] else None  # a failed check says why itself
    if r['errors'] or plan_error:
        lines += ['', '**Please fix, then edit this issue with a new zip:**']
        lines += ['- ' + e for e in r['errors']]
        if plan_error:
            lines.append('- ' + plan_error)
    if r['flags']:
        lines += ['', '**For the reviewer to look at:**'] + ['- ⚠️ ' + f for f in r['flags']]
    if r['notes']:
        lines += ['', '<details><summary>What the check changed (%d)</summary>' % len(r['notes']), '']
        lines += ['- ' + n for n in r['notes']] + ['', '</details>']
    if r.get('review'):
        base = 'https://raw.githubusercontent.com/%s/review/issue-%s/' % (ts.REPO, issue)
        lines += ['', '<details open><summary>Every picture in the theme</summary>', '']
        for label, fname in r['review']:
            lines.append('**%s**<br><img src="%s%s?run=%s" width="360">' % (label, base, fname, run))
            lines.append('')
        lines.append('</details>')
    if r['ok'] and plan.get('ok', True):
        lines += ['', '_The maintainer will review it. `/approve` publishes it._']
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'fetch' and len(sys.argv) == 3:
        return fetch(sys.argv[2])
    if cmd == 'field' and len(sys.argv) == 3:
        print(fields(os.environ.get('ISSUE_BODY', '')).get(sys.argv[2].lower(), ''))
        return 0
    if cmd == 'comment' and len(sys.argv) == 5:
        return comment(sys.argv[2], sys.argv[3], sys.argv[4])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
