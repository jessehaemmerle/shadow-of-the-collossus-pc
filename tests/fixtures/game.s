# Tiny hand-written R5900 program used only to test the tool pipeline.
  .set noreorder
  .text
  .globl _start
_start:
  lui $v0, %hi(counter)
  lw  $v1, %lo(counter)($v0)
  addiu $v1, $v1, 1
  jr $ra
  sw  $v1, %lo(counter)($v0)
  .data
  .globl counter
counter: .word 41
  .section .rodata
msg: .asciz "fixture"
  .bss
buf: .space 64
