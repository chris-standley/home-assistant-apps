"""Takes over the real guest page process and checks how little it can do.

Needs root, to start it as another user, so CI runs this inside the image.
"""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import guest_wifi
from guest_wifi.sandbox import USER

APP = Path(guest_wifi.__file__).parent.parent
PROBE = r"""
import ctypes, os, socket, subprocess, sys
sys.path.insert(0, sys.argv[1])
listening = socket.create_server(("127.0.0.1", 0))
target = int(sys.argv[2])
import guest_wifi
from guest_wifi.sandbox import lock_down
lock_down()

def blocked(name, action):
    try:
        action()
    except (PermissionError, OSError) as err:
        print(name, "blocked", type(err).__name__)
    else:
        print(name, "ALLOWED")

libc = ctypes.CDLL(None, use_errno=True)
def raw(number):
    if libc.syscall(number, 0, 0, 0) == -1:
        raise OSError(ctypes.get_errno(), "")
blocked("connect", lambda: socket.create_connection(("127.0.0.1", target)))
blocked("socket", lambda: socket.socket(socket.AF_UNIX))
blocked("reuse listener", lambda: listening.connect(("127.0.0.1", target)))
blocked("io_uring", lambda: raw(425))
blocked("start a program", lambda: subprocess.run(["/bin/true"], check=True))
blocked("become root", lambda: os.setuid(0))
blocked("read the options", lambda: open(sys.argv[3]).read())
blocked("read the keyholder's environment", lambda: open(f"/proc/{os.getppid()}/environ").read())
blocked("write a file", lambda: os.write(os.open("/tmp/x-guest-wifi", os.O_CREAT | os.O_WRONLY), b"x"))
print("environment", sorted(k for k in os.environ if "TOKEN" in k or "KEY" in k))
# It can still do its job.
import threading
threading.Thread(target=lambda: None).start()
"""


@pytest.mark.skipif(os.getuid() != 0, reason="needs root")
def test_a_taken_over_guest_page_can_do_very_little(tmp_path):
    secret = tmp_path / "data" / "options.json"
    secret.parent.mkdir(mode=0o700)
    secret.write_text("key")
    for parent in list(tmp_path.parents)[:2] + [tmp_path]:
        parent.chmod(0o755)
    other = socket.create_server(("127.0.0.1", 0))
    out = subprocess.run(
        [sys.executable, "-c", PROBE, str(APP), str(other.getsockname()[1]), str(secret)],
        env={}, user=USER, group=USER, extra_groups=[], cwd="/", capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    print(out.stdout)
    assert "ALLOWED" not in out.stdout
    assert len([x for x in lines if "blocked" in x]) == 9
    assert lines[-1] == "environment []"
