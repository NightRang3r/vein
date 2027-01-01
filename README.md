<div align="center">

<img src="docs/assets/banner.svg" alt="vein finds the hidden paths of a website: fingerprint first, then search" width="100%">

**Content discovery that looks before it guesses.**

[Get started](docs/getting-started.md) · [Options](docs/options.md) · [How it works](docs/how-it-works.md) · [All guides](docs/README.md) · [Releases](https://github.com/NightRang3r/vein/releases)

</div>

vein finds pages, files and API routes that a website doesn't link to, such as `/admin`, `/.env` or a forgotten backup. It identifies the target's technology first and then requests the paths that fit: a WordPress site gets WordPress, PHP and Nginx lists, a Spring service gets actuators, and neither gets the other's.

It is written in [Blood](https://blood-lang.org), with flags that feel familiar if you use ProjectDiscovery tools.

> [!WARNING]
> Only scan systems you own or are allowed to test.

<img src="docs/assets/terminal.svg" alt="A scan that detects Nginx, PHP and WordPress, picks the matching wordlists and lists what it found" width="100%">

## What it does

- **Fits the target.** About 7,700 technologies are recognized, and each finding can add more.
- **Listens to the target.** Links, scripts, `robots.txt`, sitemaps, source maps and API descriptions come before any list.
- **Tells real from fake.** Every hit is compared with made-up names, so pages that answer "200 OK" to anything stay out.
- **Notices blocks.** It pauses, slows down, and asks again for what a block swallowed.
- **Never starts over.** Progress is saved while it runs, and `-resume` continues after Ctrl+C or a crash.
- **Compared.** On five test applications it found more real pages than ffuf and feroxbuster. [The comparison](docs/comparison.md) has the numbers, and where it is weaker.
- **Learns.** Words that worked in earlier scans go first in the next one. Nothing about your targets is stored.

## Install

Download a build for macOS on Apple Silicon or Linux on x86-64 or arm64 from the [releases](https://github.com/NightRang3r/vein/releases), or build it yourself with [Blood](https://github.com/anomalyco/blood) 0.0.23, Clang 16 or newer and libcurl:

```sh
git clone https://github.com/NightRang3r/vein && cd vein
blood pkg fetch
blood build -o bin/vein
```

[Get started](docs/getting-started.md) has the details for each system.

## Use

```sh
vein -u https://example.com                    # fingerprint, pick lists, scan
vein -u https://example.com -fpo               # only say what it runs
vein -u https://example.com -wo > words.txt    # only write the wordlist it would use
vein -u https://example.com -r -d 2            # look inside the folders it finds
vein -l targets.txt -j -o found.jsonl          # many targets, JSON lines
```

Each result reads from left to right: address, status, size, type, title, and the list or behaviour that led to it.

| You want to | Add |
|---|---|
| go easy on a small server | `-rl 20 -c 5` |
| scan while logged in | `-H "Cookie: session=..." -vc` |
| keep vein away from some paths | `-ep /admin/delete,logout` |
| use your own wordlist as well | `-aw my.txt` |
| stop after half an hour and continue later | `-mt 30m`, then `-resume <file>` |
| hide "access denied" | `-fc 403` |

`vein -h` lists every flag, and [Options](docs/options.md) explains them.

## Guides

| Guide | Answers |
|---|---|
| [Get started](docs/getting-started.md) | How do I install it, run a first scan and read the results? |
| [Options](docs/options.md) | What does each flag do? |
| [How it works](docs/how-it-works.md) | How does it recognize technologies and avoid false results? |
| [Wordlists](docs/wordlists.md) | Where do the words come from, in what order, and how do I use mine? |
| [Requests](docs/requests.md) | How do I send cookies, other methods, bodies or a request from Burp? |
| [Results](docs/results.md) | What do the output formats hold, and how do I filter them? |
| [Large scans](docs/large-scans.md) | How do I scan many targets, limit the speed, and continue after a stop? |
| [AI](docs/ai.md) | How do I let a model propose paths, and what does it get to see? |
| [Configuration](docs/configuration.md) | Where do my defaults, keys and signatures go? |
| [Troubleshooting](docs/troubleshooting.md) | Why is it slow, blocked, or finding nothing? |
| [Comparison](docs/comparison.md) | How does it do next to ffuf and feroxbuster? |
| [Development](docs/development.md) | How is the code laid out and tested? |
| [Brand](docs/brand.md) | Which logo and colors may I use, and how? |

## Licence

[MIT](LICENSE). The wordlists and signatures that vein downloads have their own: SecLists is MIT, and Wappalyzer's rules come from a GPL-3.0 project. Neither is part of vein. The built-in `routes` list is a cleaned part of [Assetnote's wordlists](https://github.com/assetnote/wordlists) ([Apache-2.0](licenses/assetnote-wordlists.txt)), made from HTTP Archive data.
