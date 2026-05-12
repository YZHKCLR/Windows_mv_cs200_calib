from __future__ import annotations

import sys
from ctypes import POINTER, byref, c_ubyte, cast, memset, sizeof
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

from .config import CameraConfig

if TYPE_CHECKING:
    import numpy as np


class HikrobotSdkError(RuntimeError):
    pass


def _cstring(value: Any) -> str:
    if isinstance(value, bytes):
        return value.split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
    if isinstance(value, (list, tuple)):
        return bytes(value).split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
    return str(value)


def _load_mvs_modules(sdk_python_path: str | None) -> tuple[ModuleType, ModuleType, ModuleType | None]:
    if sdk_python_path:
        sdk_path = Path(sdk_python_path)
        if not sdk_path.exists():
            raise HikrobotSdkError(f"MVS Python path does not exist: {sdk_path}")
        sys.path.insert(0, str(sdk_path))

    try:
        import CameraParams_header as camera_params  # type: ignore
        import MvCameraControl_class as mvs  # type: ignore
    except ImportError as exc:
        raise HikrobotSdkError(
            "Cannot import MVS Python SDK. Set camera.sdk_python_path in config.json to the folder "
            "containing MvCameraControl_class.py."
        ) from exc

    try:
        import PixelType_header as pixel_types  # type: ignore
    except ImportError:
        pixel_types = None

    return mvs, camera_params, pixel_types


def _check(ret: int, action: str) -> None:
    if ret != 0:
        raise HikrobotSdkError(f"{action} failed, ret=0x{ret & 0xFFFFFFFF:08x}")


def _device_name(device_info: Any, mvs: ModuleType) -> str:
    if getattr(device_info, "nTLayerType", None) == mvs.MV_GIGE_DEVICE:
        info = device_info.SpecialInfo.stGigEInfo
        user_name = _cstring(info.chUserDefinedName)
        model_name = _cstring(info.chModelName)
        ip = getattr(info, "nCurrentIp", 0)
        ip_text = ".".join(str((ip >> shift) & 0xFF) for shift in (24, 16, 8, 0)) if ip else "unknown-ip"
        return f"{user_name or model_name} ({ip_text})"

    if hasattr(device_info.SpecialInfo, "stUsb3VInfo"):
        info = device_info.SpecialInfo.stUsb3VInfo
        user_name = _cstring(info.chUserDefinedName)
        model_name = _cstring(info.chModelName)
        return user_name or model_name

    return "Unknown camera"


class HikrobotCamera:
    def __init__(self, config: CameraConfig):
        self.config = config
        self.mvs, self.camera_params, self.pixel_types = _load_mvs_modules(config.sdk_python_path)
        self.camera = self.mvs.MvCamera()
        self._opened = False
        self._grabbing = False

    @classmethod
    def list_devices(cls, config: CameraConfig) -> list[str]:
        mvs, camera_params, _ = _load_mvs_modules(config.sdk_python_path)
        device_list = camera_params.MV_CC_DEVICE_INFO_LIST()
        memset(byref(device_list), 0, sizeof(device_list))
        layer_type = mvs.MV_GIGE_DEVICE | mvs.MV_USB_DEVICE
        _check(mvs.MvCamera.MV_CC_EnumDevices(layer_type, device_list), "Enum devices")

        devices = []
        for index in range(device_list.nDeviceNum):
            device_info = cast(device_list.pDeviceInfo[index], POINTER(camera_params.MV_CC_DEVICE_INFO)).contents
            devices.append(f"[{index}] {_device_name(device_info, mvs)}")
        return devices

    def open(self) -> None:
        device_list = self.camera_params.MV_CC_DEVICE_INFO_LIST()
        memset(byref(device_list), 0, sizeof(device_list))
        layer_type = self.mvs.MV_GIGE_DEVICE | self.mvs.MV_USB_DEVICE
        _check(self.mvs.MvCamera.MV_CC_EnumDevices(layer_type, device_list), "Enum devices")
        if device_list.nDeviceNum == 0:
            raise HikrobotSdkError("No MVS camera found.")
        if self.config.device_index < 0 or self.config.device_index >= device_list.nDeviceNum:
            raise HikrobotSdkError(f"device_index {self.config.device_index} out of range.")

        device_info = cast(
            device_list.pDeviceInfo[self.config.device_index],
            POINTER(self.camera_params.MV_CC_DEVICE_INFO),
        ).contents
        _check(self.camera.MV_CC_CreateHandle(device_info), "Create handle")
        _check(self.camera.MV_CC_OpenDevice(self.mvs.MV_ACCESS_Exclusive, 0), "Open device")
        self._opened = True

        if self.config.packet_size_auto and device_info.nTLayerType == self.mvs.MV_GIGE_DEVICE:
            packet_size = self.camera.MV_CC_GetOptimalPacketSize()
            if packet_size > 0:
                self.camera.MV_CC_SetIntValue("GevSCPSPacketSize", packet_size)

        self.apply_basic_settings()

    def apply_basic_settings(self) -> None:
        if self.config.trigger_mode.lower() == "off":
            self.camera.MV_CC_SetEnumValue("TriggerMode", 0)
        elif self.config.trigger_mode.lower() == "on":
            self.camera.MV_CC_SetEnumValue("TriggerMode", 1)

        for node, value in (
            ("Width", self.config.width),
            ("Height", self.config.height),
            ("OffsetX", self.config.offset_x),
            ("OffsetY", self.config.offset_y),
        ):
            if value is not None:
                _check(self.camera.MV_CC_SetIntValue(node, int(value)), f"Set {node}")

        if self.config.exposure_time_us is not None:
            self.camera.MV_CC_SetEnumValue("ExposureAuto", 0)
            _check(self.camera.MV_CC_SetFloatValue("ExposureTime", float(self.config.exposure_time_us)), "Set ExposureTime")

        if self.config.gain is not None:
            self.camera.MV_CC_SetEnumValue("GainAuto", 0)
            _check(self.camera.MV_CC_SetFloatValue("Gain", float(self.config.gain)), "Set Gain")

        self._set_pixel_format()

    def _set_pixel_format(self) -> None:
        if not self.config.pixel_format:
            return

        if hasattr(self.camera, "MV_CC_SetEnumValueByString"):
            ret = self.camera.MV_CC_SetEnumValueByString("PixelFormat", self.config.pixel_format)
            if ret != 0:
                print(
                    f"Warning: Set PixelFormat={self.config.pixel_format} failed, "
                    f"ret=0x{ret & 0xFFFFFFFF:08x}; using current camera pixel format."
                )
            else:
                return
            return

        pixel_type = self._pixel_type_by_name(self.config.pixel_format)
        if pixel_type is None:
            raise HikrobotSdkError(
                f"SDK does not support setting PixelFormat by string, and no constant was found for "
                f"{self.config.pixel_format}."
            )
        ret = self.camera.MV_CC_SetEnumValue("PixelFormat", pixel_type)
        if ret != 0:
            print(
                f"Warning: Set PixelFormat={self.config.pixel_format} failed, "
                f"ret=0x{ret & 0xFFFFFFFF:08x}; using current camera pixel format."
            )

    def _pixel_type_by_name(self, pixel_format: str) -> int | None:
        constant_names = [
            f"PixelType_Gvsp_{pixel_format}",
            f"PixelType_Gvsp_{pixel_format}_Packed",
        ]
        for module in (self.pixel_types, self.camera_params, self.mvs):
            if module is None:
                continue
            for constant_name in constant_names:
                if hasattr(module, constant_name):
                    return int(getattr(module, constant_name))
        return None

    def start(self) -> None:
        _check(self.camera.MV_CC_StartGrabbing(), "Start grabbing")
        self._grabbing = True

    def stop(self) -> None:
        if self._grabbing:
            self.camera.MV_CC_StopGrabbing()
            self._grabbing = False

    def close(self) -> None:
        self.stop()
        if self._opened:
            self.camera.MV_CC_CloseDevice()
            self.camera.MV_CC_DestroyHandle()
            self._opened = False

    def __enter__(self) -> "HikrobotCamera":
        self.open()
        self.start()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def grab_bgr(self, timeout_ms: int = 1000) -> "np.ndarray":
        import cv2
        import numpy as np

        frame = self.camera_params.MV_FRAME_OUT()
        memset(byref(frame), 0, sizeof(frame))
        _check(self.camera.MV_CC_GetImageBuffer(frame, timeout_ms), "Get image buffer")

        try:
            info = frame.stFrameInfo
            width = int(info.nWidth)
            height = int(info.nHeight)
            buffer_size = width * height * 3
            dst = (c_ubyte * buffer_size)()

            convert_param = self.camera_params.MV_CC_PIXEL_CONVERT_PARAM_EX()
            memset(byref(convert_param), 0, sizeof(convert_param))
            convert_param.nWidth = width
            convert_param.nHeight = height
            convert_param.pSrcData = frame.pBufAddr
            convert_param.nSrcDataLen = info.nFrameLen
            convert_param.enSrcPixelType = info.enPixelType
            convert_param.pDstBuffer = dst
            convert_param.nDstBufferSize = buffer_size
            convert_param.enDstPixelType = self._rgb8_pixel_type()

            if hasattr(self.camera, "MV_CC_ConvertPixelTypeEx"):
                ret = self.camera.MV_CC_ConvertPixelTypeEx(convert_param)
            else:
                ret = self.camera.MV_CC_ConvertPixelType(convert_param)
            _check(ret, "Convert pixel type")

            rgb_image = np.frombuffer(dst, dtype=np.uint8).reshape((height, width, 3)).copy()
            return cv2.cvtColor(rgb_image, cv2.COLOR_RGB2BGR)
        finally:
            self.camera.MV_CC_FreeImageBuffer(frame)

    def _rgb8_pixel_type(self) -> int:
        for module in (self.pixel_types, self.camera_params, self.mvs):
            if module is not None and hasattr(module, "PixelType_Gvsp_RGB8_Packed"):
                return int(getattr(module, "PixelType_Gvsp_RGB8_Packed"))
        return 0x02180014


def save_png(image: "np.ndarray", path: Path) -> None:
    import cv2

    path.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(path), image)
    if not ok:
        raise IOError(f"Failed to write image: {path}")
