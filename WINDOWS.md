# Windows are folders

Plan Π [starts](README.md#plan-π) with these windows, and `desktop` in the console shows them, too. It shows every folder in `/windows` as a window. The
shell's console is not among them until you choose "Terminal" in the menu. The Plan Π menu starts the programs in `/apps`; a
folder there, such as `/apps/Settings`, is a menu beside it. F12 always returns to the
text screen. The windows and their programs stay, and `desktop` shows them again.

"Power off" is the last line of the menu, also in rio. It asks all programs to close, saves the files and ends Plan Π. If a
program is still there after 3 seconds, most likely because it asks whether to save, nothing is switched off: a menu lets you
do it anyway, or stay, save, and choose "Power off" again.

All menus can be used with one press: hold the button, let go on a line. Or click, and click again.
The right button on a program in the menu offers to run it as
[administrator](README.md#home-and-the-administrator). The desktop then asks for the password, over all windows.

QEMU takes the mouse when you click in its window. Ctrl-Alt-G gives it back.

The size of the screen, background, colors, clock and keyboard are in the file
`/home/settings/general`: [README.md](README.md#settings-and-keyboard). "Settings" in the Plan Π menu
has two programs that change them, Background and General settings, one for the [FTP
server](README.md#ftp-server) and one for the [administrator's password](README.md#home-and-the-administrator); so does the right button on an empty place of the
desktop. "Spaces" gives a program its own view of the folders: [README.md](README.md#spaces), and
"Machines" shows windows of programs on [other computers](README.md#other-machines).
Background shows the pictures in `/home/pictures` and `/home/downloads`. Pictures that
the browser saves go to `/home/downloads`, and Files opens a picture in a window that has
"Use as background", too.

## Changing between windows

| | |
|---|---|
| Alt+Tab, Super+Tab; with Shift | the window used before; hold Alt or Super and press Tab again to go on in the list; Esc: stay |
| Alt+F4 | closes the window; its program may ask first whether to save |
| Super+arrow | the nearest window in that direction; behind the last one, from the other side again |
| Super+1 to Super+9, Super+0 | another [desktop](#ten-desktops), 1 to 10 |
| Super+Shift+1 to 0 | moves the window to that desktop; you stay |
| Super+Enter | a new terminal ([term9](#term9)) |
| Menu key, Shift+F10 | what the right button does, at the cursor or the selected line; then the arrows and Enter. In rio, the menu of the window if there is nothing else |
| Super+D | opens an application: type a part of its name, Enter. Up and Down choose another one, Esc closes |
| Super+R, Super+M | another size, another place: the arrows (with Shift: a little) or the mouse, then Enter or a click. Esc, or the right button: as it was. A sign in the window says RESIZE or MOVE as long as that lasts |
| Super+F, the square next to the X, a double click on the title | the window fills the screen; again: as before |
| Super+H, `_` | hides (minimizes) a window; so does a click on the active window's name in the bar |
| Super+Shift+D | hides all windows of this desktop, and brings them back; also "Show desktop" in the menu |
| Super | opens the menu, and closes it; a letter goes to the next line that begins with it |
| a click on a name in the bar | shows that window |

Super is the Windows key. Your own desktop may use these keys itself: QEMU gets them
while it holds the keyboard, after a click in its window or Ctrl-Alt-G. Without that,
Alt+F4 may close QEMU itself, like pulling the plug.

### Ten desktops

Each window is on one of ten desktops, and the screen shows one of them, in rio too. A program that starts opens its window on the one
that is shown. The bar has the numbers of those with windows, and a click goes there; in rio they are in the corner at the bottom,
behind the windows, once you use more than the first one, and its menu has all ten, with what is on them, under "More". When you go to
another one, all ten numbers are in the middle of the screen for a moment: blue is where you are, grey are those with windows. The key of the desktop
where you are shows them, too. Alt+Tab, the arrows and the bar only know the windows
of this desktop; when the plumber or a program brings a window to the front, its desktop comes with it.

These are files, too: `desktop: 3` in a window's `contents` moves it, and the number in `/windows/.desktop` is the one that is shown:

    write /windows/.desktop 3

## Terminal

The shell's window. It can have any size: long lines are divided again, and `edit` and `less`
use the new size. The last 1000 rows above it are kept while the desktop is on.

| | |
|---|---|
| the mouse; double click; Shift and a click | mark text; a word, path or address; up to there |
| Ctrl-C with something marked, Ctrl-Shift-C | copy; Ctrl-C with nothing marked stops a program, as ever |
| Ctrl-V, Ctrl-Shift-V, Shift-Insert | paste |
| the right button | Copy, Paste, Select all |
| the wheel, Shift + Page Up/Down | scroll back; in `edit` and `less`, the wheel moves in the text |

If what is pasted has several lines, a menu asks first, because the shell would run each of
them at once. Esc: paste nothing.

## term9

`/apps/term9.py [folder]`, in the menu too: a terminal as in Plan 9. You can have as many as you like, each with a
shell, folder and history of its own. The Terminal above stays: it is the computer's console.

**The window is a text.** All of it can be marked, copied, changed and removed, as in an editor. What is
at the end, behind the prompt, is sent with Enter: to the shell, or to the program that runs, if it asks
something. Pasted lines wait for Enter, too.

| | |
|---|---|
| the middle button, Ctrl and a click | runs a word that is a command, or all that is marked; opens a file, an error, an address, as the [plumber](#the-plumber-opening-what-a-text-is-about) says |
| Up, Down; Tab | earlier lines; the rest of a name, twice: all that fit |
| Ctrl-C | copies, if something is marked; else stops the program. Ctrl-\ always stops it |
| Ctrl-D | the end of what a program reads; at an empty prompt, closes the window, as `exit` does |
| Ctrl-U, Ctrl-L or `clear` | removes what is typed; all of the text |
| the right button | Run or open, Cut, Copy, Paste, Select all, Interrupt, New window |

**Programs open inside it.** `paint` (or `/apps/paint.py`) takes the place of the terminal, in its size if it can
have any; when it ends, the text is back, where the program's window was. With `&` at the end, `paint &`,
it gets a window of its own. It needs no changes for that, and it can't see the terminal's text: they are two windows, of which
the desktop shows one. `edit FILE` and `less FILE` open the Editor in this way.

A program that reads single keys (`planpi.key()`), or puts text at places of the screen, works only in the
Terminal. The last 5000 lines are kept. When the window is closed, the program that runs in it is stopped; those
started with `&` go on. In a [space](README.md#spaces) and on another machine, commands don't run.

In the folder of the window, `text.txt` is the text, and each line written into `do` runs as if it were typed:

    write /windows/term9/do ls /lib

## rio, the other environment

`environment: rio` in `/home/settings/general` gives the same windows the look and the ways of Plan 9's rio: grey behind them,
no bar, no titles, a colored edge around each. "It is now" in General settings changes it too, "Change to rio"
in the menu of the desktop's right button, and there "More", "Change to the desktop". It takes effect at once, and
all programs go on. What Plan Π starts with is another line, `start`: rio, unless you change it.

The right button beside the windows, or on the edge of one, opens the menu; so does Super. Beside the windows it works as in
Plan 9: press, move to a line and let go, which chooses it; the menu opens with what you chose last under the pointer.
Let go beside the menu, and nothing happens. After only a quick click the menu stays open, and another click chooses.

What you chose is then done with the right button, too; the left and the middle one end it instead.

| | |
|---|---|
| New | draw a rectangle: a [term9](#term9) opens in it. Only a click: one of the usual size |
| Resize | press on a window, then draw its new place |
| Move | take a window and pull it |
| Delete, Hide | press on a window: closes it, or hides it |
| the names below | windows that are hidden: back again |
| Programs, More | what is in `/apps`; the time and calendar, keyboard layout, settings, Terminal, the way back to the desktop |
| Power off | ends Plan Π, after the programs could save |

The pointer says what is next: a target to press on a window, a cross to draw, a box while one moves. What you draw is a grey
area with a red edge, over everything else. While you move a window or pull its edge, only a red edge follows the mouse; the
window comes when you let go.

Opened on an edge, the menu is for that window, which needn't be chosen again. Esc, or a press beside the
windows, ends what waits for the mouse, and so does another button while you draw, move or pull: all stays as it was.

The edges work without the menu, too: the left button pulls them to another size (at a corner, both ways), the right
button moves the window. Super + F fills the screen, and all other [keys](#changing-between-windows) are the same.

There is one title left: a window of a [space](README.md#spaces) or another [machine](README.md#other-machines) has an
orange edge with its name, so that it can't be taken for something else.

## The plumber: opening what a text is about

As in Plan 9, any text can be a link. Point at a file name, a web address, an error or a day,
and choose "Open" in the right button's menu; **the middle button does the same at once, and so
does Ctrl and a click**.

| for example | opens |
|---|---|
| `https://example.org`, `www.example.org` | the browser |
| `File "/apps/x.py", line 12`, `x.py:12` | the Editor, at line 12; if it has the file open already, there |
| `letter.docx`, `/home/pictures/Sea.jpg`, `notes.txt`, `/lib` | Writer, Pictures, Editor, Files; also names in what `ls` shows |
| `2026-12-26` | the calendar |
| a link in the browser | that page, in a new window |

It works in the Terminal, term9, acme, Editor, Writer, browser, and in fields. In the Terminal, names belong to
the folder where the shell is; in the Editor and Writer, to the one of the file.

The rules are the text file `/home/settings/plumber`; write your own there, they count at once. `plumb --check`
finds mistakes in it, `plumb letter.docx` opens something from the shell, and `plumb -n TEXT` only
says what would be started. In Python: `plumbing.find(line, at, folder)`.

A program is never run because a text names it: `/apps/files.py` opens in the Editor. For
texts of web pages, other machines, and programs in a space, only rules with `from: anywhere` count,
which is addresses and days at first: they can't make you open a file. Be careful with that
line in your own rules.

## Clock and calendar

The bar shows the day and time. A click there opens the calendar, `/apps/calendar.py`, and
another one closes it. Click a day to write notes for it; Page Up/Down change the month. A
day with notes has a star, and they are a text file such as `/home/calendar/2026-12-26`.

## Mail

`/apps/mail.py`, in the menu: reads, answers and sends your mail. `*` is a message that you haven't read, `>` one that you
have answered. "Save..." asks where an attachment goes. "Delete" moves a message to the trash of your server, and
from there deletes it for good. `mail.py ann@example.com` begins a new message. "Attach..." adds files to what you write, up
to 18 MB; "Remove" takes one away again. "Forward" sends a message on, with its text and its attachments, but not how it looks.

"Save draft" (Ctrl+S) puts what you write into the folder for drafts **on your mail server**, so you can go on with it on another
computer, and with drafts from there here: a double click on one, or "Edit", opens it. When it is saved again or sent, the
older one is deleted, but only after that has worked. Closing the window asks whether to keep it. Only the text of a draft
is kept: the look that another program gave it is lost when it is saved here, and the window says so. Until Mail is
connected, a draft waits in the outbox.

A message that is a page (HTML) is shown as one, with its fonts and colors; "As text" shows only what it says, and that is
remembered in `/home/settings/mail`. Such a page can do nothing:

- No scripts are run, and nothing is got from the net: no pictures, styles or pages inside of it. So nobody learns that you have
  read it. In place of a picture is its description, if it has one. That holds for pictures inside of the message, too.
- "Show pictures" gets those of this one message, until you go to another one. **Then the servers they are on learn that you have
  opened it, when, and from which address.** They get no cookies, and pictures too small to be seen, which are there only to
  tell on you, are left out. What gets them is `/bin/mailget.py`, which has the network but can't read mail.
- A click on a link first shows where it really leads, and warns if the link says something else. Only then the browser opens it.
- Its forms can't be filled in or sent.
- What takes it apart is `/bin/mailpage.py`, started anew for each message. Its [limits](README.md#limits-for-programs) let it
  read your mail and `/lib`, write what it has drawn into `/home/mail/drawn`, and nothing else: no network, no other files, no windows. If it takes too long, you get the text.

**Setup** needs your address and password; the servers are found from the address, or you fill them in (`imap.example.com`,
and to send with, `smtp.example.com`). About app passwords, and where the password is kept, the same holds as for
[faces](#faces); the file is `/home/mail/account`. If faces knows your mail already, Setup begins with that.

Everything is files:

| | |
|---|---|
| `/home/mail/boxes/INBOX/123/info` | who, to whom, about what, when, `seen`, `answered`, the attachments |
| `/home/mail/boxes/INBOX/123/body` | the text: `grep -r lunch /home/mail/boxes` finds it |
| `/home/mail/boxes/INBOX/123/page` | the HTML just as it came, once you have opened the message |
| `/home/mail/outbox/NAME.files/` | the attachments of the message `NAME` in the outbox; put them there first |
| `/home/mail/outbox` | what is to be sent: lines `to:`, `cc:`, `bcc:`, `subject:`, an empty line, the text; with `draft: yes` it is only saved |
| `/home/mail/state/do` | orders, a line for each: `look Sent`, `open 123 INBOX`, `delete 123 INBOX`, `send`; `maild.py --help` has all |

So another program can send mail while Mail is open: it writes the file under a name that ends in `.new`, renames it, and adds
`send` to `do`. **Any program that isn't limited can do that**, in your name. What couldn't be sent is `NAME.unsent`,
and `NAME.wrong` says why. If the connection breaks at the last moment, nobody can know whether the message went: then it isn't sent
again by itself.

- Here are the newest 100 messages of each folder that you have opened; the others stay on the server. It looks every 30 seconds.
- What you write is plain text.
- Missing: searching on the server, more than one account.
- The date of what you send has the time zone of the newest message in your Sent folder. If that is wrong, write `zone: +0200` into
  `/home/mail/account`.

What talks to the servers is `/bin/maild.py`, with [limits](README.md#limits-for-programs): it reads and writes only its
own folders in `/home/mail`; the window puts attachments where you want them. It gives the password only to a server that proves its name, and never without encryption. For a
server at home, write `network: yes` in `/limits/bin/maild.py`.

## FTP

`/apps/FTP.py`, in the menu: your files at the left, those of a server at the right. Select some and press "Send →" or "← Get"; whole
folders go, too. A double click opens a folder, or copies a file to the other side. The buttons above each side, and
the right button, open and edit files, make folders, rename and delete. It asks before it replaces a file.

**Edit** opens a file in the Editor (texts of up to 1 MB), also one that is on the server: **each time you save it there, it goes back to the server.**
**Open** does the same, with Pictures for a picture and the Writer for a `.docx`; a program is never run, only shown. If somebody else has changed the file
on the server meanwhile, you are asked first. If the connection has ended, the window says that the file is not on the server; it is sent when
you connect again. Leave the FTP window open as long as you edit: it is what sends the file.

| | |
|---|---|
| FTP with TLS | encrypted; the usual port is 21. Also called explicit TLS, FTPES |
| FTP, TLS at once | the same, encrypted from the first byte; port 990. Also called implicit, FTPS |
| SFTP (SSH) | files over [ssh](README.md#ssh-other-computers), with your keys, or it asks for the password; port 22 |
| FTP, not encrypted | **everybody on the way can read the password and the files.** Only after a question, and shown in red |

- The address can have a port, `server:2121`. The user is `anonymous` if you give none.
- It never goes on without encryption by itself: if a server has no TLS, you are asked before your password is sent.
- If a server's certificate isn't from a known authority, as at home, you see its fingerprint and decide. Later only that
  same one is good, and you are warned if it has changed.
- "Servers" has those you were connected to. They are files in `/home/ftp/servers`: how to connect, and the certificate that you
  trusted. **Passwords aren't kept**; you type them each time.
- If the connection breaks, it connects again and goes on from where it was, if the server can. A file that comes is only put in its
  place when it is complete. If you stop one that is being sent, a part of it stays on the server.
- Links in a folder are left out when the whole folder is copied, since they may lead anywhere.
- What speaks FTP is `/bin/ftpc.py`, a [limited program](README.md#limits-for-programs): it has the network, and none of your files. The window looks through
  the names that it brings, and gives it only the files that you send.

## faces

`/apps/faces.py`, in the menu: who has written to you, as in Plan 9. Each unread message in your mail is the face of
its sender. A click on one says from whom it is and about what.

**Setup** needs your mail address and password; the server is found from the address (`imap.` or `mail.` and
its domain, or what the large ones use). Google, Yahoo, Apple and AOL want an *app password*, which
you make in your account there; Microsoft's addresses don't work, as it lets no program in with a password.

**Faces** are pictures: click on a face, then "Picture...". Or put them in a folder:

    /home/faces/people/ann@example.com.png   for this address
    /home/faces/people/ann.jpg               for every ann@...
    /home/faces/people/example.com.png       for all others of example.com

PNG, JPEG or GIF, of any size. Without one, a face is the first letters of the name. The sender's address is only what the
message says, and that can be a lie: a face doesn't prove who wrote.

"Remove" takes a face away; the message stays in your mail. faces changes nothing there, and messages stay unread. When you read one
elsewhere, its face goes. It looks every 30 seconds, at the 60 newest unread ones.

Each face is a file in `/home/faces/mail`, and other programs may add their own:

    write /home/faces/mail/backup from: Backup has finished

**Your password** goes only to a server that proves its name, and always encrypted. It is asked for each time faces
starts, unless you choose "keep it": then it is in the file `/home/faces/account` as it is, for everybody who can read the disk
(also an [FTP](README.md#ftp-server) user or a machine that you let see `/`). An app password can be
taken back at any time, without changing your own.

What talks to the server is a program of its own, `/bin/facesd.py`, with [limits](README.md#limits-for-programs): it can
write in `/home/faces/mail` and `/home/faces/state` and read nothing of yours. For a mail server at home, write
`network: yes` in `/limits/bin/facesd.py`, and in Setup its name; with another port, `name:1993`.

## catclock

`/apps/catclock.py`: a cat that shows the time. Its eyes and its tail go from side to side.

## xclock

`/apps/xclock.py`: the clock of the X Window System, with hands, in a window of any size. The right button changes to the date and time as
text, and adds a hand for the seconds; it stays like that the next time (`/home/settings/xclock`). As with the original, `xclock.py -digital`
and `xclock.py -update 1` do that, too; `-analog` brings the hands back.

## Games

The menu has a line Games, and so has Programs in rio. It is the folder `/apps/Games`: a program that you put there is in it, too.

**Four in a row**, for two at this machine or against the computer (easy, normal, hard; you are red). Four discs in a line win: across, down or
diagonal. Click on a column or press 1 to 7; or choose with the arrows, and Enter, Space or Down lets go. U takes a move back, N begins a new game, in
which the other one starts. The game is the file `/home/games/four/moves`, a column for each move; it goes on from there the next time.

**Blocks** fall, and a full row goes away; several at once give more points, and every 10 rows it gets faster.

| | |
|---|---|
| Left, Right, Down | move; Down gives a point for each row |
| Up or X, Z | turn, turn the other way |
| Space | drop: two points for each row |
| P, N | pause (also when the window is minimized), new game; also with the right mouse button |

The window can have any size. The ten best results are in `/home/games/blocks/scores`: points, rows, level, day.

## stats

`/apps/stats.py`: graphs of what the machine is doing, after the program of Plan 9. Each second they move one pixel to the
left. The right button adds graphs and machines and drops them, and `/home/settings/stats` keeps which there are.

    /apps/stats.py -lme &       # only load, memory and network
    /apps/stats.py -T 5 &       # looks every 5 seconds; from 0.1 to 3600
    /apps/stats.py bob &        # this machine and bob side by side; also several

| | |
|---|---|
| `-u` cpu | how much of the time the processor had something to do |
| `-l` load | how many programs ran or wanted to, on average |
| `-m` mem | memory in use, of all there is |
| `-e` ether, `-r` etherin, `-t` etherout | bytes to and from the network: both, in, out |
| `-c` context | how often the processor went from one program to another |
| `-i` intr | interrupts; 100 a second are the clock's |
| `-s` syscall | how often programs asked the kernel for something |

Below the name are the value now and what the whole height means, which grows and shrinks with what is shown.
The numbers come from [`/proc/stats`](README.md#running-programs-proc).

With [other machines](README.md#other-machines), each has a column. The same height means the same in all of them, except for
memory, where it is all that each has. A machine must allow it: there, in Machines, "It may see what this machine is doing
(stats): yes", or `machine stats ann yes`. If there is nothing to show, the reason is beside the name.

## Editor

Files opens texts of up to 1 MB in it; `/apps/editor.py FILE &` does so in the
Terminal. Text is UTF-8, and these are shown in colors, by the end of their names: Python, HTML (also XML and SVG), CSS, JavaScript (also
JSON) and PHP; styles, scripts and PHP also inside a page. Lines of more than 5000 characters stay without colors. acme and `edit` do the same.

| | |
|---|---|
| Shift + arrows, Home, End, Page Up/Down; the mouse; double click | select text; a word |
| Ctrl-C, Ctrl-X, Ctrl-V, Ctrl-A | copy, cut, paste, select all; also with the right button |
| Ctrl-Z, Ctrl-Y | undo, redo |
| Ctrl-S, Ctrl-O | save, open |
| Ctrl-F, Ctrl-N, Ctrl-G | find, find the next one, go to a line |
| Ctrl-K | cut the line |
| Tab, Shift+Tab | with several lines selected: move them right or left |

It has the clipboard in common with `edit`: the file `/clipboard`. "Debug" in the right button's menu opens a
Python program in the debugger.

## Debugger

`/apps/debugger.py FILE [LINE]`, in the menu too: an Editor that runs the program step by step. At the right are the
variables, below them the functions that have called each other, and at the bottom what the program prints.

| | |
|---|---|
| F5, "Run" | saves and runs the program; when it is stopped: on to the next breakpoint |
| F10, "Step over" | the next line. While nothing runs, a step starts the program and stops at its first line |
| F11, "Step in" | also into the function that the line calls; not into those of `/lib`, unless a breakpoint is there |
| Shift+F11, "Step out" | until this function has returned |
| F8 | until the line with the cursor |
| F6, "Pause"; Shift+F5, "Stop" | stops it where it is; ends it |
| F9, a click on the number of a line | a breakpoint, a red square. On a line where no statement begins, the next one counts |
| Shift+F9 | a breakpoint with a condition, such as `n > 10`: a red diamond. If the condition is an error, it stops and says so |
| Ctrl-B; F2, Shift+F2 | a bookmark, blue; the next one, the one before, also in other files |

The line that comes next is yellow. If it is in another file, that file is shown, and can be changed too; what you change counts
when you run the program again. Breakpoints and bookmarks move with their lines and are kept in `/home/debugger/marks`.

**Variables.** A click opens a list, a dictionary or an object. Red is what has changed since the last stop in this function.
A double click on a value shows all of what fits in a line there, and changes a variable. A click on a function below shows its line and
its variables. In the field at the bottom you type Python while the program is stopped, `len(points)` or `total = 0`; "Evaluate" in the
menu does it with the marked text. A function can't get new variables in this way. To show values, none of the program's own
code runs, so objects are shown with their fields, not with their `__repr__`.

**Errors.** An exception that nobody catches stops the program in red, where it happened, with all variables as they
were. It can't go on from there.

**Input.** While the program runs, the field is for its `input()`. "Arguments" in the menu is what it finds in `sys.argv`.

A program that waits, for a key or a window, stops only at its next line. `planpi.key()` doesn't work here: there is no console.
A program with a file in `/limits` runs without them here; the debugger asks first. Programs take about twice as long in it; without it, nothing is slower.

## acme

`/apps/acme.py [files or folders]`, after the program of Plan 9: files, folders and what commands
show, side by side in columns. It has no menus. **Any word can be a button**: the middle button, or Ctrl
and a click, runs the word if it is a command and opens it if it is something else. "Run or
open" in the right button's menu does the same.

| what you click | |
|---|---|
| `ls`, `uptime`, any command of the shell or in `/bin` | runs, in the folder of the pane; what it shows comes into the pane `+output` of that folder |
| `notes.txt`, `x.py:12`, `File "x.py", line 5`, `/lib` | a pane with that file, at the line, or the folder |
| `https://example.org`, `letter.docx`, `2026-12-26` | what the [plumber](#the-plumber-opening-what-a-text-is-about) has for it |
| any other word | the next place in the text that has it |
| several words that are marked | one command, such as `grep -n text *.txt` |
| a part of the name at the top of a pane | that folder |

The line at the top of a pane is text, too. Write your own words there, with **two spaces between
them**: `python test.py` between others is then a button that runs your program. Enter runs the one
where the cursor is. What new panes get at the top is in `/home/settings/acme`.

| words of acme itself | |
|---|---|
| `New`, `New column`, `Close`, `Close column`, `Exit` | panes and columns; it asks first if something isn't saved |
| `Save`, `Save all`, `Reload` | another name at the top, then `Save`: saves under that name |
| `Undo`, `Redo`, `Cut`, `Copy`, `Paste`, `Find`, `Find text` | in the text of this pane |
| `Stop`, `Clear` | for `+output`: ends the commands that run, removes the text |
| `\|sort`, `>wc`, `<uptime` | a command gets the marked text, or all of it, and its result takes the place of it; only gets it; only puts its result there |
| `12` | goes to that line |
| `Help` | a short guide |

The small square in front of a name moves the pane, also to another column; a click on it gives the pane
all the room, and one more click shares it again. A column's square changes the width. A
dark square means: not saved. The keys are those of the Editor.

A program's file alone, such as `test.py`, opens; `python test.py` runs it. Commands get no
keyboard: for programs that ask something there is the Terminal, and `edit` and `less` open a
pane. `clear`, `reboot` and `poweroff` work only there. Commands that still run end when their pane or
acme is closed. `+output` keeps the last 5000 lines, and a command that shows more than 4 MB is stopped.

**Every pane is a folder**, such as `/windows/acme/3`, which other programs can use:

| | |
|---|---|
| `body`, `tag` | the text, and the line at the top; written into, they change the pane |
| `append` | what is written there is added to the end |
| `do` | each line is a click: `Save`, `python test.py`, `12`, `/welcome.txt`. `/windows/acme/do` is for acme as a whole |

    write /windows/acme/do /welcome.txt

In a [space](README.md#spaces) and on another machine it is an editor only: commands don't run there.

## Writer

Writes documents with titles, lists, fonts and pages, and keeps them as `.docx` files, which
Word and LibreOffice open too; and it opens theirs. A name that ends in `.txt` saves the text
alone. New documents go to `/home/documents` unless you say otherwise.

| | |
|---|---|
| Ctrl-B, Ctrl-I, Ctrl-U | bold, italic, underlined: the selection, or what is typed next |
| Ctrl-L, Ctrl-E, Ctrl-R, Ctrl-J | left, center, right, justified |
| `*` or `-` and a space, `1.` and a space | at the start of a paragraph: a list; Enter in an empty item ends it |
| Tab, Shift+Tab | at the start of an item: one level deeper, or back |
| Ctrl-Z, Ctrl-Y; Ctrl-X, Ctrl-C, Ctrl-V, Ctrl-A | as in the Editor |
| Ctrl-F, F3, Ctrl-H | find, find the next one, replace |
| Ctrl-N, Ctrl-O, Ctrl-S | new, open, save |
| the button Picture | puts a PNG, JPEG or GIF picture into the text |
| a click on a picture | selects it: move a corner to change its size; Delete, Ctrl-X and Ctrl-C work; the right button offers sizes |
| two clicks, three clicks | select the word, the paragraph |

It has three families of fonts, which take as much room as Arial, Times New Roman and Courier
New; other fonts are shown as the one most like them, and keep their name in the file. It can't
show tables (only their text), headers and notes. Pictures stand in the text like a letter, also
those that had another place in Word; all of a document together can have up to 10 MB. It says so when it opens a file that
has them, and asks before saving would remove them. Where pages end may differ a little from Word.

## Browser

Type an address, or words to search for; F6 or Ctrl-L goes to the address and selects it.
Tab goes to the next link and Enter follows it; Space, Page Up/Down, Home and End move in the page. Backspace goes back, Esc stops
loading, Ctrl-D makes a bookmark, Ctrl-R loads again and Ctrl-S saves.

It opens with DuckDuckGo's page for simple browsers, `duckduckgo.com/lite`, and so does the Home button. Type `bookmarks` as the
address for the page with your bookmarks. For another home page change `home:` in `/home/browser/settings`; `home: bookmarks`
makes it that page, which needs no network.

Text on a page is marked with the mouse, a word with a double click, all of it with Ctrl-A;
Ctrl-C copies it. The right mouse button has a menu for that, and for the address of a link. A
double click in the address selects all of it, as in every field.

On an image, the right mouse button offers more:

- **Copy image**: Ctrl-V puts it into a document of the Writer. It is in the file `/clipboard`, so
  `cp /clipboard /home/pictures/cat.png` works, too. WebP and SVG images are copied as PNG, on white.
- **Download image**: asks where the original goes.
- **Open image in browser**: shows it alone; Backspace goes back.

It shows text, links, tables, forms, pictures (PNG, JPEG, GIF, WebP and SVG) and style sheets (CSS)
in the fonts of Plan Π: colors, borders, round corners, columns, grids, background pictures, half-transparent
areas. The button **Plain** shows pages without their style sheets, which can be easier to read;
**Styled** brings them back. **No images** leaves out the pictures: their descriptions are shown
instead. **Images** brings them back; the browser remembers which one you chose.

Pages are like the original, not the same. A site's own fonts, shadows and animations are left
out, and gradients have one color. Bars that would stay over the page aren't shown. Menus and pages that
need JavaScript work only where you [allow it](#javascript-for-sites-you-trust).
Large pages (news sites, long Wikipedia articles) can be read after 1 to 4 seconds and are
complete after 2 to 7, measured in QEMU without KVM; a second visit is faster.

The page can be read and scrolled while its pictures arrive: those that can be seen first, and the
smallest one that is large enough when a site offers several sizes (`srcset`). Those further down
are fetched when you come near them. AVIF pictures can't be shown: when a site answers with one,
the browser asks for the same address with `?original` added, which some sites understand.

| | |
|---|---|
| `/home/browser/bookmarks` | each file is a bookmark, with the address in it; folders are groups |
| `/home/browser/settings` | `home:`, `search:` (what is typed comes after it), `pictures: no`, `styles: no`, `agent:` (the name it gives) |
| `/home/browser/javascript` | each file is a site whose pages may run JavaScript; deleting the file ends that |
| `/home/downloads` | where saving begins; you can choose [any other folder](#opening-and-saving) |
| `/limits/apps/browser.py` | what the browser may do |

### Pages inside of pages

Some pages show others in a frame (`<iframe>`): maps, forms, comments, advertisements. Each one is a folder in that
of the page, `/windows/Browser/page/frame12/`, with its own `contents`, fields and pictures. The wheel scrolls the one
under the mouse, and at its end the page around it. Links in it open in it, unless they are meant for the whole window;
Backspace leaves the whole page.

The page around it and the one inside can't look into each other, only send each other messages. A page inside of
another site's page doesn't get your cookies (unless its server marked them `SameSite=None`), so it doesn't know that
you are signed in. It can open another page in your window only when you have clicked in it, or if it is of the same
site. Sites can forbid that their pages are shown in others; then there is a link instead.

There are at most 10 on a page, 3 in each other, with 1 MB each. If there isn't room for them, the page is shown without.

### JavaScript, for sites you trust

It is off. The button **JS: off** allows it for the site of the page you are looking at, after a
question, and loads the page again; **JS: on** turns it off. All other sites stay without it, also
those you get to from there. `example.com` and `www.example.com` are the same site;
`mail.example.com` is another one. If you allowed it on an encrypted page, that doesn't count for
unencrypted ones (`unencrypted: no` in the file).

Allowing a site means trusting also the programs it brings along from others (statistics,
advertisements). They run on that page and see what you type into it. That isn't so for a page inside of the page: it runs
scripts only if you allowed its own site, too. The line at the bottom names those that you haven't (`JavaScript, but
not for example.com`), and then the button **JS: on** asks whether to allow them or to turn all off.

Many pages work, also those made with React or jQuery. What doesn't: video and sound, drawing (`canvas`),
WebSocket, uploading files, dragging, and signing in with another
site's account. Banks and large web applications won't work. Pages with a lot of scripts are slow: in.gr
can be read after 3 seconds, but needs close to a minute with its scripts. **Stop** or Esc ends the
scripts of a page until it is loaded again.

A page can start **workers** (Web Workers): scripts that calculate something while the page goes on and takes your clicks.
They can't see the page, only get messages from it and send some back, and get data from the network under the rules
below. The browser gives each a moment in turn, so they make nothing faster, but nothing waits for them either. They
end with their page, and only a page whose site you trust can have them. `SharedWorker`, `ServiceWorker` and
workers inside of workers are missing.

What scripts say, and their mistakes, is in the file `console` in the folder of the window.

What scripts can't do, on any site:

- reach files, the clipboard, other windows or your own network;
- read other sites, unless those allow it (the `Access-Control-Allow-Origin` rule), or send them your cookies;
- see cookies that a server keeps for itself (`HttpOnly`), or use those or the storage of another site;
- run without end: a script is ended after 30 seconds (Stop or Esc ends it at once), and after the third time there are no more on that page. It has
  20 MB; if a page doesn't fit with its scripts, it is opened without them. A page inside of another has 24 MB (all of them 60),
  and no more scripts after the first time. There are at most 6 workers. Each has 24 MB, which count with those of the pages
  inside, and is ended when one piece of its work has taken 2 minutes;
- keep opening windows or pages: after 3 questions or 8 pages without a click of yours, that is over.

What pages store with `localStorage` is forgotten when the browser closes.

### What a page can't do

- Without your permission pages can't run anything, and nothing opens by itself.
- The browser is a [limited program](README.md#limits-for-programs). It can't read your
  files, change anything outside `/home/browser`, start or stop programs, or see what you copied:
  the desktop does the pasting. It doesn't start without its limits.
- It runs in [user mode](README.md#memory-and-isolation): even if a page found a mistake in the
  browser and ran code of its own, the processor would keep that out of the rest of Plan Π.
- It can't connect to your own computer or others in your home.
- Encrypted pages open only if the certificate is right. The line at the bottom says when
  a page is not encrypted.
- Style sheets are only read. They can name background pictures, which are fetched like all
  pictures: from the internet only and without cookies. What a page draws stays inside the page's
  part of the window.
- Cookies are forgotten when it closes; pictures and style sheets get none. Neither are
  encrypted connections remembered after that.

[README.md](README.md#memory-and-isolation) says what this rests on. For passwords that
matter, use the browser of your own computer: this one has not been checked by others.

## Files

| | |
|---|---|
| Enter, double click | opens; Backspace goes up |
| Shift or Ctrl with click, Shift + arrows, Ctrl-A | several items |
| Ctrl-C, Ctrl-X, Ctrl-V | copy, cut, paste, also between two Files windows |
| Ctrl-R, Delete, Ctrl-N | rename, delete, new folder |
| Days back, or Ctrl-B | asks for a number, and shows this folder as it was so many days ago; 0 goes back to now |
| a letter | the next name that begins with it |
| right button | a menu, also to run programs, as [administrator](README.md#home-and-the-administrator) too, and show files whose name starts with a dot |

A click on Name, Size or Changed sorts. There is no trash, but [snapshots](README.md#snapshots) keep how the files were on each day: "Earlier versions" in the menu of a
file shows those that are different, and brings one back.

**Days back** goes to the last snapshot of that day, or of the last day before it that has one. The title says of when it is. Folders can be opened there and files copied,
but not changed. "Bring back" in the menu puts what is selected back where it was, or the whole folder if nothing is. A deleted file is found in the same way.

## Snapshots

The list has all [snapshots](README.md#snapshots), the newest first. A double click shows the files as they were then, in Files, where nothing can be
changed; they can be copied from there. "Make one now" makes one more, and "Each day" says whether one is made by itself.

"Earlier versions" in the menu of Files shows the same window for one file or folder: only the versions that differ, with
"Bring it back". That makes a snapshot of now first, so nothing is lost.

## Opening and saving

Editor, Writer, acme, Paint, Pictures, Mail ("Attach" and "Save..."), the browser ("Save" and "Download image"), faces and Background have the same window to choose a file in:

- at the left the usual folders, those of [other computers](README.md#far-their-files), and "Everything"; above, the folder that is
  shown, which can be typed too; "Up" (or Backspace in the list) and "New folder"
- a double click or Enter opens a folder or takes the file; a letter goes to the next name that begins with it; a click on Name, Size
  or Changed sorts
- the name is below. When saving, it can be typed at once; a path such as `/home/a.txt` works as well. If there is such a file, it
  asks before it is replaced
- where only some kinds of files make sense, the button at the lower left shows all files instead

It begins in the folder of the file that is open, else where the last one was, else in `/home/documents`. Esc closes it.

Paint saves PNG pictures of 400 x 310; Ctrl-S does it, too. It can't open them again to go on; Pictures shows them.

What the browser and Mail save begins in `/home/downloads`, or where the last one went, with a new name if there is such a file already.

### Saving for limited programs

The browser may not write where you want, and doesn't learn to: it asks the desktop. That works for every
[limited program](README.md#limits-for-programs) with a window, through files in the window's folder:

| | |
|---|---|
| `.save as` | what is to be saved, up to 8 MB; first |
| `save as` | then this one, with a name to begin with |
| `saved as` | what became of it, in one line: `Saved as /home/a.png`, `Not saved` or why not |

The desktop takes them and starts `/bin/saveas.py`, which shows the window with the name of the program in its title. So a
limited program can offer a file, but only you say whether and where it is kept, and the program sees nothing of your folders but
that one path. One file at a time. For programs in a [space](README.md#spaces), on another machine or with private windows
it isn't done; there the browser adds a new file to `/home/downloads` as before.

## By hand, in the Terminal

    mkdir /windows/note
    write /windows/note/contents Hello from a folder
    edit /windows/note/contents

The window changes when the file is saved. Dragging it changes `x` and `y` in the
file. `rm /windows/note` closes it.

## The contents file

Lines of `property: value`, an empty line, then text:

    title: My note
    x: 100
    y: 80
    background: yellow

    This is the text in the window.

Every property may be left out. A window without a size gets one that fits.

Subfolders are the parts of the window. Each has its own `contents`, and may have
parts inside. A part's `kind` is one of:

| kind | |
|---|---|
| `text` | shows its text; `align`: left, center, right |
| `button` | its text is the label; `drop: One\|Two`: a menu opens below it, and the choice comes as `menu` |
| `field` | the user types into its text; 42 or more pixels high, it has several lines; `secret: yes` shows stars; `select: 1` selects all of it, `select: 2` again |
| `list` | one item per line; `selected` is the number of the chosen one, from 0 |
| `picture` | shows `picture.ppm` in its folder, or `file:`; the format is PPM (P6) |
| `box` | only holds other parts; `border`: a color |
| `terminal` | the text console; it has the size of this part in the window `Terminal` |
| `page` | text in several colors, for programs that take care of it themselves, such as the editor |
| `drawing` | text in any font and size, and areas, at any place, for such programs too |

A `list` can do more. With columns, the texts in a line are separated by tabs:

| property | |
|---|---|
| `columns: 0 -88 -148` | widths; 0: what is left; negative: aligned to the right |
| `header: Name\|Size\|Changed` | titles above the columns |
| `icons: yes` | the first text is an icon: `folder file program picture up` |
| `multiple: yes` | several items, with Shift and Ctrl; `selected: 2 3 7` |

A `page` starts 4 pixels from its corner, and each character has 8 x 16. The keys come
to the program as `key`, the mouse as `press`, `drag`, `release` and `wheel`. Rows and
columns count from 0:

| property | |
|---|---|
| `inks: 0 4 8 blue, 1 0 3 #1E7B34` | colors of letters: row, from, to, color |
| `shades: 0 4 8 yellow` | the same behind the letters |
| `cursor: 2 10` | row, column |
| `styles: 0 4 8 bold+underline` | also `large`: twice as wide and high, over the next row; what follows in the row moves to the right |
| `areas: 2 5 30 4 #eeeeee tb grey` | behind the text: column, row, width, height, color or `-`, sides with a line (`t r b l`) or `-`, its color |
| `scroll: 30 25 400` | for the bar at the right: first row shown, how many, how many there are |
| `scrolls: yes` | the text is all there is, and the desktop scrolls it, with the parts in the page; `scroll` comes as an event |
| `top: 120` | with `scrolls`: go to this row; `120 2` to go there again |

A `drawing` has a line of text for each thing in it, the later ones on top. Positions are
pixels, sizes of letters tenths of a pixel; the fonts are `sans`, `serif` and `mono`, with
`-bold`, `-italic` or `-bold-italic`:

    fill 20 10 200 30 #ffeeaa
    text 24 32 190 serif-bold #202428 The y of a text is where its letters stand
    picture 20 60 320 200 small.ppm
    fill 20 280 200 30 #ffeeaa80 8
    hand 24 16 90 20 page.html
    new

A `fill` can have two more digits in its color, `00` (can't be seen) to `ff`, and at the end the
radius of its corners. A picture is a PPM file of just that size; without a path, it is in the folder of the `drawing`.

With `scrolls: yes` and `long: 5000`, its height, the desktop scrolls a `drawing` and the parts in it;
`top` and the event `scroll` are then in pixels. 
With `copy: yes` the user can mark its text and copy it; the program learns nothing of that, and
`press` comes when the button is up again, if nothing was marked. `new` before a `text` says that a new paragraph begins. The
mouse pointer is a hand over the area of a `hand`; it may end with the address of a link, which
can be copied, relative to the property `base`.

`cursor: x y height`, and `scroll` with pixels, work as in a `page`, and so do the events. In
Python, `fonts.get("serif").widths(text, 190)` says where each letter begins.

| property | |
|---|---|
| `x`, `y` | position in the window or box; negative: from the right or bottom edge. Without them, parts go below each other in order of name |
| `width`, `height` | size; 0 or negative: up to that far from the edge |
| `color`, `background` | a name (black white grey silver red green blue yellow orange purple cyan brown pink) or `#rrggbb` |
| `menu: Open\|Copy` | what the right mouse button offers on this part |
| `keys: all` | for a `page`: Ctrl+Shift+C and Ctrl+Shift+V come as they are, not as Ctrl+C and Ctrl+V |
| `act: Run or open` | for a `page`: the middle button, and Ctrl and a click, come to the program as `act`, not to the plumber; so does this line, the first one in the right button's menu |
| `picture_menu: Copy\|Save` | the same for the pictures in a `drawing`. After a choice there that begins with "Copy", the program may put one PNG, JPEG or GIF on the clipboard: as the file `copied` in the folder of the part, within 20 seconds |
| `title`, `resizable: no`, `minimized: yes`, `maximized: yes` | only for windows; `width` and `height` stay as they were before, and `inside: 1022 717` is the size it has while it fills the screen |
| `desktop: 3` | only for windows: the [desktop](#ten-desktops) it is on; without it, the first |
| `place: center` | only for windows: in the middle, if there is no `x` and `y` |
| `file: /home/documents/a.txt` | only for windows: the file it shows. The plumber goes to this window instead of opening the file again, and names in it belong to that folder |
| `focus: name` | only for windows: the part that has the keyboard |
| `front: 1` | only for windows: with each other value than before, the window comes to the front |
| `pid` | only for windows: the program it belongs to. The window goes away when that program ends, and nothing in it is ever saved to the disk |

Folders whose name starts with a dot are left out.

## The events file

What the user does is added to the file `events` in the window's folder, a line
for each event. The program reads and deletes it. `<part>` is the part's path
inside the window, such as `ok` or `buttons/ok`.

| | |
|---|---|
| `click <part>` | a button |
| `change <part>`, `enter <part>` | typing in a field; Enter in a field of one line |
| `select <n> <part>`, `open <n> <part>` | an item in a list; double click or Enter; `select -1`: none |
| `head <n> <part>`, `menu <n> <part>` | a column's title; a line in the right button's menu |
| `again <text>` | the user pointed at something that this window shows already: what the program would have been started with, without the file |
| `picture <n> <x> <y> <part>` | a line of `picture_menu`, and the place on the page |
| `press <x> <y> <part>`, `drag ...`, `release ...` | the mouse on a picture or page |
| `act <x> <y> <part>` | a click that runs or opens, on a part with the property `act` |
| `wheel <n> <part>` | the wheel on a page; negative: up |
| `scroll <row> <part>` | a page with `scrolls` now begins with this row |
| `key <n>` | a key that no part used; numbers as from `planpi.key()` |
| `resize <width> <height>` | |
| `close` | the X. If the program hasn't read it when X is clicked again, it is stopped |

A window without `pid` is deleted by its X.

## On another machine

A program in a space such as `on-bob` has its windows on the machine bob: README.md,
[Other machines](README.md#other-machines). It needs no changes: `/windows` is `/far/bob/windows`
for it, and what is written there appears in `/windows` of bob a moment later; what the user does comes
back in the same way. In `/windows` of bob, `machine: ann` says where the program runs.

- A `picture` or `drawing` can only show files in the window's own folders: put them there.
- `terminal` shows nothing there. If both sides change a property at once, the program's
  change counts if it arrives later.
- Without a connection, `Window()` raises `ConnectionError`.
- A program that bob has started here is in the space `from-bob`, with limits: its files are in `/home/documents`.

## In Python

    from window import Window

    w = Window("Hello", width=200, height=120)
    w.add("text", "label", "What is your name?")
    w.add("field", "name")
    w.add("button", "ok", "OK")
    for event in w.events():
        if event.kind == "click":
            w["label"].text = "Hello " + w["name"].text

Save it in `/apps` to have it in the menu. It stays on
the disk ([README.md](README.md#disk)).

| | |
|---|---|
| `Window(title, text="", **properties)` | makes the folder |
| `w.add(kind, name, text="", **properties)` | adds a part and returns it; parts have `add` too |
| `w["name"]` | a part |
| `part.text`, `part.get("x")`, `part.set(x=5)` | read and change its file |
| `w.events(every=None)` | waits for events until the window is closed; with `every=1`, also a `tick` when a second passes without one |
| `w.poll()` | the events so far, without waiting |
| `event.kind`, `event.name`, `event.values` | what, which part, the numbers |
| `w.close()` | deletes the folder |

`dialog(title, text, buttons=("OK",), field=None)` asks something and returns the
button, or with `field` what was typed; `None` if it was closed.

`window.py` only uses files. The `planpi` functions behind it are useful alone too:

| | |
|---|---|
| `changes(path)` | a number that grows whenever the file, or anything in the folder, changes; 0 if it doesn't exist |
| `wait_change(path, seen, seconds=None)` | waits until `changes(path)` isn't `seen` any more |
| `replace(path, old, new)` | writes a file in one step if it still holds `old` (`None`: always); returns whether it did |
| `Watch(path)` | for `select.poll()`: readable when `changes(path)` isn't what its `look()` returned last |
| `shell(line, folder, output, input=None, terminal=None)` | does what the shell does with a line, such as `ls \| sort`, without waiting. What it shows, errors too, goes to the file `output`; the first program reads the file `input`. Returns the folder afterwards, which `cd` changes, and a list of pids. With `input=True` also a number for `feed`. `terminal`: the window in whose place its programs open. Not for limited programs or in a space |
| `feed(number, text)` | gives the first of those programs something to read; `None`: that was all |
| `append(path, text)`, `take(path)` | add to a file; read and delete it, each in one step; `take(path, True)`: as bytes |

Writing `contents` with `open(path, "w")` works too, but the desktop may show it
half written for a moment. `replace` avoids that.

A window to choose a file in, as above:

    from choosing import choose
    path = choose("Open", kinds=("Pictures", (".png", ".jpg")))       # None if it was closed
    path = choose("Save as", "Save", "/home/documents", save="a.txt")  # has asked before a file is replaced

## Limits

Only a `drawing` has fonts; everything else has one, of one size. The Editor, acme and Writer can
select any text, so can the browser; fields only all of it (Ctrl-A or a double click), other pages none. All programs that aren't limited can change all windows,
since they are files; except those of programs that run as [administrator](README.md#home-and-the-administrator), and private ones ([limits](README.md#limits-for-programs)), such as those of ssh.
