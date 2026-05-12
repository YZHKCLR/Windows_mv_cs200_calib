from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .config import CharucoConfig


@dataclass(frozen=True)
class CalibrationResult:
    rms: float
    camera_matrix: np.ndarray
    distortion_coefficients: np.ndarray
    image_size: tuple[int, int]
    valid_images: int
    total_images: int


def require_cv2_aruco():
    if not hasattr(cv2, "aruco"):
        raise RuntimeError(
            "OpenCV ArUco module is unavailable. Install opencv-contrib-python, not plain opencv-python."
        )
    return cv2.aruco


def create_charuco_board(config: CharucoConfig):
    aruco = require_cv2_aruco()
    dictionary_id = getattr(aruco, config.dictionary, None)
    if dictionary_id is None:
        raise ValueError(f"Unsupported ArUco dictionary: {config.dictionary}")

    dictionary = aruco.getPredefinedDictionary(dictionary_id)
    size = (config.squares_x, config.squares_y)

    if hasattr(aruco, "CharucoBoard"):
        return aruco.CharucoBoard(
            size,
            config.square_length_m,
            config.marker_length_m,
            dictionary,
        )

    return aruco.CharucoBoard_create(
        config.squares_x,
        config.squares_y,
        config.square_length_m,
        config.marker_length_m,
        dictionary,
    )


def _detect_charuco(gray: np.ndarray, board):
    aruco = require_cv2_aruco()
    dictionary = board.getDictionary() if hasattr(board, "getDictionary") else board.dictionary

    if hasattr(aruco, "ArucoDetector"):
        detector_params = aruco.DetectorParameters()
        detector = aruco.ArucoDetector(dictionary, detector_params)
        marker_corners, marker_ids, _ = detector.detectMarkers(gray)
    else:
        detector_params = aruco.DetectorParameters_create()
        marker_corners, marker_ids, _ = aruco.detectMarkers(gray, dictionary, parameters=detector_params)

    if marker_ids is None or len(marker_ids) == 0:
        return None, None

    _, charuco_corners, charuco_ids = aruco.interpolateCornersCharuco(
        marker_corners,
        marker_ids,
        gray,
        board,
    )
    return charuco_corners, charuco_ids


def calibrate_charuco_images(images_dir: Path, config: CharucoConfig) -> CalibrationResult:
    aruco = require_cv2_aruco()
    board = create_charuco_board(config)
    image_paths = sorted(
        [
            *images_dir.glob("*.png"),
            *images_dir.glob("*.jpg"),
            *images_dir.glob("*.jpeg"),
            *images_dir.glob("*.bmp"),
        ]
    )
    if not image_paths:
        raise FileNotFoundError(f"No calibration images found in {images_dir}")

    all_corners: list[np.ndarray] = []
    all_ids: list[np.ndarray] = []
    image_size: tuple[int, int] | None = None

    for image_path in image_paths:
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            print(f"Skip unreadable image: {image_path}")
            continue

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        current_size = (gray.shape[1], gray.shape[0])
        if image_size is None:
            image_size = current_size
        elif image_size != current_size:
            print(f"Skip image with different size {current_size}: {image_path}")
            continue

        charuco_corners, charuco_ids = _detect_charuco(gray, board)
        if charuco_ids is None or charuco_corners is None or len(charuco_ids) < config.min_corners:
            found = 0 if charuco_ids is None else len(charuco_ids)
            print(f"Skip image with only {found} Charuco corners: {image_path}")
            continue

        all_corners.append(charuco_corners)
        all_ids.append(charuco_ids)
        print(f"Use {image_path.name}: {len(charuco_ids)} Charuco corners")

    if image_size is None:
        raise RuntimeError("No readable calibration images found.")
    if len(all_corners) < 3:
        raise RuntimeError(f"Need at least 3 valid images, got {len(all_corners)}.")

    rms, camera_matrix, distortion_coefficients, _, _ = aruco.calibrateCameraCharuco(
        charucoCorners=all_corners,
        charucoIds=all_ids,
        board=board,
        imageSize=image_size,
        cameraMatrix=None,
        distCoeffs=None,
    )

    return CalibrationResult(
        rms=float(rms),
        camera_matrix=camera_matrix,
        distortion_coefficients=distortion_coefficients,
        image_size=image_size,
        valid_images=len(all_corners),
        total_images=len(image_paths),
    )


def write_intrinsics_txt(result: CalibrationResult, output_txt: Path) -> None:
    output_txt.parent.mkdir(parents=True, exist_ok=True)
    dist = result.distortion_coefficients.reshape(-1)

    lines = [
        "Camera intrinsic calibration result",
        f"image_width = {result.image_size[0]}",
        f"image_height = {result.image_size[1]}",
        f"valid_images = {result.valid_images}",
        f"total_images = {result.total_images}",
        f"rms_reprojection_error = {result.rms:.10f}",
        "",
        "camera_matrix:",
    ]
    lines.extend(" ".join(f"{value:.12g}" for value in row) for row in result.camera_matrix)
    lines.append("")
    lines.append("distortion_coefficients:")
    lines.append(" ".join(f"{value:.12g}" for value in dist))
    lines.append("")
    lines.extend(
        [
            f"fx = {result.camera_matrix[0, 0]:.12g}",
            f"fy = {result.camera_matrix[1, 1]:.12g}",
            f"cx = {result.camera_matrix[0, 2]:.12g}",
            f"cy = {result.camera_matrix[1, 2]:.12g}",
        ]
    )

    output_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_charuco_board_png(config: CharucoConfig, output_png: Path, pixels_per_square: int = 200, margin_px: int = 40) -> None:
    board = create_charuco_board(config)
    width = config.squares_x * pixels_per_square
    height = config.squares_y * pixels_per_square

    if hasattr(board, "generateImage"):
        image = board.generateImage((width, height), marginSize=margin_px)
    else:
        image = board.draw((width, height), marginSize=margin_px)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(output_png), image)
    if not ok:
        raise IOError(f"Failed to write Charuco board image: {output_png}")
