"""ssh-keygen [name] [-C comment]     makes a key, so that you can log in without the password of the server
ssh-keygen -l                       lists your keys

The key goes to /home/ssh/keys (name: id_ed25519), where only ssh can read it, in OpenSSH's format. Its public half is
shown: put that line into the file ~/.ssh/authorized_keys on the server. With a passphrase, the key is useless for
somebody who gets the file."""
import os
import re
import sys
from getpass import getpass

import sshlib
from command import Command
from sshlib import KEYS

c = Command(__doc__, "l", "C")


def public(name):
    with open(f"{KEYS}/{name}.pub") as f:
        return f.read().strip()


if c.l:
    names = sorted(n for n in os.listdir(KEYS) if not n.endswith(".pub")) if os.path.isdir(KEYS) else []
    if not names:
        print("There are no keys yet (ssh-keygen)")
    for name in names:
        try:
            with open(f"{KEYS}/{name}") as f:
                key = sshlib.KeyFile(f.read())
        except (OSError, UnicodeError, sshlib.SSHError) as e:
            print(f"{name}: {e}")
            continue
        print(f"{name}: {sshlib.fingerprint(key.blob)}, {'no passphrase' if key.secret else 'with a passphrase'}")
        try:
            print(public(name))
        except OSError:
            pass
    sys.exit()
name = c.names[0] if c.names else "id_ed25519"
if len(c.names) > 1 or not re.match(r"[\w][\w.@-]*$", name) or name.endswith(".pub"):
    sys.exit("ssh-keygen: the name can have letters, digits and _ - . @")
if os.path.exists(f"{KEYS}/{name}"):
    sys.exit(f"ssh-keygen: there is a key {name} already. To delete it: sudo rm {KEYS}/{name}")
try:
    passphrase = getpass("Passphrase, or nothing for none: ")
    if passphrase and getpass("The same again: ") != passphrase:
        sys.exit("ssh-keygen: they weren't the same")
except (EOFError, KeyboardInterrupt):
    sys.exit("ssh-keygen: no key was made")
if not sshlib.hidden():
    print(sshlib.NOT_HIDDEN, end="")
private, line = sshlib.make_key(passphrase, c.C or "planpi")
for folder in sshlib.FOLDER, KEYS:
    if not os.path.isdir(folder):           # not makedirs: it may not look at /home
        os.mkdir(folder)
with open(f"{KEYS}/{name}", "w") as f:
    f.write(private)
with open(f"{KEYS}/{name}.pub", "w") as f:
    f.write(line)
print(f"""The key {name} is made. Its public half is this line:

{line}
Put it into ~/.ssh/authorized_keys on the server, for example with
    ssh-keygen -l | tail -1 | ssh ann@server "mkdir -p -m 700 .ssh; cat >> .ssh/authorized_keys" """.rstrip())
