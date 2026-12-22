"""Uptime monitor: HTTP checks, alerts and a static status page."""

import sys

__version__ = "1.0.0"


def utf8_output() -> None:
    """Print in UTF-8 even when the output is redirected to a file or a pipe.

    On Windows a redirected stdout uses the system code page (cp1251, cp866),
    which cannot encode «і», «→» or the alert emoji, and print() would crash.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # the streams are None under pythonw.exe
            stream.reconfigure(encoding="utf-8", errors="replace")
