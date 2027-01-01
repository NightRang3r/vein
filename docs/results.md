# Results

Findings go to standard output and everything else to standard error, so pipes only get findings. `-silent` hides the rest as well, apart from errors. `-o file` writes a copy without colors.

## Formats

**Text**, the default: `url [status] [size] [type] [title] [redirect] [source]`. Empty parts are left out.

**JSON lines** with `-j`, one object per finding:

```json
{"timestamp":"2027-01-01T16:08:17Z","input":"example.com","method":"GET","url":"https://example.com/admin","path":"/admin","status_code":200,"content_length":3120,"words":212,"lines":48,"content_type":"text/html","title":"Sign in","location":"","source":"common","time_ms":31}
```

**CSV** with `-csv`, with a header line. Cells that a spreadsheet would run as a formula are defused.

A 405 also has `allow`, the methods the server names.

With `-fpo -j`, each target gives one object with its technologies, versions, confidence and evidence, certificate names, other hosts, the paths it mentions, and under `endpoints` those it mentions with a method that can change data.

## Endpoints that were not checked

Some endpoints only answer to POST, PUT, PATCH or DELETE. vein never sends those on its own. Where the target mentions such an endpoint and GET led to nothing, it follows at the end of the target:

```text
https://example.com/api/import [POST] [not checked] [in /app.js]
```

Nothing is known about the answer, so these don't count as matches, and matchers and filters don't apply. In JSON and CSV they have the status 0, the source `unchecked`, and in `mentioned_in` the place that names them. `grep -v 'not checked'` leaves them out of a pipe.

## Where a finding came from

The last part names the list, or one of these:

| Source | Means |
|---|---|
| `observed` | The target mentions it |
| `derived` | A variant of something it mentions, or a common API route in a folder it mentions |
| `linked` | A page, script, JSON reply, plain text or HTML comment found during the scan names it |
| `git-index`, `ds-store`, `svn-db`, `svn-entries` | An exposed `.git/index`, `.DS_Store`, `.svn/wc.db` or `.svn/entries` names it |
| `openapi` | An API description lists it |
| `sourcemap` | The original code in a source map names it |
| `listing` | A directory listing shows it |
| `numbers` | A number missing from a row of pages, or next to its ends |
| `backup-of` | A copy next to something that exists |
| `host`, `words` | Made from the host name, or from words on its pages and, with `-r`, names in its other paths |
| `resource` | A common name below an API resource |
| `ai` | A model proposed it |
| `unchecked` | The target mentions it with a method vein didn't send |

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
