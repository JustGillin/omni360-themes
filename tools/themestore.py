"""Shared bits for the theme store's scripts: theme.txt, tags, the index."""
import datetime
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'themes.json')
PREVIEWS = os.path.join(ROOT, 'previews')
REPO = os.environ.get('GITHUB_REPOSITORY', 'JustGillin/omni360-themes')
INDEX_FORMAT = 1

# The store's categories - each theme is in one: its id in the index, and its
# name on the submit form and the console. The console shows a row for each
# that has a theme, in this order.
CATEGORIES = [('dashboards', 'Dashboards'), ('games', 'Games'), ('films-tv', 'Films and TV'),
              ('music', 'Music'), ('anime', 'Anime'), ('art', 'Art and colour'), ('other', 'Other')]


def category_id(text):
    """A category's id, from its id or its name on the form; None if it isn't one."""
    t = (text or '').strip().lower()
    for cid, name in CATEGORIES:
        if t in (cid, name.lower()):
            return cid
    return None


# What a theme brings of its own, by the folder it's in: the console's filters.
PARTS = [('sounds', 'sounds/'), ('font', 'fonts/'), ('icons', 'icons/'), ('buttons', 'buttons/'),
         ('wallpaper', 'wallpapers/'), ('pictures', 'images/')]


def theme_parts(paths):
    """A theme's "has" from its files' paths, relative to its folder or under one top folder."""
    lower = ['/' + p.replace('\\', '/').lower() for p in paths]
    return [part for part, folder in PARTS if any('/' + folder in p for p in lower)]

# theme.txt's own lines, before the look.
HEADER_KEYS = ['format', 'name', 'author', 'version', 'description', 'tags', 'min-app']
# The look: what Omni360's IsLookSetting takes, by prefix.
LOOK_PREFIXES = ['theme', 'accent', 'carousel-', 'home-', 'colors', 'tile-style', 'case-banner', 'font',
                 'wallpaper']
# An image widget's picture: the first's, or a copy's (home-image-2-file...).
IMAGE_FILE_KEY = re.compile(r'^home-image(-[0-9]+)?-file$')
# Never in a published theme: the console's own record of where it came from,
# and settings that are the person's, not the theme's.
DROP_KEYS = {'home-view', 'theme-name', 'theme-folder', 'store-id', 'store-version'}

# Built-in names that aren't files (docs/themes.md in the app).
BUILTIN_FONTS = {'selawik', 'open-sans', 'space-grotesk', 'barlow', 'titillium-web', 'chakra-petch'}
BUILTIN_BUTTONS = {'flat', 'jewel', 'original-xbox', 'design'}
BUILTIN_ICONS = {'outline', 'filled', 'original-xbox'}
BUILTIN_SOUNDS = {'glass', 'felt', 'deep', 'soft', 'ticks', 'click', 'classic'}

# One spelling for words people write two ways: Canadian wins.
TAG_SPELLINGS = {'gray': 'grey', 'color': 'colour', 'colors': 'colours', 'colorful': 'colourful',
                 'favorite': 'favourite', 'favorites': 'favourites'}


def parse_theme_txt(text):
    """[(key, value)] in order; comments and lines without a key skipped."""
    pairs = []
    for line in text.splitlines():
        line = line.strip('\r')
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        pairs.append((key.strip().lower(), value.strip()))
    return pairs


def is_look_key(key):
    return any(key == p or key.startswith(p) for p in LOOK_PREFIXES)


def tidy_tags(value):
    """'Dark, Anime ,anime, Gray' -> ['dark', 'anime', 'grey']."""
    out = []
    for raw in value.split(','):
        tag = re.sub(r'\s+', ' ', raw.strip().lower())
        tag = TAG_SPELLINGS.get(tag, tag)
        if tag and tag not in out:
            out.append(tag)
    return out


def slug(name):
    s = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return s[:40].strip('-') or 'theme'


def load_index():
    if not os.path.exists(INDEX):
        return {'format': INDEX_FORMAT, 'updated': None, 'tags': [], 'featured': [], 'themes': []}
    with open(INDEX, encoding='utf-8') as f:
        return json.load(f)


def save_index(index):
    counts = {}
    for t in index['themes']:
        for tag in t.get('tags', []):
            counts[tag] = counts.get(tag, 0) + 1
    index['tags'] = [{'tag': k, 'count': v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    index['categories'] = [{'id': cid, 'name': name,
                            'count': sum(1 for t in index['themes'] if t.get('category') == cid)}
                           for cid, name in CATEGORIES]
    index['themes'].sort(key=lambda t: t['name'].lower())
    index['featured'] = [i for i in index.get('featured', []) if any(t['id'] == i for t in index['themes'])]
    index['updated'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with open(INDEX, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(index, f, indent=2, ensure_ascii=False)
        f.write('\n')


def find_theme(index, theme_id):
    for t in index['themes']:
        if t['id'] == theme_id:
            return t
    return None


def release_tag(theme_id, version):
    return '%s-v%s' % (theme_id, version)


def download_url(theme_id, version):
    return 'https://github.com/%s/releases/download/%s/%s.zip' % (REPO, release_tag(theme_id, version), theme_id)
