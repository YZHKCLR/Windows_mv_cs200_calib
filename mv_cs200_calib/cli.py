from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path

from .config import load_config


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]


def list_cameras(config_path: Path) -> None:
    from .camera_hikrobot import HikrobotCamera

    config = load_config(config_path)
    devices = HikrobotCamera.list_devices(config.camera)
    if not devices:
        print("No camera found.")
        return
    for device in devices:
        print(device)


def capture_images(config_path: Path) -> None:
    from .camera_hikrobot import HikrobotCamera, save_png

    config = load_config(config_path)
    output_dir = config.capture.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    with HikrobotCamera(config.camera) as camera:
        print(f"Capturing {config.capture.count} PNG images to {output_dir}")
        for index in range(config.capture.count):
            if config.capture.manual_confirm:
                answer = input(
                    f"[{index + 1}/{config.capture.count}] Adjust the board, then press Enter to capture "
                    "or type q to stop: "
                ).strip()
                if answer.lower() in {"q", "quit", "exit"}:
                    print("Capture stopped by user.")
                    break

            image = camera.grab_bgr()
            path = output_dir / f"{config.capture.prefix}_{index + 1:03d}_{_timestamp()}.png"
            save_png(image, path)
            print(f"[{index + 1}/{config.capture.count}] {path}")
            if not config.capture.manual_confirm and index + 1 < config.capture.count:
                time.sleep(config.capture.interval_s)


def calibrate(config_path: Path) -> None:
    from .calibration import calibrate_charuco_images, write_intrinsics_txt

    config = load_config(config_path)
    result = calibrate_charuco_images(config.calibration.images_dir, config.charuco)
    write_intrinsics_txt(result, config.calibration.output_txt)
    print(f"RMS reprojection error: {result.rms:.6f}")
    print(f"Valid images: {result.valid_images}/{result.total_images}")
    print(f"Intrinsics written to: {config.calibration.output_txt}")


def make_board(config_path: Path, output_png: Path, pixels_per_square: int) -> None:
    from .calibration import save_charuco_board_png

    config = load_config(config_path)
    save_charuco_board_png(config.charuco, output_png, pixels_per_square=pixels_per_square)
    print(f"Charuco board written to: {output_png}")


def run_all(config_path: Path) -> None:
    capture_images(config_path)
    calibrate(config_path)


def build_parser() -> argparse.ArgumentParser:
    config_parent = argparse.ArgumentParser(add_help=False)
    config_parent.add_argument("--config", default=argparse.SUPPRESS, type=Path, help="Path to JSON config file")

    parser = argparse.ArgumentParser(description="MV-CS200-10GM Charuco calibration")
    parser.add_argument("--config", default="config.json", type=Path, help="Path to JSON config file")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list-cameras", parents=[config_parent], help="List available MVS cameras")
    subparsers.add_parser("capture", parents=[config_parent], help="Capture PNG images from the camera")
    subparsers.add_parser("calibrate", parents=[config_parent], help="Calibrate camera intrinsics from images")
    subparsers.add_parser("run", parents=[config_parent], help="Capture images and calibrate")

    board_parser = subparsers.add_parser("make-board", parents=[config_parent], help="Generate a Charuco board PNG")
    board_parser.add_argument("--output", type=Path, default=Path("output/charuco_board.png"))
    board_parser.add_argument("--pixels-per-square", type=int, default=200)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "list-cameras":
        list_cameras(args.config)
    elif args.command == "capture":
        capture_images(args.config)
    elif args.command == "calibrate":
        calibrate(args.config)
    elif args.command == "run":
        run_all(args.config)
    elif args.command == "make-board":
        make_board(args.config, args.output, args.pixels_per_square)
    else:
        parser.error(f"Unknown command: {args.command}")
