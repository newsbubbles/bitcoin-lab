"""Check an installed copy: import it, run its command, and talk to it over MCP.

Usage: python tools/smoke.py PATH_TO_BITCOIN_LAB_COMMAND
"""

import json
import subprocess
import sys

import bitcoin_lab
from bitcoin_lab.capabilities import list_capabilities
from bitcoin_lab.operations import execute_operation, list_operations

command = sys.argv[1]
request = {"scenario": {"overrides": {"etf": 100, "days": 5}}}
direct = json.loads(json.dumps(execute_operation("run_scenario", request)))


def run(*arguments: str, text: str = "") -> str:
    call = [command, *arguments]
    done = subprocess.run(call, input=text, capture_output=True, encoding="utf-8", timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


assert run("--version").split()[-1] == bitcoin_lab.__version__
assert json.loads(run("run_scenario", json.dumps(request))) == direct

messages = [
    {"id": 1, "method": "initialize", "params": {}},
    {"id": 2, "method": "tools/list"},
    {"id": 3, "method": "tools/call", "params": {"name": "run_scenario", "arguments": request}},
]
lines = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
replies = [json.loads(line) for line in run("mcp", text=lines).splitlines()]
assert [r["id"] for r in replies] == [1, 2, 3]
assert len(replies[1]["result"]["tools"]) == len(list_operations())
answer = replies[2]["result"]["structuredContent"]
assert answer == direct
assert json.loads(run("capabilities")) == list_capabilities()
print("installed copy works:", bitcoin_lab.__file__)
