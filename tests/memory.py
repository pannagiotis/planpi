"""Machines with little memory and with much."""
import re, sys

from smoke import VM, check


def memory(kernel):
    for size, usable in ("12M", 0), ("1G", 1000), ("4G", 2000):
        vm = VM(kernel, size)
        try:
            free = int(re.search(r"(\d+) KiB free", vm.run("mem"))[1]) // 1024
            check(f"memory: {size}, {'2 GB of it is used' if size == '4G' else 'all of it'}", usable <= free <= 2048, free)
            vm.put("/home/much.py", "import sys\nn = int(sys.argv[1])\ntry:\n    b = bytearray(n << 20)\n    for i in range(0, len(b), 1 << 20): b[i] = 7\n    print('GOT', sum(b[i] for i in range(0, len(b), 1 << 20)))\nexcept MemoryError: print('NO ROOM')\n")
            if usable:
                part = usable // 10
                check(f"memory: {size}, a program can have more of it", f"GOT {part * 7}" in vm.run(f"python /home/much.py {part}"))
                check(f"memory: {size}, but not all", "NO ROOM" in vm.run(f"python /home/much.py {usable // 2}"))
                vm.run("mkdir /limits/home")
                vm.run("write /limits/home/much.py memory: 10 20%")
                out = vm.run(f"/home/much.py {usable // 6}")
                check(f"memory: {size}, a part of it as a limit", f"GOT {usable // 6 * 7}" in out, out)
            check(f"memory: {size}, nothing is lost", abs(int(re.search(r"(\d+) KiB free", vm.run("mem"))[1]) // 1024 - free) <= 1)
        finally:
            vm.close()


if __name__ == "__main__":
    memory(sys.argv[1])
