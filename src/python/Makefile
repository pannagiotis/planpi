# Builds MicroPython and the Plan Π port into one library. Run from the top Makefile.
TOP := ../../third_party/micropython
BUILD ?= ../../build/python
include $(TOP)/py/mkenv.mk
QSTR_DEFS = qstrdefsport.h
MICROPY_ROM_TEXT_COMPRESSION = 0
include $(TOP)/py/py.mk
include $(TOP)/extmod/extmod.mk

GCC_INC := $(shell $(CC) -print-file-name=include)
INC += -I. -I$(TOP) -I$(BUILD)
CFLAGS += -m32 -march=pentium4 -mfpmath=sse -std=gnu11 -O2 -g -DNDEBUG -Wall -Werror \
	-ffreestanding -nostdinc -I libc -isystem $(GCC_INC) -fwrapv -fno-pie -fno-stack-protector \
	-fno-asynchronous-unwind-tables -fno-tree-loop-distribute-patterns -fno-math-errno $(INC)

TLS := ../../third_party/mbedtls
TLS_INC := -I$(TLS)/include -I$(TLS)/library -I$(TLS)/tf-psa-crypto/include -I$(TLS)/tf-psa-crypto/drivers/builtin/include \
	-I$(TLS)/tf-psa-crypto/drivers/builtin/src -I$(TLS)/tf-psa-crypto/core -I$(TLS)/tf-psa-crypto/dispatch \
	-I$(TLS)/tf-psa-crypto/extras -I$(TLS)/tf-psa-crypto/platform -I$(TLS)/tf-psa-crypto/utilities \
	-DMBEDTLS_CONFIG_FILE='"$(CURDIR)/tls_config.h"' -DTF_PSA_CRYPTO_CONFIG_FILE='"$(CURDIR)/crypto_config.h"'
TLS_SRC := $(wildcard $(TLS)/library/*.c $(addprefix $(TLS)/tf-psa-crypto/,core/*.c drivers/builtin/src/*.c extras/*.c platform/*.c utilities/*.c))
TLS_OBJ := $(TLS_SRC:$(TLS)/%.c=$(BUILD)/tls/%.o)

JS := ../../third_party/quickjs
JS_OBJ := $(addprefix $(BUILD)/js/,quickjs.o libregexp.o libunicode.o cutils.o dtoa.o)
JS_FLAGS := -I js/libc -D_GNU_SOURCE -DCONFIG_VERSION='"$(shell cat $(JS)/VERSION)"'

SRC_C = program.c modweb.c webdom.c webjs.c webhtml.c webcss.c weblayout.c vfs.c stdio.c modplanpi.c modmoving.c modsocket.c modtls.c modssh.c modvt.c modimage.c image.c svg.c webp.c modfont.c font.c modscreen.c modre.c modmt.c moddebug.c compat.c support.c \
	shared/runtime/gchelper_generic.c \
	shared/timeutils/timeutils.c \
	$(SRC_LIB_LIBM_DBL_C) $(SRC_LIB_LIBM_DBL_SQRT_SW_C)
SRC_QSTR += program.c modweb.c vfs.c stdio.c modplanpi.c modmoving.c modsocket.c modtls.c modssh.c modvt.c modimage.c modfont.c modscreen.c modre.c modmt.c moddebug.c compat.c

OBJ = $(PY_O) $(addprefix $(BUILD)/, $(SRC_C:.c=.o)) $(TLS_OBJ) $(JS_OBJ) $(BUILD)/tweetnacl.o
all: $(BUILD)/libpython.a
$(BUILD)/libpython.a: $(OBJ)
	$(Q)rm -f $@
	$(Q)$(AR) rcs $@ $(OBJ)
$(BUILD)/webjs.o: CFLAGS := -I js/libc -I $(JS) $(CFLAGS)
$(BUILD)/js/%.o: $(JS)/%.c Makefile $(wildcard js/libc/*.h js/libc/sys/*.h $(JS)/*.h)
	@mkdir -p $(@D)
	$(Q)$(CC) $(JS_FLAGS) $(CFLAGS) -w -c $< -o $@
$(BUILD)/modtls.o $(BUILD)/modssh.o: CFLAGS += $(TLS_INC)
$(BUILD)/tweetnacl.o: ../../third_party/tweetnacl/tweetnacl.c Makefile
	$(Q)$(CC) $(CFLAGS) -w -c $< -o $@
$(BUILD)/tls/%.o: $(TLS)/%.c tls_config.h crypto_config.h Makefile
	@mkdir -p $(@D)
	$(Q)$(CC) $(CFLAGS) $(TLS_INC) -Wno-unused -c $< -o $@
# without the compiler's mm_malloc.h, which wants a malloc()
$(BUILD)/tls/tf-psa-crypto/drivers/builtin/src/aesni.o: CFLAGS += -D_MM_MALLOC_H_INCLUDED
$(BUILD)/lib/libm_dbl/%.o: CFLAGS += -Wno-error -w

include $(TOP)/py/mkrules.mk
