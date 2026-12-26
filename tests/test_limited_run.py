from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import limited_run as runner


class CompilerLimits(unittest.TestCase):
    def run_python(self, program, *args, timeout=10, **options):
        return runner.execute([Path(sys.executable), "-I", "-S", "-c", program, *args],
                              timeout, **options)

    def test_input_output_arguments_and_exit_code(self):
        payload = b"\0\xff\r\n" + bytes(range(256)) * 512
        args = ["", "-v", " & echo example ", '桜"\\', "two words\\"]
        program = """
import sys
sys.stdout.buffer.write(sys.stdin.buffer.read())
sys.stderr.buffer.write(b'\\0'.join(a.encode() for a in sys.argv[1:]))
sys.exit(7)
"""
        result = self.run_python(program, *args, input_bytes=payload)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, payload)
        self.assertEqual(result.stderr, b"\0".join(a.encode() for a in args))

    def test_excess_allocation_refused_without_touching_pages(self):
        if sys.platform == "win32":
            program = """
import ctypes as c
kernel = c.WinDLL('kernel32', use_last_error=True)
allocate = kernel.VirtualAlloc
allocate.restype = c.c_void_p
allocate.argtypes = (c.c_void_p, c.c_size_t, c.c_ulong, c.c_ulong)
if allocate(None, LIMIT, 0x3000, 4) or c.get_last_error() not in (8, 1455):
    raise SystemExit(1)
"""
        else:
            program = """
import errno, mmap, resource
soft, hard = resource.getrlimit(resource.RLIMIT_AS)
if hard > LIMIT or soft != hard or resource.getrlimit(resource.RLIMIT_CORE) != (0,0):
    raise SystemExit(1)
try:
    mmap.mmap(-1, LIMIT, flags=mmap.MAP_PRIVATE, prot=0)
except OSError as error:
    if error.errno != errno.ENOMEM:
        raise
else:
    raise SystemExit(1)
"""
        result = self.run_python(f"LIMIT = {runner.MEMORY_BYTES}\n" + program)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_timeout_does_not_become_a_program_stop(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_python("import time; time.sleep(10)", timeout=0.1)
        result = self.run_python("import sys; sys.exit(1 if sys.stdin.buffer.read() else 0)")
        self.assertEqual(result.returncode, 0)

    def test_no_unlimited_retry_when_os_setup_fails(self):
        target = "scripts.windows_job.run" if sys.platform == "win32" else "scripts.limited_run._check_address_limit"
        with tempfile.TemporaryDirectory() as folder, patch(target, side_effect=OSError("limit")):
            marker = Path(folder) / "attempt"
            with self.assertRaisesRegex(OSError, "limit"):
                self.run_python("import sys; open(sys.argv[1], 'w').close()", marker)
            self.assertFalse(marker.exists())

    def test_read_limit_never_silently_truncates(self):
        with patch.object(runner, "OUTPUT_BYTES", 3):
            self.assertEqual(self.run_python("import sys; sys.stdout.buffer.write(b'123')").stdout, b"123")
            with self.assertRaisesRegex(OSError, "output exceeds"):
                self.run_python("import sys; sys.stderr.buffer.write(b'1234')")

    @unittest.skipUnless(sys.platform == "linux", "Linux address space")
    def test_stricter_inherited_limit_is_kept(self):
        import resource
        cap = 256 * 1024 * 1024
        with patch.object(resource, "getrlimit", return_value=(cap, resource.RLIM_INFINITY)):
            result = self.run_python("import resource; print(resource.getrlimit(resource.RLIMIT_AS))")
        self.assertEqual(result.stdout.strip(), str((cap, cap)).encode())
