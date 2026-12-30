"""Lets the user choose another password for the administrator. The desktop asks for it, so this program doesn't see it."""
import planpi

try:
    planpi.new_password()
except PermissionError:
    pass
