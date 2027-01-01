# Large scans

## Many targets

```sh
vein -l targets.txt -j -o found.jsonl -silent
cat targets.txt | vein -trl 100
```

vein scans 10 targets side by side, and `-bs` changes that. Targets on the same host, whatever the port or `www.`, never run at the same time.

## Speed

| Flag | Limits | Default |
|---|---|---|
| `-rl` | requests per second to each target | 150 |
| `-trl` | requests per second to all targets together | 300 |
| `-c` | requests in flight to each target | 40 |

`0` means no limit for `-rl` and `-trl`. A higher `-rl` raises the default total, but never a `-trl` you give yourself. When a target answers 429, vein waits as long as it asks for, up to 30 seconds, and goes on more slowly.

Targets scanned side by side share `-trl` evenly: with 10 of them and the default of 300, each gets about 30 requests per second. The time vein announces for a target takes that into account, but not a slow server or what the scan finds on the way.

`-stats` shows the pace and progress every few seconds.

## Recursion

`-r` scans every folder it finds, down to `-d` levels. That includes paths like `/api`, `/v2` or `/admin` that answer without a trailing slash. Below those only words that could be routes are tried, without file names and backups. Below a single API resource like `/api/users` it's 50 common names.

To keep this affordable, a folder doesn't get everything that the root gets:

1. First come up to 200 names that the target uses in its other paths.
2. Then the short built-in lists, about 1,000 words.
3. The SecLists files and the `api` list only go on where the short lists find something: each page that the lists find in a folder is worth 2,000 more words there. Below an API, its own lists don't wait.

Some folders are left out:

- folders for assets, like `/images/`, and everything below them
- folders that list their files, which are read instead
- the rest of the folders next to each other after 20 of them gave nothing, like hundreds of product pages

Lists written for one product, like WordPress, are only tried at its root.

Lists you name with `-w`, `-aw` or `-tw` are tried in full in every folder, also in the ones after those 20 and below asset folders, but not in the asset folder itself, in one that lists its files, or below a single API resource. So to have a long list everywhere, name it:

```sh
vein -u https://example.com -r -aw seclists/common.txt
```

`-na`, `-nm`, `-w` and `-ew words` turn off the names from other paths.

## Stop and continue

Ctrl+C, or `-mt 30m` after half an hour, saves the progress and prints the file. Run the same command with `-resume <file>` to continue:

```sh
vein -u https://example.com -o found.txt -mt 30m
vein -u https://example.com -o found.txt -resume ~/.config/vein/resume/example.com-1798820403.txt
```

Finished paths are skipped, findings are read again so their links and technologies count, and `-o` is added to.

The progress is also saved every 30 seconds while a scan runs, so a crash or a power cut costs little. Results from the last seconds before a crash can show up twice.

The file holds paths and hashes but none of your headers or keys, and is deleted once everything is done, including a second try at targets that refused everything.

## When a target blocks you

When a target starts answering everything with the same odd status, vein asks for the front page and a made-up name again. If those changed too, it is a block: vein pauses for 10, 30, 60, then 120 seconds, continues at half the pace when the target recovers, and asks again for what the block swallowed. Otherwise it stops and saves the progress. Block pages never count as findings.

The same happens when connections are dropped: after `-mhe` errors in a row (30), vein checks whether the host still answers, waits if it doesn't, and asks again for what got lost.

A target that is already rate limiting when the scan starts is waited for in the same way. When it refuses its front page and made-up names alike from the start, vein warns and scans on, since some sites always answer like that. If the refusals end, it asks again for what they swallowed. It also fingerprints the target once more and adds the paths and wordlists that turn up. The same happens when the block began in the middle of the fingerprint, as soon as a made-up name or a path that was refused then gets a proper answer. `-nfp` and `-na` turn that off. With `-mw`, listed words that are still waiting to be asked again then give their places to better ones, so a folder costs at most twice the limit in listed words, unless another block follows.

Some blocks are over before they can be noticed. So a path that is refused like a block would (403, 406, 429, or 502 to 504) is asked for once more before it counts as a finding.

If a target refuses nearly everything to the end, vein says so, because an empty result then says nothing about what exists there. The progress is saved, and `-resume` asks for the refused paths again. Try it more slowly, from another address, or with your browser's cookies. A target that refuses them again counts as finished.

A target that answers nearly everything with 401, or redirects it all to one login page, is named at the end as well. It counts as finished, and no progress is saved for it. Scan it again with a login: `-H "Authorization: ..."` or `-H "Cookie: ..."`, and `-vc` so that nobody on the way can read it.

vein knows a login page by a name like `/login`, `/anmelden` or `/connexion`. When the front page and made-up names lead to one page with another name, vein reads it once. It counts as a login when it has a password field and links to ten pages at most, since a front page with a small login of its own links to more.

A block that answers with the target's usual not-found status can't be told apart.
