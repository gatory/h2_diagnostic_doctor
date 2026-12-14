// The 3D view: a three.js scene holding the H2 model loaded from its URDF.
// Plain class, not React: it owns the renderer, camera and animation loop.
//
//   scene.setPose(joints)          pose the model from the bridge (by joint name)
//   scene.setHands(hands)          pose the Dex5 hands' fingers (dexHands.ts)
//   scene.setPressureView("left")  fly to a hand's palm and show its pressure pads (handPressure.ts); null: off
//   scene.setTilt(rpy)             lean the whole robot from the pelvis IMU (roll, pitch)
//   scene.setStage("gantry", true) hang the robot on the gantry / stand it on the floor (stage.ts)
//   scene.setFindings(findings)    tag checkup's findings on the body (at most MAX_TAGS)
//   scene.focusSubject("L_knee")   fly the camera to a joint; scene.resetView() flies back
//   scene.setTheme("light")        repaint the backdrop

import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { CSS2DRenderer, type CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js'
import URDFLoader, { type URDFRobot, type URDFVisual } from 'urdf-loader'
import type { Finding, Hand, Joint } from '../bridge/protocol'
import { Backdrop, type Theme } from './backdrop'
import { MAX_TAGS, createTag, findingAnchor, subjectSide } from './findingTags'
import { Gantry } from './gantry'
import type { Stage } from './stage'
import { urdfJointName } from './jointNames'
import { HAND_URDF, MOUNT_LINK, PALM, SIDES, type Side, dexJointName, mountHand, paintHand } from './dexHands'
import { HandPressure } from './handPressure'
import { SIM_JOINTS, armChain } from './simArm'
import type { Chain } from '../ui/mime/retarget'

const URDF_URL = '/renders/h2_description/H2.urdf'

// The feet: the last links of each leg (knee -> ankle_roll -> ankle_pitch), carrying the foot meshes.
const FEET = ['left_ankle_pitch_link', 'right_ankle_pitch_link']

// On the gantry the robot hangs by its strap point (torso_link's origin, at the waist), at a fixed
// height: the one that puts the feet HANG_CLEARANCE above the floor with the legs straight. Bent
// legs then lift the feet, as on the real gantry, instead of dropping the body.
const STRAP_LINK = 'torso_link'
// The gantry's straps are tied straight to the top of the torso, beside the neck. In torso_link's
// own axes (x forward, y left, z up): ±0.10 m to the sides, where the shell's top is 0.415 m above
// the link's origin (measured from the URDF meshes).
const EYELETS = [new THREE.Vector3(0, 0.1, 0.415), new THREE.Vector3(0, -0.1, 0.415)] // left, right
const HANG_CLEARANCE = 0.15 // metres (the cable in gantry.ts shortens to match; ~0.12 more is the limit)
// Leaving the gantry: the robot lowers onto its feet during the first LOWER_PART of STAGE_MS, then
// the gantry fades out. Coming back (zero_torque) plays the same backwards: fade in, then rise.
const STAGE_MS = 1600
const LOWER_PART = 0.625

// The URDF only has flat greys ("white" 0.7 shell, "dark" 0.4 joints); swap in materials matched
// to a photo of the real H2: satin silver shell, matte black actuators, hands and feet.
const SHELL = new THREE.MeshStandardMaterial({ color: 0xb0b3b7, roughness: 0.32, metalness: 0.75 })
const JOINT = new THREE.MeshStandardMaterial({ color: 0x1c1d20, roughness: 0.6, metalness: 0.2 })
const BLACK_LINKS = new Set(['waist_yaw_link', 'waist_roll_link']) // "white" in the URDF, black on the robot

// Framings, one per panel state and stage, so what's there fits the frame. Panel closed (Home):
// from the front-left; on the gantry the whole hoist (floor to boom tip, ~2.6 m), on the floor just
// the robot (1.83 m), closer. Panel open: straight in front, the robot filling the height, slid left
// into the free 40% of the screen. The camera flies in to the current framing once the model has
// loaded, and glides to the new one when the panel toggles or the stage changes.
const START_DISTANCE = 10
const INTRO_MS = 2200
const REFRAME_MS = 700

// Focusing a joint: this far from it, from the side it's on.
const FOCUS_DISTANCE = 0.9
const FOCUS_MS = 800
// The pressure view: the camera looks at a hand's palm side from this far, from in front of it and
// a little above (palm normal + finger direction + up), so the other hand isn't in the way.
const PALM_VIEW_DISTANCE = 0.38
const PALM_CENTRE = new THREE.Vector3(-0.023, 0.05, 0) // in the Dex5's own axes: mid palm, fingers straight
const FOCUS_DIRECTION = {
  left: new THREE.Vector3(0.35, 0.2, -1).normalize(), // three.js -Z is the robot's left
  right: new THREE.Vector3(0.35, 0.2, 1).normalize(),
  centre: new THREE.Vector3(1, 0.2, 0).normalize(), // from the front
}

// Fog during the fly-in: thick at the start (the robot appears out of it), normal at the end.
const INTRO_FOG = { near: 0.5, far: 3 }
const FOG = { near: 6, far: 16 }

// direction: from the target out to the camera (three.js axes: +X robot's front, -Z robot's left).
// shiftX: how far the picture slides left, as a fraction of the view's width.
type Framing = { targetY: number; distance: number; shiftX: number; direction: THREE.Vector3 }
const HOME_DIRECTION = new THREE.Vector3(1, 0.1, -0.45).normalize() // ~24° to the robot's left (user's pick, 2026-12-04)
const PANEL_DIRECTION = new THREE.Vector3(1, 0.05, 0).normalize() // straight in front (user's pick, 2026-12-04)
const FRAMING: Record<'panelOpen' | 'panelClosed', Record<Stage, Framing>> = {
  panelOpen: {
    gantry: { targetY: 1.2, distance: 3.3, shiftX: 0.3, direction: PANEL_DIRECTION }, // the robot fills the height
    floor: { targetY: 0.92, distance: 2.8, shiftX: 0.3, direction: PANEL_DIRECTION }, // head to feet
  },
  panelClosed: {
    gantry: { targetY: 1.4, distance: 3.85, shiftX: 0, direction: HOME_DIRECTION },
    floor: { targetY: 0.95, distance: 3.4, shiftX: 0, direction: HOME_DIRECTION },
  },
}

type CameraMove = {
  fromTarget: THREE.Vector3
  toTarget: THREE.Vector3
  fromDistance: number
  toDistance: number
  fromShift: number
  toShift: number
  fromDirection: THREE.Vector3
  toDirection: THREE.Vector3
  start: number
  ms: number
  clearFog: boolean // the intro: thin the fog as the camera arrives
}

type Tag = { object: CSS2DObject; detail: HTMLElement }

export type SceneStatus = { state: 'loading' } | { state: 'ready' } | { state: 'error'; message: string }

export type SceneOptions = {
  theme?: Theme
  onFps?: (fps: number) => void // about once a second
  onFocus?: (subject: string | null) => void // a joint was focused (or null: back to the overview)
}

export class RobotScene {
  robot: URDFRobot | null = null

  private renderer: THREE.WebGLRenderer
  private labelRenderer = new CSS2DRenderer() // HTML tags drawn over the canvas
  private projected = new THREE.Vector3()
  private scene = new THREE.Scene()
  // The robot's place in the world: the URDF model is its only child. The robot keeps only its
  // Z-up -> Y-up turn and its joint angles; whatever moves the whole robot (height now; IMU tilt,
  // gantry, removal tween later) moves this group. Its origin ends up at the pelvis.
  private base = new THREE.Group()
  private feet: THREE.Object3D[] = [] // what placeBase() keeps on the floor
  private baseDirty = false // pose or tilt changed: placeBase() before the next frame
  private feetBox = new THREE.Box3() // scratch for placeBase()
  private strap: THREE.Object3D | null = null // the strap point's link; null: hang by the feet instead
  private strapY = 0 // world height of the strap point while hanging (measured at load)
  private strapPos = new THREE.Vector3() // scratch for placeBase()
  private gantry: Gantry | null = null // made at load: its tip goes over the eyelets' midpoint
  private eyelets: THREE.Object3D[] = [] // children of torso_link, so they follow waist and tilt; empty: no rigging
  private leftEnd = new THREE.Vector3() // scratch for the rigging
  private rightEnd = new THREE.Vector3()
  private stage: Stage = 'floor'
  private stageT = 1 // 0 = hanging on the gantry, 1 = on the floor, in between while moving
  private stageMove: { from: number; to: number; start: number; ms: number } | null = null
  private backdrop: Backdrop
  private camera = new THREE.PerspectiveCamera(40, 1, 0.05, 50)
  private controls: OrbitControls
  private resizeObserver: ResizeObserver
  private frame = 0
  private panelOpen = false
  private reframeAfterIntro = false // the stage changed during the intro: reframe once it lands
  private move: CameraMove | null = null
  private shiftX = 0
  private direction = new THREE.Vector3() // scratch for camera moves
  private disposed = false
  private container: HTMLElement
  private options: SceneOptions
  private pose: Joint[] | null = null // newest pose, applied once the model has loaded
  private unknownJoints = new Set<string>() // bridge names with no URDF joint, warned about once
  private hands: Partial<Record<Side, URDFRobot>> = {} // the Dex5 hands that loaded, mounted on the robot
  private handPose: Partial<Record<Side, Hand>> = {} // newest hand states, applied once the hands have loaded
  private pressure: Partial<Record<Side, HandPressure>> = {} // each loaded hand's pad glows
  private pressureSide: Side | null = null // the hand the pressure view is on
  // While the camera is on the pressure view's hand: where that hand's palm was last frame (world).
  // The camera moves by as much as the palm did, so it follows the arm; orbiting and zooming still work.
  private follow: { side: Side; last: THREE.Vector3 } | null = null
  private followNow = new THREE.Vector3() // scratch
  private simArm: readonly number[] | null = null // Mime's angles for the left arm (simArm.ts), or null: telemetry
  private chain: Chain | null = null // the left arm for Mime's solver, read at load
  private findings: Finding[] = []
  private tags = new Map<string, Tag>() // rule/subject/status -> its tag on the body
  private focused: string | null = null
  private frames = 0
  private fpsSince = performance.now()

  constructor(container: HTMLElement, onStatus: (status: SceneStatus) => void, options: SceneOptions = {}) {
    this.container = container
    this.options = options
    this.renderer = new THREE.WebGLRenderer({ antialias: true })
    this.renderer.setPixelRatio(window.devicePixelRatio)
    container.appendChild(this.renderer.domElement)
    this.labelRenderer.domElement.className = 'marker-layer'
    container.appendChild(this.labelRenderer.domElement)

    this.backdrop = new Backdrop(options.theme ?? 'dark')
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.scene.background = this.backdrop.background
    this.scene.fog = this.backdrop.fog
    this.backdrop.fog.near = INTRO_FOG.near
    this.backdrop.fog.far = INTRO_FOG.far
    this.scene.add(this.backdrop.group)
    // Soft studio reflections so the materials read as plastic and metal, not flat grey.
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    pmrem.dispose()
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8e8e8e, 0.6))
    const sun = new THREE.DirectionalLight(0xffffff, 1.5)
    sun.position.set(3, 5, 2)
    this.scene.add(sun)
    this.scene.add(this.base) // empty until the model has loaded

    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.placeForIntro()

    this.resizeObserver = new ResizeObserver(() => this.resize())
    this.resizeObserver.observe(container)
    this.resize()

    this.loadRobot(onStatus)
    this.animate()
  }

  private loadRobot(onStatus: (status: SceneStatus) => void) {
    onStatus({ state: 'loading' })
    const loader = new URDFLoader()
    let robot: URDFRobot | null = null
    let pendingMeshes = 0
    let failed = false
    // The Dex5 hands: optional. One that fails to load (or any of its meshes) is left out with a
    // warning, and that side keeps the H2 URDF's own rigid hand.
    const hands: Partial<Record<Side, URDFRobot>> = {}
    const handFailed = new Set<Side>()
    let pendingHands = SIDES.length
    const handOf = (path: string) => SIDES.find((side) => path.startsWith(HAND_URDF[side].replace(/[^/]*$/, '')))

    // Count meshes ourselves: LoadingManager.onLoad can fire before they arrive
    // (three.js shares in-flight downloads between loaders without telling the
    // second manager, which happens when StrictMode mounts the view twice).
    const finishIfLoaded = () => {
      if (this.disposed || failed || !robot || pendingMeshes > 0 || pendingHands > 0) return
      this.applyMaterials(robot)
      for (const side of SIDES) {
        const hand = hands[side]
        const mount = robot.links[MOUNT_LINK[side]]
        if (!hand || handFailed.has(side)) continue
        if (!mount) {
          console.warn(`no ${MOUNT_LINK[side]} in the URDF: leaving out the ${side} Dex5 hand`)
          continue
        }
        paintHand(hand, side, SHELL, JOINT) // silver back, black palm side, like the robot
        mountHand(hand, side)
        // Hide the mount link's own hand mesh, not its children (the Dex5 hand is one now).
        for (const visual of mount.children.filter((c) => (c as URDFVisual).isURDFVisual)) visual.visible = false
        mount.add(hand)
        this.hands[side] = hand
        this.pressure[side] = new HandPressure(hand, side, JOINT)
        this.pressure[side].setActive(this.pressureSide === side) // turned on before the model loaded
      }
      robot.rotation.x = -Math.PI / 2 // URDF is Z-up, three.js is Y-up
      this.base.add(robot)
      this.feet = FEET.map((name) => robot!.links[name]).filter((link) => link !== undefined)
      if (this.feet.length < FEET.length) {
        console.warn(`foot links missing in the URDF (want ${FEET.join(', ')}): keeping the whole robot on the floor`)
        this.feet = [robot]
      }
      this.strap = robot.links[STRAP_LINK] ?? null
      if (!this.strap) console.warn(`no ${STRAP_LINK} in the URDF: hanging by the feet instead`)
      const torso = this.strap // the strap link is torso_link
      this.eyelets = torso
        ? EYELETS.map((at) => {
            const eyelet = new THREE.Object3D()
            eyelet.position.copy(at)
            torso.add(eyelet)
            return eyelet
          })
        : []
      this.robot = robot
      this.gantry = new Gantry(this.measureLoadPose()) // before any pose: the load pose has straight legs
      this.scene.add(this.gantry.group)
      this.applyStageT() // a stage set before the model loaded
      if (this.pose) this.setPose(this.pose) // data arrived before the meshes
      this.poseHands()
      try {
        this.chain = armChain(robot)
      } catch (err) {
        console.warn(`no arm chain for Mime: ${String(err)}`)
      }
      this.applySimArm()
      this.placeBase() // now, not next frame: the intro starts in place
      this.flyTo(this.framing, INTRO_MS, true)
      this.updateTags()
      onStatus({ state: 'ready' })
    }

    loader.loadMeshCb = (path, manager, material, done) => {
      pendingMeshes++
      loader.defaultMeshLoader(path, manager, material, (mesh, err) => {
        done(mesh, err)
        pendingMeshes--
        const side = handOf(path)
        if (err && side) {
          console.warn(`couldn't load ${path}: leaving out the ${side} Dex5 hand`)
          handFailed.add(side)
        } else if (err) {
          failed = true
          onStatus({ state: 'error', message: `couldn't load ${path}` })
        }
        finishIfLoaded()
      })
    }

    loader.load(
      URDF_URL,
      (loaded) => {
        robot = loaded // every mesh load has been started by now
        finishIfLoaded()
      },
      undefined,
      (err) => onStatus({ state: 'error', message: `couldn't load ${URDF_URL}: ${String(err)}` }),
    )
    for (const side of SIDES) {
      loader.load(
        HAND_URDF[side],
        (loaded) => {
          hands[side] = loaded // every mesh load has been started by now
          pendingHands--
          finishIfLoaded()
        },
        undefined,
        (err) => {
          console.warn(`couldn't load ${HAND_URDF[side]}: leaving out the ${side} Dex5 hand (${String(err)})`)
          handFailed.add(side)
          pendingHands--
          finishIfLoaded()
        },
      )
    }
  }

  private applyMaterials(robot: URDFRobot) {
    for (const [name, link] of Object.entries(robot.links)) {
      // Only this link's own visuals: its child links are handled by their own loop turn.
      for (const visual of link.children.filter((c) => (c as URDFVisual).isURDFVisual)) {
        visual.traverse((obj) => {
          if (!(obj instanceof THREE.Mesh)) return
          const old = obj.material as THREE.MeshPhongMaterial
          obj.material = old.color.r < 0.5 || BLACK_LINKS.has(name) ? JOINT : SHELL
          old.dispose()
        })
      }
    }
  }

  // ------------------------------------------------------------ Data from the bridge

  /**
   * Pose the model from the bridge's joints, matched by name (never by slot). A joint whose q is
   * null (no data, or NaN on the robot) keeps its last angle. Before the model has loaded, the pose
   * is kept and applied when it's ready.
   */
  setPose(joints: Joint[]) {
    this.pose = joints
    const robot = this.robot
    if (!robot) return
    for (const joint of joints) {
      if (joint.q === null) continue
      const name = urdfJointName(joint.name)
      if (this.simArm && SIM_JOINTS.includes(name)) continue // Mime has this arm (setSimulatedArm)
      if (!robot.joints[name]) {
        if (!this.unknownJoints.has(name)) console.warn(`no URDF joint ${name} for bridge joint ${joint.name}`)
        this.unknownJoints.add(name)
        continue
      }
      robot.setJointValue(name, joint.q)
    }
    this.baseDirty = true
  }

  /** Mime (docs/mime.md): show the left arm at these angles (shoulder pitch, roll, yaw, elbow, in
   *  radians; the wrist at 0) instead of the robot's; null gives the arm back to telemetry. */
  setSimulatedArm(q: readonly number[] | null) {
    const was = this.simArm
    this.simArm = q
    if (q) this.applySimArm()
    else if (was) this.restoreArm()
  }

  /** The left arm's joints for Mime's solver, from the loaded URDF; null until it has loaded. */
  armChain(): Chain | null {
    return this.chain
  }

  private applySimArm() {
    const robot = this.robot
    if (!robot || !this.simArm) return
    SIM_JOINTS.forEach((name, i) => robot.setJointValue(name, this.simArm![i] ?? 0))
    this.baseDirty = true
  }

  /** Back to the robot's own angles (the newest telemetry), or angle 0 without any. */
  private restoreArm() {
    const robot = this.robot
    if (!robot) return
    const fromTelemetry = new Map((this.pose ?? []).map((joint) => [urdfJointName(joint.name), joint.q]))
    for (const name of SIM_JOINTS) robot.setJointValue(name, fromTelemetry.get(name) ?? 0)
    this.baseDirty = true
  }

  /**
   * Pose the Dex5 hands' fingers from the bridge's hand motors, matched by name (dexHands.ts). A
   * side that's null (no message yet) or a motor whose q is null keeps its last angles. Before the
   * hands have loaded, the newest state is kept and applied when they're ready.
   */
  setHands(hands: { left: Hand | null; right: Hand | null }) {
    for (const side of SIDES) {
      const hand = hands[side]
      if (hand) this.handPose[side] = hand
    }
    this.poseHands()
  }

  /**
   * The pressure view: fly to `side`'s palm and light its pads (handPressure.ts), or null to turn it
   * off and fly back to the current framing. Like a focused joint, Esc / resetView() and toggling the
   * panel leave it; the glows stay until this is called with null. Before the model has loaded it
   * only remembers the side (the glows start at load, the camera keeps its intro).
   */
  setPressureView(side: Side | null) {
    if (side === this.pressureSide) return
    const subject = this.pressureSide ? `${this.pressureSide} hand` : null
    this.pressureSide = side
    for (const s of SIDES) this.pressure[s]?.setActive(s === side)
    const hand = side && this.hands[side]
    if (hand) {
      const pads = this.handPose[side]?.pad_max
      if (pads) this.pressure[side]?.update(pads)
      this.base.updateMatrixWorld(true)
      const target = hand.localToWorld(PALM_CENTRE.clone())
      const palm = PALM[side].clone().transformDirection(hand.matrixWorld)
      const fingers = new THREE.Vector3(0, 1, 0).transformDirection(hand.matrixWorld)
      const direction = palm.add(fingers).add(new THREE.Vector3(0, 0.6, 0)).normalize()
      this.flyToView(target, direction, PALM_VIEW_DISTANCE, this.framing.shiftX, FOCUS_MS)
      this.focused = `${side} hand`
      this.options.onFocus?.(this.focused)
      this.follow = { side, last: target.clone() }
    } else if (subject && this.focused === subject) {
      this.resetView() // still looking at the hand the view was on: back to the framing
    }
  }

  private poseHands() {
    for (const side of SIDES) {
      const model = this.hands[side]
      const state = this.handPose[side]
      if (!model || !state) continue
      for (const motor of state.motors) {
        if (motor.q === null) continue
        const name = dexJointName(motor.name, side)
        if (!name || !model.joints[name]) {
          const key = `${side}:${motor.name}`
          if (!this.unknownJoints.has(key)) console.warn(`no Dex5 URDF joint for ${key} (looked for ${name})`)
          this.unknownJoints.add(key)
          continue
        }
        model.setJointValue(name, motor.q)
      }
      if (side === this.pressureSide) this.pressure[side]?.update(state.pad_max)
    }
  }

  /**
   * Tilt the whole robot about its pelvis from the pelvis IMU's rpy (rad, robot axes: x forward,
   * y left, z up). Roll and pitch only: each IMU's yaw drifts (docs/robot_findings.md). A null roll
   * or pitch keeps the last tilt. Works before the model has loaded (the base already exists).
   *
   * Robot axes -> three.js: x -> X, y (left) -> -Z, z -> Y. Assumes Unitree's usual Euler order
   * (yaw, then pitch, then roll), which in three.js axes is 'YZX'. Signs and order still to be
   * checked on the robot: +roll should lean it to its right, +pitch forward.
   */
  setTilt(rpy: (number | null)[]) {
    const [roll, pitch] = rpy
    if (roll == null || pitch == null) return
    this.base.rotation.set(roll, 0, -pitch, 'YZX')
    this.baseDirty = true
  }

  /**
   * Show the robot hanging on the gantry or standing on the floor (stage.ts picks which from the
   * gear). animate: glide there (lower, then fade the gantry; backwards for the way back), also from
   * halfway through a glide. Otherwise jump: the first message, a late joiner, before the model loads.
   */
  setStage(stage: Stage, animate: boolean) {
    if (stage === this.stage) return
    this.stage = stage
    const to = stage === 'floor' ? 1 : 0
    if (animate && this.robot) {
      const ms = STAGE_MS * Math.abs(to - this.stageT)
      this.stageMove = { from: this.stageT, to, start: performance.now(), ms }
    } else {
      this.stageMove = null
      this.stageT = to
    }
    this.applyStageT()
    this.reframe(animate ? STAGE_MS : REFRAME_MS)
  }

  /** The framing for the panel state and stage now. */
  private get framing(): Framing {
    return FRAMING[this.panelOpen ? 'panelOpen' : 'panelClosed'][this.stage]
  }

  // Glide to the current framing after the stage changed. Not onto a focused joint (Esc returns to
  // the new framing), not before the model has loaded (the intro starts there), and not into the
  // intro's fog-clearing glide (it reframes when that lands).
  private reframe(ms: number) {
    if (!this.robot) return this.placeForIntro()
    if (this.focused) return
    if (this.move?.clearFog) {
      this.reframeAfterIntro = true
      return
    }
    this.flyTo(this.framing, ms)
  }

  private updateStage() {
    const move = this.stageMove
    if (!move) return
    const t = move.ms > 0 ? Math.min(1, (performance.now() - move.start) / move.ms) : 1
    this.stageT = move.from + (move.to - move.from) * t
    if (t === 1) this.stageMove = null
    this.applyStageT()
  }

  // stageT -> gantry opacity now, base height at the next placeBase().
  private applyStageT() {
    this.gantry?.setOpacity(1 - clamp01((this.stageT - LOWER_PART) / (1 - LOWER_PART)))
    this.baseDirty = true
  }

  /**
   * Height only: move the base up or down to the stage's anchor. On the floor: the lowest point of
   * the feet at y = 0. On the gantry: the strap point at strapY. While moving, a blend of the two.
   * Horizontal position stays fixed (no odometry). Runs once per frame at most, after setPose,
   * setTilt and the stage glide (baseDirty), so their order doesn't matter.
   */
  private placeBase() {
    if (!this.robot) return
    this.baseDirty = false
    this.base.updateMatrixWorld(true) // the robot's world positions depend on the base
    const t = clamp01(this.stageT / LOWER_PART)
    const lowered = t * t * (3 - 2 * t) // 0 hanging .. 1 standing, gentle at both ends
    // How far the base must move for each anchor. -=/+=: world positions already include the base.
    const toFloor = lowered > 0 || !this.strap ? -this.lowestFootY() : 0
    let toHang = 0
    if (lowered < 1) {
      toHang = this.strap
        ? this.strapY - this.strap.getWorldPosition(this.strapPos).y
        : toFloor + HANG_CLEARANCE // no strap link: feet just above the floor
    }
    this.base.position.y += toHang + (toFloor - toHang) * lowered
    if (this.gantry?.visible && this.eyelets.length) {
      this.base.updateMatrixWorld(true) // the base just moved
      const [left, right] = this.eyelets
      this.gantry.updateRigging(left.getWorldPosition(this.leftEnd), right.getWorldPosition(this.rightEnd))
    }
  }

  /** World height of the lowest point of the feet (the base's matrices must be up to date). */
  private lowestFootY(): number {
    const box = this.feetBox.makeEmpty()
    // precise: every vertex (19,146 per foot, ~1.4 ms for both on the laptop). The default turns
    // each mesh's own box, whose corners sit below the real sole once the foot is angled, so the
    // robot would float.
    for (const foot of this.feet) box.expandByObject(foot, true)
    return box.isEmpty() ? 0 : box.min.y
  }

  /**
   * From the load pose (straight legs, upright): sets strapY, the strap point's height when hanging
   * with the feet HANG_CLEARANCE up (relative to the feet, so the base's height doesn't matter), and
   * returns where the gantry's tip goes: above the eyelets' midpoint (only X and Z count).
   */
  private measureLoadPose(): THREE.Vector3 {
    const tilt = this.base.rotation.clone() // setTilt() may have run before the model loaded
    this.base.rotation.set(0, 0, 0)
    this.base.updateMatrixWorld(true)
    const footY = this.lowestFootY()
    this.strapY = this.strap ? this.strap.getWorldPosition(this.strapPos).y - footY + HANG_CLEARANCE : 0
    const over = new THREE.Vector3()
    if (this.eyelets.length) {
      for (const eyelet of this.eyelets) over.add(eyelet.getWorldPosition(this.strapPos))
      over.multiplyScalar(1 / this.eyelets.length)
    }
    this.base.rotation.copy(tilt)
    return over
  }

  /** Tag checkup's findings on the body: the worst MAX_TAGS that have a place on it (findings come worst first). */
  setFindings(findings: Finding[]) {
    this.findings = findings
    this.updateTags()
  }

  private updateTags() {
    const robot = this.robot
    if (!robot) return
    const wanted = new Map<string, { finding: Finding; anchor: THREE.Object3D }>()
    for (const finding of this.findings) {
      if (wanted.size >= MAX_TAGS) break
      const anchor = findingAnchor(finding.subject, robot)
      if (anchor) wanted.set(`${finding.rule}/${finding.subject}/${finding.status}`, { finding, anchor })
    }
    for (const [key, tag] of this.tags) {
      if (!wanted.has(key)) {
        tag.object.removeFromParent()
        tag.object.element.remove()
        this.tags.delete(key)
      }
    }
    for (const [key, { finding, anchor }] of wanted) {
      const tag = this.tags.get(key)
      if (tag) {
        tag.detail.textContent = finding.message // e.g. "q unchanged for 6.1 s": changes every update
        continue
      }
      const object = createTag(finding, (subject) => this.focusSubject(subject))
      anchor.add(object)
      this.tags.set(key, { object, detail: object.element.querySelector('.marker-detail')! })
    }
  }

  // Point each card away from the robot: left of the orbit target on screen -> card on the left.
  private updateTagSides() {
    const centerX = this.projected.copy(this.controls.target).project(this.camera).x
    for (const { object } of this.tags.values()) {
      const x = object.getWorldPosition(this.projected).project(this.camera).x
      object.element.dataset.side = x < centerX ? 'left' : 'right'
    }
  }

  // ------------------------------------------------------------ Camera

  /** Fly to a finding's place on the body, from the side it's on. False if it has no place (battery, topics). */
  focusSubject(subject: string): boolean {
    const anchor = this.robot && findingAnchor(subject, this.robot)
    if (!anchor) return false
    const target = anchor.getWorldPosition(new THREE.Vector3())
    this.flyToView(target, FOCUS_DIRECTION[subjectSide(subject)], FOCUS_DISTANCE, 0, FOCUS_MS)
    this.focused = subject
    this.options.onFocus?.(subject)
    return true
  }

  /**
   * Fly back to the current framing (Home's, or the panel's) from wherever the camera is: a focused
   * joint, or wherever the user orbited, zoomed or panned to. Not during the intro fly-in.
   */
  resetView() {
    if (!this.robot || this.move?.clearFog) return
    if (this.focused) {
      this.focused = null
      this.options.onFocus?.(null)
    }
    this.flyTo(this.framing, FOCUS_MS)
  }

  /** Reframe the robot for the side panel, and hide the tags while it's open. */
  setPanelOpen(open: boolean) {
    this.panelOpen = open
    this.labelRenderer.domElement.classList.toggle('hidden', open)
    if (this.focused) {
      this.focused = null
      this.options.onFocus?.(null)
    }
    if (this.robot) this.flyTo(this.framing, REFRAME_MS)
    else this.placeForIntro() // not loaded yet: start the fly-in on this framing's line
  }

  setTheme(theme: Theme) {
    this.backdrop.setTheme(theme)
  }

  private placeForIntro() {
    this.controls.target.set(0, this.framing.targetY, 0)
    this.camera.position.copy(this.controls.target).addScaledVector(this.framing.direction, START_DISTANCE)
    this.controls.enabled = false // until the intro finishes
    this.controls.update()
  }

  private flyTo(framing: Framing, ms: number, clearFog = false) {
    const target = new THREE.Vector3(0, framing.targetY, 0)
    this.flyToView(target, framing.direction, framing.distance, framing.shiftX, ms, clearFog)
  }

  private flyToView(target: THREE.Vector3, direction: THREE.Vector3, distance: number, shift: number, ms: number,
                    clearFog = false) {
    const offset = this.camera.position.clone().sub(this.controls.target)
    this.move = {
      fromTarget: this.controls.target.clone(),
      toTarget: target,
      fromDistance: offset.length(),
      toDistance: distance,
      fromShift: this.shiftX,
      toShift: shift,
      fromDirection: offset.normalize(),
      toDirection: direction,
      start: performance.now(),
      ms,
      clearFog,
    }
    this.controls.enabled = false // no dragging against the animation
  }

  private updateMove() {
    const move = this.move
    if (!move) return
    const t = Math.min(1, (performance.now() - move.start) / move.ms)
    const eased = 1 - (1 - t) ** 3 // fast start, gentle stop
    this.controls.target.lerpVectors(move.fromTarget, move.toTarget, eased)
    const distance = move.fromDistance + (move.toDistance - move.fromDistance) * eased
    const direction = this.direction.lerpVectors(move.fromDirection, move.toDirection, eased).normalize()
    this.camera.position.copy(this.controls.target).addScaledVector(direction, distance)
    this.shiftX = move.fromShift + (move.toShift - move.fromShift) * eased
    this.applyShift()
    if (move.clearFog) {
      this.backdrop.fog.near = INTRO_FOG.near + (FOG.near - INTRO_FOG.near) * eased
      this.backdrop.fog.far = INTRO_FOG.far + (FOG.far - INTRO_FOG.far) * eased
    }
    if (t === 1) {
      this.move = null
      this.controls.enabled = true
      if (move.clearFog && this.reframeAfterIntro) {
        this.reframeAfterIntro = false
        this.flyTo(this.framing, REFRAME_MS)
      }
    }
  }

  /**
   * Keep the pressure view's hand in view: move the camera (or the glide's end, mid-glide) by as much
   * as the palm moved since last frame. Position only, not the wrist's turn, which would spin the view.
   * Stops once the camera is sent elsewhere (Esc, a tag, the panel toggling).
   */
  private followHand() {
    const follow = this.follow
    if (!follow) return
    const hand = this.hands[follow.side]
    if (!hand || this.focused !== `${follow.side} hand` || this.pressureSide !== follow.side) {
      this.follow = null
      return
    }
    hand.updateWorldMatrix(true, false) // after placeBase(): this frame's pose, tilt and height
    const now = hand.localToWorld(this.followNow.copy(PALM_CENTRE))
    const delta = now.sub(follow.last)
    if (delta.lengthSq() === 0) return
    follow.last.add(delta)
    if (this.move) {
      this.move.toTarget.add(delta) // updateMove() places the camera from the target this frame
    } else {
      this.controls.target.add(delta)
      this.camera.position.add(delta)
    }
  }

  private resize() {
    const { clientWidth: w, clientHeight: h } = this.container
    if (w === 0 || h === 0) return
    this.renderer.setSize(w, h)
    this.labelRenderer.setSize(w, h)
    this.camera.aspect = w / h
    this.applyShift() // also updates the projection
    // setSize wipes the canvas; draw again now, or it shows blank until the next frame (a flash
    // on every step of a layout change's glide)
    this.renderer.render(this.scene, this.camera)
  }

  /** Slide the rendered picture left without moving the camera, so orbiting still circles the robot. */
  private applyShift() {
    const { clientWidth: w, clientHeight: h } = this.container
    if (this.shiftX === 0 || w === 0 || h === 0) this.camera.clearViewOffset()
    else this.camera.setViewOffset(w, h, this.shiftX * w, 0, w, h)
  }

  private animate = () => {
    if (this.disposed) return
    this.frame = requestAnimationFrame(this.animate)
    this.updateStage()
    if (this.baseDirty) this.placeBase()
    this.followHand()
    this.updateMove()
    this.controls.update()
    this.renderer.render(this.scene, this.camera)
    this.updateTagSides()
    this.labelRenderer.render(this.scene, this.camera)
    this.countFrame()
  }

  private countFrame() {
    this.frames++
    const now = performance.now()
    if (now - this.fpsSince >= 1000) {
      this.options.onFps?.(Math.round((this.frames * 1000) / (now - this.fpsSince)))
      this.frames = 0
      this.fpsSince = now
    }
  }

  /** Stop the loop and free GPU memory. Safe to call twice. */
  dispose() {
    if (this.disposed) return
    this.disposed = true
    cancelAnimationFrame(this.frame)
    this.resizeObserver.disconnect()
    this.controls.dispose()
    this.scene.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.geometry.dispose()
        const materials = Array.isArray(obj.material) ? obj.material : [obj.material]
        materials.forEach((m) => m.dispose())
      }
    })
    this.scene.environment?.dispose()
    this.backdrop.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
    this.labelRenderer.domElement.remove()
  }
}

function clamp01(x: number): number {
  return Math.min(1, Math.max(0, x))
}
