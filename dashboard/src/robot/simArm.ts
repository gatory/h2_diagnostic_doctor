// Mime's simulated arm (docs/mime.md): while Mime tracks someone, the robot's own left arm on the 3D
// view shows their arm instead of the robot's, and the view is tagged "Simulation". These are the
// joints it takes over, and the arm's chain for Mime's solver, read from the loaded URDF so it can't
// disagree with the model.
//
//   armChain(robot)   // the 5 joints from the torso out, with their angle-0 places, axes and limits

import type * as THREE from 'three'
import type { URDFJoint, URDFRobot } from 'urdf-loader'
import type { Chain } from '../ui/mime/retarget'

/** The arm from the torso out: the four the solver turns, then the wrist roll joint (only where the
 *  wrist is). */
export const CHAIN_JOINTS = [
  'left_shoulder_pitch_joint',
  'left_shoulder_roll_joint',
  'left_shoulder_yaw_joint',
  'left_elbow_joint',
  'left_wrist_roll_joint',
] as const

/** Every joint Mime takes over from telemetry: the four solved, and the wrist's three held at 0. */
export const SIM_JOINTS = [...CHAIN_JOINTS.slice(0, 4), 'left_wrist_roll_joint', 'left_wrist_pitch_joint', 'left_wrist_yaw_joint']

// urdf-loader keeps a joint's angle-0 place in these once it has been turned (not in its types).
type Turnable = URDFJoint & { origPosition?: THREE.Vector3 | null; origQuaternion?: THREE.Quaternion | null }

export function armChain(robot: URDFRobot): Chain {
  return CHAIN_JOINTS.map((name) => {
    const joint = robot.joints[name] as Turnable | undefined
    if (!joint) throw new Error(`no ${name} in the URDF`)
    return {
      name,
      position: (joint.origPosition ?? joint.position).clone(),
      quaternion: (joint.origQuaternion ?? joint.quaternion).clone(),
      axis: joint.axis.clone(),
      lower: Number(joint.limit.lower),
      upper: Number(joint.limit.upper),
    }
  })
}
