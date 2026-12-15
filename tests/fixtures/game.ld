ENTRY(_start)
SECTIONS {
  . = 0x100000;
  .text   : { *(.text) }
  .rodata : { *(.rodata) }
  .data   : { *(.data) }
  _gp = ALIGN(16) + 0x7ff0;
  .bss    : { *(.bss) }
  .reginfo : { *(.reginfo) }
  /DISCARD/ : { *(.MIPS.abiflags) *(.gnu.attributes) *(.pdr) }
}
