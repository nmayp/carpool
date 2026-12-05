# Bulk structured extraction

`carpool.extract` replaces a per-record extraction loop. You give it records with stable IDs, one set of
instructions, an output schema and optional per-record checks. It groups compatible records into shared
requests, validates each result on its own, retries only the records that failed, and lists the ones still
unresolved after the last retry. Everything is standard library; Pydantic models work as schemas if you
have Pydantic installed.

## Before and after

A loop like this is common: one request per record, a parse that fails silently, no checks.

```python
results = {}
for r in records:
    reply = client(f"Extract vendor, invoice_no, total, currency as JSON.\n\n{r['text']}")
    try:
        results[r["id"]] = json.loads(reply.text)
    except json.JSONDecodeError:
        results[r["id"]] = None          # lost, and nobody is told
```

The same job with carpool:

```python
from carpool.extract import extract, grounded, matches

res = extract(
    records,                                   # [{"id": ..., "text": ...}, ...] or Record objects
    "Extract the vendor, invoice number, amount due and currency.",
    schema,                                    # JSON Schema dict, or a Pydantic model class
    backend,                                   # any carpool backend: AnthropicBackend(), make_backend("openai:..."), ...
    checks=[grounded("vendor", "invoice_no", "total"), matches("invoice_no", r"[A-Z]{2}-\d{4,6}")],
    max_batch=10,                              # records per request; 1 = one request per record
)
for r in res:                                  # one result per input record, in input order
    if r.ok:
        save(r.id, r.data)
    else:
        print("unresolved", r.id, r.errors)    # every rejected attempt and why
print(res.summary())                           # requests, retries, tokens, cache, cost, time
```

Runnable version, offline: `python examples/bulk_extraction.py`. From the command line, with a workload
file (format in `carpool/workload.py`): `carpool extract workload.json --backend mock --out results.jsonl`.
Use `--plan` to run a measured replay plan, for example `--plan grouped:k=8+cache+dedup`. Supply the plan's
compiled function, compressor, or additional backends using the corresponding `carpool extract --help`
options. When using `shots`, put the tuning examples in the workload file and pass the new records with
`--records`. The same checked record plans can be deployed through the HTTP proxy. [Proxy policies](SERVE.md#deploy-an-optimization-policy)

## One line: `carpool.map` and `@carpool.task`

For code that already loops over items, there is no workload file to write:

```python
import carpool

labels = carpool.map(tickets, "Classify each ticket.", schema, backend, text=lambda t: t["body"])
# one result per item, in order; None where an item stayed unresolved (strict=True raises carpool.Unresolved)

@carpool.task("Extract the vendor and amount due.", schema=Invoice, backend=backend,
              checks=[carpool.grounded("vendor", "total")], max_batch=10)
def invoice(doc):          # turns one item into the text the model reads
    return doc.text

invoice(doc)               # one item -> dict, or raises carpool.Unresolved
invoice.map(docs)          # many items, grouped and validated
invoice.result(docs)       # the full ExtractionResult
await invoice.amap(docs)   # from async code
```

Both use `extract` underneath, with the same rules as below.

## What it guarantees

| step | rule |
|---|---|
| records | IDs must be unique and non-empty; `expected` and other meta fields are never sent to the model |
| grouping | records share a request only with the same `group_key`, up to `max_batch` records and `max_group_chars` characters |
| binding | a result counts only under an ID that was sent, exactly once; an ID returned twice fails that record |
| schema | every result is validated against the schema (built-in JSON Schema subset, or Pydantic) |
| checks | every per-record check runs on every attempt, retries included; a check that crashes rejects |
| retries | only failed records are retried (`retries`, default 2; `retry_batch` records per retry request, default 1), each with the reason its last answer was rejected |
| unresolved | records still failing are returned with `status="unresolved"`, `data=None` and their errors; the last rejected answer is kept in `candidate` for debugging only |
| failures | a request that raises (timeout, HTTP error) fails its records, which are then retried like any other failure |

`max_batch=1` is the per-record loop with the same validation and retries. Use it as the baseline when you
compare (`carpool replay` does).

## Checks a model suggests (`carpool suggest-checks`)

```bash
carpool suggest-checks workload.json --backend claude-lean:claude-sonnet-5-5 --yes --write
```

A model reads the schema, the instructions and a sample of records with known answers, and proposes checks.
carpool then tests each one offline on every record with a known answer:

- **False rejections:** a check that rejects even one correct answer is dropped.
- **Catch rate:** the share of corrupted answers it rejects (a value not in the record, a value taken from
  another record, an empty value). A check that catches nothing is dropped.

`--write` adds the kept checks to the workload. Measured once, on invoices
(`results/suite-live/suggest-checks/invoices.json`, $0.03): 5 proposed, 4 kept, none rejected any of the
120 correct answers.

## Schema-valid is not correct

A result can match the schema and still be wrong: the subtotal reported as the total, or the right kind of
label but the wrong one. Checks catch some of this (`grounded` rejects values that do not appear in the
record, which catches values copied from a neighbouring record); none catch a wrong value that also appears
in the text. So results carry `schema_valid` and `checks_passed`, and `carpool.extract.score(res, expected)`
reports `schema_valid` and `correct` separately when you have known answers.

## Built-in checks

`grounded(*fields)`, `one_of(field, values)`, `matches(field, regex)`, `in_range(field, lo, hi)`,
`required(*fields)`. A check is any function `check(record, data) -> None | "reason"`; the reason is shown
to the model on retry.

## Options that the replay harness compares

| option | what it does |
|---|---|
| `validate=False` | accept whatever parses, no retries (validity still reported) |
| `plain=True` | positional batch prompting without IDs, the baseline from Cheng et al. 2023 |
| `dedup=True` | records with identical text (and group key) are extracted once; copies are checked against their own record |
| `cache=True` | the shared prefix (instructions, schema, rules) is marked for provider prompt caching |
| `compress=fn` | `fn(text, instructions)` shortens record text for the first attempt; retries and checks use the original |
| `compiled=fn` | `fn(record)` answers before any model call, or returns None; its answers are validated like model answers |
| `retry_backend=` | retries go to another backend, e.g. a stronger model |
| `strong_first=fn` | records where `fn(record)` is true go straight to `retry_backend` |
| `workers=` | concurrent requests per phase (backends with a `map` method, such as batch APIs, get all prompts at once) |

## Compared with Instructor and plain batch prompting

[Instructor](https://github.com/567-labs/instructor) validates one structured response per call against a
Pydantic model and re-asks with the validation error. carpool keeps that re-ask (the rejection reason goes
into the retry prompt) but validates per record inside a grouped response, so one bad record does not cost a
whole group. [Batch prompting](https://github.com/hkunlp/batch-prompting) puts several inputs in one prompt
and reads answers back by position; carpool binds answers to IDs instead, because a dropped answer in a
positional batch shifts every later one. `plain=True` reproduces the positional baseline so the two can be
measured on your data.

## What is measured so far

Only on the simulated model (`carpool/mockllm.py`), whose error rates are assumptions; see
[BENCHMARKS.md](../reference/BENCHMARKS.md) for fixture results and the paid comparisons still needed. The earlier
measured savings in [RESULTS.md](../RESULTS.md) are for carpool's question-answering path, not this API.
