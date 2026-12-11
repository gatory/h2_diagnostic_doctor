"""Save and load Scans as JSON files in the outputs folder.

    save_scan(scan, name)  -> outputs/discovery/<date>/<name>_<time>_<interface>.json
    load_scan(path)        -> Scan

The file: the run info, then one section per probe that ran, then why any couldn't:

    {"format": 2, "taken_at": ..., "host": ..., "interface": ..., "domain_id": ..., "duration_s": ...,
     "results": {"dds": {...Snapshot...}, "cameras": {...}, "microphones": {...}},
     "errors": {"microphones": "OSError: eth10 has no IPv4 address"}}

Files saved before probes (2026-12-11) are a bare DDS Snapshot: they load as a Scan with only "dds".
Where files go is decided by h2_bridge.utils.output_paths; this module only turns a Scan into JSON and back.
"""

from dataclasses import asdict
from datetime import datetime

from h2_bridge.discovery.models import Scan
from h2_bridge.discovery.probes import PROBES

FORMAT = 2  # 1 (no "format" key): a bare DDS Snapshot
RUN_INFO = ("taken_at", "host", "interface", "domain_id", "duration_s")


def scan_to_dict(scan):
    return {"format": FORMAT, **{k: getattr(scan, k) for k in RUN_INFO},
            "results": {name: asdict(result) for name, result in scan.results.items()},
            "errors": dict(scan.errors)}


def scan_from_dict(data, probes=PROBES):
    """A Scan from its saved dict (either format). A section no probe knows is skipped.
    Raises ValueError on a wrong shape."""
    if "format" not in data:  # format 1: a bare DDS Snapshot
        snapshot = probes["dds"].load(data)
        return Scan(snapshot.taken_at, snapshot.host, snapshot.interface, snapshot.domain_id, snapshot.duration_s,
                    results={"dds": snapshot})
    try:
        results = {name: probes[name].load(section) for name, section in data["results"].items() if name in probes}
        return Scan(**{k: data[k] for k in RUN_INFO}, results=results, errors=dict(data.get("errors", {})))
    except (KeyError, TypeError) as e:
        raise ValueError(f"not a discovery scan: {e}") from None


def save_scan(scan, name="scan"):
    """Write a Scan as JSON to the outputs folder and return the path. The folder is fixed;
    `name` only sets the start of the file name; the time is when the run started."""
    import json

    from h2_bridge.utils.output_paths import output_path

    path = output_path("discovery", name, scan.interface, when=datetime.fromisoformat(scan.taken_at))
    with open(path, "w") as f:
        json.dump(scan_to_dict(scan), f, indent=2)
    return path


def load_scan(path):
    """Read a Scan back from a file written by save_scan() (or an older save_snapshot()).
    Raises ValueError if the file isn't one."""
    import json

    with open(path) as f:
        data = json.load(f)
    try:
        return scan_from_dict(data)
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from None
