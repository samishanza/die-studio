# GitHub API rate limit during parallel flow runs (2026-11-27)

Three `die gh-run` processes each ran `gh run watch` (default 3 s polling, several API calls per poll) for about 45 minutes and used the 5,000-call hourly limit; the ws8x8 download then failed with HTTP 403 and left an empty folder.

Fix: `gh run watch --interval 60`; downloads go to `.<id>.partial` and are renamed only on success; `die gh-fetch <id>` downloads a run that already finished. Check `gh api rate_limit` before starting several watchers.
