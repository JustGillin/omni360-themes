"""Takes a theme down: out of themes.json, its preview and every Release of it deleted.

    python tools/remove.py <id>

Consoles that already installed it keep it; the store just stops offering it.
"""
import os
import subprocess
import sys

import themestore as ts


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    theme_id = sys.argv[1].strip().lower()
    index = ts.load_index()
    if ts.find_theme(index, theme_id) is None:
        print('No theme "%s" in the index.' % theme_id)
        return 1
    tags = subprocess.run(['gh', 'api', '--paginate', 'repos/%s/releases?per_page=100' % ts.REPO, '--jq',
                           '.[].tag_name'], check=True, capture_output=True, text=True).stdout.split()
    for tag in tags:
        if tag.startswith(theme_id + '-v'):
            subprocess.run(['gh', 'release', 'delete', tag, '--repo', ts.REPO, '--yes', '--cleanup-tag'], check=True)
            print('deleted release', tag)
    index['themes'] = [t for t in index['themes'] if t['id'] != theme_id]
    ts.save_index(index)
    preview = os.path.join(ts.PREVIEWS, theme_id + '.jpg')
    if os.path.exists(preview):
        os.remove(preview)
    print('removed', theme_id)
    return 0


if __name__ == '__main__':
    sys.exit(main())
