// "Follow robot": the layout follows what the robot is doing. Only one rule for now, kept on purpose
// so the screen never moves away while someone is reading it: when the robot starts walking, show
// Drive; when it stops, go back to where it was.
//
//   const follow = useFollowRobot()               // on/off, remembered in this browser
//   followStep(previousGear, gear)                // 'start walking' | 'stop walking' | null

import { useState } from 'react'

const KEY = 'h2-doctor.followRobot'
const WALKING = new Set(['walk1', 'walk2']) // robot/fsm.py's gears W1 and W2 (snapshot.fsm.gear)

export type FollowEvent = 'start walking' | 'stop walking'

/** What a gear change means for the layout. A gear is null when unknown (no answer, development mode,
 *  the poller stale, a state outside the five gears): unknown never moves the layout. */
export function followStep(previous: string | null, gear: string | null): FollowEvent | null {
  if (gear === null || gear === previous) return null
  const walking = WALKING.has(gear)
  const wasWalking = previous !== null && WALKING.has(previous)
  if (walking && !wasWalking) return 'start walking'
  if (!walking && wasWalking) return 'stop walking'
  return null
}

export function useFollowRobot(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => {
    try {
      return localStorage.getItem(KEY) !== 'off'
    } catch {
      return true
    }
  })
  const set = (next: boolean) => {
    setOn(next)
    try {
      localStorage.setItem(KEY, next ? 'on' : 'off')
    } catch {
      // not remembered; fine
    }
  }
  return [on, set]
}
