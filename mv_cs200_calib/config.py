from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CameraConfig:
    sdk_python_path: str | None
    device_index: int
    exposure_time_us: float | None
    gain: float | None
    width: int | None
    height: int | None
    offset_x: int | None
    offset_y: int | None
    pixel_format: str
    packet_size_auto: bool
    trigger_mode: str


@dataclass(frozen=True)
class CaptureConfig:
    output_dir: Path
    count: int
    interval_s: float
    prefix: str
    manual_confirm: bool


@dataclass(frozen=True)
class CharucoConfig:
    squares_x: int
    squares_y: int
    square_length_m: float
    marker_length_m: float
    dictionary: str
    min_corners: int


@dataclass(frozen=True)
class CalibrationConfig:
    images_dir: Path
    output_txt: Path


@dataclass(frozen=True)
class AppConfig:
    camera: CameraConfig
    capture: CaptureConfig
    charuco: CharucoConfig
    calibration: CalibrationConfig


def _optional_int(value: Any) -> int | None:
    return None if value is None else int(value)


def _optional_float(value: Any) -> float | None:
    return None if value is None else float(value)


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    base_dir = config_path.resolve().parent

    camera = raw.get("camera", {})
    capture = raw.get("capture", {})
    charuco = raw.get("charuco", {})
    calibration = raw.get("calibration", {})

    return AppConfig(
        camera=CameraConfig(
            sdk_python_path=camera.get("sdk_python_path"),
            device_index=int(camera.get("device_index", 0)),
            exposure_time_us=_optional_float(camera.get("exposure_time_us")),
            gain=_optional_float(camera.get("gain")),
            width=_optional_int(camera.get("width")),
            height=_optional_int(camera.get("height")),
            offset_x=_optional_int(camera.get("offset_x")),
            offset_y=_optional_int(camera.get("offset_y")),
            pixel_format=str(camera.get("pixel_format", "BayerRG8")),
            packet_size_auto=bool(camera.get("packet_size_auto", True)),
            trigger_mode=str(camera.get("trigger_mode", "Off")),
        ),
        capture=CaptureConfig(
            output_dir=_resolve_path(base_dir, capture.get("output_dir", "data/images")),
            count=int(capture.get("count", 25)),
            interval_s=float(capture.get("interval_s", 0.5)),
            prefix=str(capture.get("prefix", "charuco")),
            manual_confirm=bool(capture.get("manual_confirm", True)),
        ),
        charuco=CharucoConfig(
            squares_x=int(charuco["squares_x"]),
            squares_y=int(charuco["squares_y"]),
            square_length_m=float(charuco["square_length_m"]),
            marker_length_m=float(charuco["marker_length_m"]),
            dictionary=str(charuco.get("dictionary", "DICT_4X4_50")),
            min_corners=int(charuco.get("min_corners", 12)),
        ),
        calibration=CalibrationConfig(
            images_dir=_resolve_path(base_dir, calibration.get("images_dir", "data/images")),
            output_txt=_resolve_path(base_dir, calibration.get("output_txt", "output/camera_intrinsics.txt")),
        ),
    )


def _resolve_path(base_dir: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path
