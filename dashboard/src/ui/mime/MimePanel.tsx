// The Mime view, step 1 (docs/mime.md): this computer's webcam tracks the person in front of it, and
// the 3D robot's left arm copies their arm, tagged "Simulation" (App.tsx) while it does. Nothing is
// sent to the robot or the bridge: it works with the bridge off.
//
// Each new webcam frame: MediaPipe landmarks (poseTracker.ts) -> arm directions in the torso frame ->
// the robot's four arm angles (retarget.ts) -> smoothed -> the 3D arm (RobotScene.setSimulatedArm).
// While no arm has been fitted yet, the 3D arm keeps showing the real robot's.
// The webcam runs only while it's switched on and this pane is on screen.

import { useEffect, useRef, useState, type RefObject } from 'react'
import type { RobotScene } from '../../robot/RobotScene'
import { Panel, type PanelProps } from '../Panel'
import type { PoseResult, PoseTracker } from './poseTracker'
import { Vector3 } from 'three'
import { ArmFilter, armDirections, atLimit, directionSmoothing, fitError, solveArm } from './retarget'

type MimeProps = PanelProps & {
  sceneRef: RefObject<RobotScene | null>
  onSimulating: (on: boolean) => void // the 3D arm is Mime's, not the robot's: App shows the Simulation tag
}

const JOINT_LABELS = ['Shoulder pitch', 'Shoulder roll', 'Shoulder yaw', 'Elbow']
const READOUT_MS = 100 // the numbers redraw at most this often; the 3D arm moves every frame
const MIRROR_KEY = 'h2-doctor.mime.mirror'
const SMOOTHING_KEY = 'h2-doctor.mime.smoothing'
const SMOOTHING_DEFAULT = 0.6
const CAMERA_KEY = 'h2-doctor.mime.camera' // the picked webcam's deviceId; none: the browser's default

type Readout = {
  status: string // what's happening, in words
  q: number[] | null // the 3D arm's angles (radians), null before the first fit
  limits: boolean[]
  fitDeg: number | null // how far the 3D arm points from yours, in degrees
  fps: number
}
const IDLE: Readout = { status: 'Webcam off.', q: null, limits: [], fitDeg: null, fps: 0 }

export function MimePanel({ open, sceneRef, onSimulating }: MimeProps) {
  const [on, setOn] = useState(false)
  const [mirror, setMirror] = useState(() => localStorage.getItem(MIRROR_KEY) === 'on')
  const [readout, setReadout] = useState<Readout>(IDLE)
  // The computer's cameras. Their names are only given once the page may use a camera, so the list
  // is read again after each start.
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([])
  const [cameraId, setCameraId] = useState(() => localStorage.getItem(CAMERA_KEY) ?? '')
  const listCameras = () =>
    navigator.mediaDevices
      ?.enumerateDevices()
      .then((devices) => setCameras(devices.filter((d) => d.kind === 'videoinput')))
      .catch(() => {})
  useEffect(() => {
    void listCameras()
    navigator.mediaDevices?.addEventListener('devicechange', listCameras) // a camera plugged in or out
    return () => navigator.mediaDevices?.removeEventListener('devicechange', listCameras)
  }, [])
  const video = useRef<HTMLVideoElement>(null)
  const overlay = useRef<HTMLCanvasElement>(null)
  const tracker = useRef<PoseTracker | null>(null)
  const mirrorRef = useRef(mirror) // read by the frame loop without restarting it
  mirrorRef.current = mirror
  const [smoothing, setSmoothing] = useState(() => {
    const saved = Number(localStorage.getItem(SMOOTHING_KEY))
    return localStorage.getItem(SMOOTHING_KEY) !== null && Number.isFinite(saved) ? saved : SMOOTHING_DEFAULT
  })
  const smoothingRef = useRef(smoothing)
  smoothingRef.current = smoothing

  const running = on && open

  useEffect(() => {
    const release = () => {
      sceneRef.current?.setSimulatedArm(null) // the arm shows the real robot again
      onSimulating(false)
    }
    if (!running) {
      release()
      setReadout(on ? { ...IDLE, status: 'Paused while the Mime pane is off screen.' } : IDLE)
      return
    }
    let stopped = false
    let stream: MediaStream | null = null
    let frame = 0
    // Two filters: the person's arm directions before the solver (the tracker's wobble, mostly in
    // depth, never reaches it, where a small wobble can mean a big yaw), then a light one on the angles.
    const directionFilter = new ArmFilter()
    const angleFilter = new ArmFilter(1.5, 0.2)
    let q: number[] = [0, 0, 0, 1.5] // arm hanging down, the solver's first starting point
    let simulating = false
    let lastReadout = 0
    let frames = 0
    let fpsSince = performance.now()
    let fps = 0
    const say = (status: string) => setReadout((r) => ({ ...r, status }))

    const loop = () => {
      if (stopped) return
      frame = requestAnimationFrame(loop)
      const now = performance.now()
      const result = tracker.current && video.current ? tracker.current.detect(video.current, now) : null
      if (!result) return
      frames++
      if (now - fpsSince >= 1000) {
        fps = (frames * 1000) / (now - fpsSince)
        frames = 0
        fpsSince = now
      }
      drawOverlay(overlay.current, video.current, result, mirrorRef.current)

      const chain = sceneRef.current?.armChain()
      const found = armDirections(result.world, { mirror: mirrorRef.current })
      let status: string
      if (!chain) status = 'Waiting for the 3D robot to load…'
      else if (!found.ok) status = simulating ? `Holding the arm still: ${found.reason}.` : `Looking for you: ${found.reason}.` // freeze, don't guess
      else {
        const { minCutoffHz, beta } = directionSmoothing(smoothingRef.current)
        directionFilter.setParams(minCutoffHz, beta)
        const { upper, fore } = found.directions
        const d = directionFilter.step([...upper.toArray(), ...fore.toArray()], now / 1000)
        const target = { upper: new Vector3(d[0], d[1], d[2]).normalize(), fore: new Vector3(d[3], d[4], d[5]).normalize() }
        q = solveArm(chain, target, q)
        const shown = angleFilter.step(q, now / 1000)
        sceneRef.current?.setSimulatedArm(shown)
        if (!simulating) onSimulating((simulating = true))
        status = found.hipsUsed ? 'Tracking.' : 'Tracking (hips out of the picture: using the camera’s up).'
        if (now - lastReadout >= READOUT_MS) {
          const error = fitError(chain, target, q)
          setReadout({ status, q: shown, limits: atLimit(chain, q), fitDeg: (2 * Math.asin(Math.min(1, error / 2)) * 180) / Math.PI, fps })
          lastReadout = now
        }
        return
      }
      if (now - lastReadout >= READOUT_MS) {
        setReadout((r) => ({ ...r, status, fps }))
        lastReadout = now
      }
    }

    const start = async () => {
      try {
        say('Asking for the webcam…')
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error('this page can’t use a webcam: open the dashboard on localhost (or https)')
        }
        const size = { width: 640, height: 480 }
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            video: cameraId ? { ...size, deviceId: { exact: cameraId } } : size,
            audio: false,
          })
        } catch (err) {
          if (!cameraId) throw err
          // The picked camera is gone (unplugged): the default one instead.
          stream = await navigator.mediaDevices.getUserMedia({ video: size, audio: false })
        }
        void listCameras() // now with names
        if (stopped) return
        const element = video.current!
        element.srcObject = stream
        await element.play()
        if (!tracker.current) {
          say('Loading the pose tracker (the first time: ~9 MB)…')
          const { PoseTracker } = await import('./poseTracker') // MediaPipe loads only when used
          tracker.current = await PoseTracker.create()
        }
        if (stopped) return
        say('Step back until your shoulders, hips and arm are in the picture.')
        loop()
      } catch (err) {
        if (!stopped) say(`Can’t start: ${err instanceof Error ? err.message : String(err)}`)
      }
    }
    void start()

    return () => {
      stopped = true
      cancelAnimationFrame(frame)
      stream?.getTracks().forEach((track) => track.stop()) // the webcam's light goes off
      if (video.current) video.current.srcObject = null
      release()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refs are stable; restart on on/off or another camera
  }, [running, cameraId])

  useEffect(() => () => tracker.current?.close(), []) // the tracker is kept across on/off, closed once

  const toggleMirror = () => {
    const next = !mirror
    setMirror(next)
    localStorage.setItem(MIRROR_KEY, next ? 'on' : 'off')
  }

  return (
    <Panel title="Mime">
      <div className="grid max-w-[720px] gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <Chip pressed={on} onClick={() => setOn(!on)}>{on ? 'Webcam on' : 'Webcam off'}</Chip>
          <Chip pressed={mirror} onClick={toggleMirror} title="Off: your left arm drives the robot's left arm. On: your right arm does, like your reflection.">
            Mirror
          </Chip>
          <span className="text-sm text-placeholder">
            {mirror ? 'Your right arm drives its left arm (like a reflection).' : 'Your left arm drives its left arm.'}
          </span>
        </div>
        <label className="flex items-center gap-3 text-sm text-placeholder">
          Smoothing
          <span className="text-xs">quick</span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={smoothing}
            onChange={(event) => {
              const level = Number(event.target.value)
              setSmoothing(level)
              localStorage.setItem(SMOOTHING_KEY, String(level))
            }}
            className="min-w-0 flex-1"
          />
          <span className="text-xs">steady</span>
          <span className="w-10 text-right font-mono text-xs text-on-surface tabular-nums">{smoothing.toFixed(2)}</span>
        </label>
        {cameras.length > 0 && (
          <label className="flex items-center gap-2 text-sm text-placeholder">
            Camera
            <select
              value={cameraId}
              onChange={(event) => {
                setCameraId(event.target.value)
                localStorage.setItem(CAMERA_KEY, event.target.value)
              }}
              className="min-w-0 flex-1 rounded-xs border border-divider bg-panel px-2 py-1 text-sm text-on-surface"
            >
              <option value="">The browser's default</option>
              {cameras.map((camera, i) => (
                <option key={camera.deviceId || i} value={camera.deviceId}>
                  {camera.label || `Camera ${i + 1} (turn the webcam on once to see names)`}
                </option>
              ))}
            </select>
          </label>
        )}

        <p role="status" className="m-0 rounded-xs bg-tint px-4 py-3 text-sm text-on-surface">
          {readout.status}
        </p>

        {/* The picture as a mirror (what people expect from a webcam); the tracker gets it unflipped. */}
        <div className={`relative overflow-hidden rounded-xs bg-black ${on ? '' : 'hidden'}`}>
          <video ref={video} muted playsInline className="block w-full -scale-x-100" />
          <canvas ref={overlay} className="pointer-events-none absolute inset-0 size-full -scale-x-100" />
        </div>

        <table className="w-full border-collapse text-sm">
          <tbody>
            {JOINT_LABELS.map((label, i) => (
              <tr key={label} className="border-b border-divider">
                <td className="py-1.5 text-placeholder">{label}</td>
                <td className="py-1.5 text-right font-mono text-on-surface tabular-nums">
                  {readout.q ? `${((readout.q[i] * 180) / Math.PI).toFixed(0)}°` : '—'}
                </td>
                <td className="w-24 py-1.5 pl-3 text-xs text-placeholder">{readout.limits[i] ? 'at limit' : ''}</td>
              </tr>
            ))}
            <tr className="border-b border-divider">
              <td className="py-1.5 text-placeholder">Wrist (3 joints)</td>
              <td className="py-1.5 text-right font-mono text-on-surface">0°</td>
              <td className="py-1.5 pl-3 text-xs text-placeholder">held (step 3)</td>
            </tr>
          </tbody>
        </table>
        <p className="m-0 text-xs text-placeholder">
          {readout.fitDeg !== null && `3D arm vs yours: ${readout.fitDeg.toFixed(0)}° apart · `}
          {readout.fps > 0 && `${readout.fps.toFixed(0)} frames/s · `}
          The 3D arm is a simulation: nothing is sent to the robot.
        </p>
      </div>
    </Panel>
  )
}

function Chip({ pressed, onClick, title, children }: { pressed: boolean; onClick: () => void; title?: string; children: string }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={pressed}
      title={title}
      className={`cursor-pointer rounded-xs border px-2.5 py-1 text-sm font-medium transition
        ${pressed ? 'border-placeholder bg-on-surface/15 text-on-surface' : 'border-divider bg-transparent text-placeholder hover:text-on-surface'}`}
    >
      {children}
    </button>
  )
}

// MediaPipe Pose numbers: shoulders, elbows, wrists, hips.
const BONES: [number, number][] = [[11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [11, 23], [12, 24], [23, 24]]
const ARM = { left: [11, 13, 15], right: [12, 14, 16] }

/** The tracked body over the video: the driving arm bright, the rest faint. Neutral colours. */
function drawOverlay(canvas: HTMLCanvasElement | null, video: HTMLVideoElement | null, pose: PoseResult, mirror: boolean) {
  if (!canvas || !video) return
  const width = video.clientWidth
  const height = video.clientHeight
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width
    canvas.height = height
  }
  const ctx = canvas.getContext('2d')!
  ctx.clearRect(0, 0, width, height)
  const points = pose.image
  if (points.length < 25) return
  // The same side rule as retarget.ts: the person faces the camera, so their left shoulder is on the
  // picture's right; if the tracker swapped them, highlight the arm that's really driving.
  const swapped = points[11].x < points[12].x
  const driving = new Set(mirror !== swapped ? ARM.right : ARM.left)
  ctx.lineCap = 'round'
  for (const [a, b] of BONES) {
    const bright = driving.has(a) && driving.has(b)
    ctx.strokeStyle = bright ? 'rgba(255,255,255,0.95)' : 'rgba(255,255,255,0.35)'
    ctx.lineWidth = bright ? 5 : 2
    ctx.beginPath()
    ctx.moveTo(points[a].x * width, points[a].y * height)
    ctx.lineTo(points[b].x * width, points[b].y * height)
    ctx.stroke()
  }
  ctx.fillStyle = 'rgba(255,255,255,0.95)'
  for (const i of driving) {
    ctx.beginPath()
    ctx.arc(points[i].x * width, points[i].y * height, 5, 0, 2 * Math.PI)
    ctx.fill()
  }
}
