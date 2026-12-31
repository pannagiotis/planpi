"""ftp: the FTP server, for getting files into and out of Plan Π from other computers.

ftp                        whether it runs, who may connect, the users
ftp on, ftp off            starts it, now and at every start of Plan Π; or stops it
ftp allow ADDRESS...       who may connect: 192.168.1.20, or 192.168.1.0/24; nobody else can
ftp allow none             nobody
ftp address ADDRESS        what other computers connect to: the address of the computer that runs QEMU
ftp tls only, ftp tls also  whether all must encrypt, or those that can't may come, too (as at first)
ftp user NAME [FOLDER]     a new user, or another password: asks for it. FOLDER: what it sees; if not given, /ftp/files
ftp user NAME FOLDER read  can only read there
ftp remove NAME            removes a user

Changes are for the administrator: put sudo in front."""
import getpass
import sys

import ftp_settings as ftp


def show():
    now = ftp.load()
    print("The FTP server is", "on" if ftp.running() else "off")
    print("May connect:", now.get("allow") or "nobody (ftp allow ADDRESS)")
    print("Encryption:", "everybody must (TLS)" if now.get("tls") == "only" else "TLS for those that can; others may come without (ftp tls only)")
    if ftp.fingerprint():
        print("Its certificate, SHA-256:", ftp.fingerprint())
    for name in ftp.user_names():
        user = ftp.load(f"{ftp.USERS}/{name}")
        print(f"User {name}: {user.get('folder')}{'' if user.get('write') == 'yes' else ' (only reading)'}")
    if not ftp.user_names():
        print("There are no users (ftp user NAME)")
    print("What happened: /ftp/state/log")


args = sys.argv[1:]
try:
    if not args:
        show()
    elif args == ["on"]:
        ftp.start()
        show()
    elif args == ["off"]:
        ftp.stop()
    elif args[0] == "allow" and len(args) > 1:
        among = [] if args[1:] == ["none"] else args[1:]
        for a in among:
            ftp.network(a)
        ftp.change("allow", " ".join(among))
    elif args[0] == "tls" and args[1:] in (["only"], ["also"]):
        ftp.change("tls", args[1])
    elif args[0] == "address" and len(args) == 2:
        ftp.network(args[1])
        ftp.change("address", args[1])
    elif args[0] == "user" and (len(args) in (2, 3) or len(args) == 4 and args[3] == "read"):
        password = getpass.getpass("Password: ")
        ftp.set_user(args[1], password, args[2] if len(args) > 2 else ftp.FILES, len(args) < 4)
    elif args[0] == "remove" and len(args) == 2:
        ftp.remove_user(args[1])
    else:
        sys.exit(__doc__)
except PermissionError:
    sys.exit("ftp: only the administrator may do that: sudo ftp ...")
except (ValueError, OSError) as e:
    sys.exit(f"ftp: {e}")
