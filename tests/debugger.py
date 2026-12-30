"""The debugger: stepping, breakpoints, variables, exceptions, and what the window does with them."""
import json, os, re, shutil, time

from smoke import VM, check
from desktop import Mouse

HELPER = '''import helper_two

def double(n):
    r = n * 2
    return r
'''
PROGRAM = '''import sys
import helper

class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def sum(self):
        return self.x + self.y

def add(points, start=0):
    total = start
    for p in points:
        total += p.sum()
    return total

def counter():
    seen = []
    def note(what):
        seen.append(what)
        return len(seen)
    return note

points = [Point(1, 2), Point(3, 4)]
print("sum", add(points))
note = counter()
note("a"); note("b")
name = input("Name? ")
print("Hello", name, sys.argv[1:])
big = helper.double(21)
words = {"one": 1, "γειά": [1, 2, {"deep": (5, 6)}]}
def fail(n):
    where = "in fail"
    return n / 0
try:
    fail(1)
except ZeroDivisionError:
    pass
fail(2)
'''


def debugger(kernel):
    vm = VM(kernel, "128M")
    try:
        vm.run("mkdir /home/try")
        vm.put("/home/try/helper.py", HELPER)
        vm.put("/home/try/helper_two.py", "x = 1\n")
        vm.put("/home/try/main.py", PROGRAM)
        vm.put("/ask.py", ASK)
        vm.run("desktop")
        time.sleep(2)
        steps(vm)
        window(vm)
        endless(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            shot(vm, "failed")
        raise
    finally:
        vm.close()


# What the tests need to know, in one line; the window's folder is written to like a user would act.
ASK = r'''import json, sys, time, planpi, window
folder = "/windows/Debugger"
def state():
    while True:
        try: return json.loads(open(folder + "/state").read())
        except OSError: return {}
        except ValueError: pass         # it was replaced meanwhile
what = sys.argv[1]
if what == "do":
    before = state().get("number", 0)
    for e in sys.argv[2:]: planpi.append(folder + "/events", e + "\n")
    want = sys.argv[2].split()[-1]
    for i in range(100):
        time.sleep(0.1)
        s = state()
        if s.get("number", 0) != before and s.get("is") != "running": break
    while True:
        time.sleep(0.6)
        if state() == s: break
        s = state()
s = state()
print("STATE" + json.dumps(s))
print("TITLE" + window.Part(folder).get("title"))
for part in ("now", "status", "output", "variables", "calls"):
    print("PART" + part + json.dumps([window.Part(folder + "/" + part).text, window.Part(folder + "/" + part).get("inks", ""), window.Part(folder + "/" + part).get("shades", "")]))
print("PARTtext" + json.dumps([window.Part(folder + "/text").text, "", window.Part(folder + "/text").get("shades", "")]))
'''

class Seen:
    def __init__(self, text):
        text = text.replace("\r", "")
        self.whole = text
        found = re.search("STATE(.*)", text)
        check_state = found and json.loads(found[1])
        if not check_state and "do" in text.split("\n")[0]:
            raise AssertionError(f"the debugger says nothing: {text}")
        self.state = check_state or {}
        self.parts = {m[1]: json.loads(m[2]) for m in re.finditer(r"PART(now|status|output|variables|calls|text)(\[.*\])", text)}
        self.title = (re.search("TITLE(.*)", text) or ["", ""])[1]

    def __getattr__(self, name):
        return self.parts[name][0]

    @property
    def at(self):
        """(file, function, line) that is shown"""
        if not self.state.get("stack"):
            return None
        file, name, line = self.state["stack"][self.state["frame"]]
        return os.path.basename(file), name, line

    @property
    def values(self):
        return {r[3].replace("\n", "/"): r[2] for r in self.state.get("rows", [])}


def do(vm, *events):
    return Seen(vm.run("python /ask.py " + ("do " + " ".join(f"'{e}'" for e in events) if events else "look")))


def shot(vm, name):
    if "SHOTS" in os.environ:
        Mouse(vm).pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/debugger-{name}.ppm")


def number(vm):
    """The number of F1, which the events count from."""
    return int(re.search(r"\n(\d+) (\d+)", vm.run('python -c "import planpi; print(planpi.F1, planpi.SHIFT)"').replace("\r", ""))[1])


def start(vm, *args):
    vm.run("/apps/debugger.py " + " ".join(args) + " &")
    for _ in range(40):
        if "Debugger" in vm.run("ls /windows"):
            break
        time.sleep(0.3)
    time.sleep(1)


def steps(vm):
    f1 = number(vm)
    over, into, go, toggle = (f"key {f1 + n}" for n in (9, 10, 4, 8))
    start(vm, "/home/try/main.py")
    s = do(vm, into)
    check("debugger: step in begins at the first line", s.at == ("main.py", "<module>", 1), s.whole)
    s = do(vm, into)
    check("debugger: the next line", s.at[2] == 2, s.at)
    s = do(vm, into)
    check("debugger: steps into a module that is imported, shown", s.at == ("helper.py", "<module>", 1) and s.title == "Debugger: /home/try/helper.py", s.at)
    out = "click Step out"
    s = do(vm, out)
    check("debugger: step out", s.at == ("main.py", "<module>", 4), s.at)
    s = do(vm, over)
    s = do(vm, over)
    s = do(vm, over)
    check("debugger: steps over a class and functions", s.at and s.at[2] == 25, s.whole)
    s = do(vm, over)
    check("debugger: over calls", s.at[2] == 26 and s.values["points"] == "[Point(x=1, y=2), Point(x=3, y=4)]", (s.at, s.values))
    s = do(vm, into)
    check("debugger: into a function", s.at == ("main.py", "add", 13) and list(s.values)[:2] == ["points", "start"] and s.values["start"] == "0", (s.at, s.values))
    shot(vm, "function")
    s = do(vm, over)
    s = do(vm, over)
    s = do(vm, into)
    check("debugger: into a method", s.at == ("main.py", "sum", 10) and s.values["self"] == "Point(x=1, y=2)" and [c[1] for c in s.state["stack"]] == ["sum", "add", "<module>"], s.state)
    s = do(vm, out)
    check("debugger: out of it, at the next round of the loop", s.at == ("main.py", "add", 14) and s.values["total"] == "3", (s.at, s.values))
    check("debugger: what has changed is red", "#D22B2B" in s.parts["variables"][1], s.parts["variables"])
    s = do(vm, "select 1 calls")
    check("debugger: the function that called", s.at == ("main.py", "<module>", 26) and "points" in s.values and "p" not in s.values, (s.at, s.values))
    s = do(vm, "select 0 calls")
    row = [r[3] for r in s.state["rows"]].index("points")
    s = do(vm, f"press 20 {row * 16 + 8} variables")
    check("debugger: opens a list", s.values.get("points/[1]") == "Point(x=3, y=4)", s.whole)
    row = [r[3] for r in s.state["rows"]].index("points\n[1]")
    s = do(vm, f"press 20 {row * 16 + 8} variables")
    check("debugger: and an object in it", s.values.get("points/[1]/y") == "4", s.values)

    def type_in(text):
        vm.put("/fill.py", f"import window\nwindow.change('/windows/Debugger/input', {text!r})\n")
        vm.run("python /fill.py")
        return do(vm, "enter input")

    s = type_in("total * 100 + len(points)")
    check("debugger: evaluates", s.state["answer"][1] == "302" and ">>> total * 100 + len(points)\n302" in s.output, (s.state["answer"], s.output))
    s = type_in("total = 1000")
    check("debugger: changes a local variable", s.values["total"] == "1000", s.values)
    s = type_in("nothing")
    check("debugger: a wrong name", "NameError" in s.state["answer"][1], s.state["answer"])
    s = type_in("new = 5")
    check("debugger: a function gets no new variables", "can't get new ones" in s.state["answer"][1], s.state["answer"])
    s = do(vm, "click Step out")
    check("debugger: the changed value is used", s.at[2] == 27 and "sum 1007" in s.output, (s.at, s.output))
    s = do(vm, over)
    s = do(vm, into)
    check("debugger: variables of the function around", s.at == ("main.py", "note", 21) and s.values["seen"] == "[]" and s.values["what"] == "'a'", (s.at, s.values))
    s = do(vm, over)
    check("debugger: ... change", s.values["seen"] == "['a']", s.values)
    # input: the program waits, so there is no next stop until it has something
    s = do(vm, "click Step out")
    check("debugger: after a line with two calls", s.at[2] == 29, s.at)
    vm.run(f"python -c \"import planpi; planpi.append('/windows/Debugger/events', '{over}\\n')\"")
    time.sleep(1.5)
    s = do(vm)
    check("debugger: the program asks", s.state["is"] == "running" and s.output.endswith("Name? ") and s.parts["now"][0] == "running", s.whole)
    s = type_in("Ann")
    check("debugger: the input", s.at[2] == 30 and s.values["name"] == "'Ann'", (s.at, s.values))
    s = do(vm, "key " + str(f1 + 4))
    check("debugger: stops at an exception that nobody catches", s.state["is"] == "failed" and s.at == ("main.py", "fail", 35) and "ZeroDivisionError" in s.state["why"], s.state)
    check("debugger: with the variables as they were", s.values["n"] == "2" and s.values["where"] == "'in fail'", s.values)
    check("debugger: the error as usual, without the debugger", 'File "/home/try/main.py", line 35, in fail' in s.output and "debugrun" not in s.output, s.output)
    shot(vm, "exception")
    s = do(vm, "select 1 calls")
    check("debugger: and those of the caller", s.at[1:] == ("<module>", 40) and s.values["big"] == "42" and s.values["words"].startswith("{'one': 1, 'γειά': [1, 2, {"), (s.at, s.values))
    s = type_in("n = 5")
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'click Stop\\n')\"")
    time.sleep(1.5)
    s = do(vm)
    check("debugger: stop", s.parts["now"][0] == "ended by you", s.parts["now"])
    check("debugger: nothing is left", "debugrun" not in vm.run("ps"), "")


def window(vm):
    """Breakpoints, bookmarks, editing."""
    f1 = number(vm)
    margin = 4 + 2
    def click_line(n):          # the first line is on top
        return f"press {margin} {(n - 1) * 16 + 8} text"
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'press 200 8 text\\nwheel -90 text\\n" + click_line(8) + "\\n" + click_line(15) + "\\n')\"")
    time.sleep(1)
    marks = json.loads(re.search(r"\{.*\}", vm.run("cat /home/debugger/marks"))[0])
    check("debugger: a click beside the text sets breakpoints", marks["breaks"] == {"/home/try/main.py": {"8": "", "15": ""}}, marks)
    s = do(vm)
    check("debugger: and shows them", "■  15" in s.text and "■   8" in s.text, s.text)
    s = do(vm, f"key {f1 + 4}")
    check("debugger: one on an empty line stops at the next line", s.at == ("main.py", "Point", 9) and s.state["why"] == "a breakpoint", (s.at, s.state["why"]))
    s = do(vm, f"key {f1 + 4}")
    check("debugger: runs to the next breakpoint", s.at == ("main.py", "add", 15), s.at)
    # a condition
    vm.run("""python -c "import json; p='/home/debugger/marks'; m=json.load(open(p)); m['breaks']['/home/try/main.py']={'15': 'p.x == 3', '4': 'nonsense'}; json.dump(m, open(p,'w'))" """)
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'close\\n')\"")
    time.sleep(2)
    check("debugger: closing ends the program", "debugrun" not in vm.run("ps") and "Debugger" not in vm.run("ls /windows"), "")
    start(vm, "/home/try/main.py", "15")
    s = do(vm, f"key {f1 + 4}")
    check("debugger: a condition that is wrong stops, and says so", s.at[2] == 4 and "NameError" in s.state["why"], s.state["why"])
    s = do(vm, f"key {f1 + 4}")
    check("debugger: a condition", s.at[2] == 15 and s.values["p"] == "Point(x=3, y=4)", (s.at, s.values))
    check("debugger: is a diamond", "◆  15" in s.text, s.text)
    s = do(vm, "press 200 248 text", f"key {f1 + 7}")
    check("debugger: runs to a line", s.at == ("main.py", "add", 16) and s.state["why"] == "here", (s.at, s.state["why"]))
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'click Stop\\n')\"")
    time.sleep(1)
    # marks move with the lines
    enter = "key 10"
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'wheel -90 text\\npress 60 8 text\\nkey 2\\n" + enter + "\\n" + enter + "\\n')\"")
    time.sleep(1)
    s = do(vm)
    check("debugger: marks move when lines are added", "◆  17" in s.text and "▌  3" in s.text, s.text)
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'key 26\\nkey 26\\n')\"")
    time.sleep(1)
    s = do(vm)
    check("debugger: and back", "◆  15" in s.text and "▌  1" in s.text, s.text)
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'close\\n')\"")
    time.sleep(1.5)
    if "Debugger" in vm.run("ls /windows"):
        vm.run("""python -c "import os, planpi; [planpi.append('/windows/' + w + '/events', 'click Don\\'t save\\n') for w in os.listdir('/windows') if w.startswith('Editor')]" """)
        time.sleep(1)


def endless(vm):
    f1 = number(vm)
    vm.put("/home/try/loop.py", "import time\nn = 0\nwhile True:\n    n += 1\n")
    start(vm, "/home/try/loop.py")
    vm.run(f"python -c \"import planpi; planpi.append('/windows/Debugger/events', 'key {f1 + 4}\\n')\"")
    time.sleep(2)
    s = do(vm, "click Pause")
    check("debugger: pause in an endless loop", s.state["is"] == "stopped" and s.state["why"] == "paused" and int(s.values["n"]) > 1000, s.whole)
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'close\\n')\"")
    time.sleep(1.5)
    check("debugger: it ends with the window", "debugrun" not in vm.run("ps"), "")
    vm.put("/home/try/shows.py", "from window import Window\ndef made():\n    yield 1\nw = Window('Mine', width=200, height=90)\nimport time\ntime.sleep(2)\nx = made()\nprint(x)\n")
    start(vm, "/home/try/shows.py")
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'press 200 120 text\\n')\"")
    vm.keys("f9", "f5")
    time.sleep(6)
    check("debugger: real keys", do(vm).at[1:] == ("<module>", 8), do(vm).whole)
    vm.keys("f10")                              # goes to the debugger, although the program has opened a window
    time.sleep(2)
    s = do(vm)
    check("debugger: comes to the front when the program stops", not s.state.get("stack") or s.parts["now"][0].startswith("ended"), s.whole)
    vm.run("python -c \"import planpi; planpi.append('/windows/Debugger/events', 'close\\n')\"")
    time.sleep(1.5)
    vm.put("/home/try/bad.py", "x = 1\nif x\n    y = 2\n")
    start(vm, "/home/try/bad.py")
    s = do(vm, f"key {f1 + 4}")
    check("debugger: a syntax error, with its line", s.state["is"] == "failed" and s.at[2] == 2 and "SyntaxError" in s.state["why"], s.state)
