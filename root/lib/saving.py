"""What programs that save texts need to know: whether the file was changed meanwhile, and what to say if it didn't work.

For files here, planpi.changes() knows it. Nobody tells what happens to those of another computer, in /far: for these it is
their time and size that count, as they are now or were up to 3 seconds ago."""
import os

import planpi


def stamp(path):
    """Something that is different after each change; 0 if there is no such file."""
    if not planpi.is_far(path) or os.path.isdir(path):
        return planpi.changes(path)
    try:
        about = os.stat(path)
    except OSError:
        return 0
    return about.st_mtime, about.st_size


def failure(path, e):
    """What to tell the user after an OSError."""
    if not planpi.is_far(path):
        return f"There is no room for {path}. It is as it was before"
    why = {5: "its computer can't be reached", 110: "its computer doesn't answer", 121: "its computer refused; maybe its disk is full"}.get(e.errno, e)
    return f"{path} isn't saved: {why}.\nMaybe only a part of it is there now. The text here is complete: save it again, or somewhere else"


def explain(path, e):
    """The same for a file that is only put somewhere, as lines."""
    if e.errno in (1, 13, 30):
        return f"{path} isn't saved:\nprograms may not write there. Choose another folder."
    if planpi.is_far(path):
        return failure(path, e).split(".\n")[0] + "."
    return f"{path} isn't saved: " + ("there is no room." if e.errno in (28, 12) else f"{e.strerror or e}.")


def store(path, data):
    """Writes a file, or replaces it. Here, the old one stays if that fails."""
    if planpi.is_far(path):
        with open(path, "wb") as f:
            f.write(data)
    elif not planpi.replace(path, None, data):
        raise OSError(28)


def move(source, path):
    """Puts a file somewhere else, also over another one, or to another computer."""
    if not planpi.is_far(path):
        return os.rename(source, path)
    with open(source, "rb") as f, open(path, "wb") as out:
        while True:
            data = f.read(65536)
            if not data:
                break
            out.write(data)
    os.remove(source)
