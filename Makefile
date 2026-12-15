# Matching-decompilation build. Run `make help` for the workflow.
#
# Nothing from the game is in this repository: you supply your own disc dump
# (ISO=...) and every derived file stays in git-ignored folders.

PYTHON   ?= python3
VENV     ?= .venv
PY       := $(VENV)/bin/python
CROSS    ?= mips-linux-gnu-
AS       := $(CROSS)as
LD       := $(CROSS)ld
OBJCOPY  := $(CROSS)objcopy
ASFLAGS  := -EL -march=r5900 -mabi=eabi -no-pad-sections -Iinclude
# C files need the period-accurate EE compiler (e.g. ee-gcc 2.96/3.2); set EE_CC to use them.
EE_CC    ?=
CFLAGS   ?= -O2 -G0 -Iinclude -Isrc

export PYTHONPATH := $(CURDIR)/tools

BASENAME := $(shell PYTHONPATH=tools $(PYTHON) -m sotc_tools basename 2>/dev/null)
YAML     := $(BASENAME).yaml
LDSCRIPT := $(BASENAME).ld
BUILD    := build
ELF      := $(BUILD)/$(BASENAME).elf
ROM      := $(BUILD)/$(BASENAME).rom

ASM_SRCS := $(shell find asm -name '*.s' 2>/dev/null)
C_SRCS   := $(if $(EE_CC),$(shell find src -name '*.c' 2>/dev/null))
OBJS     := $(ASM_SRCS:%.s=$(BUILD)/%.o) $(C_SRCS:%.c=$(BUILD)/%.o)

.PHONY: all help setup verify record extract configure split check clean distclean test

all: $(ROM)

help:
	@echo "make setup                 - Python venv with splat/spimdisasm"
	@echo "make verify ISO=dump.iso   - hash your dump (record=1 stores it as reference)"
	@echo "make extract ISO=dump.iso  - unpack the disc into iso/extracted/"
	@echo "make configure             - flat target image + splat yaml"
	@echo "make split                 - disassemble with splat into asm/"
	@echo "make                       - reassemble and link into $(BUILD)/"
	@echo "make check                 - byte-for-byte comparison with the original"
	@echo "make test                  - run the tool tests (no game data needed)"

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q -r tools/requirements.txt

setup: $(PY)

verify: $(PY)
	@test -n "$(ISO)" || { echo "usage: make verify ISO=path/to/your.iso"; exit 2; }
	$(PY) -m sotc_tools verify "$(ISO)" $(if $(record),--record)

extract: $(PY)
	@test -n "$(ISO)" || { echo "usage: make extract ISO=path/to/your.iso"; exit 2; }
	$(PY) -m sotc_tools extract "$(ISO)"

configure: $(PY)
	$(PY) -m sotc_tools configure --objcopy $(OBJCOPY)

split: $(PY)
	@test -f "$(YAML)" || { echo "run make configure first"; exit 2; }
	$(PY) -m splat split $(YAML)

$(BUILD)/%.o: %.s
	@mkdir -p $(dir $@)
	$(AS) $(ASFLAGS) -o $@ $<

$(BUILD)/%.o: %.c
	@mkdir -p $(dir $@)
	$(EE_CC) $(CFLAGS) -c -o $@ $<

$(ELF): $(OBJS) $(LDSCRIPT)
	$(LD) -EL -m elf32ltsmip -Map $(BUILD)/$(BASENAME).map \
	  -T undefined_syms_auto.txt -T undefined_funcs_auto.txt \
	  -T $(LDSCRIPT) -T linker_script_extra.ld -o $@

$(ROM): $(ELF)
	$(OBJCOPY) -O binary --gap-fill=0x00 $< $@

check: $(ROM)
	$(PY) -m sotc_tools check

test: $(PY)
	$(PY) -m pytest -q tests

clean:
	rm -rf $(BUILD)

# Removes everything derived from the disc (keeps your ISO and config/disc.*).
distclean: clean
	rm -rf asm assets iso/extracted *.rom *.ld *.d undefined_*_auto.txt
