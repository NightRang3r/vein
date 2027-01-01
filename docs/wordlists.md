# Wordlists

vein picks from ready-made lists and adds paths made for the target. It never tries random letters.

To see the choice without scanning for paths:

```sh
vein -u https://example.com -wo > words.txt
vein -wl                                       # every list there is
```

## The order

Duplicates are only asked for once. From first to last:

1. paths the target mentions
2. variants of those: parent folders, source maps, other API versions
3. [AI paths](ai.md), with `-ai`
4. your own lists for a detected technology, with `-tw`
5. words that worked in earlier scans
6. lists for the product, then for its language
7. files that often leak, names made from the host, and words from the front page
8. general lists
9. the matching SecLists files and, for a target that seems to have an API, routes that other APIs have, shortest list first

With several technologies, each one's lists are used, applications before the servers under them. Lists added with `-aw` go before all of this.

Where the target really serves `.aspx`, `.jsp`, `.asp` or `.cfm` pages, about 4,500 common words are tried with that extension too.

The `routes` list holds 1,500 API routes seen on many websites. They are tried below the folders where the target has its API, or else below `/api/`, and the first 500 also below `/api/v1/`. `-ew routes` leaves them out.

Some APIs start right at the root, or at the base folder you gave. vein assumes that when the front page or the not-found page there is JSON, or once three different names right in that folder answer JSON. Folders like `/api` and checks like `/health` don't count. Then it also tries the `routes` list there, and the `resources` list: names like `/revisions` or `/workflows` that APIs often have. That takes about 1,000 more requests, and more where nothing else hinted at an API, since the other API lists join in then. `-ew resources,routes` leaves both out.

Two kinds of entries are left out of the SecLists files that vein chooses: attacks like `..%5c../win.ini`, which name no page, and the images, fonts and scripts that a product ships with. Name the list with `-w` or `-aw` to have them all.

`-mw 2000` stops after 2,000 listed words per folder. As the best come first, that cuts the least likely. With `-r`, [folders get less than the root](large-scans.md#recursion) anyway.

## Your own lists

| Flag | Does |
|---|---|
| `-w my.txt` | Uses your list instead of the automatic choice. Paths the target mentions are still tried, `-na` stops that |
| `-aw my.txt` | Adds your list to the automatic choice |
| `-tw flask=my.txt` | Adds it only where the technology is found |
| `-ew backups,seclists` | Leaves lists out, `seclists` for all downloaded ones |
| `-e php,bak` | Tries these extensions instead of the ones that fit the technology |
| `-te java=jspx,jsf` | Adds extensions where the technology is found |

Lists have one path per line, and `#` starts a comment. `%EXT%` stands for each extension. A name can also be a built-in list or any SecLists web list, which is downloaded when needed.:

```sh
vein -u https://example.com -w my.txt,wordpress
vein -u https://example.com -w seclists/quickhits.txt
```

`-tw` and `-te` go best into the [configuration file](configuration.md), so every scan uses them:

```yaml
tech-wordlist:
  - flask=~/lists/flask.txt
  - java=~/lists/java.txt,seclists/JavaServlets-Common.fuzz.txt
tech-extensions:
  - java=jspx,jsf
```

`vein -tl` lists the names of all technologies. `-w` and `-e` replace the automatic choice, and these with it.

## Learning from earlier scans

vein remembers which words of its built-in and SecLists lists led to findings, and tries those first in later scans. A word only moves ahead when its list fits the target, and loses its place when it stops being found.

`~/.config/vein/history.txt` holds list names, words and counts. There are no hosts and no URLs in it, and nothing from your own lists or the target's pages. Delete it to start over. `-nh` neither reads nor writes it.

With `-sl`, the lists in your checkout count as SecLists, so keep client names out of them or add `-nh`.

## Downloads

The first run installs two things into `~/.config/vein/library`, about 15 MB:

- **Wordlists:** the 90 [SecLists](https://github.com/danielmiessler/SecLists) web lists that vein can match to a technology. The others are fetched when you name one.
- **Signatures:** Wappalyzer's rules, as published by [wappalyzergo](https://github.com/projectdiscovery/wappalyzergo).

Later runs look for a new release once a day and download only what changed. Each file is checked against the hash in its release. Without a network, vein warns and uses what is installed or built in.

The same daily check asks Google and Mozilla for the current versions of Chrome and Firefox, and reads that of Safari from MDN's browser data on GitHub. They go into the [user agent](requests.md#headers-cookies-and-logins). Nothing about your targets is sent. `-duc` skips this too.

```sh
vein -uw                                     # update now
vein -u https://example.com -duc             # no downloads, no update check
vein -u https://example.com -ew seclists     # built-in lists only
vein -u https://example.com -sl ~/SecLists   # your own checkout
```

Downloads follow `https_proxy`, not `-proxy`, which is for the target.
