"""The maintainer's commands on a published theme's issue, from maintain.yml:

    /feature              show it in the Theme Store's Featured, last of them
    /unfeature            take it out of Featured
    /category <name>      move it to another category (an id or its name)

Each may name the theme after the command's own words ("/feature metro")
when the issue isn't the one it was last published from. COMMENT_BODY and
ISSUE_NUMBER come from the environment. Prints the reply for the issue, and
exits 1 when nothing was changed.
"""
import os
import sys

import themestore as ts


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    words = os.environ.get('COMMENT_BODY', '').split()
    if not words:
        return 1
    command, rest = words[0].lower(), words[1:]
    index = ts.load_index()
    issue = int(os.environ.get('ISSUE_NUMBER', '0') or 0)

    # Which theme: one named, else the one this issue published.
    theme = None
    if rest and command in ('/feature', '/unfeature'):
        theme = ts.find_theme(index, rest[0])
    if theme is None:
        theme = next((t for t in index['themes'] if t.get('issue') == issue), None)
    if theme is None:
        print('No theme in the store was published from this issue.')
        return 1

    featured = index.setdefault('featured', [])
    if command == '/feature':
        if theme['id'] in featured:
            print('**%s** is already featured.' % theme['name'])
            return 1
        featured.append(theme['id'])
        reply = '⭐ **%s** is featured in the Theme Store.' % theme['name']
    elif command == '/unfeature':
        if theme['id'] not in featured:
            print("**%s** isn't featured." % theme['name'])
            return 1
        featured.remove(theme['id'])
        reply = '**%s** is no longer featured.' % theme['name']
    elif command == '/category':
        chosen = ts.category_id(' '.join(rest))
        if chosen is None:
            print('Categories: ' + ', '.join('`%s` (%s)' % (cid, name) for cid, name in ts.CATEGORIES))
            return 1
        theme['category'] = chosen
        reply = '**%s** is in %s now.' % (theme['name'], dict(ts.CATEGORIES)[chosen])
    else:
        return 1
    ts.save_index(index)
    print(reply)
    return 0


if __name__ == '__main__':
    sys.exit(main())
