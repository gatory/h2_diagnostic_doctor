// MediaPipe Pose in the browser, for Mime (docs/mime.md): one person's landmarks for each new webcam
// frame. Everything runs here (WebAssembly, on the GPU when it can); no picture leaves the computer.
//
//   const tracker = await PoseTracker.create()
//   const result = tracker.detect(video, performance.now())   // null: no new frame since last time
//   tracker.close()
//
// The WebAssembly files are bundled from the npm package. The model (~9 MB) comes from
// dashboard/public/mediapipe/ when `npm run models` has put it there, otherwise from Google's model
// storage (needs the internet once; the browser caches it).

import { PoseLandmarker } from '@mediapipe/tasks-vision'
import wasmLoaderPath from '@mediapipe/tasks-vision/vision_wasm_internal.js?url'
import wasmBinaryPath from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url'
import type { Landmark } from './retarget'

const LOCAL_MODEL = '/mediapipe/pose_landmarker_full.task'
const REMOTE_MODEL =
  'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task'

export type PoseResult = {
  world: Landmark[] // metres around the hips: what the retargeting uses
  image: Landmark[] // 0..1 across the picture: what's drawn over the video
}

export class PoseTracker {
  private lastVideoTime = -1
  private landmarker: PoseLandmarker

  private constructor(landmarker: PoseLandmarker) {
    this.landmarker = landmarker
  }

  static async create(): Promise<PoseTracker> {
    const model = (await exists(LOCAL_MODEL)) ? LOCAL_MODEL : REMOTE_MODEL
    const options = (delegate: 'GPU' | 'CPU') => ({
      baseOptions: { modelAssetPath: model, delegate },
      runningMode: 'VIDEO' as const,
      numPoses: 1,
    })
    const fileset = { wasmLoaderPath, wasmBinaryPath }
    try {
      return new PoseTracker(await PoseLandmarker.createFromOptions(fileset, options('GPU')))
    } catch (err) {
      console.warn(`Mime: no GPU for the pose tracker, using the CPU (${String(err)})`)
      return new PoseTracker(await PoseLandmarker.createFromOptions(fileset, options('CPU')))
    }
  }

  /** The person in the video's current frame, or null if the frame hasn't changed since the last
   *  call (or no one is in it: then `world` is empty). */
  detect(video: HTMLVideoElement, nowMs: number): PoseResult | null {
    if (video.readyState < 2 || video.currentTime === this.lastVideoTime) return null
    this.lastVideoTime = video.currentTime
    const result = this.landmarker.detectForVideo(video, nowMs)
    return { world: result.worldLandmarks[0] ?? [], image: result.landmarks[0] ?? [] }
  }

  close() {
    this.landmarker.close()
  }
}

/** Whether the dev server has this file (a missing file in public/ comes back as index.html). */
async function exists(url: string): Promise<boolean> {
  try {
    const response = await fetch(url, { method: 'HEAD' })
    return response.ok && !(response.headers.get('content-type') ?? '').includes('text/html')
  } catch {
    return false
  }
}
