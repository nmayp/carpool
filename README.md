# carpool

**trying to make LLM calls cheaper while preserving quality :)**

<details>
<summary>tools at a glance</summary>

- **Make fewer calls.** Group tasks, deduplicate identical inputs, run exact lookups, and try compiled functions.
- **Spend less on context.** Use prompt caching and compression, trim system prompts and history, or send focused file excerpts.
- **Try cheaper settings.** Use provider batches, compare models and reasoning effort, or add examples to a cheaper plan.
- **Check what holds up.** Audit spend, replay with the same checks, verify answers, retry or fall back, and watch for drift during rollout.

</details>

## try it

```bash
pip install carpool-agents
carpool bench
```

The demo runs offline with a mock model. It needs no API key.

## pick a path

- [Batch similar calls](docs/guides/EXTRACT.md)
- [Try the proxy on an existing app](docs/guides/SERVE.md)
- [See what saved money in real tests](docs/README.md#results-and-limits)

[All guides and repo map](docs/README.md) · [Contribute](CONTRIBUTING.md) · [MIT license](LICENSE)
