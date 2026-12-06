"""Windows Core Audio endpoint control."""

import ctypes as C
from contextlib import contextmanager
from uuid import UUID


class GUID(C.Structure):
    _fields_ = [("bytes", C.c_ubyte * 16)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(UUID(value).bytes_le)


class PropertyKey(C.Structure):
    _fields_ = [("format", GUID), ("pid", C.c_uint32)]


class PropVariant(C.Structure):
    _fields_ = [("type", C.c_uint16), ("reserved", C.c_uint16 * 3),
                ("value", C.c_void_p), ("extra", C.c_void_p)]


ole = C.OleDLL("ole32")
ole.CoTaskMemFree.argtypes = [C.c_void_p]
ole.CoTaskMemFree.restype = None
ole.CoUninitialize.restype = None

ENUMERATOR = "bcde0395-e52f-467c-8e3d-c4579291692e"
ENUMERATOR_IID = "a95664d2-9614-4f35-a746-de8db63617e6"
VOLUME_IID = "5cdf2c82-841e-4546-9722-0cf74078229a"
METER_IID = "c02216f6-8c67-4b5b-9d00-d008e73e0064"
POLICY = "870af99c-171d-4f9e-af0d-e63df40c2bc9"
POLICY_IID = "f8679f50-850a-41cf-9c72-430f290290c8"
FRIENDLY_NAME = PropertyKey(GUID.parse("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)
FLOWS = {"output": 0, "input": 1}


def method(obj, slot, result, types, *args):
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    return C.WINFUNCTYPE(result, C.c_void_p, *types)(table[slot])(obj, *args)


def call(obj, slot, types, *args):
    result = method(obj, slot, C.c_long, types, *args)
    if result < 0:
        raise OSError(f"Windows audio returned 0x{result & 0xffffffff:08X}")


def get(obj, slot, value_type, types=(), args=()):
    value = value_type()
    call(obj, slot, (*types, C.POINTER(value_type)), *args, C.byref(value))
    return value


@contextmanager
def owned(obj):
    try:
        yield obj
    finally:
        method(obj, 2, C.c_ulong, ())


def create(clsid, iid):
    obj = C.c_void_p()
    ole.CoCreateInstance(C.byref(GUID.parse(clsid)), None, 1,
                         C.byref(GUID.parse(iid)), C.byref(obj))
    return obj


@contextmanager
def audio_session():
    ole.CoInitializeEx(None, 0)
    try:
        with owned(create(ENUMERATOR, ENUMERATOR_IID)) as enumerator:
            yield enumerator
    finally:
        ole.CoUninitialize()


def device_id(device):
    pointer = get(device, 5, C.c_void_p)
    try:
        return C.wstring_at(pointer)
    finally:
        ole.CoTaskMemFree(pointer)


def device_name(device):
    with owned(get(device, 4, C.c_void_p, (C.c_uint,), (0,))) as store:
        prop = get(store, 5, PropVariant, (C.POINTER(PropertyKey),),
                   (C.byref(FRIENDLY_NAME),))
        try:
            return C.wstring_at(prop.value) if prop.type == 31 and prop.value else device_id(device)
        finally:
            ole.PropVariantClear(C.byref(prop))


def devices(enumerator, flow):
    with owned(get(enumerator, 3, C.c_void_p, (C.c_int, C.c_uint), (flow, 1))) as collection:
        count = get(collection, 3, C.c_uint).value
        result = []
        for index in range(count):
            with owned(get(collection, 4, C.c_void_p, (C.c_uint,), (index,))) as device:
                result.append({"id": device_id(device), "name": device_name(device)})
        return sorted(result, key=lambda device: device["name"].casefold())


def default_ids(enumerator, flow):
    ids = []
    for role in range(3):
        device = C.c_void_p()
        result = method(enumerator, 4, C.c_long,
                        (C.c_int, C.c_int, C.POINTER(C.c_void_p)),
                        flow, role, C.byref(device))
        if result == -2147023728:  # HRESULT_FROM_WIN32(ERROR_NOT_FOUND)
            ids.append(None)
            continue
        if result < 0:
            raise OSError(f"Could not read audio default (0x{result & 0xffffffff:08X})")
        with owned(device):
            ids.append(device_id(device))
    return ids


def open_device(enumerator, endpoint_id):
    return owned(get(enumerator, 5, C.c_void_p, (C.c_wchar_p,), (endpoint_id,)))


def activate(device, iid):
    return owned(get(device, 3, C.c_void_p,
                     (C.POINTER(GUID), C.c_uint, C.c_void_p),
                     (C.byref(GUID.parse(iid)), 23, None)))


def read_state(enumerator, output_override=None):
    result = {}
    for channel, flow in FLOWS.items():
        entries = devices(enumerator, flow)
        default = output_override if channel == "output" and output_override else default_ids(enumerator, flow)[1]
        state = {"devices": entries, "default": default, "volume": None, "muted": None, "peak": None}
        if default:
            with open_device(enumerator, default) as device:
                try:
                    with activate(device, VOLUME_IID) as volume:
                        state["volume"] = round(100 * get(volume, 9, C.c_float).value)
                        state["muted"] = bool(get(volume, 15, C.c_int).value)
                except OSError:
                    pass
                try:
                    with activate(device, METER_IID) as meter:
                        state["peak"] = get(meter, 3, C.c_float).value
                except OSError:
                    pass
        result[channel] = state
    return result


def change(enumerator, channel, action, value, expected_device, output_override=None):
    flow = FLOWS[channel]
    previous = default_ids(enumerator, flow)
    if action == "device":
        if value not in {device["id"] for device in devices(enumerator, flow)}:
            raise ValueError("That audio device is no longer available.")
        with owned(create(POLICY, POLICY_IID)) as policy:
            changed = []
            try:
                for role, old in enumerate(previous):
                    if old != value:
                        call(policy, 13, (C.c_wchar_p, C.c_int), value, role)
                        changed.append(role)
            except OSError:
                for role in reversed(changed):
                    if previous[role]:
                        call(policy, 13, (C.c_wchar_p, C.c_int), previous[role], role)
                raise
        return

    endpoint = output_override if channel == "output" and output_override else previous[1]
    if not endpoint or endpoint != expected_device:
        raise ValueError("The default audio device changed. Try again.")
    with open_device(enumerator, endpoint) as device, activate(device, VOLUME_IID) as volume:
        if action == "volume":
            call(volume, 7, (C.c_float, C.c_void_p), value / 100, None)
        else:
            call(volume, 14, (C.c_int, C.c_void_p), value, None)
