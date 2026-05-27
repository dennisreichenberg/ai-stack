# ai-stack

Lifecycle supervisor for the local AI stack. One command to start, stop,
restart and inspect the whole local LLM stack -- Ollama, vLLM,
ollama-proxy/llm-gateway and n8n -- instead of juggling N processes by hand.

`ai-stack` is the orchestration piece that sits next to the existing tools:

- **ai-doctor** -- deep health diagnosis / report (not duplicated here)
- **vllm-monitor** -- live vLLM metrics (not duplicated here)
- **ai-stack** -- start / stop / restart / status (this tool)

## Install

```bash
cd ai-stack
pip install -e .
```

## Commands

```bash
ai-stack up               # start every enabled service, in start order
ai-stack up ollama n8n    # start only the named services
ai-stack down             # stop managed services, in reverse order
ai-stack restart          # down then up
ai-stack status           # per-service: process / port / health
ai-stack logs ollama -n 50  # tail a managed service's log
```

`up`, `down` and `restart` exit non-zero if any step fails, so they slot into
cron or CI. `status` always exits 0 (it is a report).

Example `status` output (columns):

```
Service        Process    PID     Port              Health
ollama         running    41234   up   127.0.0.1:11434 open   up   HTTP 200
vllm           disabled   -       n/a  no port ...            n/a
ollama-proxy   stopped    -       down 127.0.0.1:4117 closed  down connection refused
n8n            external   -       up   127.0.0.1:5678 open    up   HTTP 200
```

Process states:

- `running` -- started and tracked by ai-stack (live pidfile)
- `stopped` -- enabled but not running
- `external` -- the port is in use, but the process was not started by
  ai-stack (so `down` will not touch it)
- `disabled` -- `enabled: false` in the config

## Configuration

Services are described in YAML. Resolution order (lowest to highest):

1. The bundled default (`src/ai_stack/default_services.yaml`)
2. `~/.ai-stack/config.yaml`
3. an explicit `--config path/to/stack.yaml`

Copy the bundled default and adapt the commands/ports to your machine:

```yaml
timeout: 5.0
services:
  - name: ollama
    command: ollama serve
    enabled: true
    port: 11434
    health_url: http://127.0.0.1:11434/api/tags

  - name: ollama-proxy
    command: ollama-proxy --port 4117
    enabled: true
    port: 4117
    health_url: http://127.0.0.1:4117/health
```

Per-service fields: `name`, `command`, `enabled`, `host`, `port`,
`health_url`, `cwd`, `env`, `start_timeout`. Services start in the order they
are listed and stop in reverse.

Environment overrides for the global knobs: `AI_STACK_STATE_DIR`
(default `~/.ai-stack`, holds pidfiles + logs), `AI_STACK_TIMEOUT`.

## How it works

`ai-stack` starts each service detached, records its PID under
`~/.ai-stack/run/<name>.pid` and pipes output to `~/.ai-stack/logs/<name>.log`.
`status` combines the pidfile, a TCP port check and a short HTTP health ping.
It only stops what it started -- a port already held by an externally-started
process is reported as `external` and left alone.

## Development

```bash
pip install -e ".[dev]"
ruff check src/ tests/
pytest
```

Tests never start a real process or open a real socket: the process and probe
seams (`ai_stack.process`, `ai_stack.health`) are monkeypatched.

## License

MIT -- see [LICENSE](./LICENSE).
