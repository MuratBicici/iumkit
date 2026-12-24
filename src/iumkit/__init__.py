"""Shared engine of the ium modules. The engine never imports a module."""

import os

__version__ = "0.3.4"

# QML's garbage collector works in steps, and something taken away between two of them (a bar's pieces) ends the program
# inside Qt 6.12. In one go instead. Qt reads this when the first QML engine is made.
os.environ.setdefault("QV4_GC_TIMELIMIT", "0")
