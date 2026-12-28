# Migration map

| Original | Port |
|---|---|
| `src/engine.js`: definitions, presets | `domain/parameters.py`, `data/model.json` |
| `src/engine.js`: `rng` | `compat/rng.py` |
| `src/engine.js`: the daily loop | `engine/step.py`, with one function per mechanism in `engine/mechanisms.py` |
| `src/engine.js`: starting state and constant daily inputs | `engine/scenario.py` |
| `src/relationships.js` | `relationships/` |
| `src/ops.js`: scenarios, experiments, signals, forecasts, paper accounts | `research/` |
| `src/ops.js`: schemas, validation, list of operations | `operations/` |
| `src/ops.js`: MCP, `src/api.js` | `adapters/service.py`, `adapters/mcp.py`, `adapters/http.py` |
| `src/ui.js` | Not ported (D-4) |
| JavaScript's own number text, dates and mathematics | `compat/` |

## For a client

- Operation names, arguments, units, results and error codes are the same.
- HTTP paths and the MCP endpoint are the same. The default address is `127.0.0.1:8787`.
- MCP over standard input and output is new: `bitcoin-lab mcp`.
- Nothing is connected to the original service. The owner decides when a client moves.
