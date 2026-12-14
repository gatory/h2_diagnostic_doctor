// The layout presets: which views (panes) each bottom-bar button shows, and how the screen is split
// between them. Plain data; Workspace.tsx draws it, App.tsx puts each view in its pane.
//
// Each layout answers one question someone looking at the robot has:
//   Home      is it OK?                                      the robot full screen, with its overlays
//   Diagnose  something's wrong: what, and where?            Checkup next to the robot (its tags show
//                                                            where), the numbers underneath, full width
//   Drive     it's walking: what's ahead, is it still OK?    the head camera big, robot and Checkup aside
//   Cameras   are the cameras working?                       the pictures and their health
//   Features  talk to it, set its light                      the controls next to what it sees
//   Mime      does it copy my arm right?                     the webcam beside the robot, its left arm copying yours
//   Replays   what happened then?                            the robot and the numbers
//   Settings  slides in over the robot
//
// A layout's `root` is a tree: a pane id is one pane; a split lays out its parts side by side
// ('row') or stacked ('column'), each with its starting share of the space in %. The user can drag
// the gaps; the sizes are remembered per layout in this browser (Workspace.tsx).
// `root: null` means no panes: the robot fills the screen.

import {
  ChartLine, ClockCounterClockwise, GearSix, Heartbeat, House, PersonArmsSpread, PersonSimple, SlidersHorizontal, SteeringWheel,
  Stethoscope, VideoCamera, type Icon,
} from '@phosphor-icons/react'

export const PANES = {
  robot: { title: 'Robot', Icon: PersonSimple },
  checkup: { title: 'Checkup', Icon: Stethoscope },
  telemetry: { title: 'Telemetry', Icon: ChartLine },
  cameras: { title: 'Cameras', Icon: VideoCamera },
  cameraHealth: { title: 'Camera health', Icon: Heartbeat },
  features: { title: 'Features', Icon: SlidersHorizontal },
  replays: { title: 'Replays', Icon: ClockCounterClockwise },
  mime: { title: 'Mime', Icon: PersonArmsSpread },
} as const satisfies Record<string, { title: string; Icon: Icon }>
export type PaneId = keyof typeof PANES

export type Split = { split: 'row' | 'column'; parts: { size: number; node: LayoutNode }[] }
export type LayoutNode = PaneId | Split

const row = (...parts: [number, LayoutNode][]): Split => ({ split: 'row', parts: parts.map(([size, node]) => ({ size, node })) })
const column = (...parts: [number, LayoutNode][]): Split => ({ split: 'column', parts: parts.map(([size, node]) => ({ size, node })) })

// Each button's tile colour. Green, amber and red are left out on purpose: on this dashboard they
// only ever mean checkup's pass / warn / fail.
export const LAYOUTS = [
  { id: 'home', label: 'Home', Icon: House, colour: 'bg-sky-500', root: null },
  { id: 'diagnose', label: 'Diagnose', Icon: Stethoscope, colour: 'bg-cyan-600', root: column([58, row([40, 'checkup'], [60, 'robot'])], [42, 'telemetry']) },
  { id: 'drive', label: 'Drive', Icon: SteeringWheel, colour: 'bg-slate-500', root: row([70, 'cameras'], [30, column([50, 'robot'], [50, 'checkup'])]) },
  { id: 'cameras', label: 'Cameras', Icon: VideoCamera, colour: 'bg-violet-500', root: row([70, 'cameras'], [30, 'cameraHealth']) },
  { id: 'features', label: 'Features', Icon: SlidersHorizontal, colour: 'bg-blue-600', root: row([45, 'features'], [55, column([60, 'cameras'], [40, 'robot'])]) },
  { id: 'mime', label: 'Mime', Icon: PersonArmsSpread, colour: 'bg-fuchsia-600', root: row([38, 'mime'], [62, 'robot']) },
  { id: 'replays', label: 'Replays', Icon: ClockCounterClockwise, colour: 'bg-pink-500', root: row([50, 'robot'], [50, column([30, 'replays'], [70, 'telemetry'])]) },
  { id: 'settings', label: 'Settings', Icon: GearSix, colour: 'bg-indigo-500', root: null },
] as const satisfies readonly { id: string; label: string; Icon: Icon; colour: string; root: LayoutNode | null }[]

export type LayoutId = (typeof LAYOUTS)[number]['id']
export type Layout = (typeof LAYOUTS)[number]

export function layoutOf(id: LayoutId): Layout {
  return LAYOUTS.find((layout) => layout.id === id)!
}

/** Every pane a layout shows. */
export function panesOf(layout: Layout): Set<PaneId> {
  const found = new Set<PaneId>()
  const walk = (node: LayoutNode) => {
    if (typeof node === 'string') found.add(node)
    else for (const part of node.parts) walk(part.node)
  }
  if (layout.root) walk(layout.root)
  return found
}
