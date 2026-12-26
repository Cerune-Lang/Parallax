"""Bound each compiler invocation before it can run any generated program."""

from functools import cache
import math
import os
import signal
import subprocess
import sys
import tempfile

MEMORY_BYTES = 512 * 1024 * 1024
OUTPUT_BYTES = 4 * 1024 * 1024  # Per stream, only for the small differential fixtures.


@cache
def _check_address_limit(prefix, cap):
    # WSL 1 may report a limit but still allow the mapping. Probe once for each
    # distinct limit, without writing to any pages or lowering the driver's limit.
    probe = """
import errno, mmap, resource, sys
cap = int(sys.argv[1])
if resource.getrlimit(resource.RLIMIT_AS) != (cap, cap):
    sys.exit(1)
try:
    mmap.mmap(-1, cap, flags=mmap.MAP_PRIVATE, prot=0)
except OSError as error:
    sys.exit(0 if error.errno == errno.ENOMEM else 1)
sys.exit(1)
"""
    result = subprocess.run([*prefix, sys.executable, "-I", "-S", "-c", probe,
                             str(cap)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    if result.returncode:
        raise OSError("Linux address-space limit unavailable (use native Linux or WSL 2)")


def _linux(args, timeout, stdin, stdout, stderr):
    import resource

    limits = resource.getrlimit(resource.RLIMIT_AS)
    cap = min([MEMORY_BYTES] + [v for v in limits if v != resource.RLIM_INFINITY])
    prefix = ("/usr/bin/prlimit", f"--as={cap}", "--core=0", "--")
    _check_address_limit(prefix, cap)
    with subprocess.Popen([*prefix, *args], stdin=stdin, stdout=stdout, stderr=stderr,
                          start_new_session=True) as process:
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise subprocess.TimeoutExpired(args, timeout) from None


def _read(stream):
    stream.seek(0)
    data = stream.read(OUTPUT_BYTES + 1)
    if len(data) > OUTPUT_BYTES:
        raise OSError(f"compiler output exceeds {OUTPUT_BYTES} bytes on one stream")
    return data


def execute(args, timeout, *, input_bytes=None):
    """Preserve binary streams, empty arguments and the actual exit status."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if not args or not os.path.isfile(args[0]):
        raise FileNotFoundError("compiler executable not found")
    with (tempfile.TemporaryFile() as stdin, tempfile.TemporaryFile() as stdout,
          tempfile.TemporaryFile() as stderr):
        if input_bytes:
            stdin.write(input_bytes)
            stdin.seek(0)
        if sys.platform == "linux":
            code = _linux(args, timeout, stdin, stdout, stderr)
        elif sys.platform == "win32":
            if __package__:
                from .windows_job import run
            else:
                from windows_job import run
            code = run(args, timeout, stdin, stdout, stderr, MEMORY_BYTES)
        else:
            raise OSError("bounded compiler runs need Linux or Windows 10 or newer")
        return subprocess.CompletedProcess(args, code, _read(stdout), _read(stderr))
