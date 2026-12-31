# Personal Archive

By [Vivian](https://personal-archive-c3l.pages.dev) — see the live example
site at <https://personal-archive-c3l.pages.dev>.

Turn scattered articles, notes, videos and podcasts into a local,
full-text-searchable library — and, optionally, a public static site.

- **Local-first**: your files never leave your machine; the index is one
  SQLite database (FTS5 trigram, substring search works for CJK text).
- **Static site**: plain HTML + a JSON search index, hostable anywhere.
- **Public-scope control**: generate only the types you choose, show
  third-party content as index cards only, and block private items by
  keyword (`exclude_keys`) so they never reach the public site.

## Quick start (with sample data)

```bash
python3 archive.py build          # index examples/ -> archive.db + CATALOG.md
python3 archive.py search sample  # full-text search
python3 archive.py stats
python3 gen_site.py               # generate site/ (index + item pages)
python3 -m http.server -d site    # preview at http://localhost:8000
```

## Use your own content

1. Copy `config.example.json` to `config.json`.
2. Point `roots` at your folders; each root has a `type` label and file
   `extensions` to index (`.md`/`.txt` get full-text bodies; `.mp4`/`.mp3`
   get duration via `ffprobe` if available).
3. Set `card_types` for third-party content that should appear as an index
   card (summary + link) rather than full text.
4. Set `exclude_keys`: any item whose title or path contains one of these
   substrings is kept out of the generated site, even if its type is public.
5. Rebuild: `python3 archive.py build && python3 gen_site.py article,note`

`archive.db`, `CATALOG.md`, `site/` and `config.json` are generated or
personal and are git-ignored.

## Deploy to Cloudflare Pages (optional)

```bash
pip install blake3
export CF_ACCOUNT_ID=your-account-id
export CF_API_TOKEN=your-api-token
export CF_PAGES_PROJECT=my-archive
python3 deploy_cf.py
```

Credentials come from environment variables only — never hard-code them.

## Files

| File | Purpose |
| --- | --- |
| `archive.py` | Scan roots, build SQLite FTS index + `CATALOG.md`, search/stats |
| `gen_site.py` | Generate the static site from the index |
| `deploy_cf.py` | Direct-upload `site/` to Cloudflare Pages |
| `config.example.json` | Example configuration (sample data) |
| `examples/` | Sample content so the pipeline runs out of the box |

## License

MIT © Vivian. See [LICENSE](LICENSE).
