# Omni360 Theme Store

Themes for [Omni360](https://github.com/JustGillin/omni360), the Xbox 360 dashboard. Every theme here shows
up in Omni360's **Store > Themes**, where you can download it and use it in one go.

## Sharing a theme

1. **Make it on the console.** On Home, press Start for **Edit Home**, change what you like, then leave with
   **Save as a theme**. Add more wallpapers, fonts or sounds to its folder if you want - see
   [Making a theme](https://github.com/JustGillin/omni360/blob/master/docs/themes.md).
2. **Add a few details** to its `theme.txt` (over FTP: `Game/Themes/<name>/theme.txt`):
   ```
   version: 1
   description: Gunmetal and embers.
   tags: dark, red, gears of war, games
   ```
   Tags are how people find it: its colours, its mood, what it's about.
3. **Add a screenshot** of Home with your theme on, as `preview.jpg`, if you can. Without one, the store
   shows its wallpaper.
4. **Zip the theme's folder** and [submit it](../../issues/new?template=submit-theme.yml), picking its
   category: Dashboards (a look based on another console or dashboard), Games, Films and TV, Music, Anime,
   Art and colour, or Other. Checks run straight away, and a bot comments with what it found. When the
   maintainer approves it, it's in the store.

To **update** a theme, raise its `version:` and submit it again with its id in "Updating a theme?". Only
the account that first shared a theme can update it.

## What a theme may have

- `theme.txt`, and optionally `preview.jpg`.
- `Wallpapers\` - JPEG or PNG. Bigger than 1920x1080 is made smaller; BMPs are saved as JPEG.
- `Fonts\` - TrueType (`.ttf`) that's free to share.
- `Sounds\<set>\` - 16-bit PCM WAV, up to 2 seconds (6 for the longest moments): `move`, `select`, `back` and
  any of the others [the themes guide](https://github.com/JustGillin/omni360/blob/master/docs/themes.md#sounds) lists.
- `Buttons\`, `Icons\`, `Images\` - PNG or JPEG, 512 px a side at most.
- 20 MB in all, 8 MB for any one file.

Every picture is saved again by the checks, and anything else is left out - the bot's comment says what
changed.

## Rules

- **Fan art is welcome** - game wallpapers, logos, characters - shared as fan art. If a rights holder asks
  for it to come down, it comes down ([TAKEDOWN.md](TAKEDOWN.md)).
- **Nothing adult, hateful, or meant to offend** - pictures, names, descriptions or tags.
- **Fonts must be free to share.** Google Fonts are a safe place to find them.
- The maintainer reviews every theme by hand and may say no.

Something wrong with a theme? [Report it](../../issues/new?template=report-theme.yml).

## How it works

- `themes.json` is the store's list: every theme with its details, tags, category, preview and download,
  and `has`: what it brings of its own (`sounds`, `font`, `icons`, `buttons`, `wallpaper`, `pictures`),
  read from its files when it's published, for the store's filters. Omni360 reads it straight from this
  repo.
- Each theme is a Release here (`<id>-v<version>`), its zip the Release's file.
- `previews/` holds each theme's preview, 512 px wide.
- `tools/` and `.github/` are the checks and the publishing: a submission is checked on every edit, and
  `/approve` from the maintainer publishes it (`/approve games` puts it in another category than the
  form's). On a published theme's issue, the maintainer's `/feature` and `/unfeature` add it to the store's
  Featured or take it out, and `/category <name>` moves it. Download counts are refreshed nightly.
