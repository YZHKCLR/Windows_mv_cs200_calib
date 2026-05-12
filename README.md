# MV-CS200-10GM Charuco Calibration

Python project for connecting a Hikrobot/MVS MV-CS200-10GM camera, setting basic parameters, capturing Charuco board PNG images, and calibrating camera intrinsics.

## 1. Install

Install Hikrobot MVS SDK first. Then create a Python environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy the example config:

```powershell
Copy-Item config.example.json config.json
```

Edit `camera.sdk_python_path` so it points to the MVS Python import folder that contains `MvCameraControl_class.py`.

## 2. Commands

Generate the Charuco board PNG from the same config you will use for calibration:

```powershell
python -m mv_cs200_calib make-board --config config.json --output output/charuco_board.png
```

List cameras:

```powershell
python -m mv_cs200_calib list-cameras --config config.json
```

Capture Charuco PNG images:

```powershell
python -m mv_cs200_calib capture --config config.json
```

By default, capture waits for manual confirmation before every image. Adjust the board pose, then press Enter. Type `q` to stop early. To capture automatically at `interval_s`, set `capture.manual_confirm` to `false` in `config.json`.

Calibrate from captured PNG images:

```powershell
python -m mv_cs200_calib calibrate --config config.json
```

Capture and then calibrate:

```powershell
python -m mv_cs200_calib run --config config.json
```

The calibration result is written to `output/camera_intrinsics.txt` by default.

After installing the package with `pip install -e .`, you can also use:

```powershell
mv-cs200-calib list-cameras --config config.json
```

## Notes

- `squares_x` and `squares_y` are the number of chessboard squares, not inner corners.
- `square_length_m` and `marker_length_m` must match the printed board.
- Use 15-30 sharp images from different positions, tilts, and distances.
- For GigE cameras, keep the camera and NIC in the same subnet and use the MVS tool first if the camera IP needs configuration.
- Install `opencv-contrib-python`; the plain `opencv-python` package does not include the ArUco/Charuco module.
- If `list-cameras` cannot import the MVS SDK, check that `camera.sdk_python_path` points to the folder containing `MvCameraControl_class.py`.
