// The Dex5 hands: one URDF per side (public/renders/dex5_hands/), mounted on the H2's hand links
// in place of the H2 URDF's rigid hand mesh, and posed from the bridge's hand motors by name.
//
// Joint names: the Dex5 URDF numbers its fingers 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky
// (2 is the one beside the thumb), with four joints each, from the palm out. The bridge's slot
// names (robot/joints.py HAND_JOINTS) map one to one. The URDF's limits match the spec's, and the
// recordings of 2026-11-26 use the URDF's signs too (thumb_base_bend: left 0..-1.8, right
// 0..+1.8, like Roll_12L / Roll_12R), so q goes in unchanged. Not checked yet: the knuckle_swing
// sign (it mirrors between the two URDFs), and whether knuckle_swing / knuckle_bend are swapped.

import * as THREE from 'three'

export type Side = 'left' | 'right'
export const SIDES: Side[] = ['left', 'right']

const SUFFIX: Record<Side, string> = { left: 'L', right: 'R' }

export const HAND_URDF: Record<Side, string> = {
  left: '/renders/dex5_hands/Dex5-URDF-L/Dex5-URDF-L.urdf',
  right: '/renders/dex5_hands/Dex5-URDF-R/Dex5-URDF-R.urdf',
}

/** The H2 link each hand is mounted on (its own rigid hand mesh is hidden). */
export const MOUNT_LINK: Record<Side, string> = { left: 'left_hand_link', right: 'right_hand_link' }

const FINGER_NUMBER: Record<string, number> = { thumb: 1, index: 2, middle: 3, ring: 4, pinky: 5 }

// Bridge joint (after the finger name) -> the URDF joint's prefix and number within the finger.
const FINGER_JOINT: Record<string, [string, number]> = {
  knuckle_swing: ['Roll_', 1],
  knuckle_bend: ['Pitch_', 2],
  mid_bend: ['Pitch_', 3],
  tip_bend: ['Pitch_', 4],
}
const THUMB_JOINT: Record<string, [string, number]> = {
  base_swing: ['Yaw_', 1],
  base_bend: ['Roll_', 2],
  mid_bend: ['Pitch_', 3],
  tip_bend: ['Pitch_', 4],
}

/** "index_knuckle_bend" on the left -> "Pitch_22L". Null for a name it doesn't know. */
export function dexJointName(bridgeName: string, side: Side): string | null {
  const [finger, ...rest] = bridgeName.split('_')
  const n = FINGER_NUMBER[finger]
  const joint = (finger === 'thumb' ? THUMB_JOINT : FINGER_JOINT)[rest.join('_')]
  if (!n || !joint) return null
  const name = `${joint[0]}${n}${joint[1]}${SUFFIX[side]}`
  return name === 'Roll_41L' ? 'Link_41L' : name // the left URDF misnames this one joint
}

// Where the hand sits on the H2's hand link. In the H2's zero pose the forearms point forward and
// the hand links' axes line up with the robot's (x forward, y left, z up); the link's origin is
// the wrist's flat end. The Dex5's own axes: fingers along +y, spread along x (index side +x),
// palm facing -z (left) / +z (right). Mounted fingers forward, index (and thumb) up, palms facing
// in, the Dex5's x/y/z go to the H2's z/x/y. Same turn for both sides, since the two URDFs are
// mirror images in z.
const TURN = new THREE.Matrix4().makeBasis(
  new THREE.Vector3(0, 0, 1), // Dex5 x -> H2 z
  new THREE.Vector3(1, 0, 0), // Dex5 y -> H2 x
  new THREE.Vector3(0, 1, 0), // Dex5 z -> H2 y
)
// The middle of the Dex5's mounting plate (the back face of base_link00, measured from its mesh),
// which goes on the wrist's end.
const PLATE: Record<Side, THREE.Vector3> = {
  left: new THREE.Vector3(-0.023, -0.0398, 0.0136),
  right: new THREE.Vector3(-0.023, -0.0398, -0.0136),
}

/** Place a loaded hand in its mount link's frame. */
export function mountHand(hand: THREE.Object3D, side: Side) {
  hand.quaternion.setFromRotationMatrix(TURN)
  hand.position.copy(PLATE[side]).applyMatrix4(TURN).negate()
}

// Which way the palm faces in the Dex5's own axes (the fingers curl that way).
export const PALM: Record<Side, THREE.Vector3> = { left: new THREE.Vector3(0, 0, -1), right: new THREE.Vector3(0, 0, 1) }
// A triangle facing the palm side more than this (cosine) is "inside"; the rest, sides included, is
// the outside shell.
const INSIDE_COS = 0.2

/**
 * Colour a hand like the robot's: outside (the back and sides) in `outside`, the palm side of the
 * palm and fingers in `inside`. Each mesh's triangles are sorted into two material groups by which
 * way they face, judged in the hand's own frame in its load pose (fingers straight, all joints 0),
 * so call it before posing. The URDF's own materials are freed.
 */
export function paintHand(hand: THREE.Object3D, side: Side, outside: THREE.Material, inside: THREE.Material) {
  hand.updateMatrixWorld(true)
  const toHand = new THREE.Matrix4().copy(hand.matrixWorld).invert()
  const rel = new THREE.Matrix4()
  const normalMatrix = new THREE.Matrix3()
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3()
  hand.traverse((obj) => {
    if (!(obj instanceof THREE.Mesh)) return
    const old = obj.material as THREE.Material
    const geometry = (obj.geometry as THREE.BufferGeometry).index
      ? (obj.geometry as THREE.BufferGeometry).toNonIndexed()
      : (obj.geometry as THREE.BufferGeometry)
    normalMatrix.getNormalMatrix(rel.multiplyMatrices(toHand, obj.matrixWorld))
    const position = geometry.getAttribute('position')
    const triangles = position.count / 3
    const isInside: boolean[] = []
    for (let t = 0; t < triangles; t++) {
      a.fromBufferAttribute(position, 3 * t)
      b.fromBufferAttribute(position, 3 * t + 1)
      c.fromBufferAttribute(position, 3 * t + 2)
      n.subVectors(c, b).cross(a.sub(b)).applyMatrix3(normalMatrix).normalize()
      isInside.push(n.dot(PALM[side]) > INSIDE_COS)
    }
    // Reorder the triangles: outside ones first, then inside, one group each.
    const order = [...isInside.keys()].sort((x, y) => Number(isInside[x]) - Number(isInside[y]))
    const outsideCount = isInside.filter((x) => !x).length
    for (const name of Object.keys(geometry.attributes)) {
      const attr = geometry.getAttribute(name) as THREE.BufferAttribute
      const size = attr.itemSize * 3 // values per triangle
      const sorted = new (attr.array.constructor as Float32ArrayConstructor)(attr.array.length)
      order.forEach((from, to) => sorted.set(attr.array.subarray(from * size, (from + 1) * size), to * size))
      geometry.setAttribute(name, new THREE.BufferAttribute(sorted, attr.itemSize, attr.normalized))
    }
    geometry.clearGroups()
    geometry.addGroup(0, outsideCount * 3, 0)
    geometry.addGroup(outsideCount * 3, (triangles - outsideCount) * 3, 1)
    if (geometry !== obj.geometry) obj.geometry.dispose()
    obj.geometry = geometry
    obj.material = [outside, inside]
    old.dispose()
  })
}
