# homepage

Static personal homepage, served with GitHub Pages. No build step.

| File            | URL              | What it is                         |
| --------------- | ---------------- | ---------------------------------- |
| `index.html`    | `/`              | Main site                          |
| `terminal.html` | `/terminal.html` | Interactive terminal-style version |
| `404.html`      | any unknown path | Not-found page                     |
| `.nojekyll`     | —                | Tells Pages to serve files as-is   |
| `og-image.png`  | `/og-image.png`  | Link-preview image (1200×630)      |
| `favicon.*`, `apple-touch-icon.png` | — | Site icons                |
| `robots.txt`, `sitemap.xml` | —    | Crawler hints for search engines   |
| `tech-inbox/`   | `/tech-inbox/`   | Weekly Tech Inbox (generated)      |
| `.claude/skills/tech-inbox/` | — | Skill that researches and renders the inbox |
| `skill-shelf/`  | `/skill-shelf/`  | Skill Shelf: living list of vetted agent skills (generated) |
| `.claude/skills/skill-shelf/` | — | Skill that reviews and renders the shelf |
| `.claude/lib/sitekit/` | — | Shared helpers: GitHub client, cross-lab arena, sitemap, page CSS |

## Run locally

```sh
python3 -m http.server 8000
# open http://localhost:8000
```

## Deploy to GitHub Pages

1. Create a GitHub repo. Name it `<username>.github.io` to serve the site at
   `https://<username>.github.io/`; any other name serves it at
   `https://<username>.github.io/<repo>/`.
2. Push this folder:
   ```sh
   git remote add origin git@github.com:<username>/<repo>.git
   git push -u origin main
   ```
3. In the repo: **Settings → Pages → Build and deployment → Source: Deploy from a branch**,
   branch `main`, folder `/ (root)`. Save. The site is live in a minute or two.

### Custom domain (optional)

Add a `CNAME` file containing the domain (e.g. `example.com`), point the domain's DNS at
GitHub Pages (A records `185.199.108.153`, `185.199.109.153`, `185.199.110.153`,
`185.199.111.153`, or a `CNAME` record to `<username>.github.io` for a subdomain), then enable
**Enforce HTTPS** in Settings → Pages.

## Tech Inbox

A weekly top 5 in AI, data engineering and data architecture, produced by the
`/tech-inbox` Claude Code skill in `.claude/skills/tech-inbox/`:

- `sources.toml`: feeds, web watchlist and GitHub settings. Edit it to add or drop sources.
- `scripts/collect_feeds.py`, `scripts/collect_github.py`: gather candidates.
- `scripts/arena.py`: pairwise judging and Bradley-Terry ranking.
- `scripts/render.py`: turns `tech-inbox/data/YYYY-MM-DD.json` into the issue page, the
  index, `feed.xml` and `sitemap.xml`. Never edit the generated HTML; edit the JSON and re-render.
- `tech-inbox/data/state.json`: already-published links and star history.

Run `/tech-inbox` in Claude Code from this folder. It stops for approval before publishing.

## Skill Shelf

One living page of agent skills for AI, data engineering and data architecture, refreshed by the
`/skill-shelf` skill in `.claude/skills/skill-shelf/`:

- `sources.toml`: categories, seats, discovery sources, gate limits, and the owner's own skills (`[[mine]]`).
- `scripts/collect_skills.py`: finds `SKILL.md` folders (collections, repo and code search), pins commits.
- `scripts/audit.py`: static security gate on every file at the pinned commit; nothing is ever run.
- `scripts/shelf.py`: verify listed skills, set up per-category contests, admit winners, diff changes.
- `scripts/render.py`: `skill-shelf/data/shelf.json` → `skill-shelf/index.html` + sitemap.
- Private state (remembered rejections) lives in `~/.local/state/skill-shelf/`, not in this repo.

Both curation skills share `.claude/lib/sitekit/` (one sitemap writer, so neither drops the other's pages).

## SEO notes

- `index.html` carries the title/description, canonical URL, Open Graph/Twitter tags and
  JSON-LD (`Person` with services, `ProfilePage`, `FAQPage`). The JSON-LD repeats the service
  card and FAQ text, so update it when those change.
- `terminal.html` and `404.html` are `noindex` so the homepage is the only indexed page.
- Bump `<lastmod>` for the homepage in `sitemap.xml` and `dateModified` in the JSON-LD after
  content changes. `render.py` keeps the homepage date and rewrites the inbox entries.
