"""Resets the reader's USB port - what unplugging it and plugging it in again does. entrypoint.sh runs it
before pcscd starts: a reader whose USB transfers got stuck (2026-12-11, for hours) is found on the bus, but
pcscd's "init failed" - neither a new pcscd nor a new container gets it back, only this does.

A stuck one may come back as a new device ("001/004" is "001/007" then), and a container only has the device
nodes from its start: exit code RESTART asks for another start, which leaves the reader alone - a second reset
could renumber it again (seen on the Pi, two and a half minutes until it was back).

Stdlib only, and otherwise never fatal: without a reader, or with one that won't be reset, the bridge starts."""
import fcntl
import os
import pathlib
import sys
import time

SYSFS = pathlib.Path("/sys/bus/usb/devices")
DEVFS = pathlib.Path("/dev/bus/usb")
READER_IDS = ("072f", "2200")  # ACS ACR122U
USBDEVFS_RESET = 0x5514  # _IO('U', 20), linux/usbdevice_fs.h
RENUMBERED = pathlib.Path("/var/tmp/reader-renumbered")  # survives the container's restart, not its recreation
RESTART = 3
SETTLE_SECONDS = 2


def find_reader(sysfs=SYSFS):
    """The reader's node below /dev/bus/usb ("001/004"), None while none is plugged in."""
    for device in sorted(sysfs.glob("*")):
        try:
            ids = tuple((device / name).read_text().strip() for name in ("idVendor", "idProduct"))
            if ids == READER_IDS:
                return "{:03d}/{:03d}".format(*(int((device / name).read_text()) for name in ("busnum", "devnum")))
        except (OSError, ValueError):  # an interface, a hub's port, or unplugged just now
            continue
    return None


def reset_reader(sysfs=SYSFS, devfs=DEVFS):
    node = find_reader(sysfs)
    if node is None:
        print("USB reset: no reader plugged in", flush=True)
        return False
    try:
        fd = os.open(devfs / node, os.O_WRONLY)
        try:
            fcntl.ioctl(fd, USBDEVFS_RESET, 0)
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"USB reset of the reader ({node}) failed: {exc}", flush=True)
        return False
    print(f"USB reset of the reader ({node}) done", flush=True)
    return True


def main(sysfs=SYSFS, devfs=DEVFS, renumbered=RENUMBERED):
    if renumbered.exists():
        renumbered.unlink()
        print("USB reset: done by the start before this one", flush=True)
        return 0
    reset_reader(sysfs, devfs)
    time.sleep(SETTLE_SECONDS)
    node = find_reader(sysfs)
    if node is None or (devfs / node).exists():
        return 0
    print(f"The reader came back as {node} - restarting to see it", flush=True)
    renumbered.touch()
    return RESTART


if __name__ == "__main__":
    sys.exit(main())
