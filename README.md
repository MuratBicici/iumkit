# iumkit

The shared engine of the ium desktop modules. Every module ships with its own copy, so a module runs on its own;
Corium runs several modules on a single copy.

| Part | What it does |
|---|---|
| `manifest` | Reads and checks a module's `module.json`: the engine versions it supports, its class and its bar pieces |
| `paths`, `store` | Per-user folders, portable mode, crash-safe JSON files |
| `i18n` | Live language switching for QML and Python |
| `palette` | Samples a readable dark theme from an image |
| `theme`, `family` | The look and the choices shared by all modules: dark or light, the wallpaper's colours or one's own, how updates are handled |
| `registry` | Lets modules find each other on the same computer. Nothing leaves the computer |
| `packs`, `launch`, `updates` | The module's code apart from its program, new versions of it, and the way back when one does not run |
| `release`, `packaging` | Makes the files of a release and the packaged program |
| `app` | Single instance, messages from the command line, logging, tray icon |
| `module` | Puts all of this around a module: settings, languages, tray icon, shortcut, one window. Runs alone or inside a host |
| `window`, `outside` | Full-screen or small window that closes on a click outside and frees its graphics memory while hidden |
| `qml/Ium` | Shared controls: icons, buttons, switches, the settings page |
| `hotkey`, `autostart` | Windows shortcuts and start with Windows |

The one rule: a module may import the engine, the engine never imports a module.

## Bar pieces and hosts

A module can put small pieces on a bar, such as Corium's. It lists them in `module.json`:

```json
"entry": "vitalium.main:Vitalium",
"bar": [{ "id": "rings", "qml": "qml/BarRings.qml", "capsule": "right", "order": 20 }]
```

- `entry` is the module's class, for a host that runs the module inside itself. It is also written to the registry.
- `"early": true` asks a host to start the module before the others; `"after_taskbar": true` to start it once Explorer's taskbar is there.
- `capsule` is `left`, `center` or `right`; `order` goes from 0 to 999, low first. The bar decides the height (`bar.height` in the piece), the piece its width. The user may move pieces, so `order` is only where they begin.
- A piece sees what the module's window sees (`theme`, `i18n`, `settings`, `system` and the module's own `context()`),
  and `module`: `module.open("show", x, y, width, height)` runs the command with the piece's place on the screen,
  which the module's `area()` reads from `self.anchor`.

A host passes itself as `host=` to the module's class and needs only a `theme`. The module then makes no tray icon of its own,
uses the host's colours and hides "start with Windows", which the host does for all of them.
It also does not give the process's memory back to Windows after closing its window: the process is shared, and that would slow every module in it.

A host may also have `neighbour(module_id)`, which gives the other module it runs with that id (engine 0.2.2). A module asks with
`self.neighbour("nuntium")`: it is None when the module runs alone, when the other one is not there, or with an older host.
Ask each time you need it, because modules can be switched off and on, and fall back to doing the work yourself.

## Updates

An installed module is two things: a program (`Kalendium.exe`: Python, Qt, this engine) and the module's own code beside it, its *pack*
(`_internal/pack/kalendium/`). An update is usually just a new pack, some tens of kilobytes. It lands in `packs/<id>/<version>/` in the
family's data folder, and the program starts the newest pack that fits (`launch`, `packs`). A new version is on trial until it has run
for ten seconds. If it does not start, or stops twice before that, it is given up and the version before it runs again.

- **Where they come from**: `update` in `module.json` names a GitHub repository. Its latest release holds `update.json` and the files it
  lists with their size and SHA-256 (`release` makes them: `python -m iumkit.release . --out dist`). Nothing about the user is sent; it is a plain
  download. A file whose size or checksum differs is thrown away.
- **When**: once a day, looked up by whichever ium program runs. The family's setting `updates` is `auto` (the default), `ask` or `off`.
- **Who does it**: a module on its own updates itself and starts again quietly while its window is closed. Inside a host the host does it
  (`update_subjects()` and `renew()` in `module`): Corium updates itself and the modules it runs.
- **A new program** is needed when the pack wants a newer engine or an import the program does not have (`needs` in `module.json`). Then the
  release's installer is offered. It is never run without a click.
- **From source** nothing is looked up by itself and nothing is replaced.

Trying it out: `IUM_UPDATES=http://127.0.0.1:8000` takes a server on this computer in GitHub's place
(`<server>/<owner>/<repository>/releases/latest/download/update.json`). Other addresses are ignored.

### From single modules to Corium

Whoever has one module and installs another is asked once, by a small card after a window has closed, whether Corium should run them together (`offer`).
Never again after that, whatever the answer; a line in the settings stays. A yes fetches Corium's installer, runs it and starts Corium with `--beside`.
A module that Corium added, or whose own program it removed, *belongs to* Corium: its entry in the registry names Corium's program and `"host": "corium"`,
and `packs/<id>/host.txt` tells the module's own uninstaller to leave the pack and the entry alone.

### Packaging

Parts of Qt no ium window loads are left out (`UNUSED` in `packaging`): the ready-made control styles, drawing without a graphics card for OpenGL, Qt's own OpenSSL.
A module that wants one of them has to take it off that list, and a new program is needed then.

`packaging/<id>.spec` calls `iumkit.packaging.build("<id>", SPECPATH)` and `packaging/run.py` calls `iumkit.launch.main("<id>")`. The whole standard
library goes in, since a later pack may import more than today's. Helper scripts that need a process of their own are started with
`launch.helper_command(path)`. The installer runs the program once with `--register`, so a host sees the module without its ever having been started;
a running Corium takes it in at once.

## The look

One set of choices for the whole family, in `family.json`: dark, light or like Windows; the wallpaper's colours or one's own.
`theme.colors` is what to draw with, `theme.light` says which kind it is, and `theme.dark` always holds the dark colours, for what lies over pictures.
Every combination keeps text readable (`tests/test_look.py` measures the contrast).

## Settings pages

A module's settings are a `SettingsPage` with the module's own groups in it; what every module has comes after them by itself:

```qml
SettingsPage {
    settingsCorner: 16                       // as round as the module's own window
    onBack: root.panel = ""
    SettingsGroup {
        title: root.t.timer
        SettingSwitch { key: "sound"; text: root.t.sound }
        SettingChoice { key: "snooze"; text: root.t.snooze; options: [5, 10].map(n => ({ id: n, name: n + "" })) }
    }
}
```

`key` is the key in the module's `defaults`. Alone, a module also shows the look, the updates and "start with Windows". Inside a host that has
`manifest` and `show_settings()`, those are the host's, and the page leads there.

## Pictures and long lists

`Crisp` is an `Image` for icons: give it `size`, and it is drawn on whole screen pixels at every scaling, keeps the old picture until the next one is
loaded, and says with `painted` whether there is one to see. `Icon` is a `Crisp` with the family's shapes. `Edges { flick: list }` fades the end of a
list that goes on.

## Portable mode

A file named `portable.txt` next to the executable keeps all data in a `data` folder beside it.
