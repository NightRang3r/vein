# Configuration

Everything lives in `~/.config/vein`, or `$XDG_CONFIG_HOME/vein` when that is set.

| File | Holds |
|---|---|
| `config.yaml` | your default flags |
| `provider-config.yaml` | keys for [AI providers](ai.md), readable only by you |
| `history.txt` | [words that worked](wordlists.md#learning-from-earlier-scans) in earlier scans |
| `library/` | [downloaded](wordlists.md#downloads) wordlists and signatures, and current browser versions |
| `resume/` | progress of scans that were [stopped](large-scans.md#stop-and-continue) |

## Default flags

`config.yaml` takes every flag by its long name. The command line wins. `-config` names another file.

```yaml
rate-limit: 50
verify-cert: true
header:
  - "X-Bug-Bounty: my-handle"
exclude-path:
  - logout
  - /admin/delete
```

## Keys

`vein -auth openai` asks for a key and saves it, or write it yourself:

```yaml
openai:
  - sk-...
```

## Environment variables

| Variable | Does |
|---|---|
| `XDG_CONFIG_HOME` | moves the folder above |
| `NO_COLOR` | turns colors off, like `-nc` |
| `COLORTERM` | `truecolor` or `24bit` gives vein's exact colors, anything else the nearest of sixteen |
| `https_proxy` | proxy for downloads |
| `ANTHROPIC_API_KEY` and others | [AI keys](ai.md) |

## Your own signatures

`-sig file` loads more signatures. A known id adds rules to it:

```text
acme | Acme CRM | app | php
  90 title Acme CRM
  95 header x-acme-version {v}
  92 probe /acme/status "acme":
```

The first line has the id, name, category, and the technologies it implies. Each rule starts with its confidence in percent, and `{v}` marks the version.

| Kind | Looks at |
|---|---|
| `header`, `cookie` | a header's value, a cookie's name |
| `title`, `body`, `generator` | the page |
| `script` | addresses of scripts |
| `link` | the extension of a link on the target |
| `cert` | the certificate |
| `error` | error pages |
| `favicon` | the icon's hash, as Shodan computes it |
| `probe` | the answer to one path |

`vein -tl` lists every technology with its id.
