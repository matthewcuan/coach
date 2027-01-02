# Local progress dashboard

Open `index.html` in a browser for manual mode, or serve it from the Replay Coach local backend. The page has no dependencies, external assets, analytics or cloud services. The backend is a separate integration; static preview does **not** read your match folder automatically.

- Filters: hero, date range, confirmed complete capture.
- Win rate is wins / (wins + losses); draws and unknown results are excluded.
- Average statistics exclude null values and show the sample count; zero is a valid statistic. Mixed and unknown heroes are excluded from individual hero averages. The dashboard does not infer statistics or hero-specific totals from reports.
- Match notes/reports are rendered as escaped Markdown. Manual corrections override only edited fields in the matching ID without modifying capture files; clearing a field is an explicit override. Unedited fields continue to update from disk. Version 2 backups preserve sparse corrections and version 1 backups remain readable. Existing legacy corrections keep their original override semantics until edited. Remove a correction to restore the imported row. Browser-local entries/goals persist only within that browser origin; export a backup before migrating devices or clearing browser storage. Export contains local entries and goals, not the automatically imported match archive.
- Sample mode uses invented example data, kept separate from real history.

## Backend contract

Serve `index.html` and `GET /api/matches` from the same loopback origin. The dashboard expects `{ "matches": [ ... ] }` with each object:

```
id: stable unique string
date: ISO timestamp or null
hero, rank, map, report: string or null
result: win | loss | draw | unknown
durationSeconds: nonnegative number or null (capture duration)
complete: true | false | null
stats: { eliminations, assists, deaths, damage, healing, mitigation }
```

Stats are nonnegative numbers or null. For mixed-hero matches, return `Mixed` and do not attribute whole-match stats to a single hero. Do not infer complete gameplay from successful clip encoding alone. Never expose private absolute paths, credentials, or recordings in the public repository. Backend should bind `127.0.0.1` by default. No external connection or Tailscale setup required.

## Developer smoke test

Run `node dashboard/smoke-test.cjs` with Playwright installed. Set `CHROMIUM_PATH` if using an existing Chromium binary. Tests use synthetic data and an isolated browser profile. The Python capture app remains unchanged by this frontend.

Run `node dashboard/data-test.cjs` for dependency-free tests of the actual page data helpers (no browser required).
