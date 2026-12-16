"""Checkup: judges the robot's health from telemetry's Snapshots.

    Snapshot -> rules/ -> engine.py -> report.py

    models.py   the words used here: Status, Observation, Rule, Finding
    limits.py   the numbers the rules compare with
    rules/      the checks, one file per area; the list is RULES in rules/__init__.py
    engine.py   runs the rules on every Snapshot and keeps track of what's wrong
    report.py   the result of a run: saved as JSON, and the exit code

To add a check: write a function and a Rule in the right rules/ file, put its numbers in limits.py,
add it to RULES, and add a test to tests/test_checkup.py.
"""
