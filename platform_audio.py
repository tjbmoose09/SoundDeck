"""Endpoint operations shared by the HTTP controller and the processing engine."""
import sys

if sys.platform == "win32":
    import audio as backend
    BUS_NAME = "Loop-back 1/2 (Audient EVO4)"
elif sys.platform == "darwin":
    import mac_audio as backend
    BUS_NAME = "BlackHole 2ch"
else:
    import linux_audio as backend
    BUS_NAME = "SoundDeck EQ"

audio_session = backend.audio_session
devices = backend.devices
default_ids = backend.default_ids
read_state = backend.read_state
change = backend.change


def set_role(enum, endpoint, role):
    if sys.platform == "win32":
        import ctypes as C
        with backend.owned(backend.create(backend.POLICY, backend.POLICY_IID)) as policy:
            backend.call(policy, 13, (C.c_wchar_p, C.c_int), endpoint, role)
    else:
        backend.set_default(0, endpoint)


def name_for(enum, endpoint):
    if sys.platform == "win32":
        with backend.open_device(enum, endpoint) as device:
            return backend.device_name(device)
    return next((d["name"] for d in devices(enum, 0) if d["id"] == endpoint), endpoint)
