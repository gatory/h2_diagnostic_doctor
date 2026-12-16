"""Power: the battery (BmsState_) and the main board (MainBoardState_), trimmed to the real sensors (robot/sensors.py)."""

from dataclasses import dataclass

from h2_bridge.robot import sensors


@dataclass(frozen=True)
class Battery:
    soc: int  # %
    soh: int  # %
    volts: float  # V
    current: int  # probably mA, negative = discharging (unconfirmed)
    cells: tuple  # mV, the real cells only (robot/sensors.py)
    temperatures: tuple  # unused trailing slots removed; unit unconfirmed
    cycle: int
    state: tuple  # raw bmsstate, meaning unknown
    version: str

    @property
    def cell_min(self):
        return min(self.cells)

    @property
    def cell_max(self):
        return max(self.cells)

    @property
    def cell_spread(self):
        """mV between the highest and lowest cell."""
        return self.cell_max - self.cell_min


@dataclass(frozen=True)
class Board:
    temperatures: tuple  # the real ones (robot/sensors.py); which parts they are: unknown
    fans: tuple  # raw, meaning unknown
    state: tuple  # raw, meaning unknown
    value: tuple  # raw, meaning unknown


def read_battery(bms):
    """A BmsState_ dict -> Battery, cells trimmed to the real ones (robot/sensors.py)."""
    cells = tuple(bms["cell_vol"][: sensors.NUM_BMS_CELLS])
    min(cells)  # an empty cell list is a bad shape: raise here, not in a consumer
    return Battery(
        soc=bms["soc"],
        soh=bms["soh"],
        volts=bms["bmsvoltage"][0] / 1000,  # mV -> V; equals the sum of the cells
        current=bms["current"],
        cells=cells,
        temperatures=_trim_zeros(bms["temperature"]),
        cycle=bms["cycle"],
        state=tuple(bms["bmsstate"]),
        version=f"{bms['version_high']}.{bms['version_low']}",
    )


def read_board(board):
    """A MainBoardState_ dict -> Board, temperatures trimmed to the real ones (robot/sensors.py)."""
    return Board(tuple(board["temperature"][: sensors.NUM_MAINBOARD_TEMPS]), tuple(board["fan_state"]),
                 tuple(board["state"]), tuple(board["value"]))


def _trim_zeros(values):
    """`values` without its trailing zeros (unused slots), as a tuple."""
    end = len(values)
    while end and values[end - 1] == 0:
        end -= 1
    return tuple(values[:end])
