// The gantry, built from boxes (no model file): a single-mast hoist like the real one in the photos
// (base rails on the floor, an upright behind the robot, a boom angled up over it), drawn matte black,
// plus its rigging:
//
//   boom tip (pulley) -> steel cable -> red hook -> strap triangle -> spreader bar above the head
//   -> two straps straight down beside the head, tied straight to the top of the torso
//
// The rigging is built bottom-up from the two strap ends on the robot (updateRigging(), every pose
// while shown), so it follows the robot; only the cable's length changes (the real winch sets it).
// setOpacity() fades all of it. All sizes in metres; the frame is placed around the point it's
// given (the robot's strap ends), robot facing +X, so "behind" is -X.

import * as THREE from 'three'

// Frame
const TUBE = 0.06 // square steel tube
const TIP_HEIGHT = 2.5 // the pulley at the boom's tip, above the robot
const POST_HEIGHT = 2.0 // where the boom leaves the upright
const BOOM_ANGLE = 35 // degrees above horizontal; sets how far behind the robot the upright stands
const POST_BACK = (TIP_HEIGHT - POST_HEIGHT) / Math.tan((BOOM_ANGLE * Math.PI) / 180) // 0.5 at 45° (robot's back: ~0.1)
const RAIL_GAP = 1.1 // between the base rails' centres (the robot's hands hang at ~±0.3)
const RAIL_FRONT = 0.75 // how far the rails reach in front of the robot (open end: it walks out there)
const PULLEY = 0.045 // radius

// Rigging (the real one's proportions, tightened so the frame can be lower). The spreader bar sits
// ~0.06 above the head top; the cable takes up the rest, so hanging higher (HANG_CLEARANCE in
// RobotScene.ts) only shortens it: ~0.12 shows at the current height, and past ~0.12 m more lift
// the hook would reach the pulley.
const DROP = 0.32 // the straight-down straps, from the torso's top to the bar
const TRIANGLE = 0.18 // bar up to the hook
const HOOK = 0.15 // the red hook, its bend to its eye
const BAR_OVERHANG = 0 // the bar sticks out past each strap
const STRAP_WIDTH = 0.04 // webbing
const STRAP_THICKNESS = 0.001

const UP = new THREE.Vector3(0, 1, 0)

const black = (roughness: number) =>
  new THREE.MeshStandardMaterial({ color: 0x111214, roughness, metalness: 0.1, transparent: true })

export class Gantry {
  readonly group = new THREE.Group() // at the scene's origin: everything is placed in world coordinates
  private steel = black(0.85) // matte: any shine reads grey under the studio light
  private webbing = black(0.95)
  private silver = new THREE.MeshStandardMaterial({ color: 0xc4c7cb, roughness: 0.3, metalness: 0.9, transparent: true }) // the cable
  private red = new THREE.MeshStandardMaterial({ color: 0xc8231b, roughness: 0.4, metalness: 0.3, transparent: true })
  private materials = [this.steel, this.webbing, this.silver, this.red]

  private tip = new THREE.Vector3() // world: bottom of the pulley, where the cable leaves the boom
  private straps: THREE.Mesh[] // drop L, drop R, triangle L, triangle R
  private bar: THREE.Mesh
  private hook = new THREE.Group()
  private cable: THREE.Mesh
  private v = Array.from({ length: 4 }, () => new THREE.Vector3()) // scratch for updateRigging()

  /** over: the world point the boom's tip should be above (only its X and Z are used). */
  constructor(over: THREE.Vector3) {
    const tube = new THREE.BoxGeometry(1, 1, 1) // every frame part is this cube, scaled
    const part = (from: THREE.Vector3, to: THREE.Vector3, size = TUBE) => {
      const mesh = new THREE.Mesh(tube, this.steel)
      span(mesh, from, to)
      mesh.scale.x = mesh.scale.z = size
      this.group.add(mesh)
    }
    const at = (dx: number, y: number, dz = 0) => new THREE.Vector3(over.x + dx, y, over.z + dz)
    const back = -POST_BACK
    const low = TUBE / 2 // centre height of tubes lying on the floor
    const side = RAIL_GAP / 2

    // Base: a crossbar under the upright, a second one in front of it, and a rail forward on each side.
    part(at(back, low, -side - TUBE / 2), at(back, low, side + TUBE / 2))
    part(at(back + 0.25, low, -side), at(back + 0.25, low, side))
    part(at(back - TUBE / 2, low, -side), at(RAIL_FRONT, low, -side))
    part(at(back - TUBE / 2, low, side), at(RAIL_FRONT, low, side))
    // Upright, with a wider sleeve at its foot like the real one's height adjuster.
    part(at(back, TUBE, 0), at(back, POST_HEIGHT + TUBE / 2, 0))
    part(at(back, TUBE, 0), at(back, 0.45, 0), TUBE * 1.4)
    // Boom: from the top of the upright to the tip, the plates holding the pulley, and the pulley.
    const pulleyAt = at(0, TIP_HEIGHT + PULLEY, 0)
    part(at(back, POST_HEIGHT, 0), pulleyAt)
    for (const s of [-1, 1]) {
      const plate = new THREE.Mesh(tube, this.steel)
      plate.scale.set(0.16, 0.12, 0.006)
      plate.position.copy(pulleyAt).add(new THREE.Vector3(-0.03, 0.01, (s * (TUBE + 0.012)) / 2))
      plate.rotation.z = Math.atan2(TIP_HEIGHT - POST_HEIGHT, POST_BACK) // along the boom (rising toward +X)
      this.group.add(plate)
    }
    const pulley = new THREE.Mesh(new THREE.CylinderGeometry(PULLEY, PULLEY, TUBE * 0.6, 20), this.steel)
    pulley.rotation.x = Math.PI / 2 // axle across the boom
    pulley.position.copy(pulleyAt)
    this.group.add(pulley)
    this.tip.set(over.x, TIP_HEIGHT, over.z)

    // Rigging parts: sized and placed by updateRigging().
    const strap = new THREE.BoxGeometry(STRAP_WIDTH, 1, STRAP_THICKNESS) // 1 m long: scaled to length
    this.straps = [0, 1, 2, 3].map(() => new THREE.Mesh(strap, this.webbing))
    this.bar = new THREE.Mesh(new THREE.CylinderGeometry(0.017, 0.017, 1, 16), this.steel) // 1 m: scaled
    this.cable = new THREE.Mesh(new THREE.CylinderGeometry(0.003, 0.003, 1, 6), this.silver)

    // The hook, around its own bend (origin; the eye is HOOK above it): an open ring, a shank, an eye.
    const bend = new THREE.Mesh(new THREE.TorusGeometry(0.032, 0.009, 8, 20, Math.PI * 1.55), this.red)
    bend.rotation.z = Math.PI * 0.6 // opening at the top, on one side, where the latch would be
    bend.position.y = 0.032
    const shank = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, HOOK - 0.09, 8), this.red)
    shank.position.set(0.032, 0.032 + (HOOK - 0.09) / 2, 0)
    const eye = new THREE.Mesh(new THREE.TorusGeometry(0.014, 0.006, 6, 16), this.red)
    eye.position.set(0.016, HOOK - 0.014, 0)
    this.hook.add(bend, shank, eye)

    this.group.add(...this.straps, this.bar, this.hook, this.cable)
  }

  /** Hang the rigging from where the straps meet the robot (world points, on top of the torso). */
  updateRigging(left: THREE.Vector3, right: THREE.Vector3) {
    const [barL, barR, apex, hookEye] = this.v
    barL.copy(left).addScaledVector(UP, DROP)
    barR.copy(right).addScaledVector(UP, DROP)
    apex.addVectors(barL, barR).multiplyScalar(0.5).addScaledVector(UP, TRIANGLE)
    hookEye.copy(apex).addScaledVector(UP, HOOK)

    span(this.straps[0], left, barL)
    span(this.straps[1], right, barR)
    span(this.straps[2], barL, apex)
    span(this.straps[3], barR, apex)
    span(this.bar, barL, barR, 1 + (2 * BAR_OVERHANG) / Math.max(barL.distanceTo(barR), 0.01))
    this.hook.position.copy(apex)
    span(this.cable, hookEye, this.tip)
  }

  /** 1 = solid, 0 = gone (hidden, so it costs nothing). */
  setOpacity(opacity: number) {
    this.group.visible = opacity > 0
    for (const m of this.materials) {
      m.opacity = opacity
      m.depthWrite = opacity === 1 // a half-faded part shouldn't hide what's behind it
    }
  }

  get visible(): boolean {
    return this.group.visible
  }
  // No dispose(): it lives in the scene, and RobotScene.dispose() frees every mesh there.
}

const scratch = new THREE.Vector3()

// Stretch a 1 m, Y-long mesh from a to b (stretch > 1 makes it longer at both ends).
function span(mesh: THREE.Object3D, a: THREE.Vector3, b: THREE.Vector3, stretch = 1) {
  const along = scratch.subVectors(b, a)
  const length = along.length()
  mesh.scale.y = Math.max(length, 0.001) * stretch
  if (length > 0) mesh.quaternion.setFromUnitVectors(UP, along.divideScalar(length))
  mesh.position.addVectors(a, b).multiplyScalar(0.5)
}
