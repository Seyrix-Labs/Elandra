#!/usr/bin/env python3
"""Report Vulkan devices and DMA-BUF import extensions using libvulkan."""

from __future__ import annotations

import ctypes
import ctypes.util
import json


class ApplicationInfo(ctypes.Structure):
    _fields_ = [
        ("s_type", ctypes.c_int),
        ("p_next", ctypes.c_void_p),
        ("application_name", ctypes.c_char_p),
        ("application_version", ctypes.c_uint32),
        ("engine_name", ctypes.c_char_p),
        ("engine_version", ctypes.c_uint32),
        ("api_version", ctypes.c_uint32),
    ]


class InstanceCreateInfo(ctypes.Structure):
    _fields_ = [
        ("s_type", ctypes.c_int),
        ("p_next", ctypes.c_void_p),
        ("flags", ctypes.c_uint32),
        ("application_info", ctypes.POINTER(ApplicationInfo)),
        ("enabled_layer_count", ctypes.c_uint32),
        ("enabled_layer_names", ctypes.POINTER(ctypes.c_char_p)),
        ("enabled_extension_count", ctypes.c_uint32),
        ("enabled_extension_names", ctypes.POINTER(ctypes.c_char_p)),
    ]


class ExtensionProperties(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char * 256), ("spec_version", ctypes.c_uint32)]


class PhysicalDeviceProperties(ctypes.Union):
    _fields_ = [("alignment", ctypes.c_uint64), ("data", ctypes.c_ubyte * 1024)]


def main() -> int:
    library = ctypes.util.find_library("vulkan")
    if not library:
        raise SystemExit("libvulkan was not found")
    vk = ctypes.CDLL(library)
    vk.vkCreateInstance.argtypes = [
        ctypes.POINTER(InstanceCreateInfo), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
    ]
    vk.vkCreateInstance.restype = ctypes.c_int32
    vk.vkEnumeratePhysicalDevices.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_void_p)
    ]
    vk.vkEnumeratePhysicalDevices.restype = ctypes.c_int32
    vk.vkGetPhysicalDeviceProperties.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    vk.vkEnumerateDeviceExtensionProperties.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ExtensionProperties),
    ]
    vk.vkEnumerateDeviceExtensionProperties.restype = ctypes.c_int32
    vk.vkDestroyInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

    app = ApplicationInfo(0, None, b"elandra-vulkan-probe", 1, b"Elandra", 1, 1 << 22)
    create = InstanceCreateInfo(1, None, 0, ctypes.pointer(app), 0, None, 0, None)
    instance = ctypes.c_void_p()
    result = vk.vkCreateInstance(ctypes.byref(create), None, ctypes.byref(instance))
    if result != 0:
        raise SystemExit(f"vkCreateInstance failed: {result}")
    try:
        count = ctypes.c_uint32()
        result = vk.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), None)
        if result != 0:
            raise SystemExit(f"vkEnumeratePhysicalDevices failed: {result}")
        devices = (ctypes.c_void_p * count.value)()
        result = vk.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), devices)
        if result != 0:
            raise SystemExit(f"vkEnumeratePhysicalDevices failed: {result}")

        output = []
        required = {
            "VK_KHR_external_memory_fd",
            "VK_EXT_external_memory_dma_buf",
            "VK_EXT_image_drm_format_modifier",
        }
        for device in devices:
            properties = PhysicalDeviceProperties()
            vk.vkGetPhysicalDeviceProperties(device, ctypes.byref(properties))
            raw = bytes(properties.data)
            name = raw[20:276].split(b"\0", 1)[0].decode(errors="replace")
            vendor_id = int.from_bytes(raw[8:12], "little")
            device_id = int.from_bytes(raw[12:16], "little")
            device_type = int.from_bytes(raw[16:20], "little")
            extension_count = ctypes.c_uint32()
            result = vk.vkEnumerateDeviceExtensionProperties(
                device, None, ctypes.byref(extension_count), None
            )
            if result != 0:
                raise SystemExit(f"vkEnumerateDeviceExtensionProperties failed: {result}")
            extensions = (ExtensionProperties * extension_count.value)()
            result = vk.vkEnumerateDeviceExtensionProperties(
                device, None, ctypes.byref(extension_count), extensions
            )
            if result != 0:
                raise SystemExit(f"vkEnumerateDeviceExtensionProperties failed: {result}")
            names = {item.name.decode() for item in extensions}
            output.append(
                {
                    "name": name,
                    "vendor_id": f"0x{vendor_id:04x}",
                    "device_id": f"0x{device_id:04x}",
                    "device_type": device_type,
                    "dma_buf_extensions": {name: name in names for name in sorted(required)},
                }
            )
        print(json.dumps({"libvulkan": library, "devices": output}, indent=2))
        return 0
    finally:
        vk.vkDestroyInstance(instance, None)


if __name__ == "__main__":
    raise SystemExit(main())
