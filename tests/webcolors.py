"""Colors for HTML, CSS, JavaScript and PHP in the Editor: one inside the other, over several lines, and random texts."""
from smoke import VM, check

PROGRAM = r'''import random, webcolors as W
NAMES = {getattr(W, n): n for n in "DARK_GREY GREEN CYAN RED PINK YELLOW WHITE".split()}
def colors(language, text):
    state, out = "", []
    for line in text.split("\n"):
        spans, after = W.scan(line, state, language)
        assert W.after(line, state, language) == after, (line, state)
        out += [line[a:b] + "=" + NAMES[c] for a, b, c in spans]
        state = after
    return "~".join(out) + "~ " + state[-1][0]
print("[1]", colors("HTML", "<!-- a\nb --><p class=\"x\">a &amp; b</p>"))
print("[2]", colors("HTML", "<style>\na:hover { color: #fff }\n</style><script>\nvar a = 1; /* x\n</script><b>"))
print("[3]", colors("PHP", "<a href=\"<?= $u ?>\">\n<?php // x ?><b>\n<?php echo 'a\nb'; f(1);"))
print("[4]", colors("JavaScript", "let a = `x ${ b({}) } y\nz`; c = /[/]\"/g; d = 4 / 2"))
print("[5]", colors("CSS", "h1,\n.a { margin: -1px auto; }\n/* x"))
print("[6]", colors("PHP", "<?php $t = <<<END\n $x\nEND; return;"))
random.seed(1)
bits = ["<?php", "?>", "<script>", "</script>", "<style>", "</style>", '"', "'", "`", "${", "}", "{", "/*", "*/", "<!--", "-->", "\\", "<<<A", "A", "//", "#", "$x", "a", ".", "(", " ", "/", "<", ">", "=", ";", ":", "<a ", "1", "\u03b1"]
for _ in range(1500):
    text = "\n".join("".join(random.choice(bits) for _ in range(random.randrange(12))) for _ in range(3))
    colors(random.choice(list(W.START)), text)
print("random texts are fine")
import time
from editing import Text
t = Text("<p class='a'>one</p>\n<?php if ($a) { echo 'x'; } ?>\n" * 2500)
t.highlighting = "PHP"
start = time.ticks_ms()
t.spans(4999)
print("5000 lines in", time.ticks_diff(time.ticks_ms(), start), "ms")
'''


def webcolors(kernel):
    vm = VM(kernel)
    try:
        vm.put("/colors.py", PROGRAM)
        out = vm.run("python /colors.py").replace("\r", "").encode("latin1", "replace").decode("utf-8", "replace")
        for title, number, wanted in (
                ("HTML", 1, "<!-- a=DARK_GREY~b -->=DARK_GREY~<p=YELLOW~class=CYAN~\"=GREEN~x\"=GREEN~>=YELLOW~&amp;=PINK~</p=YELLOW~>=YELLOW~ html"),
                ("a style and a script in a page", 2, "<style=YELLOW~>=YELLOW~a=YELLOW~:hover=CYAN~ color=CYAN~#fff=PINK~</style=YELLOW~>=YELLOW~<script=YELLOW~>=YELLOW~"
                 "var=YELLOW~1=PINK~/*=DARK_GREY~ x=DARK_GREY~</script=YELLOW~>=YELLOW~<b=YELLOW~>=YELLOW~ html"),
                ("PHP in a page", 3, "<a=YELLOW~href=CYAN~\"=GREEN~<?==RED~$u=CYAN~?>=RED~\"=GREEN~>=YELLOW~<?php=RED~// x =DARK_GREY~?>=RED~<b=YELLOW~>=YELLOW~"
                 "<?php=RED~echo=YELLOW~'=GREEN~a=GREEN~b'=GREEN~f=WHITE~1=PINK~ php"),
                ("JavaScript", 4, "let=YELLOW~`=GREEN~x ${=GREEN~b=WHITE~}=GREEN~ y=GREEN~z`=GREEN~/[/]\"/g=GREEN~4=PINK~2=PINK~ js"),
                ("CSS", 5, "h1=YELLOW~.a=WHITE~ margin=CYAN~-1px=PINK~/*=DARK_GREY~ x=DARK_GREY~ note"),
                ("PHP: a long text", 6, "<?php=RED~$t=CYAN~<<<END=GREEN~ $x=GREEN~END=GREEN~return=YELLOW~ php")):
            line = next((x[4:] for x in out.split("\n") if x.startswith(f"[{number}]")), "")
            check("colors: " + title, line == wanted, line or out)
        check("colors: random texts", "random texts are fine" in out, out)
        print("     " + next((x for x in out.split("\n") if x.startswith("5000 lines in")), out[-300:]))
    finally:
        vm.close()


if __name__ == "__main__":
    import sys
    webcolors(*sys.argv[1:])
