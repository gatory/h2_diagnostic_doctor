"""`h2-doctor discovery show`: which saved scan it picks and what it prints. No robot needed."""

import pytest

from h2_bridge.cli.root_parser import build_parser
from h2_bridge.discovery.models import Endpoint, Participant, Scan, Snapshot
from h2_bridge.discovery.scan_files import save_scan
from h2_bridge.utils import output_paths

MORNING, AFTERNOON = "2026-12-16T09:00:00", "2026-12-16T15:00:00"


@pytest.fixture(autouse=True)
def outputs(tmp_path, monkeypatch):
    """Every test gets its own empty outputs folder."""
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    monkeypatch.setenv("COLUMNS", "200")  # rich wraps long lines, which would split what we look for


def show(*words):
    """Run `h2-doctor discovery show <words>` and return its exit code."""
    args = build_parser().parse_args(["discovery", "show", *words])
    return args.func(args)


def save(name="scan", taken_at=MORNING, with_dds=True, errors=None):
    """Save a scan: with DDS, one participant that writes rt/lowcmd. Returns the file's path."""
    run = dict(taken_at=taken_at, host="test", interface="lo", domain_id=0, duration_s=1.0)
    snapshot = Snapshot(**run, participants=[Participant("p1")],
                        endpoints=[Endpoint("e1", "p1", "writer", "rt/lowcmd", "LowCmd_")])
    return save_scan(Scan(**run, results={"dds": snapshot} if with_dds else {}, errors=errors or {}), name=name)


# ----- which scan -----

def test_no_saved_scans(capsys):
    assert show() == 1
    assert "No saved scans" in capsys.readouterr().err


def test_newest_scan_by_default(capsys):
    newer = save("late", AFTERNOON)  # saved first, so "the last file written" would be wrong
    older = save("early", MORNING)
    assert show() == 0
    out = capsys.readouterr().out
    assert newer.name in out and older.name not in out


def test_newest_scan_with_a_name(capsys):
    save("walk", MORNING)
    newest_walk = save("walk", "2026-12-16T10:00:00")
    save("other", AFTERNOON)
    assert show("walk") == 0
    assert newest_walk.name in capsys.readouterr().out


def test_one_exact_file(capsys):
    older = save("walk", MORNING)
    save("walk", AFTERNOON)
    assert show(older.stem) == 0
    assert older.name in capsys.readouterr().out


def test_unknown_name_lists_the_saved_ones(capsys):
    save("walk")
    assert show("run") == 1
    err = capsys.readouterr().err
    assert "No scan named 'run'" in err and "walk" in err


def test_list_shows_every_file(capsys):
    save("walk", MORNING)
    save("other", AFTERNOON)
    assert show("--list") == 0
    out = capsys.readouterr().out
    assert "walk" in out and "other" in out


def test_file_that_is_not_a_scan(capsys):
    save().write_text('{"format": 2}')
    assert show() == 1
    assert "not a discovery scan" in capsys.readouterr().err


# ----- the summary line -----

def test_summary_line(capsys):
    save(errors={"cameras": "no relay"})
    assert show() == 0
    out = capsys.readouterr().out
    assert "DDS 1s: 1 participants, 1 endpoints; probes: dds (failed: cameras)" in out


def test_summary_line_without_dds(capsys):
    save(with_dds=False)
    assert show() == 0
    assert "(domain 0): probes: none" in capsys.readouterr().out


# ----- the views -----

def test_lists_are_the_default_view(capsys):
    save()
    assert show("--topics") == 0
    assert "/lowcmd" in capsys.readouterr().out


def test_participants(capsys):
    save()
    assert show("-p") == 0
    assert "1 participant(s)" in capsys.readouterr().out


@pytest.mark.parametrize("topic", ["/lowcmd", "rt/lowcmd"])
def test_endpoints_by_short_or_dds_name(capsys, topic):
    save()
    assert show("-e", topic) == 0
    out = capsys.readouterr().out
    assert "rt/lowcmd" in out and "writer" in out


@pytest.mark.parametrize("typo, meant", [("/lowcmb", "/lowcmd"), ("rt/lowcmb", "rt/lowcmd")])
def test_endpoints_typo_suggests_names_in_the_form_typed(capsys, typo, meant):
    save()
    assert show("-e", typo) == 1
    assert f"Did you mean: {meant}?" in capsys.readouterr().err


def test_endpoints_with_nothing_close(capsys):
    save()
    assert show("-e", "/xyz") == 1
    err = capsys.readouterr().err
    assert "No topic '/xyz'" in err and "Did you mean" not in err


@pytest.mark.parametrize("view", [("-p",), ("-e", "/lowcmd")])
def test_dds_views_need_a_dds_part(capsys, view):
    save(with_dds=False)
    assert show(*view) == 1
    assert "no DDS part" in capsys.readouterr().err
