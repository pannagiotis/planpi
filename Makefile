BUILD  := build
BUNDLE := $(BUILD)/bundle.o
KERNEL := $(BUILD)/planpi.elf
OBJCOPY ?= objcopy
MEM    ?= 512M
QEMU   ?= qemu-system-i386
DISK   ?= disk.img
# How large it is made. The file on your computer only takes what is really in it. One that is smaller grows, with all that it has.
DISK_SIZE ?= 4G
OLD_DISK = $(DISK:.img=)-before-0.49.img
# rdrand: the CPU's random numbers, for encryption. smep, smap, umip: see memory.c. aes, pclmulqdq: fast encryption. The card reaches the network as a program on this computer would.
comma := ,
MACHINE ?= -cpu qemu32,+rdrand,+smep,+smap,+umip,+ssse3,+sse4.1,+aes,+pclmulqdq -rtc base=localtime -nic user,model=e1000
# make run FTP=1: others can reach Plan Π's FTP server, at port 2121 of this computer
ifneq ($(FTP),)
MACHINE := $(MACHINE),hostfwd=tcp::2121-:21$(subst $() $(),,$(foreach p,2130 2131 2132 2133 2134 2135 2136 2137 2138 2139,$(comma)hostfwd=tcp::$(p)-:$(p)))
endif
# Machines (see README.md): port 5641 of this computer leads to Plan Π, and 5642 to the one of "make second".
# Only from this computer itself, or with LAN=1 also from others.
NUMBER ?= 1
MACHINE := $(MACHINE),hostfwd=tcp:$(if $(LAN),,127.0.0.1):564$(NUMBER)-:5640
# make run ADMIN=1: Plan Π's shell starts with the administrator's rights, for a password that was forgotten
DRIVE  := $(if $(ADMIN),-append admin) -drive file=$(DISK),format=raw,if=ide,index=0

CFLAGS := -m32 -march=i686 -std=gnu11 -O2 -g -Wall -Wextra -Werror \
          -ffreestanding -fwrapv -fno-pie -fno-stack-protector -fno-omit-frame-pointer \
          -fno-asynchronous-unwind-tables -fno-tree-loop-distribute-patterns \
          -mgeneral-regs-only --param=min-pagesize=0 -MMD -MP
LDFLAGS := -m elf_i386 -nostdlib -z noexecstack --build-id=none

LWIP := third_party/lwip/src
LWIP_SRC := $(wildcard $(LWIP)/core/*.c $(LWIP)/core/ipv4/*.c) $(LWIP)/netif/ethernet.c
OBJS := $(patsubst src/%,$(BUILD)/%.o,$(wildcard src/*.S src/*.c)) $(LWIP_SRC:%=$(BUILD)/%.o) $(BUILD)/support.o $(BUNDLE)

.PHONY: objects user-objects all run second run-serial debug test test-python clean
all: $(KERNEL)

PYTHON := $(BUILD)/python/libpython.a

$(KERNEL): $(OBJS) linker.ld
	$(LD) $(LDFLAGS) -T linker.ld -o $@ $(OBJS)
$(BUILD)/support.o: src/python/support.c Makefile
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -DPLANPI_KERNEL -isystem src/python/libc -c $< -o $@

# Python, as a program for user mode. The kernel contains it only as a file. See src/user.
USER := $(BUILD)/user
USER_OBJS := $(BUILD)/user/calls.c.o $(BUILD)/user/heap.c.o $(BUILD)/user/line.c.o $(addprefix $(BUILD)/,string.c.o path.c.o utf8.c.o draw.c.o font.S.o)
$(USER).bin: $(USER_OBJS) $(PYTHON) src/user/linker.ld
	$(LD) $(LDFLAGS) -T src/user/linker.ld -o $(USER).elf $(USER_OBJS) $(PYTHON)
	$(OBJCOPY) -O binary $(USER).elf $@
$(BUILD)/user/heap.c.o $(BUILD)/user/line.c.o: $(BUILD)/user/%.o: src/% Makefile
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -DUSER_PROGRAM -c $< -o $@
$(BUILD)/user/%.o: src/user/% Makefile
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -c $< -o $@
$(BUILD)/boot.S.o: $(USER).bin
$(BUILD)/boot.S.o: CFLAGS += -DUSER_BIN='"$(USER).bin"'

# MicroPython has its own build rules, which know what is out of date.
.PHONY: FORCE
$(PYTHON): FORCE
	@$(MAKE) --no-print-directory -C src/python BUILD=../../build/python

NET_FLAGS := -Isrc -Isrc/net -I$(LWIP)/include -isystem src/python/libc
$(BUILD)/net.c.o: CFLAGS += $(NET_FLAGS)
$(BUILD)/third_party/%.o: third_party/% Makefile
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) $(NET_FLAGS) -Wno-unused-parameter -Wno-address -c $< -o $@
$(BUILD)/font.S.o: src/font.bin
$(BUILD)/%.o: src/% Makefile
	@mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

# Everything under root/ goes into the kernel, which puts it on the disk; see fs.c.
ROOT := root
$(BUNDLE): $(shell find $(ROOT) -not -path '*__pycache__*') Makefile
	@mkdir -p $(BUILD)
	@{ echo '.section .rodata'; echo '.global bundle'; echo 'bundle:'; \
	   for r in $(ROOT); do (cd $$r && { find ./limits -type f 2>/dev/null; find . -name __pycache__ -prune -o -path ./limits -prune -o -type f -print | sort; }) | while read f; do \
	     echo ".long 1f, 2f, 3f"; echo '.section .rodata.files,"a"'; \
	     echo "1: .asciz \"$${f#.}\""; echo "2: .incbin \"$$r/$${f#./}\""; echo '3:'; \
	     echo '.section .rodata'; done; done; \
	   echo '.long 0'; echo '.section .note.GNU-stack,"",@progbits'; } > $(BUNDLE:.o=.s)
	$(CC) -m32 -c $(BUNDLE:.o=.s) -o $@

# The disk keeps Plan Π's files. "make clean" leaves it; delete it to start afresh.
# One from before 0.49 is copied first, since earlier versions can't read what this one makes of it.
.PHONY: disk
disk:
	@if [ ! -e $(DISK) ]; then truncate -s $(DISK_SIZE) $(DISK); \
	elif head -c 24 $(DISK) | grep -aq ' disk [12]$$'; then \
	  [ -e $(OLD_DISK) ] || { cp --sparse=always $(DISK) $(OLD_DISK:.img=.part.img) && mv $(OLD_DISK:.img=.part.img) $(OLD_DISK) && echo "$(DISK) is kept as it was in $(OLD_DISK)"; }; fi
	@truncate -s '>$(DISK_SIZE)' $(DISK)

# Window with screen, keyboard and mouse; serial log goes to this terminal.
run: $(KERNEL) disk
	$(QEMU) $(MACHINE) -kernel $(KERNEL) -m $(MEM) $(DRIVE) -serial stdio

# Another machine beside it, with a disk of its own
second:
	$(MAKE) run NUMBER=2 DISK=disk2.img FTP=

# No window: use the shell over the serial port (quit with Ctrl-A X).
run-serial: $(KERNEL) disk
	$(QEMU) $(MACHINE) -kernel $(KERNEL) -m $(MEM) $(DRIVE) $(if $(ADMIN),,-append console) -nographic

# Starts paused; attach with: gdb build/planpi.elf -ex 'target remote :1234'
debug: $(KERNEL) disk
	$(QEMU) $(MACHINE) -kernel $(KERNEL) -m $(MEM) $(DRIVE) -serial stdio -s -S

# for tests/user.py, which makes a kernel with another program in it
objects:
	@echo $(OBJS)
user-objects:
	@echo $(USER_OBJS) $(PYTHON)

test: $(KERNEL)
	python3 tests/smoke.py $(KERNEL)

# MicroPython's own test suite, run inside Plan Π and compared with CPython: as programs without limits, and with.
test-python:
	python3 tests/python_suite.py
	python3 tests/python_suite.py --user

# Broken programs on this computer, with memory checkers. Reports go to build/host/found.
N ?= 2000
.PHONY: fuzz
fuzz:
	tests/host/build.sh
	python3 tests/host/fuzz.py
	python3 tests/host/mailtext.py
	python3 tests/host/fuzz.py --calls $(N)
	python3 tests/host/fuzz.py $(N)
	tests/host/store.sh
	tests/host/spaces.sh
	tests/host/keyboard.sh
	tests/host/console.sh
	tests/host/image.sh
	ASAN_OPTIONS=detect_leaks=0 build/host/python tests/host/drawing.py
	python3 tests/host/css.py $(N)
	ASAN_OPTIONS=detect_leaks=0 build/host/python tests/host/terminal.py
	ASAN_OPTIONS=detect_leaks=0 build/host/python tests/host/js.py
	python3 tests/host/writer.py $(N)

clean:
	rm -rf $(BUILD)

-include $(OBJS:.o=.d) $(USER_OBJS:.o=.d)
