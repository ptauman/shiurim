"""Caps the CPU use of a conversion with a Windows Job Object. FFmpeg and FFprobe inherit the cap."""

import os
from contextlib import contextmanager

JOB_CPU_RATE_CONTROL_INFORMATION = 15
CPU_RATE_ENABLE = 0x1
CPU_RATE_HARD_CAP = 0x4


@contextmanager
def limit_cpu(percent):
    if os.name != 'nt':
        yield
        return
    import ctypes
    from ctypes import wintypes

    class CpuRateControl(ctypes.Structure):
        _fields_ = [('flags', wintypes.DWORD), ('rate', wintypes.DWORD)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        policy = CpuRateControl(CPU_RATE_ENABLE | CPU_RATE_HARD_CAP, int(percent * 100))
        if not kernel.SetInformationJobObject(job, JOB_CPU_RATE_CONTROL_INFORMATION,
                                              ctypes.byref(policy), ctypes.sizeof(policy)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())
        yield
    finally:
        kernel.CloseHandle(job)
