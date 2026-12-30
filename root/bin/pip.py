"""pip install <names>      gets libraries for Python from pypi.org, and what they need
      -u: also if they are there already in an older version
      -c: also those with parts in C, without these parts; few work
      -r <file>: the names are in this file, one on each line
      -i <address>: from there instead of https://pypi.org/simple/
    pip list                what is installed
    pip show <names>        what is known about it
    pip remove <names>

A name can have versions: pip install 'idna>=3,<4'. It can also be a file.whl in /home/downloads.
The libraries go into /home/python, where all programs find them, except those in /bin and /apps,
and those with the administrator's rights. Only libraries written in Python can work."""
import os
import sys
import time

from command import Command
import packages
from packages import Problem

# What people write who know the other pip
WORDS = {"uninstall": "remove", "rm": "remove", "freeze": "list"}
args = [{"--upgrade": "-u", "-U": "-u", "--index-url": "-i", "--requirement": "-r"}.get(a, a) for a in sys.argv[1:]]
c = Command(__doc__, "uc", "ri", least=1, args=args)
what, names = WORDS.get(c.names[0], c.names[0]), c.names[1:]


def warn_about_others(there):
    """Libraries whose needs aren't met any more."""
    for name, d in sorted(there.items()):
        for r in packages.requirements(d.metadata):
            if r.name in packages.PROVIDED:
                continue
            other = there.get(r.name)
            if other is None:
                print(f"Note: {d.name} needs {r.shown}, which isn't there")
            elif not packages.fits_all(packages.Version(other.version), r.specs):
                print(f"Note: {d.name} needs {r.shown}{packages.spec_text(r.specs)}, and {other.version} is there")


def install():
    roots, files = [], {}
    wanted = list(names)
    if c.r:
        with open(c.r) as f:
            for line in f:
                line = line.partition(" #")[0].strip()
                if line and line[0] not in "#-":
                    wanted.append(line)
    if not wanted:
        c.usage("which libraries?")
    for text in wanted:
        if text.endswith(".whl"):
            w = packages.local_file(text)
            files[packages.plain(w.library)] = w
            roots.append(packages.Requirement(w.library))
        else:
            roots.append(packages.Requirement(text))
    for r in roots:
        if r.name in packages.PROVIDED:
            print(f"{r.shown} is a part of Plan Π already")
    if c.i and c.i.startswith("http://"):
        print("Note: that address isn't encrypted; others on the way could change what you get")
    index = packages.Index(c.i or packages.INDEX, c.c)
    if not os.path.isdir(packages.HOME):
        os.mkdir(packages.HOME)
    try:
        chosen = packages.choose(roots, index, files, c.u)
        if not chosen:
            if any([r.name not in packages.PROVIDED for r in roots]):
                print("Everything is there already" + ("" if c.u else "; pip install -u looks for newer ones"))
            return
        for w in chosen.values():
            index.download(w)
        files, left = packages.install(list(chosen.values()))
    finally:
        packages.clean()
    there = packages.installed()
    tops = set()
    for d in there.values():
        for f in d.files or ():
            tops.add(f.partition("/")[0].replace(".py", ""))
    cache, until = {}, time.monotonic() + 8
    print("Looking whether they can work in Plan Π ...")
    for w, list_, gone in zip(chosen.values(), files, left):
        if any([not g.count(".data/") for g in gone]):
            print(f"Note: {w.library}: the parts in C were left out")
        notes = packages.look(list_, tops, cache, until)
        if notes:
            print(f"Note: {w.library} may not work, or only a part of it:")
            for text in notes:
                print("     ", text)
    warn_about_others(there)


def find(there, name):
    d = there.get(packages.plain(name))
    if d is None:
        c.error(name + " isn't installed")
    return d


try:
    if what == "install":
        install()
    elif what == "list" and not names:
        for name, d in sorted(packages.installed().items()):
            print(f"{d.name}=={d.version}" if c.names[0] == "freeze" else f"{d.name:<24}{d.version}")
    elif what == "show" and names:
        there = packages.installed()
        for name in names:
            d = find(there, name)
            if d:
                m, files = d.metadata, d.files or []
                size = sum([os.stat(f"{packages.HOME}/{f}").st_size for f in files if packages.inside(f) and os.path.exists(f"{packages.HOME}/{f}")])
                print(f"{d.name} {d.version}: {m['Summary'] or ''}")
                for label, text in ("licence", m["License-Expression"] or (m["License"] or "").partition("\n")[0]), ("page", m["Home-page"] or (m["Project-URL"] or "").rpartition(" ")[2]):
                    if text:
                        print(f"  {label}: {text}")
                print("  needs:", ", ".join([r.shown for r in packages.requirements(m)]) or "nothing else")
                print("  import:", ", ".join(sorted({f.partition("/")[0].replace(".py", "") for f in files if f.endswith(".py")})))
                print(f"  {len(files)} files, {size // 1024 + 1} KB")
    elif what == "remove" and names:
        there = packages.installed()
        for name in names:
            d = find(there, name)
            if d:
                packages.remove(d)
                del there[packages.plain(name)]
                print("Removed", d.name, d.version)
        warn_about_others(there)
    else:
        c.usage()
except (Problem, ValueError) as e:
    c.error(e)
except MemoryError:
    c.error("not enough memory")
except OSError as e:
    c.explain(e.filename or packages.HOME, e)
c.end()
