# Get started

Only scan systems you own or are allowed to test.

## Install

### A ready-made build

The [releases](https://github.com/NightRang3r/vein/releases) have one archive per system and a `SHA256SUMS.txt`:

| System | Archive |
|---|---|
| macOS 15 or newer, Apple Silicon | `vein-<version>-macos-arm64.tar.gz` |
| Linux, x86-64 | `vein-<version>-linux-amd64.tar.gz` |
| Linux, arm64 | `vein-<version>-linux-arm64.tar.gz` |

With the GitHub command line tool, on a Mac:

```sh
gh release download --repo NightRang3r/vein --pattern '*macos-arm64*' --pattern SHA256SUMS.txt
shasum -a 256 -c SHA256SUMS.txt --ignore-missing
tar xzf vein-*-macos-arm64.tar.gz
./vein -version
```

On Linux, install libcurl first: `sudo apt-get install libcurl4` on Debian and Ubuntu. macOS has it. The Linux builds run on Ubuntu 22.04, Debian 12, RHEL 9 and later, and the macOS build on macOS 15 and later.

### From source

You need [Blood](https://github.com/anomalyco/blood) 0.0.23, Clang 16 or newer, and libcurl with its headers (part of macOS, `libcurl4-openssl-dev` on Debian and Ubuntu).

```sh
git clone https://github.com/NightRang3r/vein && cd vein
blood pkg fetch
blood build -o bin/vein
```

The guides write `vein`. Use `./bin/vein`, or move the file to a folder on your `PATH`.

## Your first scan

Look first. This only says what the site runs:

```sh
vein -u https://example.com -fpo
```

Then scan it. On a live site, start gently and keep the results:

```sh
vein -u https://example.com -rl 20 -c 5 -o found.txt
```

The first run also downloads wordlists and signatures, about 15 MB, into `~/.config/vein/library`. Add `-duc` to go without.

Ctrl+C stops the scan, saves its progress, and prints the file to continue with. See [Large scans](large-scans.md#stop-and-continue).

## Reading the results

```text
https://example.com/admin [200] [3120] [text/html] [Sign in] [common]
```

From left to right: address, status, size in bytes, content type, page title, and the list or behaviour that led there. A redirect also shows where it goes, before that last part. Empty parts are left out.

| Status | Color | Usually means |
|---|---|---|
| 200-299 | on red | It opened. Look at these first |
| 300-399 | rose | It sends you elsewhere, often to a login |
| 400-499 | sand | It exists, but not for you, or not like this |
| 500-599 | plum | The server failed on it |

A result is something to look at, not proof of a weakness.

`-v` shows the evidence behind each technology, and `-debug` every request.

## Next

- Pick your options: [Options](options.md)
- Scan while logged in: [Requests](requests.md)
- Bring your own words: [Wordlists](wordlists.md)
