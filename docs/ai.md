# AI wordlists

Optional, and off unless you add `-ai`. A model sees the fingerprint and the known paths, and proposes more in the target's own style. A second round learns from the findings.

```sh
vein -auth anthropic                 # asks for the key, or set ANTHROPIC_API_KEY
vein -u https://example.com -ai
vein -u https://example.com -ai -aip deepseek -aim deepseek-flash
vein -ail                            # providers, default models and key status
```

| Provider | Environment variable |
|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai` | `OPENAI_API_KEY` |
| `deepseek` | `DEEPSEEK_API_KEY` |
| `kimi` | `MOONSHOT_API_KEY` or `KIMI_API_KEY` |
| `zai` | `ZAI_API_KEY` |
| `custom` | `VEIN_AI_API_KEY`, if it needs one |

Environment variables win over saved keys. Without `-aip`, the first provider with a key is used. `custom` is any OpenAI-compatible API, also one on your own computer:

```sh
vein -u https://example.com -ai -aip custom -aiu http://localhost:11434/v1 -aim qwen3
```

`-aic` sets how many paths to ask for per round (150), and `-air` the number of rounds (2).

## What is sent

The provider gets the host name, certificate names, detected technologies, page titles and paths. It doesn't get your headers, cookies or response bodies. Check that your agreement with the target's owner allows this.

Answers are only ever used as paths on the target. Anything that looks like it logs out or deletes is dropped.

Keys are only sent over https, or to this computer, and never through `-proxy`.
