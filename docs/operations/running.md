# Running the Lab

## Command line

```
bitcoin-lab                                      # operations and their schemas
bitcoin-lab run_scenario '{"scenario":{"preset":"capitulation"}}'
bitcoin-lab --receipt run_scenario - < request.json
```

A refused request prints a structured error on standard error, and the exit code is 2.

## HTTP

`bitcoin-lab serve` listens on `127.0.0.1:8787`. Set `PORT` to change the port. It has no authentication and answers this machine only. Do not put it on a public address.

## MCP

`bitcoin-lab mcp` speaks MCP over standard input and output. A client setting looks like this:

```json
{"mcpServers": {"bitcoin-lab": {"command": "uvx", "args": ["--from", "git+https://github.com/newsbubbles/bitcoin-lab", "bitcoin-lab", "mcp"]}}}
```

## Calculations on real records

`bitcoin-lab capabilities` lists calculations on filings, blocks and contract events. They have their own list, routes and MCP endpoint, so the 18 operations stay as they are. See [the guide](capabilities.md).

## Limits and speed

| Limit | Value |
|---|---|
| Request size | 100,000 bytes |
| Days in a scenario | 180 |
| Seeds in one call | 100 |
| Values in a sweep | 12 |
| Largest sweep | About 234,000 market days, about 22 s |

Measured on one eight-core Windows desktop with Python 3.12:

| Work | Time |
|---|---|
| One market day | About 0.09 ms |
| `run_scenario`, 30 days | 5 ms |
| `run_scenario`, 180 days | 28 ms |
| `run_ensemble`, 10 seeds, 30 days | 31 ms |
| `check_invariants` | 0.65 s |

A call runs on one core and holds its whole result in memory. The Lab keeps nothing between calls.

## Compare with the original

This needs Node and a checkout of the original at commit `c4fe337`:

```
uv run python tools/legacy/differential.py PATH_TO_ORIGINAL 10000 7
```
