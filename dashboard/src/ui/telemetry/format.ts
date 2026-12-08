// Number formatting for the Telemetry tab. Display only: nothing here decides whether a value is good.

const DEG_PER_RAD = 180 / Math.PI

/** "—" for a missing value (null: before data, or NaN/inf from the robot), else fixed digits. */
export function num(x: number | null | undefined, digits = 2): string {
  return x === null || x === undefined ? '—' : x.toFixed(digits)
}

/** Radians shown as degrees. */
export function deg(rad: number | null | undefined, digits = 1): string {
  return rad === null || rad === undefined ? '—' : (rad * DEG_PER_RAD).toFixed(digits)
}

/** Radians for a hover title: "0.1234 rad". */
export function radTitle(rad: number | null | undefined, unit = 'rad'): string {
  return rad === null || rad === undefined ? 'no value' : `${rad.toFixed(4)} ${unit}`
}

/** A list of numbers, "—" for each missing one. */
export function list(values: readonly (number | null)[], digits = 0): string {
  return values.length ? values.map((v) => num(v, digits)).join(' · ') : '—'
}

/** motorstate / error bits as hex: "0x0". */
export function hex(x: number): string {
  return `0x${x.toString(16).toUpperCase()}`
}

/** Seconds since something: "0.3 s", or "—". */
export function age(s: number | null | undefined): string {
  return s === null || s === undefined ? '—' : `${s.toFixed(1)} s`
}
