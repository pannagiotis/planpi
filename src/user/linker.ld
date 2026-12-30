ENTRY(user_start)

SECTIONS
{
    . = 0x80000000;                     /* USER_BASE */
    .text : { KEEP(*(.header)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4K); }
    code_size = SIZEOF(.text);

    . = 0x80400000;                     /* USER_DATA; in the file it follows the code */
    .data : AT(0x80000000 + code_size) { *(.data .data.*) }
    .bss : { *(COMMON) *(.bss .bss.*) }
    data_size = SIZEOF(.data);
    memory_size = ADDR(.bss) + SIZEOF(.bss) - 0x80400000;

    /DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame*) }
}
