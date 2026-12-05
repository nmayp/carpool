# carpool

**trying to make LLM calls cheaper while preserving quality :)**

Carpool groups independent tasks, checks their answers, and retries the ones that fail. Think extracting the same fields from a folder of invoices.

```bash
pip install carpool-agents
carpool bench
```

The demo runs offline with a mock model. It needs no API key.

Use Carpool as a Python library, from the command line, or through an MCP client. The GitHub repo has setup guides, examples, and measured results for different workloads.

[GitHub](https://github.com/nmayp/carpool) · [Measured results](https://github.com/nmayp/carpool/blob/main/docs/RESULTS.md)
