/* Made by tools/make_data.py. */
.section .rodata
.global font_data, font_data_end
.balign 4
font_data:
.incbin "src/font.bin"
font_data_end:
.section .note.GNU-stack,"",@progbits
