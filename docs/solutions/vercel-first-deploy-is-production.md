# A new Vercel project's first `vercel deploy` goes to production (2026-11-30)

**Problem.** `vercel deploy --yes` in a folder with no linked project creates the project and deploys to
**production**, which gets the public alias `<project>.vercel.app`. Standard Deployment Protection covers preview and
per-deployment URLs, not that production domain: it answered 200 without a login.

**Fix.** Removed the alias (`vercel alias rm <project>.vercel.app --yes`; it then answered 404) and redeployed with
`vercel deploy --yes --target=preview`. Check each URL with `curl -s -o /dev/null -w '%{http_code}'`: a private one gives
302 to `vercel.com/sso-api`.

**Next time.** Always pass `--target=preview`, and curl every alias before handing out a link.
