"""Rich tables for the `h2-doctor discovery ...` commands.

Presentation only: each function takes discovery data (a Snapshot, or its
interfaces from discovery/interfaces.py) and returns a
rich Table; printing is up to the caller (cli/discovery_commands.py). One table
per kind of row:

    catalog_table(catalog)                    one row per input, by sense (robot/inputs.py): seen?, state, how to reach it
    topics_table(found)                       one row per topic
    services_table(found, getters)            one row per service, standard and Unitree RPC (+ its getters, summed up)
    actions_table(found)                      one row per action
    cameras_table(cams)                       one row per camera (relay) or video device (Thor)
    microphones_table(mics)                   one row per microphone stream
    getters_table(getters)                    one row per query-only getter, under its service: answered, time, answer
    modes_table(getters)                      one row per mode (FSM state) the robot lists; motion clips counted
    participants_table(snapshot)              one row per participant
    endpoints_table(name, info, snapshot)     one row per writer/reader of one topic
    saved_table(files)                        one row per saved scan file

participants_table and endpoints_table share the owner columns
(Participants, Process, PID, Host, IP) via the _owner_* helpers below.
"""


def catalog_table(catalog):
    """One row per input in the catalog (discovery/catalog.py), under its group: seen, state, how to reach it."""
    from rich.markup import escape
    from rich.table import Table

    table = Table(title="The robot's inputs, by sense", header_style="bold cyan")
    table.add_column("Input")
    table.add_column("Kind", style="dim")
    table.add_column("What")
    table.add_column("Seen")
    table.add_column("State")
    table.add_column("How to reach it", style="dim", overflow="fold")

    entries = [e for g in catalog.groups for e in g.entries]
    for group in catalog.groups:
        table.add_section()
        table.add_row(f"[bold magenta]{escape(group.name)}[/]", "", f"[dim]{escape(group.doc)}[/]", "", "", "")
        for e in group.entries:
            seen = {True: "yes", False: "[dim]no[/]", None: "[dim]-[/]"}[e.seen]
            state = escape(e.status) if e.seen else f"[dim]{escape(e.status)}[/]"
            table.add_row(f"  {escape(e.name)}", e.kind, escape(e.what), seen, state, escape(e.reach))

    seen = sum(e.seen is True for e in entries)
    parts = [f"{seen} of {len(entries)} seen"]
    if "dds" in catalog.looked_at:
        parts.append(f"not catalogued: {len(catalog.uncatalogued_topics)} topics, "
                     f"{len(catalog.uncatalogued_services)} services (see --topics, --services)")
    missing = [p for p in ("dds", "getters", "cameras", "microphones") if p not in catalog.looked_at]
    if missing:
        parts.append(f"not in this scan: {', '.join(missing)}")
    table.caption = "; ".join(parts) + "; the list is robot/inputs.py"
    return table


def topics_table(found):
    """One row per topic, from list_interfaces(): short name, type, writer and reader counts.

    Service and action topics are left out (see services_table / actions_table);
    DDS topics with no short name are named in the caption.
    """
    from rich.table import Table

    table = Table(title="Topics", header_style="bold cyan")
    table.add_column("Topic", style="bold")
    table.add_column("Type", style="magenta")
    table.add_column("Writers", justify="right", style="green")
    table.add_column("Readers", justify="right", style="yellow")

    for topic in found.topics:
        table.add_row(
            topic.name,
            "\n".join(topic.types),  # usually one; several (writers disagree) show one per line
            str(len(topic.writers)),
            str(len(topic.readers)),
        )

    caption = f"{len(found.topics)} topic(s)"
    if found.other:
        caption += f"; DDS topics with no short name: {', '.join(found.other)}"
    table.caption = caption
    return table


def _getters_summary(answers):
    """A service's getters in a few words: "8 of 8 answer", or "0 of 7: service not running (3102)"."""
    ok = sum(a.code == 0 for a in answers)
    text = f"{ok} of {len(answers)} answer"
    failed = {(a.code, a.error) for a in answers if a.code != 0}
    if len(failed) == 1:  # all failed the same way: say how
        code, error = failed.pop()
        text += f": {error} ({code})"
    return text if ok == len(answers) else f"[dim]{text}[/]"


def services_table(found, getters=None):
    """One row per service, standard and Unitree RPC, from list_interfaces().

    Servers: programs that read its requests (0: nobody answers it now). Clients: programs that send them.
    Getters (with a GetterScan): how many of the allowlisted getters of that service answered; the
    details are getters_table. A service is a program that answers requests; a getter is one read-only
    call inside it (a service also has commands, which aren't asked).
    """
    from rich.table import Table

    from h2_bridge.discovery.interfaces import STANDARD

    table = Table(title="Services", header_style="bold cyan")
    table.add_column("Service", style="bold")
    table.add_column("Kind")
    table.add_column("Type", style="magenta")
    table.add_column("Servers", justify="right", style="green")
    table.add_column("Clients", justify="right", style="yellow")
    by_service = {}
    for answer in getters.answers if getters else ():
        by_service.setdefault(answer.service, []).append(answer)
    if getters:
        table.add_column("Getters (asked once)")

    for service in found.services:
        row = [
            service.name,
            "Standard" if service.kind == STANDARD else "Unitree RPC",
            service.type or "[dim]api_id in the request[/]",
            str(service.servers) if service.servers else "[dim]0[/]",
            str(service.clients),
        ]
        if getters:
            answers = by_service.get(service.name)
            row.append(_getters_summary(answers) if answers else "")
        table.add_row(*row)

    standard = sum(s.kind == STANDARD for s in found.services)
    table.caption = f"{len(found.services)} service(s): {standard} standard, {len(found.services) - standard} Unitree RPC"
    return table


def actions_table(found):
    """One row per action, from list_interfaces()."""
    from rich.table import Table

    table = Table(title="Actions", header_style="bold cyan")
    table.add_column("Action", style="bold")
    table.add_column("Type", style="magenta")
    table.add_column("Servers", justify="right", style="green")
    table.add_column("Clients", justify="right", style="yellow")

    for action in found.actions:
        table.add_row(action.name, action.type or "[dim]?[/]",
                      str(action.servers) if action.servers else "[dim]0[/]", str(action.clients))

    table.caption = f"{len(found.actions)} action(s)"
    return table


# Owner columns: who an entry belongs to, in the same order and style in every table:
# Participants (ID) -> Process -> PID -> Host -> IP
def _add_owner_columns(table):
    """Add the shared owner columns to a rich Table."""
    table.add_column("Participants", style="bold")
    table.add_column("Process")
    table.add_column("PID", justify="right", style="dim")
    table.add_column("Host", style="magenta")
    table.add_column("IP")


def _owner_cells(participant, participant_key):
    """Cell values for the owner columns. `participant` may be None if it wasn't seen."""
    from h2_bridge.discovery.interfaces import get_participant_ips

    if participant is None:
        return [participant_key[:13], "?", "?", "?", "?"]
    props = participant.properties
    return [
        participant.key[:13],  # short form of the key; enough to tell participants apart
        props.get("__ProcessName", "?"),
        props.get("__Pid", "?"),
        props.get("__Hostname", "?"),
        ", ".join(get_participant_ips(participant)) or "?",
    ]


def _owner_sort_key(participant):
    """Sort by host, then process, then PID, so a program's participants sit together."""
    if participant is None:
        return ("~", "", 0)  # unknown owners last
    props = participant.properties
    pid = props.get("__Pid", "")
    return (
        props.get("__Hostname", ""),
        props.get("__ProcessName", ""),
        int(pid) if pid.isdigit() else 0,  # numeric, so 999 sorts before 1000
    )


def participants_table(snapshot):
    """Build a rich Table with one row per participant (one DDS connection).

    Columns go from the participant itself to where it lives:
    Participant ID -> the program (Process, PID) that opened it -> the computer (Host, IP).
    """
    from rich.table import Table

    from h2_bridge.discovery.interfaces import group_endpoints_by_participant

    owned = group_endpoints_by_participant(snapshot)

    table = Table(title="Participants", header_style="bold cyan")
    _add_owner_columns(table)
    table.add_column("Writers", justify="right", style="green")
    table.add_column("Readers", justify="right", style="yellow")

    for p in sorted(snapshot.participants, key=_owner_sort_key):
        mine = owned.get(p.key, [])
        table.add_row(
            *_owner_cells(p, p.key),
            str(sum(e.kind == "writer" for e in mine)),
            str(sum(e.kind == "reader" for e in mine)),
        )

    table.caption = f"{len(snapshot.participants)} participant(s)"
    return table


def endpoints_table(name, info, snapshot):
    """Build a rich Table of every endpoint on one topic (info = one group_by_topic() entry).

    Writers first, then readers; each group sorted like the participants table.
    """
    from rich.table import Table

    participants = {p.key: p for p in snapshot.participants}

    table = Table(title=f"{name}  ({', '.join(sorted(info['types']))})", header_style="bold cyan")
    table.add_column("Kind")
    _add_owner_columns(table)
    table.add_column("Reliability")
    table.add_column("Durability")
    table.add_column("Type info", justify="center")

    for group in (info["writers"], info["readers"]):
        for e in sorted(group, key=lambda e: _owner_sort_key(participants.get(e.participant_key))):
            table.add_row(
                "[green]writer[/]" if e.kind == "writer" else "[yellow]reader[/]",
                *_owner_cells(participants.get(e.participant_key), e.participant_key),
                e.qos.get("Reliability", {}).get("kind", "?"),
                e.qos.get("Durability", {}).get("kind", "?"),
                "✓" if e.has_type_info else "✗",
            )

    table.caption = f"{len(info['writers'])} writer(s), {len(info['readers'])} reader(s)"
    return table


def _number(value, fmt="{}"):
    return fmt.format(value) if value is not None else "[dim]-[/]"


def cameras_table(cams):
    """One row per camera the relay knows, then one per video device on the Thor (a CameraScan).
    The status is the relay's own measurement (ok / failed / never checked), not a verdict of ours."""
    from rich.table import Table

    table = Table(title="Cameras", header_style="bold cyan")
    table.add_column("Name", style="bold")
    table.add_column("What")
    table.add_column("Seen by", style="magenta")
    table.add_column("Device", style="dim")
    table.add_column("Size", justify="right")
    table.add_column("FPS", justify="right")
    table.add_column("Measured")
    table.add_column("Note", style="dim")

    for c in cams.cameras:
        measured = "" if c.source == "devices" else "[dim]never[/]" if c.ok is None else "ok" if c.ok else "failed"
        size = f"{c.width}x{c.height}" if c.width and c.height else "[dim]-[/]"
        what = c.label if not c.driver_name else f"{c.label} [dim]({c.driver_name})[/]"
        table.add_row(c.name, what, "relay" if c.source == "relay" else "Thor devices", c.device or "",
                      size, _number(c.fps), measured, c.note)

    relay = f"relay {'answered' if cams.relay_answered else 'not asked' if not cams.relay_url else 'no answer'}"
    notes = [relay] + [n for n in (cams.relay_note, f"device list: {cams.devices_note}" if cams.devices_note else "") if n]
    table.caption = f"{len(cams.cameras)} camera(s); " + "; ".join(notes)
    return table


def microphones_table(mics):
    """One row per microphone stream heard (a MicScan): packets counted, no audio kept."""
    from rich.table import Table

    table = Table(title="Microphones", header_style="bold cyan")
    table.add_column("Name", style="bold")
    table.add_column("Address", style="magenta")
    table.add_column("Packets", justify="right")
    table.add_column("Packet bytes", justify="right")
    table.add_column("Packets/s", justify="right")
    table.add_column("Sample rate", justify="right")
    table.add_column("Note", style="dim")

    for m in mics.streams:
        rate = f"{m.sample_rate / 1000:.1f} kHz" if m.sample_rate else None
        table.add_row(m.name, m.address, f"{m.packets} in {m.listened_s:g}s", _number(m.packet_bytes),
                      _number(m.packets_per_s), _number(rate), m.note)
    table.caption = f"listened on {mics.interface} ({mics.local_ip}); counted only, no audio kept"
    return table


def getters_table(getters):
    """One row per allowlisted getter, asked once (a GetterScan): answered or why not, how fast, the answer."""
    from rich.table import Table

    table = Table(title="Getters (query-only), by service", header_style="bold cyan")
    table.add_column("Service / getter")
    table.add_column("SDK call")
    table.add_column("Answered")
    table.add_column("Time", justify="right")
    table.add_column("Answer")
    table.add_column("Tells", style="dim")

    by_service = {}
    for g in getters.answers:
        by_service.setdefault(g.service, []).append(g)
    for service, answers in by_service.items():
        table.add_row(f"[bold magenta]{service}[/]", "", _getters_summary(answers), "", "", "")
        for g in answers:
            answered = "yes" if g.code == 0 else f"[dim]no: {g.error} ({g.code})[/]"
            table.add_row(f"  {g.name}", g.method, answered, f"{g.seconds * 1000:.0f} ms", g.summary, g.about)

    ok = sum(g.code == 0 for g in getters.answers)
    table.caption = (f"{ok} of {len(getters.answers)} answered; each asked once, at most {getters.timeout_s:g}s; "
                     "the allowlist is robot_queries.QUERIES")
    return table


def modes_table(getters):
    """One row per FSM state the robot lists (GetAvailableFsmIds, asked by the getters probe): its id, the
    robot's name for it, which of the five gears it is, and the one the robot is in now (GetFsmId).
    Motion clips (ids MOTION_CLIP_IDS and up, ~250) are only counted."""
    from rich.markup import escape
    from rich.table import Table

    from h2_bridge.robot.fsm import GEAR_LABELS, MOTION_CLIP_IDS, gear_of

    by_name = {g.name: g for g in getters.answers}
    listed, current = by_name.get("available_fsms"), by_name.get("fsm_id")
    modes = dict(zip(*listed.value)) if listed and listed.code == 0 and listed.value else {}
    now = current.value if current and current.code == 0 else None

    table = Table(title="Modes (FSM states)", header_style="bold cyan")
    table.add_column("FSM id", justify="right")
    table.add_column("Name", style="bold")
    table.add_column("Gear (remote)", style="magenta")
    table.add_column("Now")

    states = sorted(i for i in modes if i < MOTION_CLIP_IDS)
    for fsm_id in states:
        gear = gear_of(fsm_id)
        table.add_row(str(fsm_id), escape(str(modes[fsm_id])), GEAR_LABELS[gear] if gear else "",
                      "[bold green]now[/]" if fsm_id == now else "")

    if not listed or listed.code != 0:
        why = listed.error if listed else "not asked"
        table.caption = f"the robot didn't list its modes: {why}"
    else:
        clips = len(modes) - len(states)
        table.caption = (f"{len(states)} states + {clips} motion clips (ids {MOTION_CLIP_IDS}+, not listed); "
                         f"now: {now if now is not None else 'unknown'}")
    return table


def saved_table(files):
    """Build a rich Table listing saved scans (find_outputs()'s result), newest first."""
    from rich.table import Table

    table = Table(title="Saved Scans", header_style="bold cyan")
    table.add_column("Date")
    table.add_column("Time")
    table.add_column("Name", style="bold")
    table.add_column("Interface", style="magenta")
    table.add_column("File", style="dim")

    for f in files:
        table.add_row(f.date, f"{f.time[:2]}:{f.time[2:4]}:{f.time[4:]}", f.name, f.interface, f.path.name)

    table.caption = f"{len(files)} scan(s) in outputs/discovery/"
    return table
