"""Keep a program that is only tried out from changing anything outside its own folder (Landlock, Linux 5.13 and later)."""
import ctypes
import os
import struct

CREATE, ADD, RESTRICT = 444, 445, 446  # the same numbers on x86-64 and ARM
NO_NEW_PRIVS = 38
WRITE = 1 << 1
# Write, remove a folder or file, make a device, folder, file, socket, pipe or link; since version 2 move to another
# folder, and since version 3 cut off.
CHANGES = WRITE | sum(1 << i for i in range(4, 13))


def possible():
    """Whether this system can do it."""
    return ctypes.CDLL(None, use_errno=True).syscall(CREATE, None, 0, 1) >= 3


def only(folder):
    """From now on this thread, and what it starts, can change files only below the folder. False if the system can't do that."""
    libc = ctypes.CDLL(None, use_errno=True)
    if not possible():
        return False
    changes = CHANGES | 1 << 13 | 1 << 14
    rules = libc.syscall(CREATE, struct.pack("Q", changes), 8, 0)
    if rules < 0:
        return False
    try:
        for path, allowed in ((folder, changes), ("/dev", WRITE)):
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                if libc.syscall(ADD, rules, 1, struct.pack("=Qi", allowed, fd), 0):
                    return False
            finally:
                os.close(fd)
        return not libc.prctl(NO_NEW_PRIVS, 1, 0, 0, 0) and not libc.syscall(RESTRICT, rules, 0)
    finally:
        os.close(rules)
