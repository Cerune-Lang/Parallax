"""Start a Windows 10+ compiler in a memory-limited Job from its first instruction."""

from contextlib import ExitStack
import ctypes as c
from ctypes.wintypes import (
    BOOL, DWORD, HANDLE, LPCWSTR, LPDWORD, LPVOID, LPWSTR, PHANDLE, WORD,
)
import math
import msvcrt
import os
import subprocess


class _BasicLimits(c.Structure):
    _fields_ = [
        ("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", DWORD),
        ("minimum_working_set", c.c_size_t), ("maximum_working_set", c.c_size_t),
        ("active_processes", DWORD), ("affinity", c.c_size_t),
        ("priority", DWORD), ("scheduling", DWORD),
    ]


class _ExtendedLimits(c.Structure):
    _fields_ = [
        ("basic", _BasicLimits), ("io_counters", c.c_uint64 * 6),
        ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
        ("peak_process", c.c_size_t), ("peak_job", c.c_size_t),
    ]


class _StartupInfoEx(c.Structure):
    _fields_ = [
        ("size", DWORD), ("reserved", LPWSTR), ("desktop", LPWSTR), ("title", LPWSTR),
        ("x", DWORD), ("y", DWORD), ("width", DWORD), ("height", DWORD),
        ("columns", DWORD), ("rows", DWORD), ("fill", DWORD), ("flags", DWORD),
        ("show", WORD), ("reserved_size", WORD), ("reserved_bytes", LPVOID),
        ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE), ("attributes", LPVOID),
    ]


class _ProcessInfo(c.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


_kernel = c.WinDLL("kernel32", use_last_error=True)


def _api(name, result, *parameters):
    fn = getattr(_kernel, name)
    fn.restype = result
    fn.argtypes = parameters
    return fn


_current = _api("GetCurrentProcess", HANDLE)
_close = _api("CloseHandle", BOOL, HANDLE)
_duplicate = _api("DuplicateHandle", BOOL, HANDLE, HANDLE, HANDLE, PHANDLE, DWORD, BOOL, DWORD)
_create_job = _api("CreateJobObjectW", HANDLE, LPVOID, LPCWSTR)
_set_job = _api("SetInformationJobObject", BOOL, HANDLE, DWORD, LPVOID, DWORD)
_terminate = _api("TerminateJobObject", BOOL, HANDLE, DWORD)
_init = _api("InitializeProcThreadAttributeList", BOOL, LPVOID, DWORD, DWORD, c.POINTER(c.c_size_t))
_update = _api("UpdateProcThreadAttribute", BOOL, LPVOID, DWORD, c.c_size_t, LPVOID,
               c.c_size_t, LPVOID, LPVOID)
_delete = _api("DeleteProcThreadAttributeList", None, LPVOID)
_create = _api("CreateProcessW", BOOL, LPCWSTR, LPWSTR, LPVOID, LPVOID, BOOL, DWORD,
               LPVOID, LPCWSTR, c.POINTER(_StartupInfoEx), c.POINTER(_ProcessInfo))
_wait = _api("WaitForSingleObject", DWORD, HANDLE, DWORD)
_exit_code = _api("GetExitCodeProcess", BOOL, HANDLE, LPDWORD)


def _check(result):
    if not result:
        raise c.WinError(c.get_last_error())
    return result


def _spawn(job, argv, streams):
    with ExitStack() as stack:
        # Only temporary copies of the three streams become inheritable.
        process = _current()
        handles = (HANDLE * 3)()
        for i, stream in enumerate(streams):
            dup = HANDLE()
            original = msvcrt.get_osfhandle(stream.fileno())
            # DUPLICATE_SAME_ACCESS preserves the parent stream's permissions.
            _check(_duplicate(process, original, process, c.byref(dup), 0, True, 2))
            stack.callback(_close, dup)
            handles[i] = dup.value

        jobs = (HANDLE * 1)(job)
        size = c.c_size_t()
        _init(None, 2, 0, c.byref(size))  # Size query returns ERROR_INSUFFICIENT_BUFFER.
        if not size.value:
            raise c.WinError(c.get_last_error())
        attributes = c.create_string_buffer(size.value)
        _check(_init(attributes, 2, 0, c.byref(size)))
        stack.callback(_delete, attributes)
        # PROC_THREAD_ATTRIBUTE_HANDLE_LIST and PROC_THREAD_ATTRIBUTE_JOB_LIST
        for attribute, values in ((0x20002, handles), (0x2000D, jobs)):
            _check(_update(attributes, 0, attribute, values, c.sizeof(values), None, None))

        startup = _StartupInfoEx()
        startup.size = c.sizeof(startup)
        startup.flags = 0x100  # STARTF_USESTDHANDLES
        startup.stdin, startup.stdout, startup.stderr = handles
        startup.attributes = c.addressof(attributes)
        info = _ProcessInfo()
        command = c.create_unicode_buffer(subprocess.list2cmdline(argv))
        flags = subprocess.CREATE_NO_WINDOW | 0x80000  # EXTENDED_STARTUPINFO_PRESENT
        _check(_create(argv[0], command, None, None, True, flags, None, None,
                       c.byref(startup), c.byref(info)))
        _close(info.thread)
        return info.process


def run(args, timeout, stdin, stdout, stderr, memory_bytes):
    argv = [os.fspath(arg) for arg in args]
    if not argv or any("\0" in arg for arg in argv):
        raise ValueError("invalid process arguments")
    milliseconds = math.ceil(timeout * 1000)
    if not 0 < milliseconds < 0xFFFFFFFF or not 0 < memory_bytes <= c.c_size_t(-1).value:
        raise ValueError("invalid process limits")

    with ExitStack() as stack:
        job = _check(_create_job(None, None))
        stack.callback(_close, job)
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000 | 0x200  # KILL_ON_JOB_CLOSE | JOB_MEMORY
        limits.job_memory = memory_bytes
        # JobObjectExtendedLimitInformation counts committed bytes across the job.
        _check(_set_job(job, 9, c.byref(limits), c.sizeof(limits)))
        process = _spawn(job, argv, (stdin, stdout, stderr))
        stack.callback(_close, process)
        status = _wait(process, milliseconds)
        if status == 258:  # WAIT_TIMEOUT
            _check(_terminate(job, 1))
            if _wait(process, 5000) != 0:
                raise OSError("timed out waiting for compiler cleanup")
            raise subprocess.TimeoutExpired(args, timeout)
        if status != 0:
            raise c.WinError(c.get_last_error())
        code = DWORD()
        _check(_exit_code(process, c.byref(code)))
        return code.value
