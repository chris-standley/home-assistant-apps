"""Locking down the guests' page.

By the time this runs the process is already an unprivileged user with an empty
environment. A seccomp filter then takes away, for good, the system calls it
would need to open a connection to anything or start another program. It can
still answer guests on the port it opened beforehand.
"""

from __future__ import annotations

import ctypes
import errno
import os
import platform
import resource
import struct

USER = 48231  # no account has this number, so it owns no files

PR_SET_DUMPABLE, PR_SET_SECCOMP, PR_SET_NO_NEW_PRIVS = 4, 22, 38
ALLOW, ERRNO, KILL = 0x7FFF0000, 0x00050000, 0x80000000
# (audit architecture, system call numbers)
MACHINES = {
    "x86_64": (0xC000003E, {"socket": 41, "connect": 42, "bind": 49, "execve": 59, "ptrace": 101, "execveat": 322}),
    "aarch64": (0xC00000B7, {"socket": 198, "connect": 203, "bind": 200, "execve": 221, "ptrace": 117, "execveat": 281}),
}
IO_URING_SETUP = 425  # could open sockets without the calls above


def lock_down() -> None:
    """Raises if any part can't be applied; the page must not run without it."""
    if os.getuid() == 0:
        raise RuntimeError("the guests' page must not run as root")
    if platform.machine() not in MACHINES:
        raise RuntimeError(f"no lock-down for {platform.machine()}")
    arch, calls = MACHINES[platform.machine()]
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

    def op(code: int, k: int, yes: int = 0, no: int = 0) -> bytes:
        return struct.pack("HBBI", code, yes, no, k)

    load, equal, at_least, ret = 0x20, 0x15, 0x35, 0x06
    program = [op(load, 4), op(equal, arch, 1, 0), op(ret, KILL), op(load, 0)]
    # Bit 30 marks x86's alternative numbering of the same calls.
    program += [op(at_least, 0x40000000, 0, 1), op(ret, KILL)]
    for number in [*calls.values(), IO_URING_SETUP]:
        program += [op(equal, number, 0, 1), op(ret, ERRNO | errno.EPERM)]
    program.append(op(ret, ALLOW))
    code = ctypes.create_string_buffer(b"".join(program))

    class Program(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    prog = Program(len(program), ctypes.addressof(code))
    libc = ctypes.CDLL(None, use_errno=True)
    zero = ctypes.c_ulong(0)
    for args in (
        (PR_SET_DUMPABLE, zero, zero, zero, zero),
        (PR_SET_NO_NEW_PRIVS, ctypes.c_ulong(1), zero, zero, zero),
        (PR_SET_SECCOMP, ctypes.c_ulong(2), ctypes.byref(prog), zero, zero),
    ):
        if libc.prctl(*args) != 0:
            raise OSError(ctypes.get_errno(), "couldn't lock down the guests' page")
