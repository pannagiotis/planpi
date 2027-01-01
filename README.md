# Plan Π

**A small operating system whose programs are all written in Python**, with its own desktop, Python debugger, web browser
and word processor, and with windows that can come from another machine.

The kernel is written in C and GNU assembly, for 32-bit x86. Nearly everything is a file or a folder: a window is a folder in
`/windows`, and what a program may do is a text file in `/limits`. The name says where many of these ideas come from: Plan 9.
Say "plan pi"; where only plain letters will do, it is `planpi`.

> [!WARNING]
> **Plan Π is a test system.** Don't trust it when it is connected to other computers (ssh, scp, sftp, far, Machines, the FTP server),
> and don't trust it with your email. No outside expert has checked its security: don't use it with important passwords,
> keys, messages or files. Plan Π says so itself at the first start, and in the programs concerned.

[Python](#python-everywhere) · [Debugger](#a-python-debugger) · [Browser](#a-web-browser) ·
[Machines](#several-machines-one-screen) · [Word processor](#a-word-processor) ·
[Desktops](#ten-desktops-and-keys-for-everything) · [Files on a server](#files-on-a-server) · [Disk](#a-disk-that-keeps-your-files) · [Start it](#starting-it)

Plan Π has two environments with the same programs: **rio**, after the one of Plan 9, with which it starts, and a **desktop** with a bar
and titles. Each picture below is there twice, first in rio and then on the desktop.

### Python everywhere

The desktop, the browser, the editor and the commands of the shell are Python programs, which you can read and change.
A program with a window is this short:

```python
from window import Window

w = Window("Hello", width=200, height=120)
w.add("text", "label", "What is your name?")
w.add("field", "name")
w.add("button", "ok", "OK")
for event in w.events():
    if event.kind == "click":
        w["label"].text = "Hello " + w["name"].text
```

It is MicroPython, changed to behave more like the usual Python, with many modules of the standard library, and `pip` for
libraries from PyPI that are written in Python only. [PYTHON.md](PYTHON.md) says what works and what doesn't.

### A Python debugger

In rio:

![The debugger, stopped at a breakpoint: the program, its variables, the calls and the output; in rio](docs/debugger-rio.png)

On the desktop:

![The debugger, stopped at a breakpoint: the program, its variables, the calls and the output; on the desktop](docs/debugger.png)

Step over, in and out; breakpoints, also with a condition; bookmarks. Lists and objects open with a click, what has changed
is red, and values can be changed while the program is stopped. An exception that nobody catches stops the program where it
happened, with all variables as they were. [More](WINDOWS.md#debugger)

### A web browser

In rio:

![The browser, showing Wikipedia's article about Voyager 1; in rio](docs/browser-rio.png)

On the desktop:

![The browser, showing Wikipedia's article about Voyager 1; on the desktop](docs/browser.png)

Written for Plan Π, not a port: HTML, style sheets, tables, forms and pictures (PNG, JPEG, GIF, WebP, SVG), over encrypted connections.
JavaScript (by QuickJS) is off, and runs only for the sites that you trust. It doesn't show every page as a large browser does.
[More](WINDOWS.md#browser)

### Several machines, one screen

In rio:

![The file manager and an editor that run on the machine ann, and graphs of both machines side by side; in rio](docs/machines-rio.png)

On the desktop:

![The file manager and an editor that run on the machine ann, and graphs of both machines side by side; on the desktop](docs/machines.png)

A program can run on one machine and have its windows on another. Here Files and the Editor are programs of the machine
"ann" and show its files, and `stats` shows both machines side by side. The connection is encrypted, and each machine decides what the other may do.
Two of them run on one computer with `make run` and `make second`. In rio, windows from another machine have an
orange edge. A program that is running, such as a game, can also [move to the other machine](#moving-a-running-program) and go on there. [More](#other-machines)

### A word processor

In rio:

![The Writer with a document: titles, a picture and a list; in rio](docs/writer-rio.png)

On the desktop:

![The Writer with a document: titles, a picture and a list; on the desktop](docs/writer.png)

The Writer opens and saves `.docx`, the files of Word and LibreOffice: titles, fonts, colors, lists, pictures and pages.
It can't keep tables, headers and notes, and asks before saving would remove them. [More](WINDOWS.md#writer)

### Ten desktops, and keys for everything

rio and the desktop have [ten virtual desktops](WINDOWS.md#ten-desktops): Super (the Windows key) and a number goes to one, with Shift it takes the window
along. Other keys move and resize windows, go from one to the next, open a terminal, and open the menu of the right button.
[All keys](WINDOWS.md#changing-between-windows)

### Files on a server

[The FTP window](WINDOWS.md#ftp) has your files at the left and those of a server at the right, over FTP with TLS or over ssh. **Edit** opens a file that is
on the server, and each time you save it, it goes back there. The Editor shows Python, HTML, CSS, JavaScript and PHP in
colors, also when they are mixed in one page.

### A disk that keeps your files

Files can be larger than the memory, up to 2 GB. Changes are saved about a second later, and are written so that a crash
leaves the files as they were at the last save. Everything on it has a checksum: damage is noticed, and what can be saved is
repaired at the next start. Once a day a [snapshot](#snapshots) keeps how all files are, as in Plan 9: `yesterday -c letter.txt` brings one back.
[More](#disk)

### And also

- mail, files, paint, calendar, and Plan 9's acme and plumber
- limits for each program: which files it may see and change, and whether it may use the network
- ssh, scp, sftp, folders of other computers in `/far`, and an FTP server with TLS

**What it isn't:** a system for daily use. It is a hobby project, made for QEMU and not tried on
real hardware. See also the warning at the top.

## Starting it

On Debian or Ubuntu, `sudo apt install gcc-multilib make qemu-system-x86 python3`, then in this folder:

    make run          # window: screen, keyboard and mouse
    make second       # another machine beside it, see "Other machines"
    make run-serial   # shell in this terminal (quit: Ctrl-A X)
    make debug        # waits for gdb on :1234
    make run ADMIN=1  # only the console, as administrator: for a forgotten password

Needs `gcc` with `-m32` support, `make`, `qemu-system-i386` and `python3`; at least 12 MB of
memory for Plan Π itself, and 128 MB for large web pages. `make run` gives it 512 MB; `make run MEM=2G` as much as it can use.

In Plan Π, `help` lists the commands. `python` starts interactive Python, `edit
hello.py` the editor, and `hello.py` or `python hello.py` runs a program. A
program in `/bin` runs by its bare name. End the line with `&` to run it in the
background. Ctrl-C interrupts a program; Ctrl-\ always stops it.

Your files are in `/home`, where programs may change things; the rest takes the
[administrator](#home-and-the-administrator): `sudo` in front of the line.

Typing a command works as in a Linux terminal:

| | |
|---|---|
| Up, Down | earlier lines (the last 100, until reboot); `history` lists them |
| Tab | completes a command, program, folder or file; pressed twice, lists what fits |
| Left, Right, Home, End, Ctrl + left/right | move in the line |
| Ctrl-W, Ctrl-U, Ctrl-K | delete the word before the cursor, to the start, to the end |
| Ctrl-C | drop the line |

Programs are in `/bin` and explain themselves with `--help`; the shell has some
commands of its own, which `help` lists.

| | |
|---|---|
| files | `ls cp mv rm mkdir rmdir touch find tree du df which` |
| text | `cat less head tail grep sort uniq wc cut tr diff tee seq` |
| network | `ping fetch`, [`ssh`, `ssh-keygen`](#ssh-other-computers), [`scp`, `sftp`](#scp-and-sftp-copying-files), [`far`](#far-their-files), [`pip`](PYTHON.md#libraries-from-pypi-pip) |
| others | `edit date sleep layout ps kill` |

`rm` deletes folders with their contents, without asking. To connect programs:

| | |
|---|---|
| `ls /lib \| grep json \| wc -l` | each reads what the one before prints (up to 8) |
| `sort < a.txt > b.txt`, `date >> log` | from and to files; `>>` adds at the end |
| `cp *.txt /home`, `cat ?.py` | names that fit: `*` any characters, `?` one; only in the last part of a path |
| `cat "two words.txt"` | quotes keep spaces, `*` and `\|` as they are |

Error messages go to the console, not into the pipe. A program reads the pipe with
`input()` or `sys.stdin`. `write` takes its line literally: `write a.txt 1 | 2` works.

Plan Π starts with the graphics, where every window is a folder in `/windows`: [WINDOWS.md](WINDOWS.md). Before that it
counts down for 4 seconds, in which a key chooses something else for this time:

| | |
|---|---|
| 1 | [rio](WINDOWS.md#rio-the-other-environment), as in Plan 9: this comes by itself |
| 2 | the desktop, with a bar and titles |
| 3 or Esc | only the console ("Terminal" in the menus of the other two shows it), which is the shell on the text screen |
| Enter | at once what would come by itself |

"Plan Π starts with" in General settings changes what comes by itself; `start` and `wait` are its lines in the
[settings](#settings-and-keyboard). At the first start a window says that this is a test system; once you have pressed
"I understand", `/home/settings/notice` is there and it doesn't come again. F12 returns to the text screen, `desktop` shows the graphics again, and `desktop rio` or
`desktop desktop` says as which. `make run-serial` and `make run ADMIN=1` start with the console, without counting.

The desktop's menu has a browser for the web: [WINDOWS.md](WINDOWS.md#browser).

[PYTHON.md](PYTHON.md) says what Plan Π's Python can and can't do.

| Folder or file | Contents |
|---|---|
| `src/boot.S`, `src/interrupts.c` | start, GDT, IDT, exceptions, context switch |
| `src/memory.c`, `src/heap.c` | physical pages, paging, memory of programs in user mode; heap |
| `src/task.c` | preemptive round-robin scheduler, sleep, wait/wake |
| `src/console.c`, `src/input.c` | text on the VGA screen or in the terminal window, serial; what is typed or pasted |
| `src/keyboard.c`, `src/utf8.c`, `src/font.bin` | PS/2 keyboard, layouts, settings; UTF-8; the font |
| `src/stream.c` | pipes, and files as input or output |
| `src/screen.c`, `src/draw.c` | graphics mode, mouse; drawing |
| `src/line.c` | typing a line: moving, history, Tab; for the shell, and once more in programs for Python's prompt |
| `src/fs.c` | tree of folders and files |
| `src/store.c`, `src/blocks.c`, `src/disk.c` | [the disk](#disk): saving the tree, and repairing it; contents of large files; IDE disk driver |
| `src/snapshots.c`, `root/lib/snapshot_files.py` | [snapshots](#snapshots) |
| `src/proc.c` | [/proc](#running-programs-proc) |
| `src/net.c`, `src/e1000.c` | connections and the folder `/net`; network card |
| `src/limits.c` | what a program may do |
| `src/admin.c`, `root/lib/admin.py` | the administrator's password, and asking for it |
| `src/spaces.c`, `root/lib/space_files.py` | what names of files mean to a program; the files in `/home/spaces` |
| `src/programs.c` | starts and ends programs |
| `src/user.c`, `src/user/` | user mode: the system calls, on the kernel's side and on the program's |
| `src/moving.c`, `root/lib/moving.py` | [programs that go on on another machine](#moving-a-running-program) |
| `src/random.c` | random numbers for encryption |
| `src/shell.c` | command shell |
| `src/python/` | what connects MicroPython to Plan Π, and the `planpi` module |
| `root/bin/desktop.py`, `root/lib/window.py` | shows `/windows`; windows for programs |
| `root/lib/choosing.py`, `root/bin/saveas.py` | the window to choose a file in, [for opening and saving](WINDOWS.md#opening-and-saving); the same for the browser, which may not write there itself |
| `root/` | first contents of the file system: `/bin`, `/lib`, `/apps`; put your programs here |
| `root/lib/editing.py`, `root/lib/webcolors.py` | what `edit` and the desktop's editor have in common; colors for HTML, CSS, JavaScript and PHP |
| `root/lib/command.py` | what the commands in `/bin` have in common |
| `root/apps/browser.py`, `root/lib/web/` | the browser: its window; `view.py` is one page, `frame.py` one inside of another, `fetch.py` gets them |
| `src/python/modweb.c`, `webhtml.c`, `webcss.c`, `weblayout.c` | the browser's page engine: reads pages and style sheets, and gives everything its place |
| `src/python/webjs.c`, `webdom.c`, `root/lib/web/common.js`, `page.js`, `worker.js`, `scripts.py`, `workers.py` | JavaScript on pages of trusted sites: the engine's side, changes to a page, what scripts and workers see, and what they may ask of the browser |
| `src/python/image.c`, `webp.c`, `svg.c` | read pictures |
| `tools/make_data.py` | makes the font and the layouts from Debian's `console-setup` and `xkb-data` |
| `tools/make_fonts.py`, `tools/make_pictures.py` | make the fonts in `/lib/fonts` from the Liberation fonts, and the pictures in `/home/pictures` |
| `root/apps/writer.py`, `root/lib/document.py`, `root/lib/docx.py` | the Writer: its window, paragraphs and pages, `.docx` files |
| `root/lib/plumbing.py`, `root/bin/plumb.py`, `root/home/settings/plumber` | the [plumber](WINDOWS.md#the-plumber-opening-what-a-text-is-about): opens what a text is about; its rules |
| `root/apps/acme.py`, `root/home/settings/acme` | [acme](WINDOWS.md#acme): files, folders and commands side by side; its words |
| `root/apps/term9.py`, `root/lib/panes.py` | [term9](WINDOWS.md#term9), a terminal that is a text; what it has in common with acme |
| `root/apps/mail.py`, `root/bin/maild.py`, `root/bin/mailpage.py`, `root/bin/mailget.py`, `root/lib/mailtext.py`, `imap.py`, `mailaccount.py` | [Mail](WINDOWS.md#mail): the window, the limited programs that talk to the servers, that make pictures of pages, and that get the pictures in them, what mail is made of; the last three also for faces |
| `root/apps/faces.py`, `root/bin/facesd.py` | [faces](WINDOWS.md#faces): the window, and the limited program that asks the mail server |
| `root/apps/catclock.py`, `root/apps/xclock.py` | the cat, and [xclock](WINDOWS.md#xclock) |
| `root/apps/Games/`, `root/lib/games.py` | the [games](WINDOWS.md#games); what they keep in `/home/games` |
| `root/apps/stats.py` | [stats](WINDOWS.md#stats): graphs of what the machine is doing |
| `root/apps/debugger.py`, `root/bin/debugrun.py`, `src/python/moddebug.c` | the [debugger](WINDOWS.md#debugger): its window, an Editor with more around it; the program that runs another one step by step; the interpreter's part |
| `root/apps/calendar.py` | the calendar |
| `root/lib/gallery.py` | pictures to choose from, for the background and the Writer |
| `root/bin/ftpd.py`, `root/lib/ftp_settings.py` | the FTP server; its files, used by `ftp` and the Settings |
| `root/apps/FTP.py`, `root/bin/ftpc.py` | [FTP](WINDOWS.md#ftp): the window; the limited program that talks to the server |
| `root/bin/linkd.py`, `root/lib/machine_files.py` | windows on other machines; the files in `/machines` |
| `root/bin/startd.py`, `root/lib/starting.py` | starts programs that another machine may start here, also when one of them asks |
| `src/python/font.c` | draws letters from their outlines |
| `tools/disk.py` | reads a disk image on your computer |
| `third_party/micropython/` | MicroPython 1.29.0, changed for Plan Π |
| `third_party/micropython-planpi.patch` | those changes, against the original |
| `third_party/quickjs/` | the JavaScript engine (QuickJS 2026-06-04), only in user mode |
| `root/bin/ssh.py`, `ssh-keygen.py`, `root/lib/sshlib.py`, `sshlogin.py`, `src/python/modssh.c` | [ssh](#ssh-other-computers): the programs, the protocol, logging in, the cryptography |
| `root/bin/far.py`, `root/lib/sftplib.py`, `src/far.c` | [far](#far-their-files): the program, the protocol SFTP, and the folders in `/far` that a program serves; `root/lib/saving.py` is for programs that save there |
| `root/bin/scp.py`, `root/bin/sftp.py`, `root/lib/remote.py` | [scp and sftp](#scp-and-sftp-copying-files), which use far |
| `root/bin/pip.py`, `root/lib/packages.py` | [pip](PYTHON.md#libraries-from-pypi-pip): the command; versions, the index, installing |
| `tools/make_library.py` | takes modules of `/lib` from CPython 3.13, without what Plan Π's Python can't do |
| `root/lib/terminals.py`, `src/python/modvt.c` | the terminal for programs on other computers: window and keys; colors, cursor and the other codes |
| `third_party/lwip/`, `third_party/mbedtls/`, `third_party/tweetnacl/` | network protocols (lwIP 2.2.1) and encryption (Mbed TLS 4.1.2, TweetNaCl) |
| `backup/` | Plan Π 0.3, from before Python, with its own language |

## /home and the administrator

All programs, and the shell, can change what is in `/home`, and nothing else. They can read the rest.

| In `/home` | |
|---|---|
| `documents`, `pictures`, `downloads` | your files |
| `settings`, `spaces` | [settings](#settings-and-keyboard) and [spaces](#spaces) |
| `browser`, `faces`, `calendar` | what these programs keep for you |
| `python` | libraries installed with [pip](PYTHON.md#libraries-from-pypi-pip) |
| `shared` | files for programs started from [other machines](#other-machines) |

Programs (`/bin`, `/apps`, `/lib`), limits, the FTP server's users and the other machines belong to the
administrator. To change them:

| | |
|---|---|
| `sudo cp my.py /bin` | does this line with all rights, with its pipes and `>` |
| `sudo` | a Terminal with all rights, until `exit`; the prompt says so in red |
| right button on a program, **Run as administrator** | in the Plan Π menu and in Files |
| `passwd`, or Settings → Administrator password | another password |

The Editor, acme, the FTP settings and Machines ask by themselves when you save something there.

**The password** is chosen the first time it is needed, with at least 6 characters. It isn't saved: the file
`/admin/password` has only a salted hash of it (PBKDF2 with SHA-256, 40000 rounds), and not even the administrator's
programs can open that file. The kernel asks in the text console, and the desktop in its windows; the
program that wants the rights never sees what you type. The question names the program or line: if you didn't
start it, say no. Wrong answers cost a second each, and the question ends after three.

**Exceptions** are in `/limits/everyone`, a text file of the administrator (`sudo edit /limits/everyone`), and count at once:

| | |
|---|---|
| `write: /home` | what is in this folder can be changed |
| `read: /home/diary` | but not this: only the administrator changes it |
| `hide: /home/secret` | programs can't even read this |

The longest path that fits counts. There can be 24 paths, each with less than 96 letters. The file also
allows `/windows`, `/clipboard`, `/tmp`, `/far`, `/net` and `/ftp/files`, which programs need.

- Programs without the rights can't stop those that have them, click or type in their windows, see what is in
  them, or see their arguments.
- [Limits](#limits-for-programs) hold with `sudo` too: a limited program never gets all rights.
- A program can draw a window that looks like the question, and so ask you for the password. Give it only
  after you did something that needs it.
- Whoever has the computer has the files: `make run ADMIN=1` needs no password, and the disk isn't encrypted.
- **Disks from before 0.30** are converted at the first start: `/settings`, `/documents` and the others move
  into `/home`, and so do the files and folders you made at the top. Paths in settings, spaces and limits are
  changed with them. Your own programs in `/bin` and `/apps` stay.

## Settings and keyboard

Settings are files in the folder `/home/settings`:

| | |
|---|---|
| `general` | keyboard, screen, colors, network and what starts by itself |
| `plumber` | [what opens](WINDOWS.md#the-plumber-opening-what-a-text-is-about) for a text that you point at |
| `acme` | the words at the top of [acme's](WINDOWS.md#acme) panes |

"Settings" in the desktop's menu has programs that change the general ones, and so can
`edit /home/settings/general`; both take effect at once. These are its lines:

| | |
|---|---|
| `keyboard: us gr` | layouts, up to 8; the first is used at the start |
| `switch: alt+shift` | or `ctrl+shift`, `ctrl+space`, `none` |
| `environment: desktop` | or `rio`, which looks and works [as in Plan 9](WINDOWS.md#rio-the-other-environment): how it is now; the next start sets it to what `start` says |
| `screen: 1024x768` | size of the desktop, from 640x480 to 2560x1600; the width a multiple of 8 |
| `wallpaper: #2C4A6E #16202E` | colors of the top and bottom, or the path of a picture (PNG, JPEG, GIF, PPM) |
| `accent: #2F6FD0` | color of titles and selections |
| `clock: 24` | or `12` |
| `start: rio` | or `desktop`, `console`: [what comes at the start](#plan-π) |
| `snapshots: daily` | or `off`: whether [how the files are](#snapshots) is kept once a day |
| `wait: 4` | seconds in which a key chooses another one, up to 60; 0: none |
| `ftp: off` | or `on`: the [FTP server](#ftp-server) |
| `machines: off` | or `on`: [windows on other machines](#other-machines) |
| `network: on` | or `off` |

Alt+Shift changes to the next layout. The status bar shows which one is on; in the
desktop, clicking it changes it too, and so does `layout gr`. Your own computer may
use Alt+Shift itself and keep it from QEMU: then use another `switch`, or let QEMU
take the keyboard with Ctrl-Alt-G.

Layouts are files in `/lib/keyboards` (32 of them); copy one to make your own. `dead:`
lists dead key, letter and result: in Greek, `;` then `a` gives `ά`. Ctrl with a letter
works the same in every alphabet.

If the desktop is larger than QEMU's window, the window cuts off its right and lower edge. Ctrl+Alt+F fills the whole
screen, or choose a smaller size in Settings: 1912 x 1008 leaves room for bars on a screen of 1920 x 1080. In
`/home/settings/general` any size will do whose width is a multiple of 8, such as `screen: 1880x980`.

All text is UTF-8. The font has 2059 characters: Latin, Greek, Cyrillic, Hebrew,
Armenian, Georgian and others, and box drawing. Characters it lacks, such as Chinese and
emoji, appear as a box; files keep them. Right-to-left text and combining accents are
shown one character after the other. In text mode, the screen can show 256 different
characters at once.

## Network

`make run` gives Plan Π a network card, and QEMU connects it to the network of your
computer. Nobody outside can connect to
Plan Π, unless you start it with `make run FTP=1` ([FTP server](#ftp-server)). The address comes by DHCP; only IPv4.

| | |
|---|---|
| `cat /net/status` | whether it works, the address |
| `ping www.python.org` | whether a computer answers |
| `fetch www.python.org page.html` | gets a file; without a name, prints it; `-h`: only the headers |

Every connection is a folder in `/net` with a file `contents` that says where it goes and
how much went through it. Deleting the folder closes it. You can make one yourself:

    mkdir /net/mine
    write /net/mine/contents to: example.com 80

What is added to its file `out` is sent, and what arrives is added to `in`.

`https` checks that the server is who it says, with the authorities in
`/lib/certificates.pem` (from Debian). Add your own at the end of that file.

## FTP server

Other computers can get files from Plan Π and send some, with any FTP program. (For the opposite, there is [a window](WINDOWS.md#ftp).) In the desktop's
menu, Settings has **FTP server**; in the shell:

    ftp allow 10.0.2.2 192.168.1.20     # these may connect, and nobody else
    ftp user ann                        # asks for the password
    ftp on                              # now, and whenever Plan Π starts; "ftp off"
    ftp tls only                        # nobody without encryption; "ftp tls also" lets them in again

QEMU keeps connections away from Plan Π unless it is told otherwise. **Start it with `make run
FTP=1`**: then port 2121 of your computer leads to the server, and 2130 to 2139 carry the
files. From your computer, connect to `localhost`, port 2121; Plan Π sees it as 10.0.2.2. From
another one, connect to your computer's address, port 2121; Plan Π sees that computer's own
address, if no router in between changes it. For other computers, also say `ftp address` with
the address of your computer: some clients need it to get files. Your computer's firewall must let these ports in.

These files belong to the [administrator](#home-and-the-administrator): `ftp` and the FTP settings ask for the password when they change them.

| | |
|---|---|
| `/ftp/settings` | `allow:` addresses, or networks such as `192.168.1.0/24`; with none, nobody can connect. Also the ports |
| `/ftp/users/ann` | the password, from which it can't be read; `folder:` what the user sees; `write: no` for only reading |
| `/ftp/files` | the folder of users who have no other |
| `/ftp/state/log` | who came, encrypted or not, who was refused, and what they did |
| `/ftp/certificate` | what the server shows to those who encrypt; made the first time it is switched on |
| `/ftp/key/key` | the secret that belongs to it. Only the server and the administrator can read it, and no FTP user, not even one whose folder is `/` |

- Others are cut off before the server says or reads anything. After five wrong passwords, an
  address is shut out for five minutes. Changes to the files hold at once.
- The server is a [limited program](#limits-for-programs) in user mode: it can reach the folders
  of its users and nothing else. `ftp user` keeps its limits, `/limits/bin/ftpd.py`, up to date.
  A user whose folder is `/`, with writing, can change all of Plan Π.
- **Encryption** is there for clients that ask for it (TLS 1.2 or 1.3; "explicit FTP over TLS", "FTPES" or "AUTH TLS"
  in their settings): the password and the files. The others still come in without, and then whoever can listen in
  on the network sees both. **`ftp tls only`** (or the button in the Settings) keeps those out; say that if your client can encrypt.
- The certificate is the server's own, so the client asks the first time whether it is the right one. Compare the
  fingerprint it shows with that of `ftp` or the Settings; if they differ, somebody is in between. For a new one,
  delete both files (`sudo rm /ftp/certificate /ftp/key/key`) and say `ftp on`.

## Running programs: `/proc`

Every program is a folder in `/proc`, named by its number, which `ps` shows too. The kernel answers
at the moment a file is read, so it is always right:

| | |
|---|---|
| `status` | name, state, seconds of the processor, seconds since the start, bytes of memory, mode, and its rights: `usual`, `limited` or `administrator` |
| `args`, `folder`, `parent` | the program and what it got; where it was started; who started it, 0 if that one has ended |
| `space`, `limits` | the [space](#spaces) it is in, and what it may do; empty if there is none |
| `windows`, `terminal` | its windows; the window of the [term9](WINDOWS.md#term9) it was started in |
| `ctl` | write `kill`, `interrupt` (like Ctrl-C), `stop` (it rests) or `start` (it goes on) |

    cat /proc/9/status
    write /proc/9/ctl stop
    grep -r state /proc

`/proc/stats` is about the whole machine, and what [stats](WINDOWS.md#stats) shows: `time` since the start, `cycles` of the
processor and those it was `idle` (both in 2^20), `load` (seconds that programs ran or wanted to, added up), `memory` and what is `free` of it in bytes,
`switches` between programs, `interrupts`, `calls` of the kernel, and `packets` and `bytes` `in` and `out`.
All but `memory` and `free` only count up, and begin again at 0 after 2^32: look twice and take the difference.

Nothing else can be changed there. The kernel's own tasks and the program that shows the screen can't be
stopped. [Limited programs](#limits-for-programs) see only their own folder, and can write nothing in it; and `/proc/stats`, if their file names it (`read: /proc/stats`).
`planpi.changes("/proc")` changes when a program starts or ends.

## Limits for programs

A program can be limited to what it needs with a file: `/limits/apps/browser.py` limits
`/apps/browser.py`. It may then do only what the lines in there allow:

| | |
|---|---|
| `read: /lib /home/browser` | these files, and what is in these folders |
| `write: /home/browser` | change, create and delete there |
| `add: /home/downloads` | new files there, but not read, change or delete those that are there |
| `own: /windows` | folders of its own there, with every right in them |
| `windows: private` | other programs can't look into its windows, or type there; the desktop and the administrator can |
| `network: internet` | connect to public addresses; `yes`: also to your computer (10.0.2.2) and others near it |
| `memory: 96 25%` | up to 96 MB of memory, or a quarter of the RAM if that is more; `memory: 10` is 10 MB at most. Without such a line it is 48 MB or an eighth of the RAM. Only the browser has one |
| `serve: /far` | provide folders there, with files of other computers; only [far](#far-their-files) has it |

The kernel reads the file when the program starts and checks everything the program asks
for. A limited program can't start or stop programs, see the others, read what is copied,
or change its limits. Like all programs it runs in [user mode](#memory-and-isolation), so this holds even if
a mistake in the interpreter lets it run machine code. The last quarter of the space for files is kept from it. Programs
without such a file may do what [`/limits/everyone`](#home-and-the-administrator) says.

What is hidden there (`hide:`) stays hidden from limited programs too, even if they may read the folder it is in, unless
their own file names it. So only `ssh`, `far` and `ssh-keygen` can read `/home/ssh/keys`.

## Spaces

In a space, a program sees other files than usual: the idea is that of the namespaces of
Plan 9. A folder can really be another one, only be readable, or be hidden. **Spaces** in the
desktop's menu makes them and starts programs in them; in Files, so does "Run in a space" with
the right button on a program. In the shell:

    space look-only /apps/files.py &     # this program can read everything, but change nothing
    space work                          # what is different in the space "work"

A space is a file, here `/home/spaces/work`:

| | |
|---|---|
| `/data: /ftp/files` | what the program calls `/data` is really `/ftp/files`; also for single files |
| `/lib: /lib read` | the same as outside, but nothing in it can be changed |
| `/home/documents: hidden` | as if it weren't there |
| `everything else: as usual` | or `read`, or `hidden`: then only what is listed is there |
| `limits: yes` | its programs are limited, see below; everything else must then be `hidden` |
| `network: internet` | only with limits: they may connect to public addresses; `yes`: also to those near you; without this line, to none |

- The longest name that fits counts. On the right are always the real names.
- What a program starts is in the same space, and it can't leave it for another. The file is
  read when a program starts; later changes are for the next one. With a mistake in the file,
  no program starts.
- A program can always read its own file. Programs with windows need `/lib`, `/home/settings` and
  `/windows`; the Spaces window adds them when it hides everything else.
- The title of a window shows the space of its program: `Files: / [work]`.
- [Limits](#limits-for-programs) hold in a space too, for the names that the program uses there.
- **Without limits, a space keeps order, but it isn't a wall against a hostile program**: that can
  still stop others, use the network and see everything in its `/windows`.

**A space with `limits: yes` is such a wall**, for any program started in it. In the Spaces window it is
the line "Programs". The program runs in [user mode](#memory-and-isolation) and

- sees only the folders that are listed, and changes only those without `read`;
- has windows of its own, and can't see, change or type into those of others;
- can't start or stop programs, or see which others there are;
- can't copy and paste by itself, unless `/clipboard` is listed; pasting into a field works, as the desktop does it.

If the program has [limits of its own](#limits-for-programs), both must allow something. A space with limits can't show
`/`, or parts of `/windows` and `/far`: there are the windows of others. The folders of [far](#far-their-files) can be listed, while
they are connected. What you list, you give away: with
`/apps: /apps` without `read`, for example, a program could change the others, which run without limits later.

In Python: `planpi.spawn(path, space="work")`, also `planpi.run`; `planpi.space()` is the name of
the program's own space, and `planpi.real(path)` what a file is called outside of it.

## ssh: other computers

    ssh ann@192.168.1.5             # logs in, in a window
    ssh ann@server:2222 uname -a    # one command; its text comes here
    cat notes.txt | ssh ann@server "cat > notes.txt"
    ssh -t ann@server htop          # a command that needs a terminal

"SSH" in the menu asks for the address; "Its files" there is [far](#far-their-files). A login opens a window that understands what `vim`, `htop` or `less` send: colors, the
cursor, other sizes. In [term9](WINDOWS.md#term9) the window takes its place until you are back; without the desktop, ssh has
the text screen. Ctrl+Shift+C and Ctrl+Shift+V copy and paste, or the right button; Shift+Page Up and the wheel go back
to what has gone. Programs there don't get the mouse. Instead of Alt with a letter, press Esc and then the letter.
Your Linux computer that runs QEMU is `10.0.2.2`, if it has an SSH server.

**The first time**, ssh shows the server's fingerprint. Compare it with what `ssh-keygen -lf` says there, if you can,
and answer `yes`; the key is kept in `/home/ssh/known`. If the server has another key later, ssh doesn't connect: it may be
somebody else. If you know why, `ssh -R server` forgets the old one.

**Keys**, instead of the server's password:

    ssh-keygen                      # makes one; -C "text" names it, ssh-keygen work: another file
    ssh-keygen -l | tail -1 | ssh ann@server "mkdir -p -m 700 .ssh; cat >> .ssh/authorized_keys"

The keys are in `/home/ssh/keys`, in OpenSSH's format. Only `ssh`, `far` and `ssh-keygen` can read them (and you, with `sudo`). With a
passphrase, a key is useless for somebody who gets the file or the disk. To use one from Linux, of the kind `ed25519`:
`sudo cp /home/downloads/id_ed25519 /home/ssh/keys`. ssh offers all keys to a server; `-i name` only that one.

- Passwords and passphrases are never saved.
- Only what is considered safe today: Curve25519, AES-GCM, ChaCha20-Poly1305; servers with Ed25519, ECDSA or RSA keys (from 2048
  bits). Servers from before about 2014 won't do. Newer ways that also resist future quantum computers are missing.
- ssh is a [limited program](#limits-for-programs): a server that attacks it reaches the network, `/home/ssh` with the keys and
  what is copied, but not your other files. Other programs can't look into its window or type there.
- Not there: forwarding of ports or keys, and logging in to Plan Π. For files, see the next two parts.

### scp and sftp: copying files

    scp notes.txt ann@192.168.1.5:              # into her home there
    scp ann@server:/srv/music/a.mp3 /home       # and from there
    scp -r ann@server:projects .                # a folder with all that is in it
    scp ann@server:"*.txt" /home/texts          # names that fit, there
    sftp ann@server                             # looks around, with ls, cd, get, put, rm ...; help shows all

They ask what ssh asks, and use the same keys. The port is `-P 2222`, as elsewhere, and `-i name` takes only that key. scp also copies
from one server to another, through this computer. `sftp -b file` takes the commands from a file and ends at the first that fails.

- A file that exists is replaced without a question. If a copy is stopped or the connection breaks, only a part of the file is there.
- With `-r`, links to folders aren't followed, since they can lead anywhere. These, links to nothing, devices, and names that
  can't be used here (longer than 255 bytes, control characters) are left out; scp says so, and its status is 1.
- Times and rights aren't kept: files get the time of the copy. Files from 2 GB on can't be copied.
- Both have your rights to files here, or with `sudo` all, but never see your keys or the connection. That is with
  [far](#far-their-files), a limited program: it gives them a folder in `/far` that no other program can use, and that goes when they end.

### far: their files

    far ann@192.168.1.5:projects        # her folder "projects" there is /far/projects here
    far ann@server:/srv/music music     # /srv/music there is /far/music
    far -w ann@server:notes             # and programs can save, rename and delete in there
    far                                 # which there are
    far -d music                        # the end of that one

After that, all programs can read what is in there: Files, the editor, the shell, your own. Without `-w` nothing can be changed:
saving gives "not allowed", also to the administrator. With "Its files" in the SSH window, the button "Only read" is for that.
It takes only an SSH server on the other computer, with the usual SFTP. There can be 8 such folders at once, of several servers.

- **Only the folder you name** can be reached. A link in it works if it leads to something in the same folder; others are left
  out, as are devices, and names that are longer than 255 bytes or have control characters.
- What a file is like is believed for 3 seconds; so long, a change there may not be seen. Files are fetched when they are read, in
  pieces, so a large one doesn't have to fit in memory; from 2 GB on they can't be read. Folders with more than 50000 files can't either.
- If the connection is lost, programs get an error and don't hang: at once if that is known, else after 15 to 30 seconds.
  far connects again when somebody looks there, if it can: what you typed to log in stays in its memory until then, never on the disk.
- far is a [limited program](#limits-for-programs): a server that attacks it reaches the network and `/home/ssh` with the keys, not
  your other files.

**Saving**, with `far -w`:

- It is for this folder only, and until it ends. All ordinary programs may then save and delete there, as in `/home`. To leave
  that to the administrator, add `read: /far/notes` to [`/limits/everyone`](#home-and-the-administrator). A program with limits of
  its own needs `write: /far/notes`. What your user may not do on the server, nobody here can.
- **What is deleted or replaced is gone**: nothing is kept. `rm` therefore wants `-r` for a folder that isn't empty.
- A link that is deleted only loses the link, never what it leads to, and nothing can be deleted on a way through a link. What
  isn't shown (links that lead out, odd names) is never deleted: then the folder that holds it stays, too.
- A file is changed where it is, so it keeps its rights and links to it. If the connection breaks while one is saved, only a
  part of it may be there. The program gets an error, and nothing is tried again by itself: save it again.
- The Editor, acme and Writer ask first if somebody else changed the file since you opened it, up to 3 seconds ago.
- Each piece that a program writes goes there at once, which takes about 0.01 seconds or more. For many small ones, write to `/home`
  and copy the file, or put them together first.
- `mv` and Files can move things from one computer to the other: they copy all of it and then delete it where it was.

**In a [space](#spaces)** such a folder can have any name, and a program needs no access to the network for it. With this one, a
program sees the projects of the server and can save in one folder here, and that is all:

    /lib: /lib read
    /projects: /far/projects read
    /home/results: /home/results
    everything else: hidden
    limits: yes

If the folder isn't connected, such a space doesn't start a program. To keep a folder from all ordinary programs, add
`hide: /far/projects` to [`/limits/everyone`](#home-and-the-administrator). For programs with limits of their own, `read: /far` isn't
enough: they must name the folder, as `read: /far/projects`.

## Other machines

A program can run on one computer with Plan Π and have its windows on another, as in Plan 9:
the processor and the files are those of the first, the screen, keyboard and mouse those of the
second. **Machines** in the desktop's menu says which other computers there are.

To try it on one computer, start two:

    make run          # machine 1, reached at port 5641
    make second       # machine 2, in another terminal: port 5642, and its disk is disk2.img

1. On both, open Machines, "Add a machine". The address is 10.0.2.2, the computer that runs QEMU.
   In machine 2, add machine 1 with port 5641; in machine 1, add machine 2 with port 5642.
2. "New key" on one of them; type the same key on the other. `O` and `0`, `I`, `L` and `1` are
   the same, and dashes don't matter.
   Each machine has the port of the *other* one. With its own it reaches itself, and says so.
3. On the one that shows the windows: "Its programs may have windows here: yes". On the one that
   runs the programs: "Programs of this machine can have windows there: yes".
4. "Turn on", on both. Then "Run a program there" on the one that runs them.

To start programs *on the other machine* and see them on this one:

1. On the machine that runs them: Machines, "Change", "Programs it may start on this machine", and choose
   them there. None is allowed at first. Their windows need "Programs of this machine can have windows there: yes".
2. On the machine that shows them: "Its programs may have windows here: yes"; then "Run a program from there".

In the shell, on `ann`: `machine allow bob editor paint`; on `bob`: `machine start ann editor`. Such a program uses
the processor, memory and files of the machine it runs on, but it is limited there: in user mode, without network, and
of the files it sees only `/home/shared/bob`, as `/home/documents`. It can only start programs that
you allow as well: to open a text from Files, allow Editor, too (Writer for `.docx`, Pictures for pictures).
At most 6 of them run at once.
If the connection is lost they go on for 2 minutes, and are then stopped, with what wasn't saved; when you
no longer allow a program, it is stopped at once. Programs with limits of their own (the browser), Machines and Spaces
can't be allowed. The space `/home/spaces/from-bob` says what such programs see; you can change it, but not take its limits away.

`linkd`, which talks to the other machine, can't start programs, even if it were broken into: it only writes down what is
asked. `/bin/startd.py` looks whether it is allowed, and starts it.

For real computers, `make run LAN=1` lets others reach port 5641 of yours; the address is then that
of the other computer. Plan Π sees their own addresses, if no router in between changes them. In the
shell, `machine --help` says how to do the same:

    machine add bob 192.168.1.20:5641 7K2QF-0M9XA-HR4TC-W8E3Z there
    machine on
    machine run bob /apps/editor.py

| | |
|---|---|
| `/machines/bob` | the address, port and key of a machine, and what is allowed; `windows here`, `windows there`, `may start`, `may move here`, `stats` |
| `/far/bob/windows` | windows that go to bob, folders like those in `/windows`; it exists while there is a connection |
| `/far/bob/apps` | the programs of bob that can be started from here |
| `/home/spaces/from-bob`, `/home/shared/bob` | what programs that bob starts here can use, and their files |
| `/home/spaces/moved-bob`, `/home/shared/bob/home` | the same for programs that have moved here from bob |
| `/far/bob/clipboard`, `/far/bob/state` | what is copied and pasted there; how the connection is |
| `/far/bob/stats`, `/far/bob/look` | what bob is doing, as its `/proc/stats` says; writing something into `look` gets it again |
| `/home/spaces/on-bob` | a [space](#spaces) where `/windows` is `/far/bob/windows`. Add your own lines to hide files or make them readable only |
| `/far/log` | who came, who was refused |
| `/far/projects` | not a machine with Plan Π, but files of another computer: see [far](#far-their-files) |

- Titles there begin with the machine's name: `ann: Editor`. A program can't hide that.
- When the connection breaks, the programs go on, and their windows come back with the next one.
  A new program can't start without a connection.
- What is copied goes to the machine that shows the window; it hands over its own clipboard only
  when you paste into such a window.
- If a program doesn't answer, closing its window twice removes the window, but only `kill` on its
  own machine stops it.

### Moving a running program

A program that is running can go on on the other machine exactly as it is: you begin a game on one computer and
continue on the other. Or a copy of it goes on there, and both run from then on.

0. The two are connected as above; it doesn't matter which of them may have windows on the other.
1. On the machine that it goes to: Machines, "Change", "Programs that run there may move to this machine: yes".
2. On the one where it runs: Machines, choose the other one, "Move a running program there", and then "Move" or "Copy".

In the shell: `machine moves ann yes` on bob; on ann `machine move bob blocks` or `machine copy bob blocks`. The program is named by its
name, its number, or the title of its window.

- **Its files:** copies of the files in `/home` that it has used go along (not those in `/home/settings`). On bob they are in `/home/shared/ann/home`, and the
  program finds them there under their usual names. Your own files on bob aren't touched, and the files on ann don't change any more: what it
  saves is on bob. Up to 16 MB each and 32 MB together; `-n` at the end of the command, or the button in the window, leaves them out.
- If anything goes wrong, the program just goes on where it was. It only ends there when it runs on the other machine.
- Both machines need exactly the same Plan Π, the same `build/planpi.elf`: otherwise it says so.
- Connections to the network stay behind, and so does a terminal that the program was started in. So games, editors and tools
  can move; a browser, mail or ssh can't be continued usefully.
- These can't move: programs of the administrator, those with a file in `/limits`, the desktop, and programs that wait for another
  program or for the keyboard in a terminal.
- There, it is [limited](#limits-for-programs): it has its windows and the copies of its files, no network, and nothing else of that machine. The
  space `/home/spaces/moved-ann` says so; you can add lines to it, for example for `/clipboard`, but not take the limits away.
- **What the program has in memory goes along**, too. Only move programs to machines that you trust with it.

Who can do what:

- Only the addresses in `/machines` may connect; others are cut off before anything is read. Then
  both sides must know the key, and everything is encrypted (TLS 1.3, with a new secret each time).
- A machine that may have windows here gets windows, and nothing else: it can't start programs
  (unless you allow some, see above), see what this one is doing (unless you allow [stats](WINDOWS.md#stats)), read files, see other windows or the console, or change the clipboard by itself. The program
  that does this, `/bin/linkd.py`, is a [limited one](#limits-for-programs) in user mode.
- **The other way round, who sits at the machine that shows a window uses that program as if they
  sat here.** Files, for example, can delete the files of the machine it runs on. For that, add
  lines such as `everything else: read` to the space `on-NAME`.

## Disk

`make run` creates `disk.img` and Plan Π keeps its files there. It is a disk of 4 GB, but on your computer the
file takes only what is really in it (`make run DISK_SIZE=20G` for more; it grows, and never shrinks). Changes are
saved about a second after they are made; the status bar says `files saved` or
`saving`. `poweroff` and `reboot` save first, and so does `sync`. If the window is
closed or the machine crashes before that, the files are as at the last save: never
half written, and never a mixture.

- **Programs from `root/`** are copied to the disk the first time. After that, a new
  version in `root/` replaces the one on the disk unless you changed or deleted that
  one in Plan Π; then yours stays, and a message at the start says so once. To get an
  original back: `rm` the file, `rm /.system`, `reboot`.
- **Windows of programs** go when the machine stops, since the programs do. Other
  windows come back.
- **Files on your own computer:** `python3 tools/disk.py disk.img list`, or
  `... extract FOLDER`, while Plan Π is off. `... check` reads everything and names the files that are damaged.
- **Starting afresh:** delete `disk.img`. `make clean` leaves it alone. Another disk:
  `make run DISK=other.img`.

**Large files**, those above 64 KB, are on the disk, in blocks of 32 KB; RAM only holds the blocks that were used last, and
gives that room back when programs need it. So a file can be larger than the RAM: up to 2 GB. The small ones are in RAM as well, where they can take a
quarter of it; when that is full, they go into blocks, too. There can be 60000 files and folders. A name can have 255 bytes, a whole path 1023.

**After a crash**, also in the middle of writing a large file:

- A block that changes is written to a new place. The old one is only used again when the disk has everything that belongs to
  the new version. So all files are as at the last save, about a second before.
- Each block has a checksum. If the disk gives back something else than what was written, programs get an error and not wrong contents.
- When a program writes a file anew, the disk keeps the old contents until the program has closed the file, or has ended. So
  after a crash in the middle there is the old file, and not the first half of the new one.
- What a program had not written yet, such as a text in the Editor that wasn't saved, is gone.

**A damaged disk** is repaired at the start, without a question. A message says so, and `/recovered/report` says
what was found; `sudo` is needed to look into `/recovered`. Files whose names or folders are lost are there, under a number. If a part of a large file
is lost, the rest of it can still be read, and a program that comes to the lost part gets an error. Programs of Plan Π that
are damaged are installed again. That helps against a disk that has lost something, not against one that is broken: for
that, copy `disk.img` to somewhere else now and then, while Plan Π is off.

### Snapshots

A snapshot is how all files were at one moment, as in Plan 9. One is made with the first change of each day, and `snapshot` makes one more.
They are folders in which nothing can be changed:

    /snapshots/2026/1231/home/documents/letter.txt      on December 31
    /snapshots/2026/1231-1/home/...                     the first that was made by hand on that day

In a window: **Snapshots** in the menu shows them, and brings files back; in Files, the right button on a file has "Earlier versions".

| | |
|---|---|
| `snapshot` | keeps how everything is now |
| `snapshot list`, `snapshot remove 2026/1231-1` | which there are; removes one, with the administrator's password |
| `snapshot daily off` | none by itself; or `on` |
| `yesterday letter.txt` | where the file is in the last snapshot; `-c` brings it back, `-d` shows what has changed since, `-n 7` goes back at least 7 days |
| `versions letter.txt` | all versions of it, with their dates; `-d`: with what has changed |
| `cp /snapshots/2026/1231/home/... .` | they are files like all others |

- They take only the room of what has changed since. When less than a tenth of the disk is free, the oldest daily ones go;
  7 always stay, and so do those made by hand.
- **What you delete is still in the snapshots.** To get rid of a password or a private letter, also remove the snapshots that have it.
- The rights are those of the files: what a program may not read, it can't read in a snapshot either. Windows, `/proc`, `/far` and `/net` aren't in them.
- They are on the same disk. They help when a file was deleted or changed by mistake, not when the disk is gone.
- On your own computer: `python3 tools/disk.py disk.img extract FOLDER 2026/1231`.

**Disks of older versions** are read as they are. `make run` first copies such a `disk.img` to
`disk-before-0.49.img`, since those versions can't read it any more after the first change, and then makes it larger. Delete the copy when you don't need it.

Plan Π only uses a disk that is empty or its own. If it can't use the disk,
it says so and works without saving.

## Editor

`edit <file>` (`root/bin/edit.py`) works like pico, with these keys:

| | |
|---|---|
| Shift + arrows, Home, End, Page Up/Down | select text |
| Ctrl-C, Ctrl-X, Ctrl-V, Ctrl-A | copy, cut, paste, select all |
| Ctrl-Z, Ctrl-Y | undo, redo |
| Ctrl-S, Ctrl-O, Ctrl-Q | save, save as, quit |
| Ctrl-F, Ctrl-G, Ctrl-K | find, go to line, cut line |
| Ctrl + left/right, Ctrl + Home/End | by word; start or end of the file |
| Tab, Shift+Tab | with several lines selected: move them right or left |

The desktop has an editor in a window with the same keys: [WINDOWS.md](WINDOWS.md#editor).
The clipboard is the file `/clipboard`. Under `make run-serial`, QEMU itself
uses Ctrl-A, so press it twice.

## Memory and isolation

RAM (up to 2 GiB; what is above isn't used) is identity mapped with page 0 left out and kernel code
read-only; the kernel heap grows on demand from `0xC0000000`.

**All programs run in user mode**, the desktop and the commands too; only the shell and the parts that
serve the disk, the network and the status bar belong to the kernel (`ps` shows the mode). The kernel
contains no Python: the interpreter is a program that it carries as a file (`src/user`), linked for
addresses from `0x80000000`. Each program has its own page tables for that: code, which all share and
nobody can write; variables; up to 48 MiB of heap, or an eighth of the RAM (the browser has more, see [limits](#limits-for-programs)); a stack that grows to 1 MiB. The processor keeps it
to this memory and away from the machine, whatever code it runs, so a mistake in the interpreter, in
reading a picture or in a font can damage that one program and nothing else.

All a program can do is ask the kernel, with about ninety system calls (`src/user/calls.h`), and the
kernel checks every address, path, number and permission itself. A program that tries more is stopped,
with a message. If the processor has SMEP, SMAP and UMIP, they are used too. The desktop draws into a
buffer that the kernel lends it while it owns the screen; the video card itself stays with the kernel.

**User mode is not the same as limits.** A program without [limits](#limits-for-programs) can't touch the
memory of others or of the kernel, or [change the system](#home-and-the-administrator), but it may ask for what you may
do without `sudo`: read files, change those in `/home`, start and stop programs, use the network. So give a program that you don't trust limits, or start it in a
[space with limits](#spaces). The browser, the FTP server, `linkd`, `facesd`, `maild`, `mailpage`, `mailget` and `ftpc` have them from the start.

What the browser's protection still rests on: the system calls (`src/user.c` and what they
use), and the network code (lwIP), which handles packets inside the kernel. Someone who took
over the browser could also still do what its limits allow: see what you do in it, change
`/home/browser` and connect to the internet.

## Tests

    make test         # boots Plan Π and drives the shell, commands, keyboard, editor, desktop, disk,
                      # network, limits (with a hostile program), browser (with hostile pages) and
                      # user mode (with machine code that tries to break out; needs gcc), sizes of
                      # the screen, the Writer, FTP server, two machines together, programs that move from one to the other (also damaged ones), the FTP window (with servers that lie), pip (with an index that lies),
                      # ssh and far (with servers that lie)
    make test-python  # MicroPython's test suite in Plan Π, without limits and with, compared with CPython
    make fuzz         # damaged programs and random calls, on this computer, with
                      # the compiler's memory checkers (N=20000 for more), and
                      # power failures on a simulated disk, and damaged
                      # keyboard layouts, pictures, pages, style sheets and
                      # documents (with LibreOffice, if it is there)

## Licences

Plan Π's own code is under the MIT licence (`LICENSE`). The parts below come from others and keep
their own licences.

MicroPython is under the MIT licence (`third_party/micropython/LICENSE`). Many
modules in `root/lib` come from micropython-lib, some of them changed; see
`root/lib/LICENSE.txt`. Others (listed in `tools/make_library.py`) come from CPython 3.13, under the Python
licence, which is in the same file; they are shortened and changed. The font is made from public-domain console fonts of Debian's
`console-setup`. The fonts in `/lib/fonts` are made from the Liberation fonts, under the SIL
Open Font License (`root/lib/fonts/LICENSE.txt`).

lwIP is under a BSD licence (`third_party/lwip/COPYING`), Mbed TLS under Apache 2.0
(`third_party/mbedtls/LICENSE`), QuickJS under the MIT licence (`third_party/quickjs/LICENSE`), TweetNaCl in the public domain. The certificates are Mozilla's, under MPL 2.0.

The article in the pictures of the browser (`docs/browser-rio.png`, `docs/browser.png`) is Wikipedia's, under CC BY-SA 4.0; the picture of the
spacecraft in them is NASA's.

Plan Π is an independent project. It has no connection with Bell Labs, Nokia or the Plan 9 Foundation, and contains no code of Plan 9.

## Next

The shell in Python.
