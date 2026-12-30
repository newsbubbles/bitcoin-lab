# Declared differences from the original

The port returns the original's result, to the character, for every frozen case except where a difference is listed here. Each one needs the owner's acceptance before the port replaces anything.

| Id | Original | Port | Why |
|---|---|---|---|
| D-1 | `Date.parse` also accepts prose and near-ISO dates (`Dec 25 2026`, `2026-1-5`, `1`). A time with no offset uses the machine's local zone. | Accepts the ECMAScript ISO format only. A time with no offset is UTC. | The same request must mean the same time on every machine. |
| D-2 | `pow` comes from the C library built into the JavaScript engine. | `pow` is correctly rounded. Equal on all 4,210 frozen cases. On 50,000 random cases 29 differ, by one unit in the last place. | Only user-written relationships use `pow`. No simulation does. |
| D-3 | Names such as `constructor` and `toString` pass as field, parameter and operation names. | Refused, like any other unknown name. | An accident of the language, not a rule of the Lab. |
| D-4 | The server also serves the browser page and guide. | API and MCP only. Those paths return 404. | The brief excludes UI work. |
| D-5 | Some errors carry the JavaScript engine's own message, such as `Cannot read properties of null`. Bad JSON on the command line gives `OPERATION_ERROR`. | The same request is refused, with our own message. Bad JSON on the command line gives `INVALID_JSON`. A tool call with no name says `null`, not `undefined`. Very deep JSON is refused with a structured error. | Those messages change between engine versions. |

## Additions

These do not change any answer of the original. The command `capabilities`, the paths under `/api/v1/capabilities` and the package `bitcoin_lab.capabilities` are new. The original refuses those names. See [the guide](../operations/capabilities.md).
