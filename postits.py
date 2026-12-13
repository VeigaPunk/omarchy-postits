"""Install or remove the omarchy-postits widgets. Called by install.sh and uninstall.sh.

Every check runs before anything is written. New file contents are computed in memory,
each changed config gets one timestamped backup, and every file is replaced atomically.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WIDGETS = ("gkeep", "eureka", "eurekabutwwkd")  # also the order of the chips on the bar
SIGNALS = {"gkeep": 12, "eureka": 13, "eurekabutwwkd": 14}
LISTS = ("modules-left", "modules-center", "modules-right")
TRAY = "group/tray-expander"
SKILL_HOMES = (".omp/agent/skills", ".agents/skills", ".agent/skills")

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
WAYBAR = HOME / ".config" / "waybar"
CONFIG = WAYBAR / "config.jsonc"
STYLE = WAYBAR / "style.css"
HYPR = HOME / ".config" / "hypr"
HYPRLAND = HYPR / "hyprland.conf"
BIN = HOME / ".local" / "bin"


def module(widget):
    return f"custom/{widget}"


def block_fields(widget):
    launcher = f"~/.local/bin/{widget}"
    return {
        "exec": f"{launcher} waybar",
        "return-type": "json",
        "interval": 30,
        "signal": SIGNALS[widget],
        "tooltip": True,
        "exec-on-event": False,
        "format": "{}",
        "on-click": f"{launcher} capture",
        "on-click-right": f"{launcher} list",
    }


def show(path):
    path = str(path)
    home = str(HOME)
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def notes_dir(widget):
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base).expanduser() if base else HOME / ".local" / "share") / widget


# ---------------------------------------------------------------- JSONC, located


class JsoncError(ValueError):
    pass


class SeveralBars(JsoncError):
    """The config is a top-level array with one object per bar."""


class Node:
    """A parsed JSONC value that remembers where it sits in the text."""

    def __init__(self, start, end, value, items=None, members=None):
        self.start, self.end, self.value = start, end, value
        self.items = items  # arrays: list of Node
        self.members = members  # objects: list of (key, key_start, Node)


class Parser:
    def __init__(self, text):
        self.text, self.i = text, 0

    def fail(self, what):
        line = self.text.count("\n", 0, self.i) + 1
        raise JsoncError(f"{what} at line {line}")

    def skip(self):
        text = self.text
        while self.i < len(text):
            if text[self.i] in " \t\r\n\ufeff":
                self.i += 1
            elif text.startswith("//", self.i):
                end = text.find("\n", self.i)
                self.i = len(text) if end == -1 else end
            elif text.startswith("/*", self.i):
                end = text.find("*/", self.i + 2)
                if end == -1:
                    self.fail("unterminated comment")
                self.i = end + 2
            else:
                return

    def value(self):
        self.skip()
        if self.i >= len(self.text):
            self.fail("unexpected end of file")
        char = self.text[self.i]
        if char == "{":
            return self.container("}", self.member)
        if char == "[":
            return self.container("]", self.value)
        if char == '"':
            return self.string()
        match = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?|true|false|null").match(self.text, self.i)
        if not match:
            self.fail("unexpected character")
        self.i = match.end()
        return Node(match.start(), match.end(), json.loads(match.group()))

    def string(self):
        match = re.compile(r'"(?:[^"\\\n]|\\.)*"').match(self.text, self.i)
        if not match:
            self.fail("unterminated string")
        self.i = match.end()
        try:
            return Node(match.start(), match.end(), json.loads(match.group()))
        except ValueError:
            self.fail("bad string")

    def member(self):
        self.skip()
        if self.i >= len(self.text) or self.text[self.i] != '"':
            self.fail("expected a key")
        key = self.string()
        self.skip()
        if not self.text.startswith(":", self.i):
            self.fail("expected ':'")
        self.i += 1
        return key.value, key.start, self.value()

    def container(self, close, element):
        start = self.i
        self.i += 1
        parts = []
        while True:
            self.skip()
            if self.text.startswith(close, self.i):
                break
            parts.append(element())
            self.skip()
            if self.text.startswith(",", self.i):
                self.i += 1
            elif not self.text.startswith(close, self.i):
                self.fail(f"expected ',' or '{close}'")
        self.i += 1
        if close == "]":
            return Node(start, self.i, [part.value for part in parts], items=parts)
        return Node(start, self.i, {key: node.value for key, _, node in parts}, members=parts)


def parse(text):
    parser = Parser(text)
    node = parser.value()
    parser.skip()
    if parser.i != len(text):
        parser.fail("unexpected text after the config")
    if node.items is not None:
        raise SeveralBars("several bars (a top-level array); only one bar per file is supported")
    if node.members is None:
        raise JsoncError("the top level is not a single bar object")
    return node


def member(node, key):
    for name, _, value in node.members:
        if name == key:
            return value
    return None


def gap_between(text, first, second, fallback):
    """The whitespace a container puts after each comma, so new entries match the old ones."""
    between = text[first.end:second]
    comma = between.find(",")
    if comma != -1 and not between[comma + 1:].strip():
        return between[comma + 1:]
    return fallback


def array_gap(text, array):
    first = array.items[0]
    if len(array.items) > 1:
        found = gap_between(text, first, array.items[1].start, None)
        if found is not None:
            return found
    lead = text[array.start + 1:first.start]
    if "\n" in lead and not lead.strip():
        return "\n" + lead.rsplit("\n", 1)[1]
    return " "


def object_gap(text, obj):
    members = obj.members
    if len(members) > 1:
        found = gap_between(text, members[-2][2], members[-1][1], None)
        if found is not None:
            return found
    line_start = text.rfind("\n", 0, members[-1][1]) + 1
    indent = text[line_start:members[-1][1]]
    return "\n" + indent if not indent.strip() else " "


def insert_after(text, prev, gap, fragment):
    return text[:prev.end] + "," + gap + fragment + text[prev.end:]


def insert_before(text, start, gap, fragment):
    return text[:start] + fragment + "," + gap + text[start:]


def placed(text, names, nodes, widget, gap, fragment, starts, fallback):
    """Insert fragment so our widgets keep the fixed order, next to the ones already there."""
    rank = WIDGETS.index(widget)
    before = [w for w in WIDGETS[:rank] if module(w) in names]
    after = [w for w in WIDGETS[rank + 1:] if module(w) in names]
    if before:
        return insert_after(text, nodes[names.index(module(before[-1]))], gap, fragment)
    if after:
        return insert_before(text, starts[names.index(module(after[0]))], gap, fragment)
    return fallback()


def add_module_name(text, widget):
    root = parse(text)
    lists = [member(root, key) for key in LISTS]
    if any(node is not None and node.items is not None and module(widget) in node.value for node in lists):
        return text
    array = member(root, "modules-right")
    names = array.value
    nodes = array.items
    quoted = json.dumps(module(widget))
    if not nodes:
        return text[:array.start + 1] + quoted + text[array.start + 1:]
    gap = array_gap(text, array)

    def fallback():
        if TRAY in names:
            return insert_after(text, nodes[names.index(TRAY)], gap, quoted)
        return insert_before(text, nodes[0].start, gap, quoted)

    return placed(text, names, nodes, widget, gap, quoted, [n.start for n in nodes], fallback)


def render_block(widget, gap):
    indent = gap.rsplit("\n", 1)[1] if "\n" in gap else ""
    inner = indent + (indent or "  ")
    fields = [f"{inner}{json.dumps(key)}: {json.dumps(value)}" for key, value in block_fields(widget).items()]
    newline = "\n" if "\n" in gap else " "
    body = ("," + newline).join(fields)
    return f"{json.dumps(module(widget))}: {{{newline}{body}{newline}{indent}}}"


def add_module_block(text, widget):
    root = parse(text)
    if member(root, module(widget)) is not None:
        return text
    if not root.members:
        return text[:root.start + 1] + "\n  " + render_block(widget, "\n  ") + "\n" + text[root.start + 1:]
    gap = object_gap(text, root)
    block = render_block(widget, gap)
    names = [key for key, _, _ in root.members]
    values = [node for _, _, node in root.members]
    starts = [start for _, start, _ in root.members]
    return placed(text, names, values, widget, gap, block, starts,
                  lambda: insert_after(text, values[-1], gap, block))


def remove_from_list(text, widget):
    while True:
        root = parse(text)
        for key in LISTS:
            array = member(root, key)
            if array is None or array.items is None or module(widget) not in array.value:
                continue
            nodes = array.items
            i = array.value.index(module(widget))
            if i > 0:
                text = text[:nodes[i - 1].end] + text[nodes[i].end:]
            elif len(nodes) > 1:
                text = text[:nodes[0].start] + text[nodes[1].start:]
            else:
                text = text[:nodes[0].start] + text[nodes[0].end:]
            break
        else:
            return text


def remove_block(text, widget):
    while True:
        root = parse(text)
        names = [key for key, _, _ in root.members]
        if module(widget) not in names:
            return text
        i = names.index(module(widget))
        _, start, node = root.members[i]
        if i > 0:
            text = text[:root.members[i - 1][2].end] + text[node.end:]
        elif len(names) > 1:
            text = text[:start] + text[root.members[1][1]:]
        else:
            text = text[:start] + text[node.end:]


# ---------------------------------------------------------------- CSS and Hyprland


def css_rule(widget):
    return re.compile(rf"(?m)^#custom-{widget}\s*\{{")


def css_present(style, widget):
    return re.search(rf"#custom-{widget}(?![\w-])", style) is not None


def add_css(style, widget):
    if css_present(style, widget):
        return style
    snippet = (ROOT / widget / "share" / "waybar" / f"{widget}.css").read_text(encoding="utf-8").strip() + "\n"
    if not style:
        return snippet
    return style + ("\n" if style.endswith("\n") else "\n\n") + snippet


def remove_css(style, widget):
    while True:
        match = css_rule(widget).search(style)
        if not match:
            return style
        end = style.find("}", match.end())
        if end == -1:
            return style
        end += 1
        if style.startswith("\n", end):
            end += 1
        start = match.start()
        if style[:start].endswith("\n\n"):
            start -= 1
        style = style[:start] + style[end:]


def hypr_lines(widget):
    return f"\n# {widget} local notes\nsource = ~/.config/hypr/{widget}.conf\n"


def add_source(text, widget):
    if f"hypr/{widget}.conf" in text:
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + hypr_lines(widget)


def remove_source(text, widget):
    if hypr_lines(widget) in text:
        return text.replace(hypr_lines(widget), "", 1)
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines
            if not (line.lstrip().startswith("source") and f"hypr/{widget}.conf" in line)
            and line.strip() != f"# {widget} local notes"]
    return "".join(kept)


# ---------------------------------------------------------------- files


def read(path):
    return path.read_bytes().decode("utf-8")


def atomic_write(path, data):
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True)
    mode = real.stat().st_mode & 0o7777 if real.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def backup(path, stamp):
    target = path.with_name(f"{path.name}.bak.{stamp}")
    n = 1
    while target.exists():
        target = path.with_name(f"{path.name}.bak.{stamp}.{n}")
        n += 1
    shutil.copy2(path, target)
    return target


class Plan:
    """File changes collected before anything is written."""

    def __init__(self):
        self.configs = {}  # path -> (old text, new text): backed up, then replaced
        self.files = []  # (path, bytes, message): plain copies
        self.removals = []  # (path, message)
        self.links = []  # (link, target, message)
        self.notes = []

    def edit(self, path, change, *args):
        old, new = self.configs.get(path, (None, None))
        if old is None:
            old = new = read(path)
        self.configs[path] = (old, change(new, *args))

    def changed(self):
        return (any(old != new for old, new in self.configs.values())
                or self.files or self.removals or self.links)

    def apply(self):
        stamp = time.strftime("%s")
        edits = [(path, new) for path, (old, new) in self.configs.items() if old != new]
        for path, _ in edits:
            print(f"backed up {show(path)} to {backup(path, stamp).name}")
        for path, data, message in self.files:
            atomic_write(path, data)
            print(message)
        for path, new in edits:
            atomic_write(path, new.encode("utf-8"))
            print(f"updated {show(path)}")
        for path, message in self.removals:
            path.unlink()
            print(message)
        for link, target, message in self.links:
            link.parent.mkdir(parents=True, exist_ok=True)
            tmp = link.with_name(f".{link.name}.tmp")
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
            tmp.symlink_to(target)
            os.replace(tmp, link)
            print(message)


def reload_desktop():
    if shutil.which("hyprctl"):
        if subprocess.run(["hyprctl", "reload"], stdout=subprocess.DEVNULL).returncode:
            print("warning: hyprctl reload failed", file=sys.stderr)
        subprocess.run(["hyprctl", "configerrors"])
    if shutil.which("omarchy"):
        if subprocess.run(["omarchy", "restart", "waybar"]).returncode:
            print("warning: omarchy restart waybar failed; restart waybar yourself", file=sys.stderr)


# ---------------------------------------------------------------- install


def gtk4_missing():
    check = "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk"
    result = subprocess.run([sys.executable, "-c", check], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode != 0


def config_problems(widgets, text):
    """Problems with config.jsonc that stop the edit, or [] when it can be edited."""
    try:
        root = parse(text)
    except SeveralBars as error:
        return [f"{show(CONFIG)} defines {error}"]
    except JsoncError as error:
        return [f"{show(CONFIG)} is not valid JSONC ({error}); fix it first"]
    right = member(root, "modules-right")
    if right is None or right.items is None:
        return [f"{show(CONFIG)} has no \"modules-right\" list; add one (e.g. \"modules-right\": []) and run again"]
    problems = []
    for widget in widgets:
        for key, _, node in root.members:
            if key != module(widget) and isinstance(node.value, dict) and node.value.get("signal") == SIGNALS[widget]:
                problems.append(f"{widget}: waybar signal {SIGNALS[widget]} is already used by \"{key}\" in "
                                f"{show(CONFIG)}; give that module another signal and run again")
    return problems


def launcher_installed(widget):
    link = BIN / widget
    return link.is_file() and os.access(link, os.X_OK)


def install_preflight(widgets, script):
    failures = []  # (widget or None, message)
    warnings = []
    if gtk4_missing():
        failures.append((None, "python-gobject with GTK 4 is not importable (sudo pacman -S --needed python-gobject gtk4)"))
    for path in (CONFIG, STYLE, HYPRLAND):
        if not path.is_file():
            failures.append((None, f"{show(path)} not found (an Omarchy desktop with Waybar and Hyprland is required)"))
    if CONFIG.is_file():
        try:
            text = read(CONFIG)
        except UnicodeDecodeError:
            failures.append((None, f"{show(CONFIG)} is not UTF-8 text"))
        else:
            failures += [(None, problem) for problem in config_problems(widgets, text)]
    for widget in widgets:
        link = BIN / widget
        if (link.exists() or link.is_symlink()) and not link.is_symlink():
            failures.append((None, f"{show(link)} exists and is not a symlink; move it away and run again"))
    if "eureka" in widgets:
        if "eurekabutwwkd" not in widgets and not launcher_installed("eurekabutwwkd"):
            fix = " ".join(widget for widget in WIDGETS if widget in widgets or widget == "eurekabutwwkd")
            failures.append(("eureka", "eureka: eurekabutwwkd is not installed (eureka saves each finished idea there); "
                                       f"run: {script} {fix}"))
        if not shutil.which("crontab"):
            failures.append(("eureka", "eureka: crontab not found (sudo pacman -S --needed cronie)"))
        if not shutil.which("systemctl") or subprocess.run(
                ["systemctl", "is-active", "--quiet", "cronie"]).returncode:
            failures.append(("eureka", "eureka: cronie.service is not active (sudo systemctl enable --now cronie)"))
        omp = BIN / "omp"
        if not (omp.is_file() and os.access(omp, os.X_OK)):
            failures.append(("eureka", f"eureka: {show(omp)} is missing or not executable (eureka runs each idea with OMP)"))
        if not any((HOME / base / "eurekabutwwkd" / "SKILL.md").is_file() for base in SKILL_HOMES):
            warnings.append("eureka: the eurekabutwwkd skill is not in ~/.omp/agent/skills or ~/.agents/skills; "
                            "queued ideas will fail until it is installed (https://github.com/VeigaPunk/eurekabutwwkd)")
    return failures, warnings


def install(widgets, script):
    failures, warnings = install_preflight(widgets, script)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if failures:
        print("Cannot install; nothing was changed. Missing:", file=sys.stderr)
        for _, message in failures:
            print(f"  - {message}", file=sys.stderr)
        rest = [widget for widget in widgets if widget != "eureka"]
        if rest and all(owner == "eureka" for owner, _ in failures):
            print("Only eureka's requirements are missing. To install the others now, run:", file=sys.stderr)
            print(f"  {script} {' '.join(rest)}", file=sys.stderr)
        return 1

    plan = Plan()
    for widget in widgets:
        share = ROOT / widget / "share"
        plan.edit(CONFIG, add_module_name, widget)
        plan.edit(CONFIG, add_module_block, widget)
        plan.edit(STYLE, add_css, widget)
        plan.edit(HYPRLAND, add_source, widget)
        for source, target in ((share / "waybar" / f"{widget}.svg", WAYBAR / f"{widget}.svg"),
                               (share / "hypr" / f"{widget}.conf", HYPR / f"{widget}.conf")):
            data = source.read_bytes()
            if not target.is_file() or target.read_bytes() != data:
                plan.files.append((target, data, f"copied {widget}/share/{source.parent.name}/{source.name} to {show(target)}"))
        link, launcher = BIN / widget, ROOT / widget / "bin" / widget
        if not (link.is_symlink() and link.resolve() == launcher.resolve()):
            plan.links.append((link, launcher, f"linked {show(link)} -> {show(launcher)}"))

    if not plan.changed():
        print(f"Already installed: {', '.join(widgets)}. Nothing changed.")
        return 0
    plan.apply()
    reload_desktop()
    print(f"Installed {', '.join(widgets)}: chips in {show(CONFIG)}, launchers in {show(BIN)}.")
    for widget in widgets:
        print(f"{widget} notes live in {show(notes_dir(widget))}/ (uninstall.sh never removes them).")
    if "eureka" in widgets:
        print("eureka queues each new note as an idea and runs it in OMP after the next reboot.")
    return 0


# ---------------------------------------------------------------- uninstall


def crontab_without_eureka():
    """Drop eureka's one-shot @reboot line, the same way eureka/eureka/reboot.py schedule() edits it."""
    sys.path.insert(0, str(ROOT / "eureka"))
    from eureka.reboot import ENTRY

    env = dict(os.environ, LC_ALL="C")
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, env=env)
    if result.returncode:
        if not result.stderr.startswith("no crontab for "):
            print(f"warning: could not read the crontab ({result.stderr.strip()}); "
                  f"remove the line ending in '# eureka:pending' yourself", file=sys.stderr)
        return
    lines = result.stdout.splitlines(keepends=True)
    kept = [line for line in lines if line.rstrip("\r\n") != ENTRY]
    if kept == lines:
        return
    result = subprocess.run(["crontab", "-"], input="".join(kept), text=True, capture_output=True, env=env)
    if result.returncode:
        print(f"warning: could not update the crontab ({result.stderr.strip()})", file=sys.stderr)
    else:
        print("removed eureka's @reboot line from the crontab (queued ideas stay in its notes)")


def uninstall(widgets, script):
    if "eurekabutwwkd" in widgets and "eureka" not in widgets and launcher_installed("eureka"):
        print("Cannot uninstall; nothing was changed: eureka is still installed and saves each finished idea "
              f"through eurekabutwwkd. Remove both: {script} eureka eurekabutwwkd", file=sys.stderr)
        return 1
    if CONFIG.is_file():
        try:
            parse(read(CONFIG))
        except SeveralBars as error:
            print(f"Cannot uninstall; nothing was changed: {show(CONFIG)} defines {error}", file=sys.stderr)
            return 1
        except (JsoncError, UnicodeDecodeError) as error:
            print(f"Cannot uninstall; nothing was changed: {show(CONFIG)} is not valid JSONC ({error})", file=sys.stderr)
            return 1

    plan = Plan()
    for widget in widgets:
        share = ROOT / widget / "share"
        if CONFIG.is_file():
            plan.edit(CONFIG, remove_from_list, widget)
            plan.edit(CONFIG, remove_block, widget)
        if STYLE.is_file():
            plan.edit(STYLE, remove_css, widget)
        if HYPRLAND.is_file():
            plan.edit(HYPRLAND, remove_source, widget)
        for source, target in ((share / "waybar" / f"{widget}.svg", WAYBAR / f"{widget}.svg"),
                               (share / "hypr" / f"{widget}.conf", HYPR / f"{widget}.conf")):
            if target.is_file() and not target.is_symlink():
                if target.read_bytes() == source.read_bytes():
                    plan.removals.append((target, f"removed {show(target)}"))
                else:
                    plan.notes.append(f"kept {show(target)}: it differs from the shipped copy")
        link, launcher = BIN / widget, ROOT / widget / "bin" / widget
        if link.is_symlink() and link.resolve() == launcher.resolve():
            plan.removals.append((link, f"removed {show(link)}"))

    changed = plan.changed()
    if changed:
        plan.apply()
    for note in plan.notes:
        print(note)
    if "eureka" in widgets and shutil.which("crontab"):
        crontab_without_eureka()
    if changed:
        reload_desktop()
    print(f"Removed {', '.join(widgets)} from the bar." if changed else f"Nothing of {', '.join(widgets)} was installed.")
    for widget in widgets:
        print(f"{widget} notes remain in {show(notes_dir(widget))}/")
    return 0


def main(argv):
    action, script, names = argv[0], argv[1], argv[2:]
    usage = f"usage: {script} [{'] ['.join(WIDGETS)}]   (no names = all three)"
    if any(name in ("-h", "--help") for name in names):
        print(usage)
        return 0
    unknown = [name for name in names if name not in WIDGETS]
    if unknown:
        print(f"{script}: unknown widget {', '.join(unknown)}", file=sys.stderr)
        print(usage, file=sys.stderr)
        return 2
    widgets = [widget for widget in WIDGETS if widget in names] or list(WIDGETS)
    return install(widgets, script) if action == "install" else uninstall(widgets, script)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
