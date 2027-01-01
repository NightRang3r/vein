# Development

```sh
blood pkg fetch
blood check && blood test
blood build -o bin/vein
python3 tests/docs.py bin/vein    # options.md matches -h, and links work
python3 tests/live.py bin/vein    # the built program against real servers
```

`tests/live.py` starts its servers on 127.0.0.1, needs no internet, and takes under a minute. It wants Python 3.9 or newer, and `openssl` for the https cases. Name cases to run only those, and add `--slow` for the crash test.

Each folder under `src/` is one feature with its types, logic, data and tests.

| Slice | Does |
|---|---|
| `cli`, `settings` | flags, help, configuration files |
| `target`, `http` | URLs and scope, transport over libcurl, speed limits |
| `stop` | the switch that ends every target's scan |
| `request` | methods, bodies, reading saved requests |
| `fingerprint` | signatures, probes, profile |
| `wappalyzer` | Wappalyzer's rules: patterns, selectors, inline globals |
| `library` | downloading and updating SecLists and Wappalyzer |
| `wordlist` | built-in lists and choosing among all of them |
| `history` | which stock words led to findings in earlier scans |
| `ai` | providers, prompt, reading replies |
| `scan` | calibration, filters, the adaptive engine |
| `report`, `console` | results, logs and colors |
| `app` | wires the slices together |

Functions name the services they use, so tests replace the network with `Http.Fake` and the disk with `MemFs`.

Pages come from strangers. A trap ends the run for every target, so check before you index or slice, and use `std.text.ascii_lower_str` when positions are shared with the original text: `str.lower()` can change its length.

## Releasing

Set the version in `package.blood` and `src/cli/banner.blood`, push to `main`, and wait for the checks. A tag like `v0.3.0` then builds the archives and publishes the release.
