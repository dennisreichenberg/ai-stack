"""Configuration loader for ai-stack.

The stack is described by a YAML file that lists the managed services, their
start commands, ports, health-check URLs and start order. Resolution order
(lowest to highest precedence):

1. The bundled default config (``default_services.yaml`` shipped in the
   package) -- a sensible local stack: Ollama, vLLM, ollama-proxy, n8n.
2. ``~/.ai-stack/config.yaml`` (or an explicit ``--config`` path).
3. A few environment overrides for the global knobs (``AI_STACK_STATE_DIR``,
   ``AI_STACK_TIMEOUT``).

Start order is the order in which services appear in the file. ``up`` walks
that order; ``down`` walks it in reverse.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path

import yaml

DEFAULT_STATE_DIR = Path.home() / ".ai-stack"
DEFAULT_TIMEOUT = 5.0
DEFAULT_START_TIMEOUT = 30.0
DEFAULT_HOST = "127.0.0.1"
_BUNDLED_CONFIG = "default_services.yaml"


class ConfigError(ValueError):
    """Raised when the config file is missing or malformed."""


@dataclass(frozen=True)
class ServiceSpec:
    """A single managed service definition."""

    name: str
    command: str
    enabled: bool = True
    host: str = DEFAULT_HOST
    port: int | None = None
    health_url: str | None = None
    cwd: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    start_timeout: float = DEFAULT_START_TIMEOUT


@dataclass(frozen=True)
class Config:
    """Fully-resolved ai-stack configuration."""

    services: tuple[ServiceSpec, ...] = ()
    state_dir: Path = DEFAULT_STATE_DIR
    timeout: float = DEFAULT_TIMEOUT

    def enabled_services(self) -> tuple[ServiceSpec, ...]:
        return tuple(s for s in self.services if s.enabled)

    def find(self, name: str) -> ServiceSpec | None:
        for s in self.services:
            if s.name == name:
                return s
        return None


def default_config_path() -> Path:
    """Location of the optional user config: ``~/.ai-stack/config.yaml``."""
    return DEFAULT_STATE_DIR / "config.yaml"


def _read_bundled_default() -> str:
    return resources.files("ai_stack").joinpath(_BUNDLED_CONFIG).read_text(encoding="utf-8")


def _load_yaml_text(text: str, source: str) -> dict:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source}: invalid YAML ({exc})") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{source}: top-level YAML must be a mapping")
    return data


def _parse_service(raw: object, index: int) -> ServiceSpec:
    if not isinstance(raw, dict):
        raise ConfigError(f"service #{index} must be a mapping")
    name = raw.get("name")
    if not name:
        raise ConfigError(f"service #{index} is missing 'name'")
    command = raw.get("command")
    if not command:
        raise ConfigError(f"service '{name}' is missing 'command'")
    port = raw.get("port")
    if port is not None:
        try:
            port = int(port)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"service '{name}': port must be an integer") from exc
    env = raw.get("env") or {}
    if not isinstance(env, dict):
        raise ConfigError(f"service '{name}': env must be a mapping")
    return ServiceSpec(
        name=str(name),
        command=str(command),
        enabled=bool(raw.get("enabled", True)),
        host=str(raw.get("host", DEFAULT_HOST)),
        port=port,
        health_url=(str(raw["health_url"]) if raw.get("health_url") else None),
        cwd=(str(raw["cwd"]) if raw.get("cwd") else None),
        env={str(k): str(v) for k, v in env.items()},
        start_timeout=float(raw.get("start_timeout", DEFAULT_START_TIMEOUT)),
    )


def _build(data: dict, source: str) -> Config:
    raw_services = data.get("services")
    if not raw_services:
        raise ConfigError(f"{source}: no 'services' defined")
    if not isinstance(raw_services, list):
        raise ConfigError(f"{source}: 'services' must be a list")
    services = tuple(_parse_service(s, i) for i, s in enumerate(raw_services))
    names = [s.name for s in services]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ConfigError(f"{source}: duplicate service name(s): {', '.join(sorted(dupes))}")

    cfg = Config(services=services)
    if "state_dir" in data and data["state_dir"]:
        cfg = replace(cfg, state_dir=Path(os.path.expanduser(str(data["state_dir"]))))
    if "timeout" in data and data["timeout"] is not None:
        cfg = replace(cfg, timeout=float(data["timeout"]))
    return cfg


def load_config(
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Config:
    """Resolve a ``Config`` from the YAML file plus environment overrides.

    If neither ``config_path`` nor ``~/.ai-stack/config.yaml`` exists, the
    bundled default stack definition is used.
    """
    env = os.environ if env is None else env

    if config_path is not None:
        if not config_path.exists():
            raise ConfigError(f"config file not found: {config_path}")
        text, source = config_path.read_text(encoding="utf-8"), str(config_path)
    else:
        user_path = default_config_path()
        if user_path.exists():
            text, source = user_path.read_text(encoding="utf-8"), str(user_path)
        else:
            text, source = _read_bundled_default(), f"<bundled {_BUNDLED_CONFIG}>"

    cfg = _build(_load_yaml_text(text, source), source)

    if env.get("AI_STACK_STATE_DIR"):
        cfg = replace(cfg, state_dir=Path(os.path.expanduser(env["AI_STACK_STATE_DIR"])))
    if env.get("AI_STACK_TIMEOUT"):
        cfg = replace(cfg, timeout=float(env["AI_STACK_TIMEOUT"]))

    return cfg
