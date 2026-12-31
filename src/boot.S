/* Entry point, GDT and interrupt stubs. */

.set MB_MAGIC, 0x1BADB002
.set MB_FLAGS, 0x3              /* page-align modules, give us a memory map */

.section .multiboot, "a"
.align 4
.long MB_MAGIC, MB_FLAGS, -(MB_MAGIC + MB_FLAGS)

.section .bss
.align 16
boot_stack: .skip 65536
boot_stack_top:

.section .data
.align 8
.global gdt_tss
gdt:
    .quad 0
    .quad 0x00CF9B000000FFFF    /* 0x08: ring 0 code, flat 4 GiB */
    .quad 0x00CF93000000FFFF    /* 0x10: ring 0 data, flat 4 GiB */
    .quad 0x00CFFB000000FFFF    /* 0x18: ring 3 code; paging keeps it to its own memory */
    .quad 0x00CFF3000000FFFF    /* 0x20: ring 3 data */
gdt_tss:
    .quad 0                     /* 0x28: the TSS; see interrupts.c */
gdt_ptr:
    .word . - gdt - 1
    .long gdt

.section .text
.global _start
_start:
    cli
    cld
    mov $boot_stack_top, %esp
    lgdt gdt_ptr
    ljmp $0x08, $1f
1:  mov $0x10, %cx
    mov %cx, %ds
    mov %cx, %es
    mov %cx, %fs
    mov %cx, %gs
    mov %cx, %ss
    /* Enable the FPU and SSE; Python's floats use them. */
    mov %cr0, %ecx
    and $~0x4, %ecx             /* EM off */
    or $0x22, %ecx              /* MP, NE */
    mov %ecx, %cr0
    mov %cr4, %ecx
    or $0x600, %ecx             /* OSFXSR, OSXMMEXCPT */
    mov %ecx, %cr4
    fninit
    xor %ebp, %ebp              /* terminates stack backtraces */
    sub $8, %esp                /* keep calls 16-byte aligned */
    push %ebx                   /* multiboot info */
    push %eax                   /* multiboot magic */
    call kmain
2:  cli
    hlt
    jmp 2b

/*
 * One 16-byte stub per vector, so stub N is at isr_stubs + 16*N. Vectors where
 * the CPU doesn't push an error code push a zero, keeping the frame uniform.
 */
.global isr_stubs
.align 16
isr_stubs:
.set vec, 0
.rept 50
    .align 16
    .if !(vec == 8 || (vec >= 10 && vec <= 14) || vec == 17 || vec == 21)
    push $0
    .endif
    push $vec
    jmp isr_common
    .set vec, vec + 1
.endr

/*
 * Save state as a struct frame and call isr_dispatch(frame). It returns the
 * frame to resume, which may belong to another task: that is the entire
 * context switch. Coming from user mode, the CPU has switched to the task's
 * kernel stack (tss.esp0) and pushed the program's esp and ss above the frame.
 * Nothing of the program's is trusted: segments and flags are set afresh.
 */
.align 16
isr_common:
    pusha
    push %ds
    push %es
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    push $2                     /* also DF and AC off; AC would let the kernel touch user memory */
    popf
    push %esp
    call isr_dispatch
    mov %eax, %esp
isr_return:
    pop %es
    pop %ds
    popa
    add $8, %esp                /* vector + error code */
    iret

/* void user_enter(struct frame *f): continues at a frame made up by user_main. */
.global user_enter
user_enter:
    cli
    mov 4(%esp), %esp
    jmp isr_return

/* The program for user mode: the Python library, linked for its addresses. See user.c. */
.section .rodata.user, "a"
.align 4096
.global user_image
user_image:
    .incbin USER_BIN
    .align 4096
.global user_image_end
user_image_end:

.section .note.GNU-stack, "", @progbits
