# How it works

vein works in three steps: it finds out what the target runs, chooses paths that fit, and adapts while it scans.

## 1. Fingerprint

`-fpl` sets how far this goes. Each level includes the ones before.

| Level | Looks at |
|---|---|
| 1, passive | headers, cookies, HTML and its comments, script names, names on the certificate |
| 2, active | favicon hash, error pages, `OPTIONS`, `robots.txt`, sitemaps, as XML or plain text (also up to 10 more that `robots.txt` or a sitemap index names), and product-specific probes, which must differ from the site's not-found page |
| 3, behaviour (default) | whether `x.php` is refused differently from `x.aspx`, whether paths ignore case, and which endpoints linked scripts mention, also in up to 50 more scripts that these load later |

vein's own signatures for 121 technologies and Wappalyzer's for about 7,700 run side by side. Independent evidence adds up to a confidence, and technologies from 50% up count. `-v` shows the evidence, and `-t` adds a technology you already know.

vein has no browser. Wappalyzer's rules for JavaScript variables only see what inline scripts assign, and its rules on DOM properties and computed CSS are skipped.

It does put together paths that scripts build from pieces: `` `/api/accounts/${id}/ledger` `` is tried as `/api/accounts` and `/api/accounts/1/ledger`, and constants like `const API = "/backend"` are filled in. Variables become `1`, or a UUID where they are named like one.

Scripts that are only loaded later are found by the names that webpack, Vite and Next.js leave in the first ones. At most 50 are read per target, those named after admin, settings or an API first.

Other hosts of the same domain that pages and scripts name, like the API behind a front end, are listed but never requested.

### APIs behind a front end

An API says little about itself, but its front end often names its routes. `-tu` uses them when that page mentions the target's host, also below a base folder like `/api/v1` that its scripts set:

```sh
vein -u https://api.example.com -tu https://app.example.com
```

`-tu /app/login` does the same with another page of the target, when the front page says little.

## 2. Select

The best matches go first. [Wordlists](wordlists.md#the-order) has the whole order.

## 3. Scan and adapt

### Telling real from fake

Many sites answer "200 OK" to anything. So whatever looks like a hit is compared with made-up names of the same kind in the same folder: for `/old/config.php`, vein asks for two names like `/old/vn3f….php`. If those get the same answer, it isn't a finding. This keeps out soft 404s, single-page apps and login walls.

- A made-up name that gets no answer is asked for again, up to three times.
- Some servers drop every request for a missing page. Findings there still count, with a warning that they could not be checked.
- A refusal, like 403, is asked for once more before it counts, since it may come from a short block.
- A page that was found as `/admin` isn't shown again as `/Admin`. After three of those, or on IIS, paths count as ignoring case, and other spellings are no longer asked for.
- A redirect from `/images` to `/images/` is left out when that folder was already found.
- A redirect to another page of the site is left out when that page doesn't exist or is what made-up names get, as when WordPress guesses an address. vein asks for each such page once with GET, and follows up to three redirects in a row. Redirects to logins, to other hosts and to addresses with a query stay.
- A redirect that only adds a slash stays, since a folder without an index page may answer 404. It is checked as well when the application says with `X-Redirect-By` that the redirect is its own.
- When more than 12 findings look the same, the rest are hidden.
- `-nac` turns all of this off.

### Learning on the way

Hits are read again, and add to the scan:

- links and script endpoints are followed, also those in scripts that are loaded later, within the same limit of 50. These scripts are not reported
- OpenAPI and Swagger descriptions, in JSON or YAML, are read for the paths they list
- source maps are read for the routes in the site's original code. One that is cut at the 1 MiB vein reads of a response (`-rsr`) before its code ends is requested once more and read up to 16 MiB, for at most five such files per target. If that fails, it is tried once more later, and `-v` shows when it fails again
- files that list their folder are read for the names in them: git's index (`.git/index`), `.DS_Store`, and Subversion's `.svn/wc.db` or older `.svn/entries`. Long ones are read up to 16 MiB, like source maps. Settings, backups and server-side pages are tried first, assets and third-party folders are left out, and nothing is downloaded from the repository itself
- JSON replies, `security.txt` and other small plain texts are read for paths and addresses on the target, at most 20 from one folder per reply, so a long list of products doesn't use up the scan
- paths in HTML comments are tried, like `<!-- old admin: /admin-old/ -->`
- forms, scripts and API descriptions also tell which method an endpoint takes, or both where a script chooses between two. Many servers answer 404 to GET where only POST works, so such endpoints are [listed as not checked](results.md#endpoints-that-were-not-checked), up to 500 per target
- numbers missing from a row are tried: where `/reports/1.html`, 2, 3 and 5 exist, vein asks for 4 and for two beyond each end, at most 24 per row and 200 per target
- words a page uses are tried as paths
- backup names are tried next to files, like `config.php.bak` and `config_old.php`
- a newly recognized technology adds its lists, also in the folder where it was found
- three different names right in the base folder that answer JSON show that an API starts there, which [adds two lists](wordlists.md#the-order)
- directory listings are read to the bottom, and no names are guessed inside them

`-na` turns off following links and adding words and lists. `-nm` turns off backup names, missing numbers and names derived from the target.

### Noticing a block

See [Large scans](large-scans.md#when-a-target-blocks-you).
