"""One discovery run: the probes picked, side by side, into one Scan.

    scan = run_scan(ScanSettings("eth10", 0, 10, RELAY_URL), ["dds", "cameras"])
    scan.dds                    # the DDS Snapshot
    scan.results["cameras"]     # a CameraScan
    scan.errors                 # {probe name: why it couldn't run}

First each probe's `prepare` (if any) runs on the main thread, one after another: the imports and
the DDS start that two threads can't do at the same time. Then each probe runs in its own thread, so
the getters, the microphones' 2 s listen and the relay's answer fit inside the DDS probe's 10 s.
A probe that raises (in prepare or run) is noted in `errors`; the others go on (like LiveSource's poller plans).
"""

import socket
import threading
from datetime import datetime

from h2_bridge.discovery.models import Scan
from h2_bridge.discovery.probes import PROBES


def run_scan(settings, names=None, probes=PROBES):
    """Run the probes named (default: all, in PROBES' order) with `settings`; returns a Scan."""
    names = list(probes) if names is None else [n for n in probes if n in names]
    scan = Scan(
        taken_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        host=socket.gethostname(),
        interface=settings.interface,
        domain_id=settings.domain_id,
        duration_s=settings.duration_s,
    )

    def _failed(name, e):  # any failure of one probe: note it, the others go on
        scan.errors[name] = f"{type(e).__name__}: {e}"

    ready = []
    for name in names:  # main thread, one at a time
        try:
            if probes[name].prepare:
                probes[name].prepare(settings)
            ready.append(name)
        except Exception as e:
            _failed(name, e)

    def _one(name):
        try:
            scan.results[name] = probes[name].run(settings)
        except Exception as e:
            _failed(name, e)

    threads = [threading.Thread(target=_one, args=(n,), name=f"probe-{n}", daemon=True) for n in ready]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    scan.results = {n: scan.results[n] for n in names if n in scan.results}  # PROBES' order, not finishing order
    return scan
