# Results

Findings go to standard output and everything else to standard error, so pipes only get findings. `-silent` hides the rest as well, apart from errors. `-o file` writes a copy without colors.

## Formats

**Text**, the default: `url [status] [size] [type] [title] [redirect] [source]`. Empty parts are left out.

**JSON lines** with `-j`, one object per finding:

```json
{"timestamp":"2027-01-01T16:08:17Z","input":"example.com","method":"GET","url":"https://example.com/admin","path":"/admin","status_code":200,"content_length":3120,"words":212,"lines":48,"content_type":"text/html","title":"Sign in","location":"","source":"common","time_ms":31}
```

**CSV** with `-csv`, with a header line. Cells that a spreadsheet would run as a formula are defused.

With `-fpo -j`, each target gives one object with its technologies, versions, confidence and evidence, certificate names, other hosts, and the paths it mentions.

## Where a finding came from

The last part names the list, or one of these:

| Source | Means |
|---|---|
| `observed` | The target mentions it |
| `derived` | A variant of something it mentions |
| `linked` | A page or script found during the scan links to it |
| `openapi` | An API description lists it |
| `sourcemap` | The original code in a source map names it |
| `listing` | A directory listing shows it |
| `backup-of` | A copy next to something that exists |
| `host`, `words` | Made from the host name, or from words on its pages |
| `resource` | A common name below an API resource |
| `ai` | A model proposed it |

## Matchers and filters

Matchers keep what fits, filters hide it. Numbers take lists and ranges, like `200,300-399`.

| By | Keep | Hide |
|---|---|---|
| status | `-mc` | `-fc` |
| size | `-ml` | `-fl` |
| words | `-mwc` | `-fwc` |
| lines | `-mlc` | `-flc` |
| text in the body | `-ms` | `-fs` |
| regex on headers and body | `-mr` | `-fe` |
| similarity to a page | | `-fsim /some/page` |

Without `-mc`, these count: 200-299, 301, 302, 303, 307, 308, 401, 403, 405 and 500. `-mc all` takes every status.

`-fsim` hides everything that shares nine words in ten with that page. Hidden results are still read for links.

## Exit status

| Status | Means |
|---|---|
| 0 | The run ended normally, with or without findings |
| 1 | It could not run, for example because a wordlist is missing |
| 2 | The flags or the configuration file are wrong |
