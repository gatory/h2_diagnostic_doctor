import { useEffect, useRef, useState } from 'react'
import { useBridgeClient, useBridgeView } from './bridge/useBridge'
import type { Theme } from './robot/backdrop'
import type { Side } from './robot/dexHands'
import type { RobotScene } from './robot/RobotScene'
import { RobotView } from './robot/RobotView'
import { BottomNav, type Tab } from './ui/BottomNav'
import { CameraWindow } from './ui/cameras/CameraWindow'
import { relayUrl, useCameraWindow } from './ui/cameras/cameras'
import { CONTROLLER_TOGGLE, useControllerTaps } from './ui/cameras/controllerTaps'
import { CheckupPanel } from './ui/checkup/CheckupPanel'
import { FeaturesPanel } from './ui/features/FeaturesPanel'
import { HomeOverlay } from './ui/home/HomeOverlay'
import { ReplaysPanel } from './ui/replays/ReplaysPanel'
import { useCommandKey } from './ui/settings/commandKey'
import { SettingsPanel } from './ui/settings/SettingsPanel'
import { useBridgeAddress } from './ui/settings/settings'
import { TelemetryPanel } from './ui/telemetry/TelemetryPanel'

const THEME_KEY = 'h2-doctor.theme'

export default function App() {
  const [tab, setTabState] = useState<Tab>('home')
  // The 3D view's pressure view (a hand's palm with its pads lit), turned on from the Telemetry tab.
  // Leaving that tab turns it off.
  const [pressureHand, setPressureHand] = useState<Side | null>(null)
  const setTab = (next: Tab) => {
    setTabState(next)
    if (next !== 'telemetry') setPressureHand(null)
  }
  const [theme, setTheme] = useTheme()
  const [fps, setFps] = useState(0)
  const [focused, setFocused] = useState<string | null>(null)
  const sceneRef = useRef<RobotScene | null>(null)
  const address = useBridgeAddress() // ?bridge=, else Robot / This computer from Settings (Robot at first)
  const client = useBridgeClient(address.url)
  const commandKey = useCommandKey() // the bridge's H2_COMMAND_KEY, typed in Settings; sent by Features
  const view = useBridgeView(client)
  const findings = view.latest?.checkup.findings ?? NO_FINDINGS
  const cameras = useCameraWindow() // the floating camera window, over every tab
  useControllerTaps(client, CONTROLLER_TOGGLE, cameras.toggle) // L1/R1 eyes, L2/R2 wrists (off for now)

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

  return (
    <div className="grid h-full grid-rows-[1fr_auto]">
      {/* min-h-0: let the 3D view shrink to the row; overflow-hidden: closed panels hide past the right edge */}
      <main className="relative min-h-0 overflow-hidden">
        <RobotView
          panelOpen={tab !== 'home'}
          pressureHand={pressureHand}
          client={client}
          theme={theme}
          findings={findings}
          dimmed={view.state === 'closed'}
          sceneRef={sceneRef}
          onFps={setFps}
          onFocus={setFocused}
        />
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
        {/* One panel per tab, each in its own folder (ui/<tab>/), all with the same props (PanelProps) */}
        <TelemetryPanel open={tab === 'telemetry'} view={view} pressureHand={pressureHand} onPressureHand={setPressureHand} />
        <ReplaysPanel open={tab === 'replays'} view={view} />
        <CheckupPanel open={tab === 'checkup'} view={view} />
        <FeaturesPanel open={tab === 'features'} view={view} client={client} commandKey={commandKey.key} />
        <SettingsPanel
          open={tab === 'settings'}
          view={view}
          address={address}
          commandKey={commandKey}
          theme={theme}
          onTheme={setTheme}
        />
        {/* After the panels, so it floats over them; the relay runs on the same computer as the bridge */}
        <CameraWindow cameras={cameras} relay={relayUrl(address.url)} />
      </main>
      <BottomNav view={view} tab={tab} onTab={setTab} camerasOpen={cameras.open} onCameras={cameras.toggleWindow} />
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
