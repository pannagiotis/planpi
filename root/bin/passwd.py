"""passwd: another password for the administrator. It is asked for by Plan Π itself; no program gets to know it."""
import sys

import planpi

if len(sys.argv) > 1:
    sys.exit(__doc__)
try:
    planpi.new_password()
except PermissionError as e:
    sys.exit(f"passwd: {e}")
