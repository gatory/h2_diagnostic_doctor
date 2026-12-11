"""CommandLog: every command as one JSON line in outputs/commands/<date>/commands_<time>_<iface>.jsonl.

    log = CommandLog("eth10", echo=print_one)   # echo(entry): also show it (the CLI's console line)
    desk = CommandDesk(key, live=True, ..., log=log)

The file is made at the first command (none: no file). An entry never holds the key (desk.py builds it).
"""

import json


class CommandLog:
    """A log(entry) for CommandDesk that appends to the commands file, then calls echo(entry) if given."""

    def __init__(self, interface, echo=None):
        self.interface = interface
        self.echo = echo
        self.path = None  # set at the first command

    def __call__(self, entry):
        from h2_bridge.utils.output_paths import output_path

        if self.path is None:
            self.path = output_path("commands", "commands", self.interface, ext="jsonl")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if self.echo is not None:
            self.echo(entry)
