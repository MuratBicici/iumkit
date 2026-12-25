"""Shared engine of the ium modules. The engine never imports a module."""

import os

__version__ = "0.3.4"

# QML's garbage collector works in steps, and something taken away between two of them (a bar's pieces) ends the program
# inside Qt 6.12. In one go instead. Qt reads this when the first QML engine is made.
os.environ.setdefault("QV4_GC_TIMELIMIT", "0")

# No compiled QML on the disk. Qt takes the names of the QML modules it has loaded straight from such a file, without a copy.
# When the file is replaced later (a type it uses is new after an update), Windows may drop that memory and give back zeros:
# Qt no longer knows the module and every window that imports it stays closed until the program starts again.
# Compiling costs a window 5 to 20 ms, the first time it opens.
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")
