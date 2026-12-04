"""Refreshes each theme's download count in themes.json from its Releases.

    python tools/downloads.py

Every Release of a theme (<id>-v<version>) counts: an update doesn't reset
how popular it is.
"""
import json
import subprocess
import sys

import themestore as ts


def main():
    out = subprocess.run(['gh', 'api', '--paginate', 'repos/%s/releases?per_page=100' % ts.REPO,
                          '--jq', '.[] | {tag: .tag_name, n: ([.assets[].download_count] | add // 0)}'],
                         check=True, capture_output=True, text=True).stdout
    counts = {}
    for line in out.splitlines():
        if line.strip():
            r = json.loads(line)
            counts[r['tag']] = r['n']
    index = ts.load_index()
    changed = False
    for t in index['themes']:
        n = sum(v for tag, v in counts.items() if tag.startswith(t['id'] + '-v'))
        if n != t.get('downloads', 0):
            t['downloads'] = n
            changed = True
    if changed:
        ts.save_index(index)
    print('changed' if changed else 'unchanged')
    return 0


if __name__ == '__main__':
    sys.exit(main())
