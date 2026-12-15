"""Read config.toml (+ an overlay file) and build the stages it names from the registries in stages.py."""

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

import stages
from settings import Settings

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "config.toml"


@dataclass
class Stages:
    gate: object
    eyes: object
    ears: object
    brain: object
    lights: object
    voices: dict[str, object]  # language -> voice
    names: dict[str, str]  # stage -> the name config.toml picked, for the timing log


def load(overlay: Path | None = None) -> dict:
    config = tomllib.loads(DEFAULT_CONFIG.read_text())
    if overlay is not None:
        config = _merge(config, tomllib.loads(overlay.read_text()))
    return config


def _merge(base: dict, over: dict) -> dict:
    merged = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict) and key != "voices":
            merged[key] = _merge(base[key], value)
        else:
            merged[key] = value
    return merged


def settings_from(config: dict) -> Settings:
    mode = config.get("mode", {})
    known = {f.name for f in fields(Settings)}
    unknown = set(mode) - known
    if unknown:
        raise ValueError(f"unknown [mode] keys in the config: {sorted(unknown)}")
    return Settings(**{k: tuple(v) if isinstance(v, list) else v for k, v in mode.items()})


def _pick(registry: dict, kind: str, name: str):
    if name not in registry:
        raise ValueError(f"unknown {kind} {name!r} in the config; known: {', '.join(registry)}")
    return registry[name]


def build_stages(config: dict, robot) -> Stages:
    """`robot()` opens the shared H2Audio the first time a stage asks for it."""
    picked = config["stages"]

    def options(table: str, name: str) -> dict:
        return config.get(table, {}).get(name, {})

    voices = {}
    for language, name in picked["voices"].items():
        make = _pick(stages.VOICES, "voice", name)
        voices[language] = make(options("voice", name), robot, language)
    names = {kind: picked[kind] for kind in ("gate", "eyes", "ears", "brain", "lights")}
    names |= {f"voice_{language}": name for language, name in picked["voices"].items()}
    return Stages(
        gate=_pick(stages.GATES, "gate", picked["gate"])(options("gate", picked["gate"]), robot),
        eyes=_pick(stages.EYES, "eyes", picked["eyes"])(options("eyes", picked["eyes"]), robot),
        ears=_pick(stages.EARS, "ears", picked["ears"])(options("ears", picked["ears"]), robot),
        brain=_pick(stages.BRAINS, "brain", picked["brain"])(options("brain", picked["brain"]), robot),
        lights=_pick(stages.LIGHTS, "lights", picked["lights"])(options("lights", picked["lights"]), robot),
        voices=voices,
        names=names,
    )
