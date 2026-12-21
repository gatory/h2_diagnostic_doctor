"""A live 3D map from the head stereo camera that keeps every picture and gets fuller as the camera moves.

Each pair -> depth -> placed where the camera was (Open3D odometry) -> added into one map (mapping.py).
The window shows the map (redrawn every few pictures) and the camera's path in red. Close the window or press
Ctrl-C to stop; the map is saved as a .ply in bridge/outputs/stereo_depth/. Reads only: never commands the robot.

    # live from the Thor's relay; robot standing still: the map fills in and gets less noisy
    uv run --with opencv-python --with open3d python features/stereo_depth/live_map.py --still
    # live, robot walked slowly with the remote; --record keeps the pairs to rebuild the map later
    uv run --with opencv-python --with open3d python features/stereo_depth/live_map.py --record
    # rebuild from a recorded walk, at the desk
    uv run --with opencv-python --with open3d python features/stereo_depth/live_map.py --replay outputs/stereo_depth/<date>_<time>_walk

Move slowly: the two eyes aren't taken at the same instant, so fast moves give bad depth and a lost camera.
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from depth import compute_depth, make_matcher
from depth_view import SAVE_DIR, THOR_RELAY, rectifier_for
from pair_files import PairWriter, read_pairs
from pointcloud import PointCloud, write_ply
from relay_frames import RelayPair

REDRAW_EVERY = 5                 # pictures between two redraws of the map (reading the map's dots takes time)
MAX_EYE_GAP_MS = 40.0            # live pairs whose eyes arrived further apart than this are skipped


class Window:
    """Open3D window: the map's dots, the camera's path, an axes marker at the start (red forward, green left)."""

    def __init__(self):
        import open3d as o3d
        self.o3d = o3d
        self.view = o3d.visualization.Visualizer()
        self.view.create_window("head stereo live map", 1280, 800)
        self.cloud = o3d.geometry.PointCloud()
        self.path = o3d.geometry.LineSet()
        self.view.add_geometry(o3d.geometry.TriangleMesh.create_coordinate_frame(size=0.3))
        self.view.add_geometry(self.cloud)
        self.view.add_geometry(self.path)
        self.view.get_render_option().point_size = 2.0
        self._first = True

    def draw(self, points: np.ndarray, colours: np.ndarray, path: np.ndarray) -> None:
        o3d = self.o3d
        self.cloud.points = o3d.utility.Vector3dVector(points)
        self.cloud.colors = o3d.utility.Vector3dVector(colours)
        if len(path) >= 2:
            self.path.points = o3d.utility.Vector3dVector(path)
            self.path.lines = o3d.utility.Vector2iVector([[i, i + 1] for i in range(len(path) - 1)])
            self.path.paint_uniform_color([1, 0, 0])
        self.view.update_geometry(self.cloud)
        self.view.update_geometry(self.path)
        if self._first and len(points):
            self.view.reset_view_point(True)
            control = self.view.get_view_control()
            control.set_up([0, 0, 1])
            control.set_front([-1, 0, 0.4])
            self._first = False

    def alive(self) -> bool:
        running = self.view.poll_events()
        self.view.update_renderer()
        return running

    def close(self) -> None:
        self.view.destroy_window()


def live_pairs(relay: str, max_gap_ms: float):
    """(left, right, t_s, eye_gap_ms) for each new live pair; pairs with eyes too far apart are counted, not given."""
    pair = RelayPair(relay)
    print(f"reading {relay}/head/0 and /head/1")
    started, last = time.monotonic(), None
    try:
        while True:
            if pair.error():
                sys.exit(pair.error())
            newest = pair.newest()
            if newest is None or (newest[0].arrived_s, newest[1].arrived_s) == last:
                time.sleep(0.005)
                yield None
                continue
            left, right = newest
            last = (left.arrived_s, right.arrived_s)
            gap_ms = 1000 * abs(left.arrived_s - right.arrived_s)
            if gap_ms > max_gap_ms:
                yield "skipped"
                continue
            yield left.image, right.image, left.arrived_s - started, gap_ms
    finally:
        pair.close()


def replayed_pairs(folder: Path):
    for left, right, t_s in read_pairs(folder):
        yield left, right, t_s, 0.0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--relay", default=THOR_RELAY, help=f"camera relay address (default {THOR_RELAY})")
    parser.add_argument("--replay", type=Path, metavar="FOLDER", help="a walk saved with --record, instead of the relay")
    parser.add_argument("--record", action="store_true", help="also save every pair used, to rebuild the map later")
    parser.add_argument("--still", action="store_true",
                        help="the camera doesn't move: skip odometry, only fill in and average the map")
    parser.add_argument("--no-window", action="store_true", help="no 3D window; only save the map at the end")
    parser.add_argument("--max-eye-gap-ms", type=float, default=MAX_EYE_GAP_MS,
                        help=f"skip live pairs whose eyes arrived further apart (default {MAX_EYE_GAP_MS:.0f})")
    parser.add_argument("--fov", type=float, default=90.0, help="degrees of view kept when straightening (default 90)")
    parser.add_argument("--width", type=int, default=640, help="width of the straightened pictures (default 640)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    from mapping import Mapper   # needs open3d: imported here so --help works without it

    pairs = replayed_pairs(args.replay) if args.replay else live_pairs(args.relay, args.max_eye_gap_ms)
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    writer = PairWriter(SAVE_DIR / f"{stamp}_walk") if args.record and not args.replay else None
    window = None if args.no_window else Window()
    matcher, rectifier, mapper = make_matcher(), None, None
    added = lost = skipped = 0
    started = time.monotonic()
    try:
        for item in pairs:
            if window and not window.alive():
                break
            if item is None:
                continue
            if item == "skipped":
                skipped += 1
                continue
            left_image, right_image, t_s, gap_ms = item
            if rectifier is None:
                rectifier = rectifier_for(left_image, args)
                mapper = Mapper(rectifier.size, rectifier.focal_px, still=args.still)
            if writer:
                writer.write(left_image, right_image, t_s, gap_ms)
            left, right = rectifier.straighten(left_image, right_image)
            depth = compute_depth(matcher, left, right, rectifier.focal_px, rectifier.baseline_m)
            step = mapper.add(left, depth.depth_m)
            added += step.added
            lost += step.lost
            if (added + lost) % REDRAW_EVERY == 0:
                points, colours = mapper.points()
                if window:
                    window.draw(points, colours, mapper.path_robot())
                where = step.pose[:3, 3]
                rate = (added + lost) / max(time.monotonic() - started, 1e-6)
                print(f"\r{added} added, {lost} lost, {skipped} skipped (eyes apart) | {len(points):,} dots | "
                      f"camera at {where[2]:+.2f} fwd {-where[0]:+.2f} left {-where[1]:+.2f} up m | {rate:.1f} pairs/s",
                      end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        if writer:
            writer.close()
            print(f"recorded {writer.count} pairs in {writer.folder}")
        if mapper is not None:
            points, colours = mapper.points()
            path = SAVE_DIR / f"{stamp}_map.ply"
            write_ply(path, PointCloud(points.astype(np.float32), (colours * 255).round().astype(np.uint8)))
            print(f"map: {len(points):,} dots from {added} pictures ({lost} lost), saved {path}")
        if window:
            window.close()


if __name__ == "__main__":
    main()
