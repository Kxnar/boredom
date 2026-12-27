import json
import os
import re
import select
import signal
import sys
from dataclasses import dataclass
from time import monotonic

KEYS = {
    3: "quit",
    4: "quit",
    8: "backspace",
    9: "tab",
    10: "enter",
    13: "enter",
    14: "new",
    18: "reset",
    19: "#",
    20: "theme",
    26: "undo",
    127: "backspace",
}
ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}
MOUSE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([mM])")
CSI = re.compile(rb"\x1b(?:\[[0-9:;?<>]*|O)([@-~])")
# Kitty keyboard flags: disambiguation, event type, all keys and associated
# text. Legacy terminals continue sending ordinary bytes and arrow sequences.
KEYBOARD_ON = "\033[>27u\033[?1004h"
KEYBOARD_OFF = "\033[?1004l\033[<u"


@dataclass(frozen=True)
class KeyEvent:
    key: str
    phase: int  # 1 press, 2 repeat, 3 release
    caps_lock: bool = False


def terminal_size(fd):
    if os.getenv("TERM", "").startswith("foot") and not os.getenv("TMUX"):
        from .foot import terminal_size as foot_terminal_size

        return foot_terminal_size(fd)
    import fcntl
    import struct
    import termios

    rows, cols, _, _ = struct.unpack(
        "HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, bytes(8))
    )
    return cols, rows, None


def caps_led(paths):
    states = []
    for path in paths:
        try:
            states.append(path.read_text().strip() == "1")
        except OSError:
            continue
    return any(states) if states else None


def keyboard_event(seq, code):
    if seq == b"\x1b[O":
        return KeyEvent("blur", 3)
    if seq.startswith(b"\x1b[?") or code not in "ABCDu~":
        return None
    fields = seq[2:-1].split(b";")
    if code in ARROWS and len(fields) == 1:
        return ARROWS[code]
    if seq == b"\x1b[3~":
        return "backspace"
    try:
        modifiers = fields[1].split(b":") if len(fields) > 1 else []
        flags = int(modifiers[0] or 1) - 1 if modifiers else 0
        phase = int(modifiers[1]) if len(modifiers) > 1 else 1
        if code in ARROWS:
            key = ARROWS[code]
        elif code == "~":
            if fields[0] != b"3":
                return None
            key = "backspace"
        else:
            value = int(fields[0].split(b":")[0])
            if flags & 4 and 97 <= value <= 122:
                key = KEYS.get(value - 96)
            elif value in KEYS or value == 27:
                key = KEYS.get(value, "esc")
            elif 32 <= value <= 126:
                key = chr(value)
                if len(fields) > 2 and fields[2]:
                    text = int(fields[2].split(b":")[0])
                    if 32 <= text <= 126:
                        key = chr(text)
                elif flags & 1:
                    key = key.upper().translate(
                        str.maketrans("1234567890/\x60-=", "!@#$%^&*()?~_+")
                    )
                # Release reports omit associated text and may carry newer modifiers.
                if phase == 3:
                    key = chr(value)
            else:
                return None
    except ValueError:
        return None
    if key and phase in (1, 2, 3):
        return KeyEvent(key, phase, bool(flags & 64))
    return None


def decode(buf, expired=False):
    """Consume complete events and keep a fragmented escape sequence for the next read."""
    while buf:
        b = buf[0]
        if b != 27:
            del buf[0]
            if b in KEYS or 32 <= b < 127:
                yield KEYS.get(b, chr(b))
            continue
        m = MOUSE.match(buf)
        if m:
            button, x, y = map(int, m.groups()[:3])
            up = m[4] == b"m"
            del buf[: m.end()]
            yield (x - 1, y - 1, button, up)
            continue
        m = CSI.match(buf)
        if m:
            code = m[1].decode()
            seq = bytes(buf[: m.end()])
            del buf[: m.end()]
            event = keyboard_event(seq, code)
            if event is not None:
                yield event
            continue
        if not expired and (len(buf) == 1 or buf[1] in (91, 79)):
            break
        del buf[0]
        yield "esc"


class Control:
    """Nonblocking newline JSON on the inherited, private socket."""

    def __init__(self, fd):
        self.fd = fd
        os.set_blocking(fd, False)
        self.incoming = bytearray()
        self.outgoing = bytearray()

    def send(self, message):
        self.outgoing.extend(json.dumps(message).encode() + b"\n")
        self.flush()

    def flush(self):
        try:
            while self.outgoing:
                count = os.write(self.fd, self.outgoing)
                if not count:
                    raise BrokenPipeError
                del self.outgoing[:count]
        except BlockingIOError:
            pass

    def read(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        if not data:
            raise EOFError
        self.incoming.extend(data)
        while (end := self.incoming.find(b"\n")) >= 0:
            yield json.loads(self.incoming[:end])
            del self.incoming[:end + 1]


def run(app, control=None):
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    screen = None
    # Local LEDs also update while idle and in terminals sending plain bytes.
    if control or os.getenv("SSH_CONNECTION"):
        leds = []
    else:
        from pathlib import Path

        leds = list(Path("/sys/class/leds").glob("*::capslock/brightness"))
    reported_caps = False
    buf = bytearray()
    inputs = [fd, control.fd] if control else [fd]

    def stop(*args):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    try:
        tty.setraw(fd)
        sys.stdout.write(
            "\033[?1049h\033[?25l\033[?7l\033[?1002h\033[?1006h" + KEYBOARD_ON
        )
        redraw = True
        while app.running:
            w, h, cell = terminal_size(fd)
            if app.game and app.game.typing and not app.game.done:
                led = caps_led(leds)
                caps = reported_caps if led is None else led
                redraw |= app.caps_lock != caps
                app.caps_lock = caps
            if redraw or (w, h, cell) != (screen.w, screen.h, screen.cell):
                new = app.draw(w, h, cell)
                sys.stdout.write(new.ansi(screen))
                sys.stdout.flush()
                screen = new
                redraw = False
                if control and w >= 52 and h >= 22:
                    app.after_draw()
            t = monotonic()
            outputs = [control.fd] if control and control.outgoing else []
            ready, writable, _ = select.select(inputs, outputs, [], 0.045 if buf else 0.25)
            if writable:
                control.flush()
            if control and app.ranked:
                redraw |= app.tick()
            elif app.game and not app.game.done and not app.modal:
                g = app.game
                before = int(g.elapsed)
                g.elapsed += monotonic() - t
                redraw |= g.options["timer"] and before != int(g.elapsed)
            hidden = w < 52 or h < 22
            if fd in ready:
                # The terminal can shrink while select waits for this input.
                cols, rows, _ = terminal_size(fd)
                hidden |= cols < 52 or rows < 22
                data = os.read(fd, 4096)
                if not data:
                    break
                buf.extend(data)
            for ev in decode(buf, not ready):
                if hidden:
                    # Discard play behind the resize prompt, including held input.
                    app.drag = None
                    if app.game:
                        app.game.stroke = None
                    if ev == "quit" or isinstance(ev, KeyEvent) and ev.key == "quit":
                        app.running = False
                    continue
                if isinstance(ev, KeyEvent):
                    if ev.key != "blur":
                        reported_caps = ev.caps_lock
                    if not app.keyboard(ev.key, ev.phase):
                        continue
                elif isinstance(ev, tuple):
                    if redraw:
                        screen_hits = app.draw(w, h, cell).hits
                    else:
                        screen_hits = screen.hits
                    x, y, button, release = ev
                    app.mouse(screen_hits.get((x, y)), button, release)
                else:
                    app.key(ev)
                redraw = True
            # Process concurrent terminal input under the old authorization
            # state. Discard fragmented and queued keystrokes on reveal.
            if control and control.fd in ready:
                for msg in control.read():
                    locked = app.locked
                    app.receive(msg)
                    if locked and not app.locked:
                        buf.clear()
                        termios.tcflush(fd, termios.TCIFLUSH)
                    redraw = True
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write(
            KEYBOARD_OFF + "\033[0m\033[?1006l\033[?1002l\033[?7h\033[?25h\033[?1049l"
        )
        sys.stdout.flush()


def main():
    if (
        len(sys.argv) == 2
        and sys.argv[1] == "--hosted"
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        from .hosted import HostedApp

        try:
            control = Control(3)
            run(HostedApp(control.send), control)
        except KeyboardInterrupt:
            pass
        except (EOFError, OSError, ValueError, KeyError, TypeError):
            sys.stderr.write("Hosted session disconnected.\n")
            raise SystemExit(1)
        return

    import argparse

    from .games import ALIASES, GAMES
    from .settings import PUBLIC, SIZES

    parser = argparse.ArgumentParser(
        prog="boredom", description=f"{len(PUBLIC)} offline puzzles. One shared seed."
    )
    parser.add_argument("game", nargs="?", help="open a game directly (see --list)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-s", "--seed", help="play a shared seed, e.g. --seed river-17")
    group.add_argument(
        "-d", "--daily", action="store_true", help="use today's local date as seed"
    )
    group.add_argument("--hosted", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--list", action="store_true", help="list game names and aliases"
    )
    level = parser.add_mutually_exclusive_group()
    for name in ("Easy", "Hard"):
        level.add_argument(
            "--" + name.lower(),
            dest="level",
            action="store_const",
            const=name,
            help="select " + name + " difficulty",
        )
    parser.add_argument(
        "--size", type=int, help="board size or word length"
    )
    parser.add_argument(
        "--attempts", type=int, choices=range(4, 9), help="number of guesses in Five"
    )
    args = parser.parse_args()
    if args.hosted:
        from .hosted import HostedApp

        if args.game or args.list or args.level or args.size is not None or args.attempts:
            parser.error("--hosted cannot be combined with local options")
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            parser.error("open boredom in an interactive terminal")
        try:
            control = Control(3)
            run(HostedApp(control.send), control)
        except KeyboardInterrupt:
            pass
        except (EOFError, OSError, ValueError, KeyError, TypeError):
            parser.exit(1, "Hosted session disconnected.\n")
        return
    if args.list:
        for k in PUBLIC:
            name, tag, _ = GAMES[k]
            aliases = ", ".join(a for a, v in ALIASES.items() if v == k)
            print(f"{k:10} {name:13} {tag:26} {aliases:18} sizes {SIZES[k]}")
        return
    kind = None
    if args.game:
        kind = args.game.lower().replace("-", "").replace("+", "").replace(" ", "")
        kind = ALIASES.get(kind, kind)
        if kind not in PUBLIC:
            parser.error("unknown game. Use boredom --list")
    from .app import App, fresh

    if args.daily:
        from datetime import date

        seed = date.today().isoformat()
    else:
        seed = args.seed if args.seed is not None else fresh()
    if args.size is not None and (not kind or args.size not in SIZES[kind]):
        parser.error("specify a game and a valid size from boredom --list")
    if args.attempts and kind != "five":
        parser.error("--attempts is for Five")
    try:
        app_type = App
        if os.getenv("SSH_CONNECTION") == "1":
            from .history_ui import ArchiveApp

            app_type = ArchiveApp
        app = app_type(
            seed,
            kind,
            shared=args.seed is not None,
            level=args.level,
            size=args.size,
            attempts=args.attempts,
        )
    except ValueError as e:
        parser.error(str(e))
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("open boredom in an interactive terminal")
    try:
        run(app)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
