"""Depth from a straightened pair: match each left pixel to the right picture, then distance = f * B / shift.

The matching is OpenCV's semi-global block matching (StereoSGBM): classic, no model, no GPU.
It finds nothing on plain surfaces (a white wall has no detail to match), so expect holes there.
"""

from dataclasses import dataclass

import cv2
import numpy as np

# Matching tries shifts of 0 .. MAX_DISPARITY_PX - 1 pixels. The largest shift sets the nearest
# distance it can see: at the default 640 x 496, 90° view, about 0.27 m.
MAX_DISPARITY_PX = 64
BLOCK_PX = 5                     # size of the patch compared between the eyes
NEAREST_SHOWN_M = 0.3            # colour scale of the depth picture
FARTHEST_SHOWN_M = 5.0
CLICK_PATCH_PX = 7               # a clicked distance is the median over this square


@dataclass(frozen=True)
class DepthResult:
    disparity_px: np.ndarray      # float32, NaN where nothing matched
    depth_m: np.ndarray           # float32, NaN where nothing matched


def make_matcher() -> cv2.StereoSGBM:
    return cv2.StereoSGBM_create(
        minDisparity=0,
        numDisparities=MAX_DISPARITY_PX,
        blockSize=BLOCK_PX,
        P1=8 * 3 * BLOCK_PX ** 2,       # OpenCV's usual smoothness settings for colour pictures
        P2=32 * 3 * BLOCK_PX ** 2,
        uniquenessRatio=10,
        speckleWindowSize=100,
        speckleRange=2,
        disp12MaxDiff=1,
        mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
    )


def compute_depth(matcher: cv2.StereoSGBM, left: np.ndarray, right: np.ndarray,
                  focal_px: float, baseline_m: float) -> DepthResult:
    # SGBM answers in sixteenths of a pixel, and with a value below the minimum where it found no match.
    raw = matcher.compute(left, right).astype(np.float32) / 16.0
    disparity = np.where(raw > 0, raw, np.nan).astype(np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        depth = (focal_px * baseline_m / disparity).astype(np.float32)
    return DepthResult(disparity, depth)


def colour_depth(depth_m: np.ndarray) -> np.ndarray:
    """Near = red, far = blue, no match = black."""
    clipped = np.clip(np.nan_to_num(depth_m, nan=FARTHEST_SHOWN_M), NEAREST_SHOWN_M, FARTHEST_SHOWN_M)
    scale = 255 * (FARTHEST_SHOWN_M - clipped) / (FARTHEST_SHOWN_M - NEAREST_SHOWN_M)
    picture = cv2.applyColorMap(scale.astype(np.uint8), cv2.COLORMAP_TURBO)
    picture[np.isnan(depth_m)] = 0
    return picture


def depth_at(depth_m: np.ndarray, x: int, y: int) -> float | None:
    """The median distance around (x, y), ignoring holes; None if the whole patch is a hole."""
    half = CLICK_PATCH_PX // 2
    patch = depth_m[max(0, y - half):y + half + 1, max(0, x - half):x + half + 1]
    found = patch[~np.isnan(patch)]
    return float(np.median(found)) if found.size else None
