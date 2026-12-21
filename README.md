# iumkit

The shared engine of the ium desktop modules. Every module ships with its own copy, so a module runs on its own;
Corium (planned) will run several modules on a single copy.

| Part | What it does |
|---|---|
| `manifest` | Reads and checks a module's `module.json`: the engine versions it supports, its class and its bar pieces |
| `paths`, `store` | Per-user folders, portable mode, crash-safe JSON files |
| `i18n` | Live language switching for QML and Python |
| `palette` | Samples a readable dark theme from an image |
| `theme` | The palette shared by all modules, taken from the wallpaper and stored in one file |
| `registry` | Lets modules find each other on the same computer. Nothing leaves the computer |
| `app` | Single instance, messages from the command line, logging, tray icon |
| `module` | Puts all of this around a module: settings, languages, tray icon, shortcut, one window. Runs alone or inside a host |
| `window`, `outside` | Full-screen or small window that closes on a click outside and frees its graphics memory while hidden |
| `qml/Ium` | Shared controls: icons, buttons, switches, the general settings |
| `hotkey`, `autostart` | Windows shortcuts and start with Windows |

The one rule: a module may import the engine, the engine never imports a module.

## Bar pieces and hosts

A module can put small pieces on a bar, such as Corium's. It lists them in `module.json`:

```json
"entry": "vitalium.main:Vitalium",
"bar": [{ "id": "rings", "qml": "qml/BarRings.qml", "capsule": "right", "order": 20 }]
```

- `entry` is the module's class, for a host that runs the module inside itself. It is also written to the registry.
- `capsule` is `left`, `center` or `right`; `order` goes from 0 to 999, low first. The bar decides the height (`bar.height` in the piece), the piece its width.
- A piece sees what the module's window sees (`theme`, `i18n`, `settings`, `system` and the module's own `context()`),
  and `module`: `module.open("show", x, y, width, height)` runs the command with the piece's place on the screen,
  which the module's `area()` reads from `self.anchor`.

A host passes itself as `host=` to the module's class and needs only a `theme`. The module then makes no tray icon of its own,
uses the host's colours and hides "start with Windows", which the host does for all of them.
It also does not give the process's memory back to Windows after closing its window: the process is shared, and that would slow every module in it.

A host may also have `neighbour(module_id)`, which gives the other module it runs with that id (engine 0.2.2). A module asks with
`self.neighbour("nuntium")`: it is None when the module runs alone, when the other one is not there, or with an older host.
Ask each time you need it, because modules can be switched off and on, and fall back to doing the work yourself.

## Portable mode

A file named `portable.txt` next to the executable keeps all data in a `data` folder beside it.
