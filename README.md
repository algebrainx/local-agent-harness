# Local Agent Harness

**A small, safe agent loop for local models. It repairs the broken tool calls that small models produce, confines what tools may do, and logs every step.**

🇬🇧 English · [🇩🇪 Deutsch](README.de.md)

![python](https://img.shields.io/badge/python-3.8%2B-1d1d1f?style=flat-square) ![dependencies](https://img.shields.io/badge/dependencies-0-1d1d1f?style=flat-square) ![license](https://img.shields.io/badge/license-MIT-1d1d1f?style=flat-square)

Small open-weight models (1B to 8B) can follow instructions but often answer with *almost* JSON: markdown fences, single quotes, trailing commas, `True`/`None`, or output cut off mid-object. A strict parser then fails and the agent dies. This harness is built around that reality.

Works with any **OpenAI-compatible** endpoint: Ollama, the llama.cpp server, vLLM, LM Studio. Python standard library only.

## What it does

| Part | Purpose |
|---|---|
| `repair` | Lenient JSON parser: fences, prose around the JSON, single quotes, unquoted keys, trailing commas, comments, Python literals, truncated output |
| schema check | Validates tool arguments (type, required, enum, items) and sends a precise error back to the model |
| agent loop | Native tool calls **or** a plain-text JSON protocol for models without tool support; step limit; retry budget for invalid replies |
| sandbox | File tools cannot leave the work folder (symlinks and `..` blocked); **writing and commands are off by default**; commands need an exact allowlist, no shell, timeout, output cap; calculator without `eval` |
| transcript | Every model reply and tool call goes to a JSONL file you can read, diff and replay |

## Quick start

```bash
git clone https://github.com/algebrainx/local-agent-harness && cd local-agent-harness
ollama pull qwen2.5:7b              # or any model you run
python -m agentharness run "What is in notes.txt? Then compute 17*23." \
    --model qwen2.5:7b --root ./work
```

Another server: `--base-url http://localhost:8080/v1` (llama.cpp server) or any other OpenAI-compatible URL.

Enable more, deliberately:

```bash
python -m agentharness run "Summarise todo.md into summary.md" --model qwen2.5:7b --root ./work --allow-write
python -m agentharness run "..." --model qwen2.5:7b --dry-run   # show planned tool calls, execute none
python -m agentharness run "Run the tests" --model qwen2.5:7b --root ./work --allow-cmd python
```

Modes: `--mode auto` (default, native tool calls, also accepts JSON in text), `--mode native`, `--mode text` (for models without tool support).

### Try the repair on your own model's output

```bash
echo "Sure! {'tool': 'read_file', 'args': {'path': 'a.txt',}}" | python -m agentharness repair
```

### Use as a library

```python
from agentharness import agent, sandbox, tools
box = sandbox.Sandbox("./work")
res = agent.run("List the files", tools.default_tools(box), "http://localhost:11434/v1", "qwen2.5:7b")
print(res["status"], res["answer"])   # ok | max_steps | invalid_output
```

## Built-in tools

`read_file`, `list_dir`, `calculator` (always); `write_file` (`--allow-write`); `run_command` (`--allow-cmd PROGRAM`, repeatable). Add your own with `tools.Tool(name, description, json_schema, function)`.

## Safety model

- A model's output is **untrusted input**. Paths are resolved with `realpath` and must stay inside the root. Commands run without a shell and only if the exact program name is allowlisted.
- Refusals are returned to the model as tool results, not raised, so the loop continues.
- The sandbox is a guard rail, **not** a security boundary against a hostile program. For untrusted code use a container or VM and do not allow commands.

## Honest limits

- Tested with scripted fake model replies and a local HTTP server that speaks the chat API. **Not yet tested against a real model**, so tune prompts and `--mode` for yours.
- One tool call per reply in text mode, no streaming, no parallel agents, no memory beyond the conversation.
- Repair makes a best guess: if a model sends nonsense, you get a validation error, not magic.

## Tests

```bash
python -m unittest discover -s tests
```

## License

MIT.
