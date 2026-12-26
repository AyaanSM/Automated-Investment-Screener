# The fast site at Cloudflare

`fast_site/build.py` writes every page of both countries as finished files (about 25,000), and Cloudflare hands them out. A small
Worker, `fast_site/worker.js`, answers for what can't be a finished file: prices during the day, and signing in.

| What | Job | When |
| --- | --- | --- |
| Every page | `.github/workflows/cloudflare.yml` | Weekdays at 22:45 UTC, after the closing prices are in, or by hand |
| Home, market pages, prices | `.github/workflows/cloudflare-live.yml` | About once a minute while a market is open, and with each hour's headlines |

## Settings

In the repository, under Settings > Secrets and variables > Actions.

| Name | Kind | What it is |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Secret | A token made from Cloudflare's template Edit Cloudflare Workers, for the domain in `fast_site/wrangler.jsonc` too, and the account's number |
| `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, `AUTH0_CLIENT_SECRET` | Secret | The Auth0 application Offherd, as in accounts-setup.md |
| `AUTH0_DELETE_CLIENT_ID`, `AUTH0_DELETE_CLIENT_SECRET` | Secret | The Auth0 application Delete accounts |
| `SITE_ADDRESS` | Variable | The site's address, `https://bullknight.com`, without a slash at the end. The live job does nothing without it |
| `CONTACT` | Variable | The address that visitors can write to, shown on the Privacy page |

In Auth0, the application Offherd needs `SITE_ADDRESS/callback` among its Allowed Callback URLs and `SITE_ADDRESS/` among its
Allowed Logout URLs.

## Trying it on your own computer

```
python fast_site/build.py --out site --stocks NKE,AAPL --pages markets --host cloudflare --accounts
python fast_site/live.py --site site --out live --once
(cd live && python -m http.server 8651) &
npx wrangler dev --config fast_site/wrangler.jsonc --var LIVE_FILES:http://localhost:8651/
```

## Moving visitors over

Portfolios and watchlists are in each visitor's browser, which keeps them apart for each address. Once `NEW_ADDRESS` in `settings.py` is
set, every page of the Streamlit site shows a link that brings them along (`moved_view.py`, `fast_site/move.js`).

## Limits

- The Paid plan has room for 100,000 files of up to 25 MB each, and for 10 million Worker requests a month. Finished files don't count as requests.
- `lock_pages` from accounts-setup.md has no effect here: finished pages are open to everyone.
- Prices are one to three minutes old: the snapshot takes about one, and drawing the pages about half of one.
