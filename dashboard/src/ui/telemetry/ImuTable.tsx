// The pelvis IMU (inside LowState_) and the torso IMU as two columns of one box: the name on top, then
// that IMU's roll and pitch as a bubble level, then every value as a bar from the middle plus the number
// (angles in degrees, radians on hover). A tilt, or the two disagreeing, shows without reading a number.
// The roll and pitch rows take checkup's colour when its IMU agreement rule ("IMU roll" / "IMU pitch")
// has a finding: it compares the two IMUs through the waist joints.

import type { Imu } from '../../bridge/protocol'
import type { FindingIndex } from './findingIndex'
import { edge, withFinding } from './findingIndex'
import { deg, num, radTitle } from './format'
import { CenterBar, Level, Unknown } from './marks'
import { guessTitle } from './unknowns'

// label, then per IMU: bar + number. gap-x-6 between the two IMUs' columns comes from the wider gap class.
const COLS = 'grid grid-cols-[7rem_minmax(3rem,1fr)_3.5rem_minmax(3rem,1fr)_3.5rem] gap-x-4'
const AXES = ['x', 'y', 'z']
const DEG = 180 / Math.PI
const RING_DEG = 10 // the level's outer ring

// `scale`: the bar is full at ± this much, in the value's own unit (rad, rad/s, m/s²). Drawing scales, not limits.
type Row = { label: string; subject?: string; scale: number; get: (imu: Imu) => number | null; show: (v: number | null) => string; title?: (v: number | null) => string }

const ROWS: Row[] = [
  ...['roll', 'pitch', 'yaw'].map((axis, i): Row => ({
    label: `${axis} °`,
    subject: axis === 'yaw' ? undefined : `IMU ${axis}`,
    scale: axis === 'yaw' ? Math.PI : 30 / DEG,
    get: (imu) => imu.rpy[i] ?? null,
    show: (v) => deg(v),
    title: (v) => radTitle(v),
  })),
  ...AXES.map((axis, i): Row => ({ label: `gyro ${axis} °/s`, scale: 60 / DEG, get: (imu) => imu.gyro[i] ?? null, show: (v) => deg(v), title: (v) => radTitle(v, 'rad/s') })),
  ...AXES.map((axis, i): Row => ({ label: `accel ${axis} m/s²`, scale: 12, get: (imu) => imu.accel[i] ?? null, show: (v) => num(v) })),
]

const toDeg = (rad: number | null | undefined) => (rad === null || rad === undefined ? null : rad * DEG)

export function ImuTable({ pelvis, torso, findings }: { pelvis: Imu | null; torso: Imu | null; findings: FindingIndex }) {
  const imus: [string, Imu | null][] = [
    ['Pelvis', pelvis],
    ['Torso', torso],
  ]
  return (
    <div className="rounded-xs bg-tint py-3 text-sm tabular-nums">
      {/* Names on top, one per column */}
      <div className={`${COLS} border-l-[3px] border-l-transparent px-3`}>
        <span />
        {imus.map(([name, imu]) => (
          <span key={name} className="col-span-2 text-center text-[15px] font-medium text-on-surface">
            {name}
            {!imu && <span className="ml-2 text-sm font-normal text-placeholder">no message yet</span>}
          </span>
        ))}
      </div>
      {/* Each IMU's level, above its own column */}
      <div
        className={`${COLS} items-center border-l-[3px] border-l-transparent px-3 py-2`}
        title={`Dot right = roll +, dot down = pitch +. Outer ring = ${RING_DEG}°, inner = ${RING_DEG / 2}°.`}
      >
        <span className="text-xs text-placeholder">
          level
          <br />
          ring = {RING_DEG}°
        </span>
        {imus.map(([name, imu]) => (
          <span key={name} className="col-span-2 grid place-items-center">
            <Level rollDeg={toDeg(imu?.rpy[0])} pitchDeg={toDeg(imu?.rpy[1])} ringDeg={RING_DEG} />
          </span>
        ))}
      </div>
      {ROWS.map((row) => {
        const found = row.subject ? findings.get(row.subject) : undefined
        return (
          <div key={row.label} title={withFinding(row.label, found)} className={`${COLS} items-center px-3 py-1 text-on-surface ${edge(found)}`}>
            <span className="text-placeholder">{row.label}</span>
            {imus.map(([name, imu]) => {
              const v = imu ? row.get(imu) : null
              return (
                // `contents`: the bar and the number sit straight in the row's grid
                <span key={name} className="contents" title={row.title?.(v)}>
                  <CenterBar value={v} scale={row.scale} />
                  <span className="text-right">{row.show(v)}</span>
                </span>
              )
            })}
          </div>
        )
      })}
      <div className={`${COLS} px-3 py-1 text-on-surface ${edge(undefined)}`}>
        <span className="whitespace-nowrap text-placeholder">
          temperature
          <Unknown title={guessTitle('imuTemp')} />
        </span>
        <span className="col-span-2 text-right">{pelvis?.temperature ?? '—'}</span>
        <span className="col-span-2 text-right">{torso?.temperature ?? '—'}</span>
      </div>
    </div>
  )
}
