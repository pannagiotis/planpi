# Plan Π: runs programs. Their output goes to the screen; it cannot be captured.
import planpi
import os

PIPE, STDOUT, DEVNULL = -1, -2, -3


class SubprocessError(Exception):
    pass


class TimeoutExpired(SubprocessError):
    pass


class CalledProcessError(SubprocessError):
    def __init__(self, returncode, cmd):
        super().__init__("Command %r returned non-zero exit status %d." % (cmd, returncode))
        self.returncode = returncode
        self.cmd = cmd


class CompletedProcess:
    def __init__(self, args, returncode):
        self.args = args
        self.returncode = returncode

    def check_returncode(self):
        if self.returncode:
            raise CalledProcessError(self.returncode, self.args)

    def __repr__(self):
        return "CompletedProcess(args=%r, returncode=%d)" % (self.args, self.returncode)


def _find(args, shell=False):
    if isinstance(args, str):
        args = args.split() if shell else [args]
    args = [str(a) for a in args]
    if args[0] in ("python", "python3", "/bin/python"):
        args = args[1:]
    program = args[0]
    if not program.endswith(".py"):
        program = "/bin/" + os.path.basename(program) + ".py"
    if not os.path.isfile(program):
        raise OSError(2, "No such file or directory: " + args[0])
    return [program] + args[1:]


def run(args, *, shell=False, check=False, cwd=None, **kw):
    if kw.get("capture_output") or kw.get("stdout") not in (None, DEVNULL):
        raise NotImplementedError("Plan Π cannot capture a program's output yet")
    here = os.getcwd()
    try:
        if cwd:
            os.chdir(cwd)
        result = CompletedProcess(args, planpi.run(*_find(args, shell)))
    finally:
        os.chdir(here)
    if check:
        result.check_returncode()
    return result


def call(args, **kw):
    return run(args, **kw).returncode


def check_call(args, **kw):
    return run(args, check=True, **kw).returncode


def check_output(args, **kw):
    return run(args, stdout=PIPE, check=True, **kw).stdout


class Popen:
    def __init__(self, args, *, shell=False, **kw):
        self.args = args
        self.pid = planpi.spawn(*_find(args, shell))
        self.returncode = None

    def poll(self):
        if self.returncode is None and not planpi.running(self.pid):
            self.returncode = planpi.wait(self.pid)
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = planpi.wait(self.pid)
        return self.returncode

    def kill(self):
        planpi.kill(self.pid)

    terminate = kill
