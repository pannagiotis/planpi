"""testsystem: says that Plan Π is a test system. The desktop shows it until the user has pressed the button once."""
import sys
import time

from notice import FIRST, SEEN
from window import dialog

if "--help" in sys.argv:
    sys.exit(print(__doc__))
if dialog("A test system", FIRST, ("I understand",)):
    try:
        with open(SEEN, "w") as f:
            f.write(time.strftime("The notice about the test system was read on %Y-%m-%d. Without this file it is shown again.\n"))
    except OSError as e:
        print(f"testsystem: {SEEN}: {e}", file=sys.stderr)
