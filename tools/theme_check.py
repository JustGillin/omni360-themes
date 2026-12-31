"""Checks a submitted theme zip and writes a cleaned copy of it.

    python tools/theme_check.py --zip theme.zip --out clean/ --review review/ --report report.json
        [--submitter LOGIN] [--update-id ID]

Nothing is published as uploaded: every picture is decoded and saved again,
fonts and sounds are opened, only known folders and file types are kept,
and theme.txt is rewritten from the lines it may have. The report says what
was wrong (errors: refused), what was changed (notes), what to look at
(flags: possible adult pictures or bad words), and the theme's details.
"""
import argparse
import io
import json
import os
import posixpath
import re
import shutil
import sys
import wave
import zipfile

from PIL import Image

import themestore as ts

MAX_ZIP = 20 * 1024 * 1024        # the upload, and the theme once cleaned
MAX_FILE = 8 * 1024 * 1024        # any one file, unpacked
MAX_UNPACKED = 60 * 1024 * 1024   # the whole zip unpacked (a zip bomb stops here)
MAX_FILES = 300
WALLPAPER_MAX = (1920, 1080)
SMALL_MAX = 512                   # the console's limit for Images, Buttons, Icons
PREVIEW_MAX_W = 1280
REVIEW_W = 480
# Omni360's kSounds (src/UiSound.cpp): every name it plays, and the longest it takes.
SOUND_NAMES = {'move', 'select', 'back', 'edge', 'tab', 'adjust', 'page', 'on', 'off', 'mark', 'unmark', 'denied',
               'open', 'close', 'game', 'game-close', 'zoom-out', 'zoom-in', 'grab', 'drop', 'delete', 'toast',
               'success', 'error', 'warning', 'connect', 'disconnect', 'queued', 'ready', 'startup', 'welcome',
               'launch', 'sleep', 'shutdown'}
SOUND_MAX_SECONDS = 2.0
SOUND_LONG = {'ready', 'startup', 'welcome', 'launch', 'sleep', 'shutdown'}
SOUND_LONG_MAX_SECONDS = 6.0
IMAGE_EXT = {'.jpg', '.jpeg', '.png'}
NSFW_CLASSES = {'FEMALE_BREAST_EXPOSED', 'FEMALE_GENITALIA_EXPOSED', 'MALE_GENITALIA_EXPOSED', 'ANUS_EXPOSED',
                'BUTTOCKS_EXPOSED'}
# A flag for the reviewer, not a verdict: 0.45 flagged the shaded Xbox 360 orb
# as "buttocks" (52%) on issue #2.
NSFW_SCORE = 0.6

Image.MAX_IMAGE_PIXELS = 40_000_000


class Report:
    def __init__(self):
        self.errors, self.notes, self.flags = [], [], []
        self.meta = {}
        self.files = []
        self.review = []  # (label, file name in the review folder)

    def to_dict(self):
        return {'ok': not self.errors, 'errors': self.errors, 'notes': self.notes, 'flags': self.flags,
                'meta': self.meta, 'files': self.files, 'review': self.review}


def safe_name(name):
    """A zip member's path, or None if it could land outside the folder."""
    name = name.replace('\\', '/')
    if name.startswith('/') or (len(name) > 1 and name[1] == ':'):
        return None
    parts = [p for p in name.split('/') if p not in ('', '.')]
    if any(p == '..' for p in parts):
        return None
    return '/'.join(parts)


def read_zip(path, report):
    """{relative path: bytes} below the folder holding theme.txt."""
    if os.path.getsize(path) > MAX_ZIP:
        report.errors.append('The zip is over %d MB.' % (MAX_ZIP // (1024 * 1024)))
        return None
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        report.errors.append("That isn't a zip file.")
        return None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        report.errors.append('The zip has more than %d files.' % MAX_FILES)
        return None
    total = 0
    names = {}
    for info in infos:
        name = safe_name(info.filename)
        if name is None:
            report.errors.append('Refused a file with an unsafe path: %s' % info.filename)
            return None
        if name.startswith('__MACOSX/') or posixpath.basename(name) in ('.DS_Store', 'Thumbs.db', 'desktop.ini'):
            continue
        if info.file_size > MAX_FILE:
            report.errors.append('%s is over %d MB.' % (name, MAX_FILE // (1024 * 1024)))
            return None
        total += info.file_size
        if total > MAX_UNPACKED:
            report.errors.append('The zip unpacks to more than %d MB.' % (MAX_UNPACKED // (1024 * 1024)))
            return None
        names[name] = info
    # theme.txt at the top, or in one folder at the top.
    tops = [n for n in names if posixpath.basename(n).lower() == 'theme.txt' and n.count('/') <= 1]
    if len(tops) != 1:
        report.errors.append('The zip needs exactly one theme.txt, at its top or in one folder.'
                             if tops else 'There is no theme.txt in the zip.')
        return None
    prefix = posixpath.dirname(tops[0])
    files = {}
    for name, info in names.items():
        if prefix:
            if not name.startswith(prefix + '/'):
                report.notes.append('Left out %s (outside the theme folder).' % name)
                continue
            rel = name[len(prefix) + 1:]
        else:
            rel = name
        data = z.read(info)
        if len(data) != info.file_size:
            report.errors.append('%s did not unpack properly.' % name)
            return None
        files[rel] = data
    return files


TILE_KEY = re.compile(r'^home-tile-[0-9]+$')
TILE_PICTURE_FIELDS = (' picture=', ' bg-picture=')


def tile_picture_span(line, field):
    """Where a tile line's picture= or bg-picture= value is, as Omni360's
    ParseTile reads it (it may have spaces): (start, end), or None."""
    at = line.find(field)
    if at < 0:
        return None
    start = at + len(field)
    end = line.find(' bg-picture=', start) if field == ' picture=' else -1
    label = line.find(' label=', start)
    if end < 0 or (label >= 0 and label < end):
        end = label
    if end < 0:
        end = len(line)
    return start, end


def find_file(files, folder, name):
    """The key of folder/name in files, matched without case, or None."""
    want = (folder + '/' + name).lower() if folder else name.lower()
    for k in files:
        if k.lower() == want:
            return k
    return None


def clean_image(data, max_w, max_h, as_jpeg, label, report):
    """The picture decoded and saved again, within max_w x max_h; None if it isn't one."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        report.errors.append("%s isn't a picture Omni360 can read." % label)
        return None, None
    if img.width * img.height == 0:
        report.errors.append('%s is empty.' % label)
        return None, None
    if img.width > max_w or img.height > max_h:
        scale = min(max_w / img.width, max_h / img.height)
        size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
        report.notes.append('Made %s smaller: %dx%d to %dx%d.' % (label, img.width, img.height, size[0], size[1]))
        img = img.resize(size, Image.LANCZOS)
    out = io.BytesIO()
    if as_jpeg:
        img.convert('RGB').save(out, 'JPEG', quality=90, optimize=True)
    else:
        img.convert('RGBA').save(out, 'PNG', optimize=True)
    return out.getvalue(), img


def check_wav(data, label, report):
    try:
        w = wave.open(io.BytesIO(data))
        ok = w.getsampwidth() == 2 and w.getcomptype() == 'NONE' and w.getnchannels() in (1, 2)
        seconds = w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        report.errors.append("%s isn't a WAV file." % label)
        return False
    if not ok:
        report.errors.append('%s must be 16-bit PCM, mono or stereo.' % label)
        return False
    stem = posixpath.splitext(label.replace('\\', '/').rsplit('/', 1)[-1])[0].lower()
    longest = SOUND_LONG_MAX_SECONDS if stem in SOUND_LONG else SOUND_MAX_SECONDS
    if seconds > longest:
        report.errors.append('%s is %.1f s long; Omni360 plays that one only up to %d s.' % (label, seconds, longest))
        return False
    return True


def check_font(data, label, report):
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(io.BytesIO(data))
        f['cmap']
        f['glyf']
    except Exception:
        report.errors.append("%s isn't a TrueType font Omni360 can use." % label)
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--zip', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--review', required=True)
    ap.add_argument('--report', required=True)
    ap.add_argument('--submitter', default='')
    ap.add_argument('--update-id', default='')
    ap.add_argument('--no-nsfw', action='store_true', help='skip the picture scan (local tests)')
    args = ap.parse_args()

    report = Report()
    for d in (args.out, args.review):
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d)
    files = read_zip(args.zip, report)
    if files is not None:
        check_theme(files, args, report)
    with open(args.report, 'w', encoding='utf-8') as f:
        json.dump(report.to_dict(), f, indent=2, ensure_ascii=False)
    print(json.dumps({'ok': not report.errors, 'errors': report.errors, 'flags': report.flags}, indent=2))
    return 0


def check_theme(files, args, report):
    out_files = {}  # relative path in the clean theme -> bytes
    images = []     # (label, PIL image) for the picture scan and review

    # --- theme.txt ---
    key = find_file(files, '', 'theme.txt')
    raw = files.pop(key)
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        report.errors.append('theme.txt must be saved as UTF-8 text.')
        return
    pairs = ts.parse_theme_txt(text)
    if len(pairs) > 600:
        report.errors.append('theme.txt has too many lines.')
        return
    header, look, seen = {}, [], set()
    for k, v in pairs:
        if any(ord(c) < 32 for c in v):
            report.errors.append('theme.txt line "%s" has control characters.' % k)
            return
        if len(v) > 300:
            report.errors.append('theme.txt line "%s" is too long.' % k)
            return
        if k in seen:
            continue  # the console reads the first
        seen.add(k)
        if k in ts.HEADER_KEYS:
            header[k] = v
        elif k in ts.DROP_KEYS:
            report.notes.append('Left out "%s:" (it belongs to each console, not the theme).' % k)
        elif ts.is_look_key(k):
            if v:
                look.append((k, v))
        else:
            report.notes.append('Left out "%s:", which Omni360 doesn\'t know.' % k)
    look_map = dict(look)

    name = header.get('name', '').strip()
    author = header.get('author', '').strip()
    version = header.get('version', '').strip()
    description = header.get('description', '').strip()
    tags = ts.tidy_tags(header.get('tags', ''))
    if not name:
        report.errors.append('theme.txt needs a "name:".')
    elif len(name) > 48:
        report.errors.append('The name is over 48 characters.')
    if not author:
        report.errors.append('theme.txt needs an "author:".')
    elif len(author) > 32:
        report.errors.append('The author is over 32 characters.')
    if not version:
        report.errors.append('theme.txt needs a "version:" (1, 1.1, 2...).')
    elif len(version) > 16 or not all(c.isalnum() or c in '._-' for c in version):
        report.errors.append('The version may only have letters, numbers, dots and dashes.')
    if len(description) > 200:
        report.errors.append('The description is over 200 characters.')
    if len(tags) > 10:
        report.errors.append('Up to 10 tags, please.')
    if any(len(t) > 24 for t in tags):
        report.errors.append('Tags are a few words each: under 24 characters.')
    fmt = header.get('format', '1').strip()
    if fmt not in ('1', '2'):
        report.errors.append('This theme is format %s; this store takes format 2.' % fmt)
        return

    # --- the files: each kind from its folder, or (format 1) loose at the top ---
    def take(kind_folder, value, loose_ok=True):
        k = find_file(files, kind_folder, value)
        if k is None and loose_ok:
            k = find_file(files, '', value)
            if k is not None:
                report.notes.append('Moved %s into %s\\ (format 2).' % (value, kind_folder))
        return k

    used = set()
    consumed = set()  # source files dealt with, kept or refused

    # Wallpapers: every one in Wallpapers\ (alternates), and the one it starts with.
    for k in list(files):
        if k.lower().startswith('wallpapers/') and k.count('/') == 1 and \
                posixpath.splitext(k)[1].lower() in IMAGE_EXT | {'.bmp'}:
            used.add(k)
    wall = look_map.get('wallpaper', '')
    if wall:
        k = take('Wallpapers', wall)
        if k is None:
            report.errors.append('theme.txt starts with the wallpaper "%s", which isn\'t in Wallpapers\\.' % wall)
        else:
            used.add(k)
    for k in sorted(used):
        consumed.add(k)
        base = posixpath.basename(k)
        stem, ext = posixpath.splitext(base)
        data, img = clean_image(files[k], WALLPAPER_MAX[0], WALLPAPER_MAX[1], ext.lower() != '.png',
                                'Wallpapers\\' + base, report)
        if data is not None:
            # A BMP (which the console can't read) as a JPEG.
            out_base = stem + '.jpg' if ext.lower() == '.bmp' else base
            if out_base != base:
                report.notes.append('Saved Wallpapers\\%s as %s.' % (base, out_base))
                if wall.lower() == base.lower():
                    look_map['wallpaper'] = out_base
            out_files['Wallpapers/' + out_base] = data
            images.append(('Wallpaper: ' + out_base, img))

    # Fonts: the one it uses, with a bold beside it; any others in Fonts\.
    font = look_map.get('font', '')
    font_keys = set(k for k in files if k.lower().startswith('fonts/') and k.lower().endswith('.ttf'))
    if font and font.lower() not in ts.BUILTIN_FONTS:
        k = take('Fonts', font)
        if k is None:
            report.errors.append('theme.txt uses the font "%s", which isn\'t in Fonts\\.' % font)
        else:
            font_keys.add(k)
            stem = posixpath.splitext(posixpath.basename(k))[0]
            base = stem.rsplit('-', 1)[0]
            for bold in ('%s-Bold.ttf' % base, '%s-SemiBold.ttf' % base):
                bk = take('Fonts', bold)
                if bk is not None:
                    font_keys.add(bk)
    for k in sorted(font_keys):
        consumed.add(k)
        if check_font(files[k], 'Fonts\\' + posixpath.basename(k), report):
            out_files['Fonts/' + posixpath.basename(k)] = files[k]

    # Sounds: every set in Sounds\, only the files Omni360 plays.
    sounds = look_map.get('home-sounds', '')
    sets = {}
    for k in files:
        parts = k.split('/')
        if len(parts) == 3 and parts[0].lower() == 'sounds':
            sets.setdefault(parts[1], []).append(k)
    if sounds and sounds.lower() not in ts.BUILTIN_SOUNDS and not any(s.lower() == sounds.lower() for s in sets):
        report.errors.append('theme.txt uses the sound set "%s", which isn\'t a folder in Sounds\\.' % sounds)
    for s, keys in sorted(sets.items()):
        for k in sorted(keys):
            consumed.add(k)
            base = posixpath.basename(k)
            stem, ext = posixpath.splitext(base)
            if ext.lower() != '.wav' or stem.lower() not in SOUND_NAMES:
                report.notes.append('Left out Sounds\\%s\\%s (Omni360 plays %s.wav).' % (s, base,
                                    ', '.join(sorted(SOUND_NAMES))))
                continue
            if check_wav(files[k], 'Sounds\\%s\\%s' % (s, base), report):
                out_files['Sounds/%s/%s' % (s, stem.lower() + '.wav')] = files[k]

    # Buttons, icons and the image widgets' pictures: PNG/JPEG, 512 px at most.
    # Each image widget has its own picture: home-image-file for the first,
    # home-image-2-file, home-image-3-file... for its copies.
    image_keys = sorted(k for k in look_map if ts.IMAGE_FILE_KEY.match(k))
    # Each tile's picture and its Picture background's, from Images\ too:
    # named plainly, as Omni360 0.44 writes them (older ones wrote "Theme/").
    tile_names = []  # (key, field, name)
    for key in sorted(k for k in look_map if TILE_KEY.match(k)):
        for field in TILE_PICTURE_FIELDS:
            span = tile_picture_span(' ' + look_map[key], field)
            if span is None:
                continue
            line = ' ' + look_map[key]
            value = line[span[0]:span[1]]
            if not value:
                continue
            plain = value.split('/')[-1]
            if plain != value:
                look_map[key] = (line[:span[0]] + plain + line[span[1]:])[1:]
            tile_names.append((key, field, plain))
    for folder, keys_using, builtins in (('Buttons', ['home-buttons'], ts.BUILTIN_BUTTONS),
                                         ('Icons', ['home-icons'], ts.BUILTIN_ICONS),
                                         ('Images', image_keys, set())):
        keys = set(k for k in files if k.lower().startswith(folder.lower() + '/') and k.count('/') == 1 and
                   posixpath.splitext(k)[1].lower() in IMAGE_EXT)
        for key in keys_using:
            value = look_map.get(key, '')
            if value and value.lower() not in builtins:
                k = take(folder, value)
                if k is None:
                    report.errors.append('theme.txt uses "%s" for %s, which isn\'t in %s\\.' % (value, key, folder))
                else:
                    keys.add(k)
        if folder == 'Images':
            for key, field, value in tile_names:
                k = take(folder, value)
                if k is None:
                    report.errors.append('%s uses "%s" as a picture, which isn\'t in Images\\.' % (key, value))
                else:
                    keys.add(k)
        for k in sorted(keys):
            consumed.add(k)
            base = posixpath.basename(k)
            data, img = clean_image(files[k], SMALL_MAX, SMALL_MAX, False, folder + '\\' + base, report)
            if data is not None:
                name_out = posixpath.splitext(base)[0] + '.png'
                for key in keys_using:
                    if name_out != base and look_map.get(key) == base:
                        look_map[key] = name_out
                if folder == 'Images' and name_out != base:
                    for key, field, value in tile_names:
                        line = ' ' + look_map[key]
                        span = tile_picture_span(line, field)
                        if span is not None and line[span[0]:span[1]] == base:
                            look_map[key] = (line[:span[0]] + name_out + line[span[1]:])[1:]
                out_files['%s/%s' % (folder, name_out)] = data
                images.append(('%s: %s' % (folder[:-1] if folder != 'Images' else 'Image', base), img))

    # The preview.
    pk = find_file(files, '', 'preview.jpg') or find_file(files, '', 'preview.png')
    preview_img = None
    if pk:
        consumed.add(pk)
        data, preview_img = clean_image(files[pk], PREVIEW_MAX_W, PREVIEW_MAX_W, True, 'preview', report)
        if data is not None:
            out_files['preview.jpg'] = data
            images.append(('Preview', preview_img))
    else:
        report.notes.append('No preview.jpg: the store shows its wallpaper instead. A screenshot of Home with the '
                            'theme on shows it best.')

    for k in sorted(files):
        if k not in consumed:
            report.notes.append('Left out %s (not used, or not a kind of file a theme may have).' % k)

    # --- theme.txt, rewritten ---
    lines = ['# An Omni360 theme - see docs/themes.md in the Omni360 repo.', 'format: 2', 'name: ' + name,
             'author: ' + author, 'version: ' + version]
    if description:
        lines.append('description: ' + description)
    if tags:
        lines.append('tags: ' + ', '.join(tags))
    if header.get('min-app'):
        lines.append('min-app: ' + header['min-app'])
    for k, v in look:
        lines.append('%s: %s' % (k, look_map.get(k, v)))
    out_files['theme.txt'] = ('\r\n'.join(lines) + '\r\n').encode('utf-8')

    # The console's drive (FATX) holds names of 42 characters at most, and its
    # unzip leaves longer ones out - so a theme would arrive without them.
    for rel in sorted(out_files):
        for part in rel.split('/'):
            if len(part) > 42:
                report.errors.append('"%s" is %d characters long; the Xbox only takes names up to 42. Rename it.'
                                     % (part, len(part)))
    total = sum(len(v) for v in out_files.values())
    if total > MAX_ZIP:
        report.errors.append('The cleaned theme is over %d MB.' % (MAX_ZIP // (1024 * 1024)))

    report.meta = {'name': name, 'author': author, 'version': version, 'description': description, 'tags': tags,
                   'minApp': header.get('min-app', ''), 'format': 2, 'size': total,
                   'wallpaper': ('Wallpapers/' + look_map['wallpaper']) if look_map.get('wallpaper') else '',
                   'submitter': args.submitter, 'updateId': args.update_id}
    report.files = sorted([{'path': k, 'size': len(v)} for k, v in out_files.items()], key=lambda f: f['path'])

    # --- content flags: for the maintainer to look at, never decided here ---
    words_flagged = []
    try:
        from better_profanity import profanity
        profanity.load_censor_words()
        for label, value in (('name', name), ('author', author), ('description', description),
                             ('tags', ', '.join(tags))):
            if value and profanity.contains_profanity(value):
                words_flagged.append(label)
    except ImportError:
        report.notes.append('(Word check not run here.)')
    for label in words_flagged:
        report.flags.append('Possible bad language in the %s.' % label)

    for i, (label, img) in enumerate(images):
        thumb = img.convert('RGB')
        if thumb.width > REVIEW_W:
            thumb = thumb.resize((REVIEW_W, max(1, int(thumb.height * REVIEW_W / thumb.width))), Image.LANCZOS)
        fname = '%02d.jpg' % i
        thumb.save(os.path.join(args.review, fname), 'JPEG', quality=82)
        report.review.append([label, fname])
    if not args.no_nsfw and images:
        try:
            from nudenet import NudeDetector
            detector = NudeDetector()
            for (label, img), (_, fname) in zip(images, report.review):
                full = os.path.join(args.review, 'scan-' + fname)
                # Transparent parts on mid-grey, not black: a cut-out logo on
                # black reads to the detector as a shaded body.
                scan = img.convert('RGBA')
                flat = Image.new('RGB', scan.size, (128, 128, 128))
                flat.paste(scan, mask=scan.split()[3])
                flat.save(full, 'JPEG', quality=92)
                hits = [d for d in detector.detect(full) if d['class'] in NSFW_CLASSES and d['score'] >= NSFW_SCORE]
                os.remove(full)
                if hits:
                    best = max(hits, key=lambda d: d['score'])
                    report.flags.append('Possible nudity in %s (%s, %.0f%%).' % (label, best['class'].lower().replace(
                        '_', ' '), best['score'] * 100))
        except ImportError:
            report.notes.append('(Picture scan not run here.)')

    if report.errors:
        return
    for rel, data in out_files.items():
        path = os.path.join(args.out, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)


if __name__ == '__main__':
    sys.exit(main())
