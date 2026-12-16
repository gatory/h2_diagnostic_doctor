"""The three commands that play a recording: which file they open, and what `telemetry replay` says at its end."""

import gzip
import json

import pytest

from fakes import FakeSource
from h2_bridge.cli.root_parser import cli
from h2_bridge.telemetry.core_topics import CORE_TOPICS
from h2_bridge.telemetry.recording_format import RecordingWriter
from h2_bridge.utils import output_paths

TELEMETRY = ["telemetry", "replay", "--speed", "1000"]
SERVER = ["server", "--host", "127.0.0.1", "--port", "0", "replay", "--speed", "1000"]
CHECKUP = ["checkup", "--replay"]
every_command = pytest.mark.parametrize("command", [TELEMETRY, SERVER, CHECKUP], ids=["telemetry", "server", "checkup"])


@pytest.fixture(autouse=True)
def outputs(tmp_path, monkeypatch):
    """Every test gets its own empty outputs folder."""
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    monkeypatch.setenv("COLUMNS", "300")  # rich wraps long lines, which would split what we look for


def record(name="test"):
    """Record 1 s of the fake robot; returns the file's path."""

    class LiveLike:  # just what RecordingWriter reads from a source
        interface, domain_id, topics = "test0", 0, CORE_TOPICS
        dropped = dict.fromkeys(CORE_TOPICS, 0)

    source = FakeSource(duration=1.0)
    with RecordingWriter(LiveLike(), name) as writer:
        while not source.done:
            writer.add(source.poll(), source.now())
    return writer.path


def change_footer(path, change):
    """Rewrite the recording with `change(footer)` as its footer; None leaves it out."""
    *lines, footer = gzip.decompress(path.read_bytes()).decode().splitlines()
    footer = change(json.loads(footer))
    lines += [json.dumps(footer)] if footer else []
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))


# ----- which file -----

@every_command
def test_no_recordings(capsys, command):
    assert cli([*command]) == 1
    assert "No recordings" in capsys.readouterr().err


@every_command
def test_newest_by_default(capsys, command):
    path = record()
    assert cli([*command]) != 1  # checkup's own verdict may be 3 or 4
    assert f"Newest recording: {path}" in capsys.readouterr().err


@every_command
def test_a_given_file(capsys, command):
    path = record()
    assert cli([*command, str(path)]) != 1
    assert "Newest recording" not in capsys.readouterr().err


@every_command
@pytest.mark.parametrize("name", ["missing.jsonl.gz", "not_a_recording.txt"])
def test_a_file_that_cannot_be_opened(capsys, tmp_path, command, name):
    (tmp_path / "not_a_recording.txt").write_text("hello")
    assert cli([*command, str(tmp_path / name)]) == 1
    doing = "check" if command is CHECKUP else "replay"
    assert f"Can't {doing}:" in capsys.readouterr().err


# ----- how the recording ended -----

def test_clean_ending(capsys):
    record()
    cli(TELEMETRY)
    err = capsys.readouterr().err
    assert "Recording ended cleanly" in err and "0 dropped while recording" in err
    assert "Hz when recorded" in err and "no average rates" not in err


def test_footer_from_before_average_rates(capsys):
    change_footer(record(), lambda footer: {k: v for k, v in footer.items() if k != "avg_hz"})
    cli(TELEMETRY)
    err = capsys.readouterr().err
    assert "Recording ended cleanly" in err and "no average rates" in err


def test_no_footer(capsys):
    change_footer(record(), lambda footer: None)
    cli(TELEMETRY)
    err = capsys.readouterr().err
    assert "didn't close cleanly." in err and "cut off" not in err


def test_cut_off_file(capsys):
    path = record()
    path.write_bytes(path.read_bytes()[:-200])
    cli(TELEMETRY)
    assert "the file is cut off" in capsys.readouterr().err
