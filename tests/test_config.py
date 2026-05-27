from pathlib import Path

import pytest

from ai_stack import config as config_mod
from ai_stack.config import Config, ConfigError, ServiceSpec, load_config


def test_bundled_default_loads():
    cfg = load_config()
    names = [s.name for s in cfg.services]
    assert names == ["ollama", "vllm", "ollama-proxy", "n8n"]
    # vLLM ships disabled (model-specific command), so it is excluded.
    assert [s.name for s in cfg.enabled_services()] == ["ollama", "ollama-proxy", "n8n"]
    ollama = cfg.find("ollama")
    assert ollama is not None and ollama.port == 11434


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "stack.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_custom_config_overrides_services(tmp_path):
    cfg = load_config(
        _write(
            tmp_path,
            """
            timeout: 2.5
            services:
              - name: one
                command: run-one
                port: 1111
              - name: two
                command: run-two
                enabled: false
            """,
        )
    )
    assert cfg.timeout == 2.5
    assert [s.name for s in cfg.services] == ["one", "two"]
    assert [s.name for s in cfg.enabled_services()] == ["one"]


def test_missing_config_path_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "does-not-exist.yaml")


def test_invalid_yaml_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "services: [unclosed"))


def test_missing_services_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "timeout: 1.0\n"))


def test_service_without_command_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "services:\n  - name: x\n"))


def test_duplicate_names_raise(tmp_path):
    text = "services:\n  - {name: a, command: c}\n  - {name: a, command: d}\n"
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, text))


def test_env_overrides(tmp_path):
    cfg = load_config(
        _write(tmp_path, "services:\n  - {name: a, command: c}\n"),
        env={"AI_STACK_STATE_DIR": str(tmp_path / "state"), "AI_STACK_TIMEOUT": "9"},
    )
    assert cfg.state_dir == tmp_path / "state"
    assert cfg.timeout == 9.0


def test_find_returns_none_for_unknown():
    cfg = Config(services=(ServiceSpec(name="a", command="c"),))
    assert cfg.find("a").name == "a"
    assert cfg.find("nope") is None


def test_default_config_path_under_home():
    assert config_mod.default_config_path().name == "config.yaml"
