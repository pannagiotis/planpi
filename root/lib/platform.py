"""What this is."""
import sys


def system(): return "PlanPi"
def node(): return "planpi"
def release(): return __import__("planpi").version
def version(): return __import__("planpi").version
def machine(): return "i686"
def processor(): return "i686"
def architecture(*args): return "32bit", ""
def python_version(): return "%d.%d.%d" % tuple(sys.version_info[:3])
def python_version_tuple(): return tuple(python_version().split("."))
def python_implementation(): return "MicroPython"
def platform(*args): return "PlanPi-%s-i686" % release()
