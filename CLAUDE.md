# ai-stack -- Agent Context Cache

## What is this
A single CLI that runs the local AI stack as one unit: start, stop, restart
and status for Ollama, vLLM, ollama-proxy/llm-gateway and n8n. It closes the
operational gap that ai-doctor (diagnosis only) and vllm-monitor (live metrics
only) leave open. ai-stack is lifecycle/orchestration, NOT monitoring or
diagnosis -- do not grow it into either.

Built for REI-417 (part of the REI-408 tool-gap analysis). See
docs/tool-gap-analysis-rei408.md in the monorepo.

Sibling tooling: [[ai-doctor]] (health report), [[vllm-monitor]] (live vLLM
metrics), [[ollama-proxy]] / [[llm-gateway]] (routing). Same Click + Rich +
httpx stack convention as the other monorepo tools.

GitHub: dedicated repo dennisreichenberg/ai-stack; also lives in the monorepo
`ai-stack/` subdir. Profile-repo mirroring is [[profile-repo-updater]]'s job.

## Key paths
- `src/ai_stack/`
  - `cli.py` -- Click group + 5 subcommands (up / down / restart / status /
    logs); thin, delegates to Supervisor and renders via `reporter`
  - `config.py` -- YAML loader -> frozen `Config` of `ServiceSpec`. Precedence:
    bundled default < `~/.ai-stack/config.yaml` < `--config`. Env overrides:
    `AI_STACK_STATE_DIR`, `AI_STACK_TIMEOUT`
  - `default_services.yaml` -- bundled fallback stack (shipped as package data)
  - `health.py` -- probe seams mirroring ai-doctor: `ProbeResult`,
    `make_client` (monkeypatched in tests), `tcp_port_open`, `probe_port`,
    `probe_health`. Probes never raise
  - `process.py` -- the ONLY place real OS processes are touched: `spawn`
    (detached, logs to file), `pid_running`, `terminate` (psutil, kills the
    child tree). Monkeypatched in tests
  - `supervisor.py` -- `Supervisor`: pidfile/log state under the state dir,
    `start_service` / `stop_service` / `wait_until_ready`, batch `up` / `down`
    (reverse) / `restart` / `status`, `tail_log`
  - `reporter.py` -- Rich tables; never `print()` from `cli.py`
- `tests/` -- pytest; no real subprocess, no real socket, no real HTTP
  (monkeypatch the process + health seams; `mock_client` via
  `httpx.MockTransport`)

## Stack
- Python >=3.10
- Click 8 + Rich 13 for UX, httpx for health pings, PyYAML for config,
  psutil for cross-platform process liveness + tree termination

## CLI surface
- `ai-stack up [SERVICES...]`   -- start enabled services in start order
- `ai-stack down [SERVICES...]` -- stop managed services in reverse order
- `ai-stack restart [SERVICES...]` -- down then up
- `ai-stack status [SERVICES...]`  -- per service: process / port / health
- `ai-stack logs SERVICE [-n N]`   -- tail a managed service's log
Global: `--config FILE`.

up/down/restart exit 1 if any step fails. status always exits 0 (a report).

## Status semantics (process column)
- `running`  -- started + tracked by ai-stack (live pidfile)
- `stopped`  -- enabled, not running
- `external` -- port in use but not started by ai-stack (down leaves it alone)
- `disabled` -- enabled: false in config

## State
- pidfiles: `~/.ai-stack/run/<name>.pid`
- logs:     `~/.ai-stack/logs/<name>.log`
- override the root with `AI_STACK_STATE_DIR`

## Boundaries (do not duplicate)
- Diagnosis / health report stays in ai-doctor.
- Live metrics stay in vllm-monitor.
- ai-stack reuses the ai-doctor PROBE CONVENTION (not its code -- separate
  package); it only needs a quick reachable/health signal, not a full report.

## Token-saving notes
- This file is the contract; do not re-read README every heartbeat.
- Adding a managed service = a YAML entry, no code change.
- Adding a lifecycle behaviour: keep all real process work behind
  `process.py` and all probing behind `health.py` so tests stay hermetic.
- Encoding: ASCII only, German umlaut fallback (ae/oe/ue/ss). No Unicode
  arrows/em-dashes/typographic quotes (CP1252 terminal). Use `->` and `--`.
