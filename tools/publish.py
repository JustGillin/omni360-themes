"""Publishes a checked theme: its zip as a Release, its preview, its entry in themes.json.

    python tools/publish.py --clean clean/ --report report.json --issue 12 [--plan-only]

--plan-only says what publishing would do (the id, new or an update) or why
it can't, without doing it: the check workflow puts that in its comment.
The repo's owner may publish anything; anyone else only new themes and
updates to their own.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile

from PIL import Image

import themestore as ts

PREVIEW_W = 512


def plan(meta, index, owner):
    """(theme id, existing entry or None, error or None)."""
    submitter = meta.get('submitter', '')
    update_id = (meta.get('updateId') or '').strip().lower()
    if update_id:
        entry = ts.find_theme(index, update_id)
        if entry is None:
            return None, None, 'There is no theme "%s" to update.' % update_id
        if submitter not in (entry.get('owner'), owner):
            return None, None, 'Only %s can update "%s".' % (entry.get('owner'), update_id)
        if meta['version'] == entry['version']:
            return None, None, ('"%s" is already at version %s: raise the version in theme.txt.'
                                % (update_id, meta['version']))
        return update_id, entry, None
    base = ts.slug(meta['name'])
    entry = ts.find_theme(index, base)
    if entry is not None and entry.get('owner') == submitter:
        return None, None, ('You already have a theme called "%s". To update it, submit again with '
                            '"Update to: %s".' % (meta['name'], base))
    theme_id, n = base, 2
    while ts.find_theme(index, theme_id) is not None:
        theme_id = '%s-%d' % (base, n)
        n += 1
    return theme_id, None, None


def build_zip(clean_dir):
    """The theme's files at the zip's top, in a set order with a set date, so the same theme makes the same zip."""
    paths = []
    for root, _, files in os.walk(clean_dir):
        for f in files:
            full = os.path.join(root, f)
            paths.append((os.path.relpath(full, clean_dir).replace(os.sep, '/'), full))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel, full in sorted(paths):
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(full, 'rb') as f:
                z.writestr(info, f.read())
    return out.getvalue()


def write_preview(clean_dir, meta, theme_id):
    """previews/<id>.jpg: its preview.jpg, or else the wallpaper it starts with, 512 px wide."""
    src = os.path.join(clean_dir, 'preview.jpg')
    if not os.path.exists(src) and meta.get('wallpaper'):
        src = os.path.join(clean_dir, *meta['wallpaper'].split('/'))
    os.makedirs(ts.PREVIEWS, exist_ok=True)
    dst = os.path.join(ts.PREVIEWS, theme_id + '.jpg')
    if not os.path.exists(src):
        img = Image.new('RGB', (PREVIEW_W, PREVIEW_W * 9 // 16), (24, 24, 24))
    else:
        img = Image.open(src).convert('RGB')
        if img.width > PREVIEW_W:
            img = img.resize((PREVIEW_W, max(1, img.height * PREVIEW_W // img.width)), Image.LANCZOS)
    img.save(dst, 'JPEG', quality=85, optimize=True)
    return 'previews/%s.jpg' % theme_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clean', required=True)
    ap.add_argument('--report', required=True)
    ap.add_argument('--issue', required=True)
    ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--dist', default='dist')
    args = ap.parse_args()

    with open(args.report, encoding='utf-8') as f:
        report = json.load(f)
    owner = ts.REPO.split('/')[0]
    index = ts.load_index()
    if not report['ok']:
        print(json.dumps({'ok': False, 'error': 'The theme has not passed its checks.'}))
        return 1
    meta = report['meta']
    theme_id, entry, error = plan(meta, index, owner)
    result = {'ok': error is None, 'error': error, 'id': theme_id, 'update': entry is not None,
              'tag': ts.release_tag(theme_id, meta['version']) if theme_id else None}
    if args.plan_only or error:
        print(json.dumps(result))
        return 0 if error is None else 1

    data = build_zip(args.clean)
    os.makedirs(args.dist, exist_ok=True)
    zip_path = os.path.join(args.dist, theme_id + '.zip')
    with open(zip_path, 'wb') as f:
        f.write(data)
    tag = result['tag']
    notes = 'By %s. Submitted in #%s.' % (meta['author'], args.issue)
    # gh's own output goes to the log, not to stdout: stdout is this script's
    # result, read as JSON. A Release left by a run that failed after making
    # it gets this zip in place of its own, so publishing can simply run again.
    exists = subprocess.run(['gh', 'release', 'view', tag, '--repo', ts.REPO], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL).returncode == 0
    if exists:
        subprocess.run(['gh', 'release', 'upload', tag, zip_path, '--repo', ts.REPO, '--clobber'], check=True,
                       stdout=sys.stderr)
    else:
        subprocess.run(['gh', 'release', 'create', tag, zip_path, '--repo', ts.REPO, '--title',
                        '%s %s' % (meta['name'], meta['version']), '--notes', notes], check=True,
                       stdout=sys.stderr)

    # Its category: one named after /approve ("/approve games"), else the
    # form's, else what it was, else Other.
    words = os.environ.get('COMMENT_BODY', '').split()
    chosen = ts.category_id(' '.join(words[1:])) if len(words) > 1 else None
    if chosen is None:
        import issue
        chosen = ts.category_id(issue.fields(os.environ.get('ISSUE_BODY', '')).get('category', ''))
    if chosen is None:
        chosen = entry.get('category') if entry and entry.get('category') else 'other'
    paths = [os.path.relpath(os.path.join(d, f), args.clean) for d, _, fs in os.walk(args.clean) for f in fs]

    today = datetime.date.today().isoformat()
    new = {
        'id': theme_id,
        'name': meta['name'],
        'author': meta['author'],
        'owner': entry['owner'] if entry else meta.get('submitter', owner),
        'version': meta['version'],
        'description': meta.get('description', ''),
        'tags': meta.get('tags', []),
        'category': chosen,
        'has': ts.theme_parts(paths),
        'format': meta.get('format', 2),
        'minApp': meta.get('minApp', ''),
        'preview': write_preview(args.clean, meta, theme_id),
        'download': ts.download_url(theme_id, meta['version']),
        'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'downloads': entry.get('downloads', 0) if entry else 0,
        'added': entry['added'] if entry else today,
        'updated': today,
        'issue': int(args.issue),
    }
    index['themes'] = [t for t in index['themes'] if t['id'] != theme_id] + [new]
    ts.save_index(index)
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
