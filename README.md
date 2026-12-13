# omarchy-postits

Three local post-it widgets for the Omarchy Waybar. Click a chip, paste a note, save it. Notes are plain JSON on your disk: no sign-in, no network, no account.

> [!IMPORTANT]
> **Tested on pre-Quattro Omarchy only:** Omarchy 3.8.3, Waybar 0.15.0, Hyprland 0.56.2.
> Omarchy Quattro is not supported yet.[^quattro]

## Install

```sh
git clone https://github.com/VeigaPunk/omarchy-postits.git ~/.local/share/omarchy-postits && ~/.local/share/omarchy-postits/install.sh
```

That installs all three widgets. The installer checks every requirement before it changes anything, backs up each config file it edits, and restarts Waybar at the end. To install only some, name them:

```sh
~/.local/share/omarchy-postits/install.sh gkeep
```

## The widgets

| Widget | Colour | What it does |
|---|---|---|
| **gkeep** | Yellow `#fff475` | Post-it notes on the bar. Nothing else. |
| **eureka** | Ice white `#f4f9ff`, light-bulb icon | Same widget, but every new note is an *idea*: after your next reboot it runs once in [OMP](https://github.com/can1357/oh-my-pi), headless. |
| **eurekabutwwkd** | Klein Blue `#002FA7` | Receives each finished eureka run as a note holding a link to the exported session. Also works as a plain notes widget. |

gkeep stands on its own, and so does eurekabutwwkd. eureka needs eurekabutwwkd to hand its results to, so the installer refuses eureka without it.

## Using a widget

- **Left click** the chip: a post-it opens. **Paste**, then **Save** (or Ctrl+Enter).
- **Right click** the chip, or **All notes** in the window: the list, one line per note as `dd:mm [hh:mm]` plus a short summary.
- Click a row to open that note. **Copy** puts the whole note on the clipboard. **Delete** asks for a second click on **Confirm**.
- The chip shows the note count. Hover for the newest note.
- From a terminal: `gkeep add "text"` saves a note without opening a window. `gkeep --help` lists the rest.

Notes live in `~/.local/share/<widget>/notes.json` (or under `$XDG_DATA_HOME`). They are outside the clone, and uninstalling never touches them.

## How eureka runs an idea

1. You save a new note in eureka. It adds one `@reboot` line to your crontab.
2. After the next reboot, once the desktop session is up, each queued idea runs once as `omp --print /skill:eurekabutwwkd`, with the note as the prompt.
3. When the run ends, eureka exports the session to HTML with `omp --export` and saves its `file://` link as a new note in eurekabutwwkd.
4. Only after that note is on disk does eureka delete the idea. If the export or the save fails, the idea stays.

The crontab line is removed once nothing is queued. Editing an existing note does not queue a run.

> [!WARNING]
> An idea is a real, unattended agent run. It uses your OMP default model, spends from your account, and can run commands on your machine, starting in the clone's `eureka/` directory. Write ideas accordingly.

## Requirements

| For | You need |
|---|---|
| All widgets | Omarchy with Waybar (pre-Quattro), Python 3, `python-gobject`, `gtk4`, `wl-clipboard`. A stock Omarchy has all of these. |
| eureka | The eurekabutwwkd widget, `cronie` enabled (`sudo systemctl enable --now cronie`), [OMP](https://github.com/can1357/oh-my-pi) at `~/.local/bin/omp`, and the [eurekabutwwkd skill](https://github.com/VeigaPunk/eurekabutwwkd) where OMP finds skills. |

If something is missing, the installer says what, changes nothing, and exits. When only eureka's requirements are missing it prints the command that installs the other two.

## What the installer changes

All of it is under your home directory, and each edited file gets a `.bak.<timestamp>` copy next to it first.

| File | Change |
|---|---|
| `~/.config/waybar/config.jsonc` | Adds `custom/gkeep`, `custom/eureka`, `custom/eurekabutwwkd` to `modules-right`, after the tray expander, and one module block each (refresh signals 12, 13, 14). Comments and formatting are kept. |
| `~/.config/waybar/style.css` | Appends one `#custom-<widget>` rule each, and copies `<widget>.svg` beside it. |
| `~/.config/hypr/hyprland.conf` | Adds one `source =` line each for `~/.config/hypr/<widget>.conf`, the floating-window rule. |
| `~/.local/bin/<widget>` | A symlink into the clone. Keep the clone where it is. |

Then it reloads Hyprland and restarts Waybar. Running it again changes nothing. If one of the signal numbers is already used by another module, it stops and names that module.

To update, `git -C ~/.local/share/omarchy-postits pull`. The launchers point into the clone, so there is nothing to reinstall.

## Uninstall

```sh
~/.local/share/omarchy-postits/uninstall.sh
```

Name widgets to remove only those. It takes out exactly what the installer added, plus eureka's `@reboot` crontab line if one is pending. On a config the installer was the last to touch, the three files come back byte for byte. Your notes stay. Delete the clone yourself when you are done.

## If something looks wrong

- **A chip shows `!`:** the widget could not read its notes. Hover the chip for the error.
- **A chip is missing after install:** run `~/.local/bin/gkeep waybar` in a terminal. It should print one line of JSON.
- **An idea did not run:** look in `~/.local/share/eureka/runs/`. There is one log per idea, ending in `OMP exit: <code>`.

## Compatibility and contributing

This has been run on one setup: the versions in the note at the top. Pull requests that widen that are welcome, and I will gladly take them, especially for newer Omarchy releases. Useful things to include: your Omarchy, Waybar and Hyprland versions, and the output of `python3 -m unittest discover -s tests`.

Each widget has its own tests too: `cd gkeep && python3 -m unittest discover -s tests`.

## License

MIT. See [LICENSE](LICENSE).

[^quattro]: Quattro, the next Omarchy, replaces Waybar with its own bar, and these widgets have not been ported or tested there. Each widget directory keeps a `BarWidget.qml` and a `manifest.json` as an untested starting point. Feel free to try a port; a PR that makes it work is welcome.
