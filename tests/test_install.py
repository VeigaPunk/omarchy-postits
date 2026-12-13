"""install.sh / uninstall.sh against a throwaway HOME with stub desktop commands."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STOCK = Path.home() / ".local/share/omarchy/config"
OPERATOR_CONFIG = Path.home() / ".config/waybar/config.jsonc"
WIDGETS = ("gkeep", "eureka", "eurekabutwwkd")
KEYS = ["exec", "return-type", "interval", "signal", "tooltip", "exec-on-event", "format", "on-click", "on-click-right"]
SIGNALS = {"gkeep": 12, "eureka": 13, "eurekabutwwkd": 14}
ENTRY = '@reboot "$HOME/.local/bin/eureka" reboot # eureka:pending'
STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$HOME/stub-calls.log"
case "$(basename "$0")" in
  systemctl) exit "${STUB_CRONIE_RC:-0}" ;;
  crontab)
    if [ "$1" = -l ]; then
      [ -f "$HOME/stub-crontab" ] || { echo "no crontab for user" >&2; exit 1; }
      cat "$HOME/stub-crontab"
    elif [ "$1" = - ]; then
      cat > "$HOME/stub-crontab"
    fi ;;
esac
exit 0
"""


def jsonc(text):
    """Independent JSONC reader: drop comments outside strings and trailing commas, then json."""
    out, i = [], 0
    while i < len(text):
        if text[i] == '"':
            end = re.compile(r'"(?:[^"\\]|\\.)*"').match(text, i).end()
            out.append(text[i:end])
            i = end
        elif text.startswith("//", i):
            i = text.find("\n", i) if "\n" in text[i:] else len(text)
        elif text.startswith("/*", i):
            i = text.index("*/", i) + 2
        else:
            out.append(text[i])
            i += 1
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", "".join(out)))


def stock_available():
    return all((STOCK / name).is_file() for name in ("waybar/config.jsonc", "waybar/style.css", "hypr/hyprland.conf"))


@unittest.skipUnless(stock_available(), "needs Omarchy's stock configs in ~/.local/share/omarchy/config")
class InstallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        stubs = Path(self.tmp.name) / "stubs"
        stubs.mkdir()
        for name in ("hyprctl", "omarchy", "systemctl", "crontab", "pkill"):
            (stubs / name).write_text(STUB)
            (stubs / name).chmod(0o755)
        (self.home / ".config/waybar").mkdir(parents=True)
        (self.home / ".config/hypr").mkdir(parents=True)
        (self.home / ".local/bin").mkdir(parents=True)
        for name in ("waybar/config.jsonc", "waybar/style.css", "hypr/hyprland.conf"):
            shutil.copyfile(STOCK / name, self.home / ".config" / name)
        omp = self.home / ".local/bin/omp"
        omp.write_text("#!/bin/sh\nexit 0\n")
        omp.chmod(0o755)
        skill = self.home / ".agents/skills/eurekabutwwkd/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("stub\n")
        self.env = dict(os.environ, HOME=str(self.home), PATH=f"{stubs}:{os.environ['PATH']}",
                        XDG_DATA_HOME=str(self.home / ".local/share"))
        self.env.pop("XDG_CONFIG_HOME", None)
        self.original = {name: self.read(name) for name in ("config", "style", "hypr")}

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return self.home / ".config" / {"config": "waybar/config.jsonc", "style": "waybar/style.css",
                                        "hypr": "hypr/hyprland.conf"}[name]

    def read(self, name):
        return self.path(name).read_bytes()

    def write(self, name, data):
        self.path(name).write_bytes(data)
        self.original[name] = data

    def run_script(self, script, *names, ok=True, **env):
        result = subprocess.run([str(REPO / script), *names], env={**self.env, **env},
                                capture_output=True, text=True, timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def install(self, *names, **kw):
        return self.run_script("install.sh", *names, **kw)

    def uninstall(self, *names, **kw):
        return self.run_script("uninstall.sh", *names, **kw)

    def snapshot(self):
        tree = {}
        for path in sorted(self.home.rglob("*")):
            rel = str(path.relative_to(self.home))
            if path.is_symlink():
                tree[rel] = ("link", os.readlink(path))
            elif path.is_file():
                tree[rel] = path.read_bytes()
        return tree

    def config(self):
        return jsonc(self.read("config").decode())

    def chips(self):
        return [name for name in self.config()["modules-right"] if name.startswith("custom/")
                and name.removeprefix("custom/") in WIDGETS]

    def assert_installed(self, widgets):
        config = self.config()
        self.assertEqual(self.chips(), [f"custom/{w}" for w in widgets])
        style = self.read("style").decode()
        hypr = self.read("hypr").decode()
        for widget in widgets:
            block = config[f"custom/{widget}"]
            self.assertEqual(list(block), KEYS)
            self.assertEqual(block["signal"], SIGNALS[widget])
            self.assertIs(block["exec-on-event"], False)
            self.assertEqual(block["exec"], f"~/.local/bin/{widget} waybar")
            self.assertEqual(len(re.findall(rf"^#custom-{widget} \{{", style, re.M)), 1)
            self.assertEqual(hypr.count(f"source = ~/.config/hypr/{widget}.conf"), 1)
            link = self.home / ".local/bin" / widget
            self.assertEqual(link.resolve(), (REPO / widget / "bin" / widget).resolve())
            self.assertTrue((self.home / ".config/waybar" / f"{widget}.svg").is_file())
            self.assertTrue((self.home / ".config/hypr" / f"{widget}.conf").is_file())

    def backups(self):
        return sorted(p.name for p in self.home.rglob("*.bak.*"))

    # ------------------------------------------------------------ install

    def test_stock_all_three_follow_the_tray(self):
        out = self.install().stdout
        self.assert_installed(WIDGETS)
        right = self.config()["modules-right"]
        self.assertEqual(right[:4], ["group/tray-expander", "custom/gkeep", "custom/eureka", "custom/eurekabutwwkd"])
        self.assertEqual(right[4:], jsonc(self.original["config"].decode())["modules-right"][1:])
        self.assertEqual(len(self.backups()), 3)
        self.assertIn("notes live in", out)
        calls = (self.home / "stub-calls.log").read_text()
        self.assertIn("hyprctl reload", calls)
        self.assertIn("omarchy restart waybar", calls)

    def test_glyphs_comments_and_trailing_newline_survive(self):
        text = self.original["config"].decode()
        self.install()
        after = self.read("config").decode()
        self.assertTrue(after.endswith("}\n"))
        removed = [line for line in text.splitlines() if line not in after.splitlines()]
        self.assertEqual(removed, [])

    def test_every_subset_and_order_gives_the_all_three_file(self):
        self.install()
        expected = self.read("config")
        orders = [
            [["gkeep"], ["eurekabutwwkd"], ["eureka"]],
            [["eurekabutwwkd"], ["eureka"], ["gkeep"]],
            [["eureka", "eurekabutwwkd"], ["gkeep"]],
            [["eurekabutwwkd", "gkeep"], ["eureka"]],
            [["eurekabutwwkd", "eureka", "gkeep"]],
        ]
        for order in orders:
            with self.subTest(order=order):
                self.path("config").write_bytes(self.original["config"])
                self.path("style").write_bytes(self.original["style"])
                self.path("hypr").write_bytes(self.original["hypr"])
                for names in order:
                    self.install(*names)
                self.assertEqual(self.read("config"), expected)
                self.assert_installed(WIDGETS)

    def test_each_subset_keeps_the_fixed_order(self):
        for subset in (["gkeep"], ["eurekabutwwkd"], ["eurekabutwwkd", "gkeep"], ["eureka", "eurekabutwwkd"]):
            with self.subTest(subset=subset):
                self.path("config").write_bytes(self.original["config"])
                self.install(*subset)
                self.assertEqual(self.chips(), [f"custom/{w}" for w in WIDGETS if w in subset])
                self.assertEqual(self.config()["modules-right"][0], "group/tray-expander")

    def test_one_line_modules_right(self):
        text = self.original["config"].decode()
        one_line = re.sub(r'"modules-right": \[[^\]]*\]',
                          lambda m: '"modules-right": ' + json.dumps(jsonc(text)["modules-right"]), text)
        self.assertNotEqual(one_line, text)
        self.write("config", one_line.encode())
        self.install("eurekabutwwkd")
        self.install("gkeep", "eureka")
        line = next(l for l in self.read("config").decode().splitlines() if '"modules-right"' in l)
        self.assertEqual(line, '  "modules-right": ["group/tray-expander", "custom/gkeep", "custom/eureka", '
                               '"custom/eurekabutwwkd", "bluetooth", "network", "pulseaudio", "cpu", "battery"],')
        self.assert_installed(WIDGETS)
        self.uninstall()
        self.assertEqual(self.read("config"), one_line.encode())

    def test_without_tray_the_chips_go_first(self):
        text = self.original["config"].decode().replace('    "group/tray-expander",\n', "", 1)
        self.write("config", text.encode())
        self.install("eurekabutwwkd")
        self.install("gkeep")
        self.assertEqual(self.config()["modules-right"][:3], ["custom/gkeep", "custom/eurekabutwwkd", "bluetooth"])
        self.uninstall()
        self.assertEqual(self.read("config"), text.encode())

    def test_comments_inside_the_config(self):
        text = self.original["config"].decode()
        text = text.replace('"modules-right": [\n', '"modules-right": [ // right side\n', 1)
        text = text.replace('    "bluetooth",\n', '    /* radios */ "bluetooth",\n', 1)
        text = "// my bar\n" + text
        self.write("config", text.encode())
        self.install()
        after = self.read("config").decode()
        self.assertIn("// right side", after)
        self.assertIn("/* radios */", after)
        self.assert_installed(WIDGETS)
        self.uninstall()
        self.assertEqual(self.read("config"), text.encode())

    def test_rerun_changes_nothing(self):
        self.install()
        before = self.snapshot()
        out = self.install().stdout
        self.assertIn("Nothing changed", out)
        calls = before.pop("stub-calls.log")
        after = self.snapshot()
        self.assertEqual(after.pop("stub-calls.log"), calls + b"systemctl is-active --quiet cronie\n")
        self.assertEqual(after, before)

    def customised_config(self):
        """The operator's layout: chips already present, blocks in another order, a private module."""
        text = self.original["config"].decode()
        text = text.replace('    "group/tray-expander",\n',
                            '    "group/tray-expander",\n    "custom/gkeep",\n    "custom/eureka",\n'
                            '    "custom/eurekabutwwkd",\n    "custom/private",\n', 1)
        blocks = []
        for widget in ("eurekabutwwkd", "eureka", "gkeep"):
            fields = ",\n".join(f'    "{k}": {json.dumps(v)}' for k, v in {
                "exec": f"~/.local/bin/{widget} waybar", "return-type": "json", "interval": 30,
                "signal": SIGNALS[widget], "tooltip": True, "exec-on-event": False, "format": "{}",
                "on-click": f"~/.local/bin/{widget} capture", "on-click-right": f"~/.local/bin/{widget} list"}.items())
            blocks.append(f'  "custom/{widget}": {{\n{fields}\n  }}')
        blocks.append('  "custom/private": {\n    "exec": "true",\n    "signal": 11\n  }')
        return text[:text.rstrip().rfind("}")].rstrip() + ",\n" + ",\n".join(blocks) + "\n}\n"

    def test_customised_config_with_the_modules_is_untouched(self):
        text = self.customised_config()
        self.write("config", text.encode())
        self.install()
        self.assertEqual(self.read("config"), text.encode())
        self.assertNotIn("config.jsonc.bak", " ".join(self.backups()))

    @unittest.skipUnless(OPERATOR_CONFIG.is_file() and '"custom/eurekabutwwkd"' in OPERATOR_CONFIG.read_text(errors="replace"),
                         "no live waybar config with the widgets on this machine")
    def test_live_config_with_the_modules_is_untouched(self):
        data = OPERATOR_CONFIG.read_bytes()
        self.write("config", data)
        self.install()
        self.assertEqual(self.read("config"), data)

    # ------------------------------------------------------------ refusals

    def assert_refused(self, result, before):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nothing was changed", result.stderr)
        after = self.snapshot()
        after.pop("stub-calls.log", None)
        before.pop("stub-calls.log", None)
        self.assertEqual(after, before)

    def test_signal_used_by_another_module_is_refused(self):
        text = self.original["config"].decode().replace(
            '  "tray": {', '  "custom/clash": {\n    "exec": "true",\n    "signal": 13\n  },\n  "tray": {', 1)
        self.write("config", text.encode())
        before = self.snapshot()
        result = self.install(ok=False)
        self.assert_refused(result, before)
        self.assertIn('signal 13 is already used by "custom/clash"', result.stderr)
        self.install("gkeep", "eurekabutwwkd")

    def test_config_without_modules_right_is_refused(self):
        text = re.sub(r'  "modules-right": \[[^\]]*\],\n', "", self.original["config"].decode())
        self.write("config", text.encode())
        before = self.snapshot()
        result = self.install(ok=False)
        self.assert_refused(result, before)
        self.assertIn('no "modules-right"', result.stderr)

    def test_missing_eureka_requirements_change_nothing_and_name_the_subset(self):
        (self.home / ".local/bin/omp").unlink()
        before = self.snapshot()
        result = self.install(ok=False, STUB_CRONIE_RC="3")
        self.assert_refused(result, before)
        self.assertIn("cronie.service is not active", result.stderr)
        self.assertIn("omp is missing or not executable", result.stderr)
        self.assertIn("install.sh gkeep eurekabutwwkd\n", result.stderr)

    def test_missing_shared_requirement_names_no_subset(self):
        self.path("hypr").unlink()
        before = self.snapshot()
        result = self.install(ok=False)
        self.assert_refused(result, before)
        self.assertIn("hyprland.conf not found", result.stderr)
        self.assertNotIn("install.sh gkeep eurekabutwwkd", result.stderr)

    def test_eureka_without_eurekabutwwkd_is_refused(self):
        before = self.snapshot()
        result = self.install("gkeep", "eureka", ok=False)
        self.assert_refused(result, before)
        self.assertIn("eurekabutwwkd is not installed", result.stderr)
        self.assertIn("install.sh gkeep eureka eurekabutwwkd\n", result.stderr)
        self.assertIn("install.sh gkeep\n", result.stderr)
        self.install("eurekabutwwkd")
        self.install("eureka")
        self.assert_installed(["eureka", "eurekabutwwkd"])

    def test_eurekabutwwkd_stays_while_eureka_is_installed(self):
        self.install()
        before = self.snapshot()
        result = self.uninstall("eurekabutwwkd", ok=False)
        self.assert_refused(result, before)
        self.assertIn("uninstall.sh eureka eurekabutwwkd", result.stderr)
        self.uninstall("eureka")
        self.uninstall("eurekabutwwkd")
        self.assert_installed(["gkeep"])

    def test_several_bars_in_one_file_are_refused(self):
        text = "[\n" + self.original["config"].decode().rstrip() + ",\n" + self.original["config"].decode() + "]\n"
        self.write("config", text.encode())
        for action in (self.install, self.uninstall):
            with self.subTest(action=action.__name__):
                before = self.snapshot()
                result = action(ok=False)
                self.assert_refused(result, before)
                self.assertIn("config.jsonc defines several bars (a top-level array); only one bar per file is supported",
                              result.stderr)
                self.assertNotIn("not valid JSONC", result.stderr)

    def test_unknown_widget_is_a_usage_error(self):
        before = self.snapshot()
        result = self.install("gkeep", "nope", ok=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stderr)
        after = self.snapshot()
        self.assertEqual(after, before)
        self.assertEqual(self.uninstall("nope", ok=False).returncode, 2)

    # ------------------------------------------------------------ uninstall

    def test_install_then_uninstall_restores_the_stock_files(self):
        self.install()
        notes = self.home / ".local/share/gkeep/notes.json"
        notes.parent.mkdir(parents=True)
        notes.write_text('{"notes": []}\n')
        self.uninstall()
        for name in ("config", "style", "hypr"):
            self.assertEqual(self.read(name), self.original[name], name)
        for widget in WIDGETS:
            self.assertFalse((self.home / ".local/bin" / widget).is_symlink())
            self.assertFalse((self.home / ".config/waybar" / f"{widget}.svg").exists())
            self.assertFalse((self.home / ".config/hypr" / f"{widget}.conf").exists())
        self.assertTrue(notes.is_file())

    def test_uninstalling_one_widget_matches_never_installing_it(self):
        self.install("gkeep", "eurekabutwwkd")
        expected = {name: self.read(name) for name in ("config", "style", "hypr")}
        for name in ("config", "style", "hypr"):
            self.path(name).write_bytes(self.original[name])
        self.install()
        self.uninstall("eureka")
        self.assertEqual(self.read("config"), expected["config"])
        self.assertEqual(self.read("hypr"), expected["hypr"])
        self.assertEqual(self.read("style"), expected["style"])
        self.assert_installed(["gkeep", "eurekabutwwkd"])

    def test_uninstall_keeps_css_that_follows_its_block(self):
        self.install("gkeep")
        unrelated = "\n#unrelated {\n  color: red;\n}\n"
        self.path("style").write_bytes(self.read("style") + unrelated.encode())
        self.install("eurekabutwwkd")
        self.uninstall("gkeep")
        style = self.read("style").decode()
        self.assertNotIn("#custom-gkeep", style)
        self.assertIn(unrelated, style)
        self.assertIn("#custom-eurekabutwwkd {", style)
        self.assertTrue(style.startswith(self.original["style"].decode()))

    def test_uninstall_removes_only_the_eureka_crontab_line(self):
        self.install()
        other = "0 * * * * echo hourly\n"
        (self.home / "stub-crontab").write_text(other + ENTRY + "\n")
        self.uninstall("gkeep")
        self.assertIn(ENTRY, (self.home / "stub-crontab").read_text())
        self.uninstall("eureka")
        self.assertEqual((self.home / "stub-crontab").read_text(), other)

    def test_uninstall_leaves_foreign_links_and_edited_rules(self):
        self.install("gkeep")
        link = self.home / ".local/bin/gkeep"
        link.unlink()
        link.symlink_to("/bin/true")
        rule = self.home / ".config/hypr/gkeep.conf"
        rule.write_text(rule.read_text() + "# mine\n")
        self.uninstall("gkeep")
        self.assertTrue(link.is_symlink())
        self.assertTrue(rule.is_file())
        self.assertEqual(self.read("config"), self.original["config"])


if __name__ == "__main__":
    unittest.main()
