import { useEffect, useRef, useState } from 'react'
import { useBridgeClient, useBridgeView } from './bridge/useBridge'
import type { Theme } from './robot/backdrop'
import type { Side } from './robot/dexHands'
import type { RobotScene } from './robot/RobotScene'
import { RobotView } from './robot/RobotView'
import { BottomNav } from './ui/BottomNav'
import { CameraDeck } from './ui/cameras/CameraDeck'
import { CameraHealthPanel } from './ui/cameras/CameraHealthPanel'
import { relayUrl, useCameras, type CameraName } from './ui/cameras/cameras'
import { CONTROLLER_TOGGLE, useControllerTaps } from './ui/cameras/controllerTaps'
import { CheckupPanel } from './ui/checkup/CheckupPanel'
import { FeaturesPanel } from './ui/features/FeaturesPanel'
import { FSM_STALE_S } from './ui/home/FSMStateBlock'
import { HomeOverlay } from './ui/home/HomeOverlay'
import { followStep, useFollowRobot } from './ui/layout/follow'
import { layoutOf, panesOf, type LayoutId } from './ui/layout/layouts'
import { Pinned, useSlots } from './ui/layout/Pinned'
import { Workspace } from './ui/layout/Workspace'
import { MimePanel } from './ui/mime/MimePanel'
import { ReplaysPanel } from './ui/replays/ReplaysPanel'
import { SettingsPanel } from './ui/settings/SettingsPanel'
import { useBridgeAddress } from './ui/settings/settings'
import { TelemetryPanel } from './ui/telemetry/TelemetryPanel'

const THEME_KEY = 'h2-doctor.theme'

export default function App() {
  const [tab, setTabState] = useState<LayoutId>('home')
  const mainRef = useRef<HTMLElement>(null)
  const slots = useSlots() // where each pane is: the views below are placed over them
  const layout = layoutOf(tab)
  const shown = panesOf(layout) // the views on screen in this layout
  // The 3D view's pressure view (a hand's palm with its pads lit), turned on from the Telemetry view.
  // A layout without Telemetry turns it off.
  const [pressureHand, setPressureHand] = useState<Side | null>(null)
  const setTab = (next: LayoutId) => {
    if (next === tab) return
    slots.switching() // the views glide to their new panes
    setTabState(next)
    if (!panesOf(layoutOf(next)).has('telemetry')) setPressureHand(null)
  }
  const [theme, setTheme] = useTheme()
  const [fps, setFps] = useState(0)
  const [simulating, setSimulating] = useState(false) // Mime drives the 3D robot's left arm
  const [focused, setFocused] = useState<string | null>(null)
  const sceneRef = useRef<RobotScene | null>(null)
  const address = useBridgeAddress() // ?bridge=, else Robot / This computer from Settings (Robot at first)
  const client = useBridgeClient(address.url)
  const view = useBridgeView(client)
  const findings = view.latest?.checkup.findings ?? NO_FINDINGS
  const cameras = useCameras()

  // Controller taps (L1/R1 eyes, L2/R2 wrists): show that camera big in the Cameras layout; the same
  // tap again goes back to the layout it came from.
  const cameFrom = useRef<LayoutId>('home')
  const onCameraTap = (name: CameraName) => {
    if (tab === 'cameras' && cameras.main === name) return setTab(cameFrom.current)
    if (tab !== 'cameras') cameFrom.current = tab
    cameras.show(name)
    setTab('cameras')
  }
  useControllerTaps(client, CONTROLLER_TOGGLE, onCameraTap)

  // Follow robot (layout/follow.ts): Drive, with the left eye big, while the robot walks; back to
  // where it was when it stops. Live only, and only a known gear moves the layout.
  const [follow, setFollow] = useFollowRobot()
  const fsm = view.latest?.source === 'live' ? view.latest.snapshot.fsm : null
  const gear = fsm && fsm.answered && (fsm.age_s ?? 0) <= FSM_STALE_S ? fsm.gear : null
  const lastGear = useRef<string | null>(null)
  const beforeDrive = useRef<LayoutId>('home')
  useEffect(() => {
    const event = followStep(lastGear.current, gear)
    if (gear !== null) lastGear.current = gear
    if (!follow || !event) return
    if (event === 'start walking' && tab !== 'drive') {
      beforeDrive.current = tab
      cameras.show('head/0')
      setTab('drive')
    } else if (event === 'stop walking' && tab === 'drive') {
      setTab(beforeDrive.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a gear change moves the layout
  }, [gear, follow])

  // Esc, anywhere: back to Home (the camera glides to Home's view), or on Home, the camera flies
  // back to that view from wherever it was orbited, zoomed or focused. Not while typing in a field.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || isTyping(event.target)) return
      if (tab !== 'home') setTab('home')
      else sceneRef.current?.resetView()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tab])

  // Each view is drawn once and placed over its pane (layout/Pinned.tsx), so switching layouts never
  // reloads the robot or empties a panel. A view with no pane in this layout is hidden.
  const pin = { slots, host: mainRef, whenNoPane: 'hide' } as const
  return (
    <div className="grid h-full grid-rows-[1fr_auto]">
      {/* min-h-0: let the content shrink to the row; overflow-hidden: Settings hides past the right edge */}
      {/* bg-bar: never the page's white showing through while panes fade in or the robot's canvas resizes */}
      <main ref={mainRef} className="relative min-h-0 overflow-hidden bg-bar">
        {/* key: each layout gets its own panes and splitters */}
        <Workspace key={layout.id} layout={layout} slots={slots} />
        {/* A layout without panes (Home, Settings): the robot fills the screen; one with panes but no
            robot pane (Cameras): hidden */}
        <Pinned id="robot" {...pin} whenNoPane={layout.root ? 'hide' : 'fill'}>
          <RobotView
            panelOpen={tab === 'settings'}
            pressureHand={pressureHand}
            client={client}
            theme={theme}
            findings={findings}
            dimmed={view.state === 'closed'}
            simulation={simulating ? 'Left arm: copying you (Mime)' : null}
            sceneRef={sceneRef}
            onFps={setFps}
            onFocus={setFocused}
          />
        </Pinned>
        {tab === 'home' && (
          <HomeOverlay
            view={view}
            fps={fps}
            theme={theme}
            focused={focused}
            onToggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            onFocus={(subject) => sceneRef.current?.focusSubject(subject) ?? false}
          />
        )}
        <Pinned id="telemetry" {...pin}>
          <TelemetryPanel open={shown.has('telemetry')} view={view} pressureHand={pressureHand} onPressureHand={setPressureHand} />
        </Pinned>
        <Pinned id="checkup" {...pin}>
          <CheckupPanel open={shown.has('checkup')} view={view} />
        </Pinned>
        <Pinned id="features" {...pin}>
          <FeaturesPanel open={shown.has('features')} view={view} client={client} />
        </Pinned>
        <Pinned id="mime" {...pin}>
          <MimePanel open={shown.has('mime')} view={view} sceneRef={sceneRef} onSimulating={setSimulating} />
        </Pinned>
        <Pinned id="replays" {...pin}>
          <ReplaysPanel open={shown.has('replays')} view={view} />
        </Pinned>
        <Pinned id="cameraHealth" {...pin}>
          <CameraHealthPanel open={shown.has('cameraHealth')} view={view} />
        </Pinned>
        {/* The relay runs on the same computer as the bridge */}
        <Pinned id="cameras" {...pin}>
          <CameraDeck open={shown.has('cameras')} cameras={cameras} relay={relayUrl(address.url)} />
        </Pinned>
        <SettingsPanel open={tab === 'settings'} view={view} address={address} theme={theme} onTheme={setTheme} />
      </main>
      <BottomNav view={view} tab={tab} onTab={setTab} follow={follow} onFollow={setFollow} simulating={simulating} />
    </div>
  )
}

const NO_FINDINGS: never[] = [] // one array, so "no findings" doesn't re-tag the robot every render

/** Dark or light, remembered in this browser; sets data-theme on <html> for the CSS. */
function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      return localStorage.getItem(THEME_KEY) === 'light' ? 'light' : 'dark'
    } catch {
      return 'dark' // storage blocked: still works, just not remembered
    }
  })
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem(THEME_KEY, theme)
    } catch {
      // not remembered; fine
    }
  }, [theme])
  return [theme, setTheme]
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}
