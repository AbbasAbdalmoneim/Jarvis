"""
Make the NVIDIA DLLs installed by pip (nvidia-cublas-cu12, nvidia-cudnn-cu12 ...)
visible to CTranslate2 / faster-whisper on Windows. Must run before importing them.
"""
import os
import sys
from pathlib import Path

_done = False


def setup():
    global _done
    if _done or sys.platform != "win32":
        return
    _done = True
    try:
        import nvidia  # namespace package created by the nvidia-* wheels
    except ImportError:
        return
    for root in list(getattr(nvidia, "__path__", [])):
        for sub in Path(root).iterdir():
            for d in (sub / "bin", sub / "lib"):
                if d.is_dir() and any(d.glob("*.dll")):
                    try:
                        os.add_dll_directory(str(d))
                    except (OSError, AttributeError):
                        pass
                    os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
