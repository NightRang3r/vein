# Comparison

vein v0.3.1 next to [ffuf](https://github.com/ffuf/ffuf) 2.1.0 and [feroxbuster](https://github.com/epi052/feroxbuster) 2.14.0, on five applications that ran on the same computer in January 2027.

## Real pages found

| Application | ffuf, small list | ffuf, big list | feroxbuster | vein | vein `-r` |
|---|---|---|---|---|---|
| OWASP Juice Shop (Express) | 14 | 8 | 12 | **55** | 54 |
| DVWA (PHP) | 8 | 14 | 26 | 235 | **244** |
| WordPress 7.2 | 4 | 10 | 1 | **476** | **476** |
| Gitea | 8 | 6 | 12 | 155 | **173** |
| Directus | 21 | 27 | 28 | 30 | **55** |

## What it took

Requests, and seconds without any speed limit:

| Application | ffuf, small list | ffuf, big list | feroxbuster | vein | vein `-r` |
|---|---|---|---|---|---|
| Juice Shop | 4,758 in 24 s | crashed | crashed | crashed | crashed |
| DVWA | 4,758 in 6 s | 47,133 in 7 s | 47,208 in 25 s | 23,245 in 10 s | 77,945 in 19 s |
| WordPress | 4,758 in 15 s | 47,133 in 182 s | stopped after 15 minutes | 46,172 in 191 s | 229,732 in 601 s |
| Gitea | 4,758 in 4 s | 47,133 in 37 s | 47,165 in 69 s | 19,137 in 20 s | 147,817 in 73 s |
| Directus | 4,758 in 5 s | 47,133 in 56 s | 94,177 in 132 s | 14,901 in 19 s | 62,232 in 74 s |

Juice Shop ran out of memory under every tool but the smallest run, so its counts are what each found until then.

## How to read this

- **Where the lead comes from.** Most of it is what the target says about itself: DVWA has open directory listings, Gitea and Juice Shop describe or name their API, and WordPress is recognized and gets its own lists. On a site that gives nothing away, expect a smaller difference.
- **Many of these pages are ordinary.** Most of WordPress' 476 are PHP files that every WordPress has.
- **Where vein is weaker.** Directus has its API right at `/`. Names like `/panels` are in big general lists but not among vein's first choice, so without `-r` it missed some that the others found.
- **`-r` is expensive.** It took three to eight times the requests on four of the five, and paid off mainly on Directus and Gitea.
- **Small and quick.** ffuf with a small list is the fastest look at a site.

## How it was measured

- ffuf ran with `-ac`, once with SecLists' `common.txt` (4,751 words) and once with `raft-medium-directories.txt` and `raft-medium-files.txt` together (about 47,000). feroxbuster ran with its defaults and the big list. vein ran with its defaults plus `-rl 0 -nh`, so without a speed limit or anything learned earlier.
- All tools counted the same statuses: 200-299, 301, 302, 303, 307, 308, 401, 403, 405 and 500.
- Each run had a limit of 15 minutes. A proxy counted the requests.
- Every result was requested again and compared with made-up names of the same kind in the same folder. What looked the same wasn't counted as real. That left out 56 of feroxbuster's results on WordPress, and at most 6 of any tool elsewhere; for vein it was 5 on WordPress and at most 1 elsewhere.
- Images, styles, fonts and scripts weren't counted. Neither were the same page in another case or with another slash at the end, nor endpoints that vein only lists as not checked.
- The applications were the Docker images `bkimminich/juice-shop`, `vulnerables/web-dvwa`, `wordpress`, `gitea/gitea` and `directus/directus`, without a login. Other versions, settings and lists give other numbers.
