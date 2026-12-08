// Fields whose meaning or unit isn't confirmed (docs/robot_findings.md), each with a guess and a way to
// check it. The guesses are guesses: nothing reads them but the "?" tags' hover text and the Unknowns
// section, and checkup judges none of these fields.

export type UnknownField = { step: number; field: string; guess: string; confirm: string }

// The checks, easiest first. Fields in one step are settled by the same test, so they are done together.
// Steps 1 to 3 follow each other in one sitting and fit in one recording (`h2-doctor watch --record`):
// start recording with the robot cold, let it warm up, walk through the modes, then plug in the charger.
export const STEPS: { step: number; title: string; how: string }[] = [
  { step: 1, title: 'Cold start', how: 'Start a recording, then switch the robot on after it has sat off for an hour or more: a reading that is a temperature starts near room temperature and climbs.' },
  { step: 2, title: 'Switch modes', how: 'Same recording, once warm: go zero torque, damp, ready, and note what changes at each switch.' },
  { step: 3, title: 'Plug in the charger', how: 'Same recording, last: plug the charger in for a minute, then unplug it.' },
  { step: 4, title: 'Needs a tool', how: 'A multimeter or a known weight. Each is its own small test.' },
  { step: 5, title: 'Needs someone else', how: 'Nothing on this robot settles it.' },
]

// Settled on the robot (2026-12-07), so no longer tagged "?". The three that never carry a value are
// hidden from their cards while they read 0 and come back by themselves if one ever doesn't.
export const SETTLED: { field: string; result: string }[] = [
  { field: 'battery temperatures', result: '°C' },
  { field: 'main board temperatures', result: '°C' },
  { field: 'motor temperatures', result: 'Taken as °C (decided, not measured against a thermometer)' },
  { field: 'main board fans', result: 'Never filled in: all six read 0 while the fans can be heard running. Hidden while 0.' },
  { field: 'main board value', result: 'Never filled in: always 0. Hidden while 0.' },
  { field: 'hand IMU angles', result: 'Never filled in: always 0. Hidden while 0.' },
]

export const UNKNOWNS = {
  batteryCurrent: {
    step: 3,
    field: 'battery current',
    guess: 'mA, negative while discharging (about 70 V x 3 A = 215 W standing, which is plausible)',
    confirm: 'The sign should flip to positive while charging.',
  },
  batteryTempParts: {
    step: 3,
    field: 'battery temperatures: which is which',
    guess: 'The first runs a few degrees warmer than the rest: perhaps the pack\'s own electronics, with the others on the cells',
    confirm: 'While charging, the electronics sensor should warm first and the cell sensors follow slowly and together.',
  },
  batteryState: {
    step: 3,
    field: 'battery state',
    guess: 'The first number is a set of status flags (577 = 0x241: three bits on); the last is the cell count (18).',
    confirm: 'See which bits turn on or off when the charger goes in and out.',
  },
  boardState: {
    step: 2,
    field: 'main board state',
    guess: 'Status flags (32 = 0x20: one bit on)',
    confirm: 'See whether the number changes at a mode switch (try development mode too).',
  },
  motorMode: {
    step: 2,
    field: 'motor mode',
    guess: 'Body 10 (0x0A) = closed-loop servo mode, as on older Unitree motors; hand 1 = enabled; thumb 0 = position-only joint',
    confirm: 'A change between zero torque and Ready settles it.',
  },
  tau: {
    step: 4,
    field: 'torque (tau)',
    guess: 'N·m, estimated from motor current (the docs give no unit)',
    confirm: 'Hold a known weight at a known distance from the elbow and compare.',
  },
  boardTempParts: {
    step: 1,
    field: 'main board temperatures: which is which',
    guess: 'The fourth (near room temperature) is an air sensor; the first three are chips, which chips unknown',
    confirm: 'The air one should climb last and least. Under load, see which chip climbs first; a hand near the board or a fan on it should move the air one most.',
  },
  imuTemp: {
    step: 1,
    field: 'body IMU temperature',
    guess: '°C of a heated IMU chip (78-81). The other reading: °F, since 79 °F is 26 °C, room temperature.',
    confirm: 'If it climbs from about 20 to about 80 it is °C; if it stays near 79 it is °F.',
  },
  handImuTemp: {
    step: 1,
    field: 'hand IMU temperature',
    guess: 'Hundredths of a °C: 6498 = 64.98 °C, close to the finger motors next to it',
    confirm: 'It should begin near 2000-2500 and climb.',
  },
  handPower: {
    step: 4,
    field: 'hand power / system voltage',
    guess: 'In tens of volts: 2.39 = 23.9 V, a 24 V supply',
    confirm: 'Measure the hand\'s supply with a multimeter.',
  },
  pads: {
    step: 4,
    field: 'hand pressure pads',
    guess: 'Raw sensor counts, no unit; which pad is where on the hand isn\'t known either',
    confirm: 'Press one pad at a time with a known weight and note which column moves and by how much.',
  },
  modeMachine: {
    step: 5,
    field: 'mode_machine',
    guess: 'The robot model or variant number (the docs say "H2 model")',
    confirm: 'Compare with another H2, or ask Unitree.',
  },
} satisfies Record<string, UnknownField>

export type UnknownKey = keyof typeof UNKNOWNS

/** Hover text for a "?" tag. */
export function guessTitle(key: UnknownKey): string {
  return `Not confirmed. Guess: ${UNKNOWNS[key].guess}`
}
