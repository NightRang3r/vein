# Options

`vein -h` prints the same list. Every flag has one dash, and values follow after a space or `=`. Flags marked **list** take several values, separated by commas or by repeating the flag. `-H` is only repeated, because headers contain commas.

Any flag can have a default in the [configuration file](configuration.md), by its long name.

## Target

| Flag | Does |
|---|---|
| `-u`, `-target` | **List.** What to scan: a host, or an address with a folder to start in. Without `http://` or `https://`, vein tries `https` first |
| `-l`, `-list` | File with one target per line. Targets can also be piped in |
| `-ep`, `-exclude-path` | **List.** Paths never to request, with everything below them, or regexes. See [Requests](requests.md#headers-cookies-and-logins) |
| `-resume` | Continues a stopped scan from its file. Give the other flags again. See [Large scans](large-scans.md#stop-and-continue) |

## Fingerprint

| Flag | Does | Default |
|---|---|---|
| `-fpl`, `-fp-level` | How deep to look: 1 passive, 2 active, 3 behaviour. See [How it works](how-it-works.md#1-fingerprint) | 3 |
| `-fpo`, `-fp-only` | Prints the fingerprint and stops | |
| `-nfp`, `-no-fingerprint` | Skips fingerprinting and uses general lists | |
| `-t`, `-tech` | **List.** Technologies to assume as well | |
| `-tu`, `-tech-url` | One more page to fingerprint, as a path or address | |
| `-sig`, `-signatures` | **List.** Files with [your own signatures](configuration.md#your-own-signatures) | |
| `-tl`, `-tech-list` | Lists every technology vein knows | |

## Wordlist

[Wordlists](wordlists.md) explains how these work together.

| Flag | Does | Default |
|---|---|---|
| `-w`, `-wordlist` | **List.** Files or list names to use instead of the automatic choice | |
| `-aw`, `-append-wordlist` | **List.** Files or list names to add to it | |
| `-tw`, `-tech-wordlist` | **List.** Lists to add when a technology is found: `flask=my.txt` | |
| `-ew`, `-exclude-wordlist` | **List.** Lists never to use, `seclists` for all downloaded ones | |
| `-e`, `-extensions` | **List.** Extensions to try instead of the fitting ones | |
| `-te`, `-tech-extensions` | **List.** Extensions to add when a technology is found: `java=jspx,jsf` | |
| `-sl`, `-seclists` | Your own SecLists folder, instead of the download | |
| `-mw`, `-max-words` | Most listed words per folder, best first. 0 for all | 0 |
| `-nm`, `-no-mutations` | No names made from the target, no backup variants | |
| `-nh`, `-no-history` | Neither uses nor records which words worked | |
| `-wo`, `-words-only` | Prints the wordlist and stops | |
| `-wl`, `-wordlist-list` | Lists all wordlists | |

## AI

See [AI wordlists](ai.md).

| Flag | Does | Default |
|---|---|---|
| `-ai` | Asks a model for more paths | |
| `-aip`, `-ai-provider` | `anthropic`, `openai`, `deepseek`, `kimi`, `zai` or `custom` | first with a key |
| `-aim`, `-ai-model` | The model | depends on the provider |
| `-aiu`, `-ai-url` | Address of an OpenAI-compatible API | |
| `-aic`, `-ai-count` | Paths to ask for per round | 150 |
| `-air`, `-ai-rounds` | Rounds. Later ones learn from findings | 2 |
| `-auth` | Asks for a provider's key and saves it | |
| `-ail`, `-ai-list` | Lists providers and whether they have a key | |

## Matchers

Keep only what fits. Numbers take lists and ranges. See [Results](results.md#matchers-and-filters).

| Flag | Keeps results by |
|---|---|
| `-mc`, `-match-code` | status. Default 200-299, 301, 302, 303, 307, 308, 401, 403, 405, 500. `all` for every one |
| `-ml`, `-match-length` | size in bytes |
| `-mwc`, `-match-word-count` | number of words |
| `-mlc`, `-match-line-count` | number of lines |
| `-mr`, `-match-regex` | a regex on headers and body |
| `-ms`, `-match-string` | text in the body |

## Filters

Hide what fits.

| Flag | Hides results by |
|---|---|
| `-fc`, `-filter-code` | status |
| `-fl`, `-filter-length` | size in bytes |
| `-fwc`, `-filter-word-count` | number of words |
| `-flc`, `-filter-line-count` | number of lines |
| `-fe`, `-filter-regex` | a regex on headers and body |
| `-fs`, `-filter-string` | text in the body |
| `-fsim`, `-filter-similar` | **List.** likeness to the page at this path or address |
| `-nac`, `-no-auto-calibration` | Not a filter: turns off the automatic check against made-up names |

## Discovery

| Flag | Does | Default |
|---|---|---|
| `-r`, `-recursive` | Scans the folders and API paths it finds too, [with fewer words where nothing turns up](large-scans.md#recursion) | |
| `-d`, `-depth` | How many levels down `-r` goes | 2 |
| `-na`, `-no-adaptive` | Doesn't follow links or add words and lists on the way | |

## Output

| Flag | Does |
|---|---|
| `-o`, `-output` | Writes findings to a file as well |
| `-j`, `-jsonl` | One JSON object per line |
| `-csv` | CSV with a header line |
| `-silent` | Only findings and errors |
| `-nc`, `-no-color` | No colors |

## Requests

Called "configurations" in `-h`. See [Requests](requests.md).

| Flag | Does | Default |
|---|---|---|
| `-config` | Another configuration file | `~/.config/vein/config.yaml` |
| `-H`, `-header` | Header for every request to the target. Repeat it for more | |
| `-x`, `-method` | **List.** Methods to try every path with | GET, or POST with `-body` |
| `-body` | Body to send, or `@file` | |
| `-rr`, `-request` | File with a raw request to copy | |
| `-ua`, `-user-agent` | User agent | a current browser |
| `-p`, `-proxy` | `http` or `socks5` proxy for the target | |
| `-vc`, `-verify-cert` | Only talks to targets with a valid certificate | |
| `-fr`, `-follow-redirects` | Scans the host a target redirects to, whichever it is | same host and `www.` |

## Speed

See [Large scans](large-scans.md#speed).

| Flag | Does | Default |
|---|---|---|
| `-rl`, `-rate-limit` | Requests per second to each target. 0 for no limit | 150 |
| `-trl`, `-total-rate-limit` | Requests per second to all targets together. 0 for no limit | 300 |
| `-c`, `-concurrency` | Requests in flight to each target | 40 |
| `-bs`, `-bulk-size` | Targets scanned side by side | 10 |
| `-mt`, `-max-time` | Stops after this long, like `30m`, and saves the progress | |
| `-timeout` | Seconds to wait for an answer | 10 |
| `-retries` | How often a failed request is tried again | 1 |
| `-mhe`, `-max-host-error` | Errors in a row before vein pauses | 30 |
| `-rsr`, `-response-size-read` | Most bytes to read of a response | 1048576 |

## Downloads

See [Wordlists](wordlists.md#downloads).

| Flag | Does | Default |
|---|---|---|
| `-uw`, `-update-wordlists` | Updates wordlists and signatures now | |
| `-ud`, `-update-directory` | Where to keep them | `~/.config/vein/library` |
| `-duc`, `-disable-update-check` | No downloads and no check | |

## Help and debugging

| Flag | Does | Default |
|---|---|---|
| `-v`, `-verbose` | Shows evidence and decisions | |
| `-debug` | Shows every request | |
| `-stats` | Shows pace and progress while scanning | |
| `-si`, `-stats-interval` | Seconds between those | 5 |
| `-version` | Shows the version | |
| `-h`, `-help` | Shows the flags | |
