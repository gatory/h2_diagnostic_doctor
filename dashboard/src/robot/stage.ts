// Which stage the 3D view shows, from the FSM gear (snapshot.fsm.gear). Pure: no three.js, no React.
//
//   gantry: the robot hangs from the gantry's strap (zero_torque, damp at the start of a session)
//   floor:  the robot stands on its feet, no gantry (ready, walk1, walk2)
//
// Rules (decided 2026-12-04):
// - zero_torque always means gantry, and starts a new session: after an emergency stop (damp) the
//   robot is restarted, and it comes back in zero torque on the gantry, then goes damp -> ready.
// - damp means gantry until the robot has been free (ready/walk) in this session (since the page
//   loaded or the last zero_torque); after that damp stays on the floor (damp is also the e-stop).
// - An unknown gear (null: poller stale, 3102 development mode, no answer, a state outside the five
//   gears) keeps the last stage; with no stage yet it means floor.

export type Stage = 'gantry' | 'floor'

export type StageState = {
  stage: Stage | null // null until the first message
  beenFree: boolean // ready/walk seen since the page loaded or the last zero_torque
}

export const START: StageState = { stage: null, beenFree: false }

const FREE_GEARS = new Set(['ready', 'walk1', 'walk2'])

export function nextStage(state: StageState, gear: string | null | undefined): StageState {
  if (gear === 'zero_torque') return { stage: 'gantry', beenFree: false }
  if (gear === 'damp') return { ...state, stage: state.beenFree ? 'floor' : 'gantry' }
  if (gear && FREE_GEARS.has(gear)) return { stage: 'floor', beenFree: true }
  return { ...state, stage: state.stage ?? 'floor' } // unknown: keep the last stage
}
