"""The window of the app under test, seen from the X server of the test (no window manager).

    python3 window.py state   # prints "visible", "hidden" or "none"
    python3 window.py close   # asks the window to close, like its close button

Only the standard library and libX11, which the web engine needs anyway.
"""

import ctypes
import sys
from ctypes import byref, c_char_p, c_int, c_long, c_uint, c_ulong, c_void_p

TITLE = b"Anthology"
IS_VIEWABLE = 2
CLIENT_MESSAGE = 33

x11 = ctypes.CDLL("libX11.so.6")
x11.XOpenDisplay.restype = c_void_p
x11.XDefaultRootWindow.restype = c_ulong
x11.XDefaultRootWindow.argtypes = [c_void_p]
x11.XInternAtom.restype = c_ulong
x11.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
x11.XQueryTree.argtypes = [c_void_p, c_ulong] + [c_void_p] * 4
x11.XFetchName.argtypes = [c_void_p, c_ulong, c_void_p]
x11.XGetWMProtocols.argtypes = [c_void_p, c_ulong, c_void_p, c_void_p]
x11.XGetWindowAttributes.argtypes = [c_void_p, c_ulong, c_void_p]
x11.XSendEvent.argtypes = [c_void_p, c_ulong, c_int, c_long, c_void_p]
x11.XFlush.argtypes = [c_void_p]
x11.XFree.argtypes = [c_void_p]
# A window may disappear while the tree is read.
ERROR_HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
ignore = ERROR_HANDLER(lambda *_: 0)
x11.XSetErrorHandler(ignore)


class Attributes(ctypes.Structure):
    # XWindowAttributes up to map_state; the rest is room for what follows.
    _fields_ = [
        ("x", c_int), ("y", c_int), ("width", c_int), ("height", c_int),
        ("border_width", c_int), ("depth", c_int), ("visual", c_void_p), ("root", c_ulong),
        ("window_class", c_int), ("bit_gravity", c_int), ("win_gravity", c_int),
        ("backing_store", c_int), ("backing_planes", c_ulong), ("backing_pixel", c_ulong),
        ("save_under", c_int), ("colormap", c_ulong), ("map_installed", c_int),
        ("map_state", c_int), ("rest", c_long * 8),
    ]  # fmt: skip


class ClientMessage(ctypes.Structure):
    _fields_ = [
        ("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", c_void_p),
        ("window", c_ulong), ("message_type", c_ulong), ("format", c_int),
        ("data", c_long * 5), ("rest", c_long * 12),
    ]  # fmt: skip


def children(display: int, window: int) -> list[int]:
    root, parent, found, count = c_ulong(), c_ulong(), c_void_p(), c_uint()
    if not x11.XQueryTree(display, window, byref(root), byref(parent), byref(found), byref(count)):
        return []
    if not found.value:
        return []
    result = list((c_ulong * count.value).from_address(found.value))
    x11.XFree(found)
    return result


def windows(display: int) -> list[int]:
    """The windows of the app: titled, and able to be asked to close."""
    delete = x11.XInternAtom(display, b"WM_DELETE_WINDOW", 0)
    result = []
    for window in children(display, x11.XDefaultRootWindow(display)):
        name = c_char_p()
        if not x11.XFetchName(display, window, byref(name)) or name.value != TITLE:
            continue
        protocols, count = c_void_p(), c_int()
        if x11.XGetWMProtocols(display, window, byref(protocols), byref(count)):
            if delete in (c_ulong * count.value).from_address(protocols.value):
                result.append(window)
            x11.XFree(protocols)
    return result


def close(display: int, window: int) -> None:
    event = ClientMessage(type=CLIENT_MESSAGE, window=window, format=32)
    event.message_type = x11.XInternAtom(display, b"WM_PROTOCOLS", 0)
    event.data[0] = x11.XInternAtom(display, b"WM_DELETE_WINDOW", 0)
    x11.XSendEvent(display, window, 0, 0, byref(event))
    x11.XFlush(display)


def main(command: str) -> int:
    display = x11.XOpenDisplay(None)
    if not display:
        print("no display", file=sys.stderr)
        return 1
    found = windows(display)
    if command == "close":
        if len(found) != 1:
            print(f"expected one window, found {len(found)}", file=sys.stderr)
            return 1
        close(display, found[0])
        return 0
    states = []
    for window in found:
        attributes = Attributes()
        x11.XGetWindowAttributes(display, window, byref(attributes))
        states.append("visible" if attributes.map_state == IS_VIEWABLE else "hidden")
    print(" ".join(states) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
