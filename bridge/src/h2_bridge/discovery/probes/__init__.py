"""Probes: one per kind of input, each a read-only look (models.Probe: name, run, load).

    dds          who is on the DDS network: topics, services, actions (probes/dds.py)
    cameras      the camera relay's cameras + the Thor's video devices (probes/cameras.py)
    microphones  the microphone stream, counted for a moment (probes/microphones.py)
    getters      each allowlisted query-only getter, asked once (probes/getters.py)

A new kind of input = a module with its result dataclass at the top and run/load, + one line here.
"""

from h2_bridge.discovery.probes import cameras, dds, getters, microphones

PROBES = {p.name: p for p in (dds.PROBE, getters.PROBE, cameras.PROBE, microphones.PROBE)}
