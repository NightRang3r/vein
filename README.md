# vein

Context-aware content discovery. vein fingerprints a target first, then requests the paths that fit it: a WordPress site gets WordPress, PHP and Nginx lists, a Spring service gets actuators, and neither gets the other's. Written in [Blood](https://github.com/anomalyco/blood), with the look and flags of ProjectDiscovery tools.

Only scan systems you are allowed to test.

## Build

Needs the `blood` toolchain 0.0.23, clang 16 or newer, and libcurl (part of macOS, `libcurl4-openssl-dev` on Debian and Ubuntu). Runs on macOS and Linux.

```sh
blood pkg fetch
blood build -o bin/vein
```

## Use

```sh
vein -u https://example.com                    # fingerprint, pick lists, scan
vein -u example.com -fpo                       # fingerprint only
vein -u example.com -wo > words.txt            # only write the wordlist it would use
vein -l targets.txt -j -o found.jsonl -silent  # many targets, 10 at a time, JSON lines
cat targets.txt | vein -rl 50 -r -d 2          # recursive, 50 requests per second
vein -u example.com -t laravel -e php          # tell it what you already know
vein -u example.com -tu /app/login             # fingerprint this page too, when the front page says little
vein -u example.com -w my.txt,wordpress        # your lists, plus paths the site mentions (-na for lists only)
vein -u example.com -ep /admin/delete,logout   # never request these, or anything below them
vein -u example.com -mt 30m                    # stop after 30 minutes and save the progress
vein -u example.com -w seclists/quickhits.txt  # any SecLists web list, downloaded when needed
vein -u example.com -x GET,POST                # try every path with both methods
vein -rr login.txt                             # like a request saved from Burp
```

When the front page redirects, vein scans where it leads, as long as that is the same host or its `www.` twin (`http` to `https` included). `-fr` allows any other host, which then gets your `-H` headers too, so check that you may test it. Certificates of targets are never verified.

`vein -h` lists every flag, `-v` shows the evidence behind each technology.

An API says little about itself, but its front end often names its routes. `-tu` uses them when that page mentions the target's host, also below a base folder like `/api/v1` that its scripts set:

```sh
vein -u https://api.example.com -tu https://app.example.com
```

## Your own lists per technology

`-tw` adds your lists, and `-te` your extensions, only on targets where the technology is found. They go best into `~/.config/vein/config.yaml`, so every scan uses them:

```yaml
tech-wordlist:
  - flask=~/lists/flask.txt
  - java=~/lists/java.txt,seclists/JavaServlets-Common.fuzz.txt
tech-extensions:
  - java=jspx,jsf
```

On the command line that is `-tw flask=my.txt -te java=jspx,jsf`. `vein -tl` lists the names of all technologies. Your lists come right after the paths the target mentions. `-w` and `-e` replace the automatic choice, and these with it.

## Methods, bodies and saved requests

```sh
vein -u https://example.com/api -body '{"id":1}'         # POST, as JSON
vein -u https://example.com/api -x PUT -body @body.json  # body from a file
vein -rr login.txt                                       # method, headers, cookies, body and host of the request
vein -rr login.txt -u https://staging.example.com/api/   # same, somewhere else
```

`-rr` reads a raw request, which Burp writes with "Copy to file". Flags win over what the file says. The scan starts at the root of the host, so add `-u` to aim at a folder. vein tries `https` first, then `http`.

- Fingerprinting always uses plain GET, with your headers.
- The body goes with every method except GET and HEAD, or with GET when that is the only one. Its content type comes from `-H`, the saved request, or a look at the body. Binary bodies don't work.
- With methods that take a body, 400, 411, 415 and 422 count as hits too, because an endpoint that complains about its input exists.
- With several methods, an answer that is the same as for another method is left out, and so is "method not allowed" when another one works.
- Results show the method when it isn't GET.

vein sends the methods you name to every path it tries. PUT, PATCH and DELETE, and often POST, can change data on the target.

## Many targets

`-l` scans 10 targets side by side, `-bs` changes that. Each one has its own pace: `-rl` and `-c` count per target, so 10 targets at the default 150 requests per second make up to 1,500 in total. Targets on the same host, whatever the port or `www.`, never run at the same time.

## Matchers and filters

`-mc`, `-ml`, `-mwc`, `-mlc`, `-ms` and `-mr` pick results by status, length, words, lines, text and regex. `-fc`, `-fl`, `-fwc`, `-flc`, `-fs` and `-fe` hide them the same way. Regexes see headers and body. `-fsim /some/page` hides everything that shares nine words in ten with that page. Hidden results are still read for links.

## Recursion

`-r` scans every directory it finds, down to `-d` levels. Lists written for one product, like WordPress, are only tried at its root. That includes paths like `/api`, `/v2` or `/admin` that answer without a trailing slash. Below those only words that could be routes are tried, without file names and backups, about 6,000 with all lists. Below a single API resource like `/api/users` it's 50 common names. Your own `-w` lists are used as they are, and only below the first kind.

## Stopping, resuming and blocks

Ctrl+C or `-mt` saves the progress and prints the file. Run the same command with `-resume <file>` to continue: finished paths are skipped, findings are read again so their links and technologies count, and `-o` is added to. The file holds paths and hashes but none of your headers or keys, and is deleted once everything is done.

The progress is also saved every 30 seconds while a scan runs, so a crash or a power cut costs little: `-resume` works the same with that file. Results from the last seconds before a crash can show up twice.

When a target starts answering everything with the same odd status, vein asks for the front page and a made-up name again. If those changed too, it is a block: vein pauses for 10, 30, 60, then 120 seconds, continues at half the pace when the target recovers, and asks again for what the block swallowed. Otherwise it stops and saves the progress. Block pages never count as findings. A block that answers with the target's usual not-found status can't be told apart.

The same happens when connections are dropped: after `-mhe` errors in a row (30), vein checks whether the host still answers, waits if it doesn't, and asks again for what got lost.

`-ep` takes paths, which cover everything below them, and regexes. It holds for every request to the target, fingerprinting included.

## Downloads

The first run installs two things into `~/.config/vein/library`, about 15 MB:

- **Wordlists**: the 90 [SecLists](https://github.com/danielmiessler/SecLists) web lists that vein can match to a technology. The other lists are fetched when you name one.
- **Signatures**: Wappalyzer's rules, as published by [wappalyzergo](https://github.com/projectdiscovery/wappalyzergo).

Later runs look for a new release once a day and download only the files that changed. Each file is checked against the hash in its release. Without a network, vein warns and uses what is installed or built in.

```sh
vein -uw                             # update now
vein -u example.com -duc             # no downloads or update check
vein -u example.com -ew seclists     # built-in lists only
vein -u example.com -sl ~/SecLists   # use your own checkout
vein -wl                             # every list, and whether it is installed
```

Downloads follow `https_proxy`, not `-proxy`, which is for the target.

## How it decides

1. **Fingerprint** (`-fpl 1` to `3`)
   - Passive: headers, cookies, HTML, scripts, certificate names. vein's own signatures for 121 technologies and Wappalyzer's for about 7,700 run side by side.
   - Active: favicon hash, error pages, `OPTIONS`, robots.txt, sitemap, and product-specific probes that must differ from the site's not-found page.
   - Behaviour: whether `x.php` is refused differently from `x.aspx`, whether paths ignore case, and which endpoints linked JavaScript mentions.

   vein has no browser, so Wappalyzer's rules for JavaScript variables only see what inline scripts assign, and its rules on DOM properties and computed CSS are skipped.

   Other hosts of the same domain that pages and scripts name, like the API behind a front end, are listed but never requested.

   Independent evidence is combined into a confidence. Technologies from 50% up count.
2. **Select**, best matches first: paths the target mentions, variants of those (parent directories, source maps, other API versions), AI paths, product lists, language lists, exposures, names from the host, words from the front page, general lists, then the matching SecLists files, shortest first. Where the target really serves `.aspx`, `.jsp`, `.asp` or `.cfm` pages, about 4,500 common words are tried with that extension too.
3. **Scan and adapt**
   - Anything that looks like a hit is compared with made-up names of the same kind in the same directory, so soft 404s, single-page apps and login walls stay out.
   - Directory listings are read to the bottom. With `-r`, no names are guessed inside them.
   - Hits are read again: links are followed, OpenAPI and Swagger descriptions are read for their paths, words they use are tried as paths, backup names are tried, and a newly recognized technology adds its lists in the directory where it was found.

The last bracket of each result names the list or behaviour that led to it.

## AI wordlists

Optional. The model sees the fingerprint and known paths, and proposes more in the target's own style. A second round learns from the findings.

```sh
vein -auth anthropic                 # prompts for the key, or set ANTHROPIC_API_KEY
vein -u example.com -ai
vein -u example.com -ai -aip deepseek -aim deepseek-flash
vein -u example.com -ai -aip custom -aiu http://localhost:11434/v1 -aim qwen3   # any OpenAI-compatible API
vein -ail                            # providers, default models and key status
```

Providers: `anthropic`, `openai`, `deepseek`, `kimi`, `zai`, `custom`. Environment variables win over saved keys. With `-ai`, the host name, certificate names, detected technologies, page titles and paths go to the provider. Your headers, cookies and response bodies don't. Answers are only ever used as paths on the target.

## Files

`~/.config/vein/config.yaml` holds default flags by long name:

```yaml
rate-limit: 50
header:
  - "X-Bug-Bounty: my-handle"
```

`~/.config/vein/provider-config.yaml` holds keys, readable only by you:

```yaml
openai:
  - sk-...
```

Own signatures load with `-sig file`. A known id adds rules to it:

```text
acme | Acme CRM | app | php
  90 title Acme CRM
  95 header x-acme-version {v}
  92 probe /acme/status "acme":
```

The number is the confidence. Kinds are `header`, `cookie`, `body`, `title`, `generator`, `script`, `link` (extension of a link on the target), `cert`, `error`, `favicon` and `probe`.

## Code

Each folder under `src/` is one feature with its types, logic, data and tests.

| Slice | Does |
| --- | --- |
| `cli`, `settings` | flags, help, configuration files |
| `target`, `http` | URLs and scope, transport over libcurl |
| `stop` | the switch that ends every target's scan |
| `request` | methods, bodies, reading saved requests |
| `fingerprint` | signatures, probes, profile |
| `wappalyzer` | Wappalyzer's rules: patterns, selectors, inline globals |
| `library` | downloading and updating SecLists and Wappalyzer |
| `wordlist` | built-in lists and choosing among all of them |
| `ai` | providers, prompt, reading replies |
| `scan` | calibration, filters, the adaptive engine |
| `report`, `console` | results and logs |
| `app` | wires the slices together |

```sh
blood check && blood test
```

## Licence

[MIT](LICENSE). The wordlists and signatures that vein downloads have their own: SecLists is MIT, and Wappalyzer's rules come from a GPL-3.0 project. Neither is part of vein.
