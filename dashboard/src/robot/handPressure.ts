// The pressure view: each Dex5 pressure pad's reading glows on the palm side of the hand, at the pad's
// place (a landmark on a finger segment or the palm). Pad level only: the snapshot has one number per
// pad (Hand.pad_max, the highest of its cells), so each pad is one glow, brightest at its landmark.
//
// Which slot is where is a GUESS (docs/robot_findings.md, unknowns.ts 'pads'): 15 pads, 16 slots, of
// which 15 use 6 cells and slot 14 uses 4. Read as: 3 slots per finger (index, middle, ring, pinky:
// tip, pad, root), then the thumb (tip, pad: the spec has no thumb root), then the palm's 2x5 grid
// split over slots 14 (4 cells) and 15 (6 cells), drawn as one palm glow (the brighter of the two).
// In the curl test (limit_test_141937, left hand) slots 1, 4, 7, 10 rose most, every third: fits the
// 3-per-finger guess, not yet which part each is. To confirm: press one pad at a time.
//
// The readings have no zero (they rest between about -30 and +60 and drift), so a glow is the reading
// above the lowest one seen since the view was turned on, on a drawing scale (PRESSURE_FULL), not a limit.
// Colours: a heat map (HEAT, inferno-like: the palm's black, purple, red, orange, pale yellow), the
// user's choice (2026-12-10). It isn't a checkup verdict even where it's red; the pressure view's
// scale next to its toggle says so.

import * as THREE from 'three'
import type { URDFRobot } from 'urdf-loader'
import type { Side } from './dexHands'

/** Counts above resting at which a glow is full white. A drawing scale, not a limit. */
export const PRESSURE_FULL = 300

const SUFFIX: Record<Side, string> = { left: 'L', right: 'R' }

// Slot -> the Dex5 link it sits on (side suffix added by linkName). The guess above.
const PAD_LINK: string[] = [
  ...[2, 3, 4, 5].flatMap((finger) => [`Link_${finger}4`, `Link_${finger}3`, `Link_${finger}2`]), // tip, pad, root
  'Link_14', // thumb tip
  'Link_13', // thumb pad
  'palm',
  'palm',
]

function linkName(link: string, side: Side): string {
  if (link === 'palm') return side === 'left' ? 'base_link00L' : 'base_link00' // the right one has no suffix
  return link + SUFFIX[side]
}

// How far a glow reaches from its landmark (m): a finger segment's whole pad, half the palm.
const REACH = { finger: 0.03, palm: 0.05 }
/** The heat map's stops, from no pressure (the palm's own black) to full; also drawn as the scale. */
export const HEAT = ['#1c1d20', '#57106e', '#bc3754', '#f98e09', '#fcffa4']

// HEAT sampled at 256 levels, mixed in sRGB (as drawn in the scale), stored in three.js's linear colours.
const RAMP: THREE.Color[] = Array.from({ length: 256 }, (_, i) => {
  const x = (i / 255) * (HEAT.length - 1)
  const k = Math.min(HEAT.length - 2, Math.floor(x))
  const a = new THREE.Color().setStyle(HEAT[k], THREE.SRGBColorSpace).convertLinearToSRGB()
  const b = new THREE.Color().setStyle(HEAT[k + 1], THREE.SRGBColorSpace).convertLinearToSRGB()
  return a.lerp(b, x - k).convertSRGBToLinear()
})

type Spot = {
  geometry: THREE.BufferGeometry
  colors: THREE.BufferAttribute
  slots: number[] // the pads on this link (the palm has two)
  vertices: Uint32Array // the palm-side vertices the glow reaches
  weights: Float32Array // 0..1 each, 1 at the landmark
  level: number // last drawn, 0..1
}

/**
 * Builds the glows on one hand, after paintHand() (it uses its two groups: 0 outside, 1 palm side)
 * and before posing (landmarks are found in the load pose). The palm side gets its own material,
 * coloured per vertex; while the view is off every vertex keeps `base`, so it looks like before.
 */
export class HandPressure {
  private spots: Spot[] = []
  private baseline: (number | null)[] = []
  private active = false
  private material: THREE.MeshStandardMaterial
  private base: THREE.Color

  constructor(hand: URDFRobot, side: Side, inside: THREE.MeshStandardMaterial) {
    this.base = inside.color.clone()
    this.material = new THREE.MeshStandardMaterial({
      color: 0xffffff, // the colour is all in the vertices
      roughness: inside.roughness,
      metalness: inside.metalness,
      vertexColors: true,
    })
    const slotsOf = new Map<string, number[]>()
    PAD_LINK.forEach((link, slot) => {
      const name = linkName(link, side)
      slotsOf.set(name, [...(slotsOf.get(name) ?? []), slot])
    })

    hand.traverse((obj) => {
      if (!(obj instanceof THREE.Mesh) || !Array.isArray(obj.material)) return
      const geometry = obj.geometry as THREE.BufferGeometry
      const colors = new THREE.BufferAttribute(new Float32Array(geometry.getAttribute('position').count * 3), 3)
      for (let i = 0; i < colors.count; i++) colors.setXYZ(i, this.base.r, this.base.g, this.base.b)
      geometry.setAttribute('color', colors)
      obj.material = [obj.material[0], this.material]

      const link = linkOf(obj)
      const slots = link ? slotsOf.get(link) : undefined
      const insideGroup = geometry.groups[1]
      if (!slots || !insideGroup || insideGroup.count === 0) return
      // The landmark: the middle of this link's palm-side surface, in the mesh's own frame.
      const position = geometry.getAttribute('position')
      const first = insideGroup.start
      const end = insideGroup.start + insideGroup.count
      const centre = new THREE.Vector3()
      const p = new THREE.Vector3()
      for (let i = first; i < end; i++) centre.add(p.fromBufferAttribute(position, i))
      centre.divideScalar(insideGroup.count)
      const reach = PAD_LINK[slots[0]] === 'palm' ? REACH.palm : REACH.finger
      const vertices: number[] = []
      const weights: number[] = []
      for (let i = first; i < end; i++) {
        const t = 1 - p.fromBufferAttribute(position, i).distanceTo(centre) / reach
        if (t <= 0) continue
        vertices.push(i)
        weights.push(t * t * (3 - 2 * t)) // soft edge
      }
      this.spots.push({ geometry, colors, slots, vertices: Uint32Array.from(vertices), weights: Float32Array.from(weights), level: 0 })
    })
  }

  /** Turn the glows on (starting a new resting baseline) or off (back to plain black). */
  setActive(on: boolean) {
    if (on === this.active) return
    this.active = on
    this.baseline = []
    for (const spot of this.spots) this.paint(spot, 0)
  }

  /** The newest pad readings (Hand.pad_max, by slot). Ignored while off. */
  update(pads: (number | null)[]) {
    if (!this.active) return
    pads.forEach((v, slot) => {
      if (v === null) return
      const low = this.baseline[slot]
      if (low == null || v < low) this.baseline[slot] = v
    })
    for (const spot of this.spots) {
      let level = 0
      for (const slot of spot.slots) {
        const v = pads[slot]
        const low = this.baseline[slot]
        if (v != null && low != null) level = Math.max(level, Math.min(1, (v - low) / PRESSURE_FULL))
      }
      if (Math.abs(level - spot.level) > 0.005) this.paint(spot, level)
    }
  }

  private paint(spot: Spot, level: number) {
    spot.level = level
    const { colors, vertices, weights } = spot
    // Hottest at the landmark, cooling towards the glow's edge; 0 is the palm's own black.
    for (let k = 0; k < vertices.length; k++) {
      const c = level * weights[k] > 0 ? RAMP[Math.round(level * weights[k] * 255)] : this.base
      colors.setXYZ(vertices[k], c.r, c.g, c.b)
    }
    colors.needsUpdate = true
  }
}

/** The URDF link a mesh belongs to (its nearest link ancestor's name). */
function linkOf(obj: THREE.Object3D): string | null {
  for (let o: THREE.Object3D | null = obj; o; o = o.parent) {
    if ((o as THREE.Object3D & { isURDFLink?: boolean }).isURDFLink) return o.name
  }
  return null
}
