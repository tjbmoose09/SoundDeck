"""Core Audio hardware abstraction layer for default devices, volume and mute."""
import ctypes as C
from contextlib import nullcontext

audio_session = nullcontext
core = C.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
U = C.c_uint32


def four(value):
    return int.from_bytes(value.encode("ascii"), "big")


class Address(C.Structure):
    _fields_ = [("selector", U), ("scope", U), ("element", U)]


P = C.POINTER(Address)
core.AudioObjectGetPropertyDataSize.argtypes = [U, P, U, C.c_void_p, C.POINTER(U)]
core.AudioObjectGetPropertyData.argtypes = [U, P, U, C.c_void_p, C.POINTER(U), C.c_void_p]
core.AudioObjectSetPropertyData.argtypes = [U, P, U, C.c_void_p, U, C.c_void_p]
core.AudioObjectIsPropertySettable.argtypes = [U, P, C.POINTER(C.c_ubyte)]
cf.CFStringGetCString.argtypes = [C.c_void_p, C.c_void_p, C.c_long, U]
cf.CFStringGetCString.restype = C.c_ubyte
cf.CFRelease.argtypes = [C.c_void_p]
cf.CFRelease.restype = None


def address(key, scope="glob", element=0):
    return Address(four(key), four(scope), element)


def data(obj, addr, kind):
    value = kind()
    size = U(C.sizeof(value))
    if core.AudioObjectGetPropertyData(obj, C.byref(addr), 0, None, C.byref(size), C.byref(value)):
        return None
    return value


def size_of(obj, addr):
    size = U()
    if core.AudioObjectGetPropertyDataSize(obj, C.byref(addr), 0, None, C.byref(size)):
        return 0
    return size.value


def string(obj, key):
    ptr = data(obj, address(key), C.c_void_p)
    if not ptr or not ptr.value:
        return ""
    try:
        out = C.create_string_buffer(4096)
        return out.value.decode("utf8") if cf.CFStringGetCString(ptr, out, len(out), 0x08000100) else ""
    finally:
        cf.CFRelease(ptr)


def objects(flow):
    addr = address("dev#")
    ids = data(1, addr, U * (size_of(1, addr) // C.sizeof(U)))
    stream = address("stm#", "inpt" if flow else "outp")
    return [(i, string(i, "uid "), string(i, "lnam")) for i in ids or [] if size_of(i, stream)]


def devices(enum, flow):
    return [{"id": uid, "name": name} for _, uid, name in objects(flow) if uid]


def default_ids(enum, flow):
    obj = data(1, address("dIn " if flow else "dOut"), U)
    return [None, (string(obj.value, "uid ") or None) if obj and obj.value else None]


def write(obj, addr, value):
    if core.AudioObjectSetPropertyData(obj, C.byref(addr), 0, None, C.sizeof(value), C.byref(value)):
        raise OSError("Core Audio could not change that device control.")


def set_default(flow, uid):
    for number, device, _ in objects(flow):
        if uid == device:
            write(1, address("dIn " if flow else "dOut"), U(number))
            return
    raise ValueError("The selected device is unavailable.")


def controls(obj, flow, action):
    scope = "inpt" if flow else "outp"
    kind = C.c_float if action == "volume" else U
    values = []
    for element in (0, 1, 2):
        addr = address("volm" if action == "volume" else "mute", scope, element)
        value = data(obj, addr, kind)
        writable = C.c_ubyte()
        if value is None or core.AudioObjectIsPropertySettable(obj, C.byref(addr), C.byref(writable)) or not writable.value:
            continue
        values.append((addr, value.value))
        if element == 0:
            break
    return values


def read_state(enum, output_override=None):
    result = {}
    for flow, name in enumerate(("output", "input")):
        rows = objects(flow)
        uid = output_override if not flow and output_override else default_ids(enum, flow)[1]
        obj = next((i for i,u,_ in rows if u == uid), 0)
        levels = [v for _,v in controls(obj, flow, "volume")] if obj else []
        mute = [v for _,v in controls(obj, flow, "mute")] if obj else []
        result[name] = {"default": uid, "devices": [{"id": u, "name": n} for _,u,n in rows],
                        "volume": round(100*sum(levels)/len(levels)) if levels else None,
                        "muted": all(mute) if mute else None, "peak": None}
    return result


def change(enum, channel, action, value, expected, output_override=None):
    flow = int(channel == "input")
    if action == "device":
        return set_default(flow, value)
    uid = output_override if not flow and output_override else default_ids(enum, flow)[1]
    obj = next((i for i,u,_ in objects(flow) if u == uid), None)
    if obj is None or uid != expected:
        raise ValueError("The device changed. Try again.")
    targets = controls(obj, flow, action)
    if not targets:
        raise ValueError("This device uses a hardware control for that setting.")
    for addr, _ in targets:
        write(obj, addr, C.c_float(value/100) if action == "volume" else U(value))
