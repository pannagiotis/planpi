"""ssh [-p PORT] [-i KEY] [-t] user@server [command]
Logs in on another computer, in a window, or runs one command there: its input and output are those of ssh.

  -p PORT   another port than 22; also user@server:PORT
  -i KEY    only this key of those in /home/ssh/keys, instead of all
  -t        a terminal for the command too, such as: ssh -t ann@server htop
  -R        ssh -R server: forget the server's key, when it has got a new one

Keys come from ssh-keygen. In the window: Ctrl+Shift+C and V copy and paste, Shift+Page Up goes back."""
import select
import sys

import planpi
import sshlib
from sshlib import SSHError
from sshlogin import Plain, connect
from terminals import Closed, open_terminal

USAGE = __doc__.split("\n")[0]


def fail(text, status=255):
    print("ssh: " + text, file=sys.stderr)
    sys.exit(status)


def arguments(args):
    port = key = None
    terminal = forget = False
    while args and args[0].startswith("-") and args[0] != "-":
        a = args.pop(0)
        if a == "--help":
            print(__doc__)
            sys.exit()
        if a == "--":
            break
        if a == "-t":
            terminal = True
        elif a == "-R":
            forget = True
        elif a[:2] in ("-p", "-i"):
            value = a[2:] or (args.pop(0) if args else "")
            if not value:
                fail("use: " + USAGE, 2)
            if a[1] == "i":
                key = value
            elif value.isdigit() and 0 < int(value) < 65536:
                port = int(value)
            else:
                fail("the port is a number from 1 to 65535", 2)
        else:
            fail(f"unknown option {a}; use: {USAGE}", 2)
    if not args:
        fail("use: " + USAGE, 2)
    return args[0], port, key, terminal, forget, " ".join(args[1:])


def ended(channel):
    if channel.signal:
        return 128
    return 255 if channel.status is None else channel.status


def one_command(user, host, port, key, line):
    ui = Plain()
    t = connect(ui, user, host, port, key)
    try:
        def on_data(data, error):
            (sys.stderr if error else sys.stdout).buffer.write(data)
        channel = sshlib.Channel(t, on_data)
        channel.start(line)
        source = None if sys.stdin.isatty() else sys.stdin
        if not source:
            channel.end()
        while not channel.done:
            if channel.poll():
                continue
            # no more is read than the server takes
            reads = [t.sock] + ([source] if source and len(channel.waiting) < 65536 else [])
            if source in select.select(reads, [], [])[0]:
                data = source.buffer.read1(4096)
                if data:
                    channel.write(data)
                else:
                    channel.end()
                    source = None
        return ended(channel)
    finally:
        t.close()


def login(user, host, port, key, line):
    where = user + "@" + host + (f":{port}" if port != 22 else "")
    ui = open_terminal("ssh " + where, where)
    ui.tell = ui.show
    t = None
    try:
        try:
            ui.show(f"Connecting to {where} ...\n")
            ui.draw()
            t = connect(ui, user, host, port, key)
            channel = sshlib.Channel(t, lambda data, error: ui.feed(data))
            ui.take_size()
            channel.terminal(ui.screen.columns, ui.screen.rows)
            channel.start(line)
            while not channel.done:
                ui.look()
                typed, size = ui.take(), ui.take_size()
                if typed:
                    channel.write(typed)
                if size:
                    channel.resize(*size)
                if ui.screen.title:
                    ui.set_title(f"{where}: {ui.screen.title}")
                if channel.poll():
                    ui.draw_soon()
                    continue
                if not channel.done:
                    ui.wait(t.sock, False, True)
            if ended(channel) == 255:
                raise SSHError("The connection has ended")
            return ended(channel)
        except SSHError as e:
            ui.show("\x1b[0m\x1b[?25h" + "\n" * (ui.screen.x > 0) + f"\n{e}\n\nEnter closes this.")
            while b"\r" not in ui.take():
                ui.wait(None)
            return 255
    except Closed:
        return 255
    finally:
        if t:
            t.close()
        ui.close()


def main():
    target, port, key, terminal, forget, line = arguments(sys.argv[1:])
    try:
        user, host, own_port = sshlib.parse_target(target)
    except SSHError as e:
        fail(str(e), 2)
    port = port or own_port or 22
    if forget:
        name = sshlib.host_name(host, port)
        print(f"The key of {name} is forgotten" if sshlib.forget_keys(name) else f"{name} isn't known")
        return 0
    if not user:
        fail(f"who are you there? ssh ann@{target}", 2)
    if line and not terminal:
        try:
            return one_command(user, host, port, key, line)
        except SSHError as e:
            fail(str(e))
    if not planpi.graphics() and not (sys.stdin.isatty() and sys.stdout.isatty()):
        fail("a login needs the desktop or the keyboard")
    return login(user, host, port, key, line)


if __name__ == "__main__":
    sys.exit(main())
