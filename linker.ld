ENTRY(_start)

SECTIONS
{
    . = 1M;
    kernel_start = .;

    /* The Multiboot header must be within the first 8 KiB of the file. */
    .text : ALIGN(4K) { *(.multiboot) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }

    /* Everything below this line is mapped writable, everything above is not. */
    . = ALIGN(4K);
    kernel_ro_end = .;

    .data : { *(.data .data.*) }
    .bss : { *(COMMON) *(.bss .bss.*) }

    . = ALIGN(4K);
    kernel_end = .;

    /DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame*) }
}
