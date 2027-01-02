"""Tritron Launcher settings for the Settings app (page Gaming > Tritron Launcher).

tritron-launcher --settings-get                 print the settings as JSON
tritron-launcher --settings-set KEY=VALUE ...   save, then print the JSON
tritron-launcher --clear-logs                   delete the game logs, then print the JSON

A bad key or value prints one line on stderr and exits 2; nothing is saved then.
An open Tritron Launcher window watches its config file and follows the change.
"""

import gettext
import json
import os
import shutil
import sys

# No window here: keep GTK off the display, so stderr holds only our own error line.
for _var in ("DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(_var, None)

from tritron_launcher.config_manager import ConfigManager
from tritron_launcher.core import get_gpus, load_json_file, save_json_file
from tritron_launcher.language_config import (LANG_NAMES, LOCALE_DIR, MIN_TRANSLATION_PERCENT,
                                          get_translation_completions)
from tritron_launcher.path_manager import (ENVAR_DIR, IS_FLATPAK, LAUNCHER_MODULE_ARGS, LAUNCHER_PATH,
                                       LOGS_DIR, PathManager)

VERSION = "2.0.0"

# English labels; the Settings app marks the default choice itself
gettext.NullTranslations().install()

BOOL_KEYS = (
    "mangohud", "gamemode", "discord-rpc-enabled", "no-sleep-enabled", "cloud-saves", "sdl-enabled",
    "wayland", "wow64", "splash-window-enabled", "automatic-updates", "auto-close-on-launch",
    "gamepad-navigation", "autostart-enabled", "system-tray", "minimized-startup-enabled", "mono-icon",
    "auto-create-shortcuts", "whats-new-enabled", "steamgriddb-enabled",
)
CHOICE_KEYS = ("default-runner", "default-runtime", "gpu", "language", "startup-window-size")
TEXT_KEYS = ("default-prefix", "steamgriddb-api-key")
DEFAULTS = {"default-runner": "Choutes Proton", "default-runtime": "umu-steamrt4", "gpu": ""}


class BadValue(Exception):
    pass


class _Choices:
    """Stands in for a combobox, so the launcher's own list builders fill a list."""

    def __init__(self):
        self.items = []

    def append(self, item_id, label, *_rest):
        label = label.replace(" (Default)", "")
        if all(i["id"] != item_id for i in self.items):
            self.items.append({"id": item_id, "label": label})

    def set_active(self, *_a):
        pass

    def configure_ellipsize(self, *_a):
        pass


def runner_choices():
    from tritron_launcher.utils import populate_combobox_with_runners
    box = _Choices()
    populate_combobox_with_runners(box)
    return box.items


def runtime_choices():
    from tritron_launcher.utils import populate_combobox_with_runtimes
    box = _Choices()
    populate_combobox_with_runtimes(box)
    return box.items


def language_choices():
    langs = [{"id": "en_US", "label": "English"}]
    if os.path.isdir(LOCALE_DIR):
        for code, done in get_translation_completions(LOCALE_DIR, "tritron-launcher").items():
            if code != "en_US" and done >= MIN_TRANSLATION_PERCENT:
                langs.append({"id": code, "label": LANG_NAMES.get(code, code)})
    return [{"id": "", "label": "System language"}] + sorted(langs, key=lambda i: i["label"])


def choices():
    return {
        "default-runner": runner_choices(),
        "default-runtime": runtime_choices(),
        "gpu": [{"id": "", "label": "Default"}] + [{"id": g["slot"], "label": g["name"]} for g in get_gpus()],
        "language": language_choices(),
        "startup-window-size": [{"id": "None", "label": "Default size"}, {"id": "Remember", "label": "Remember size"},
                                {"id": "Maximized", "label": "Maximized"}, {"id": "Fullscreen", "label": "Fullscreen"}],
    }


def language_value(language, langs):
    """The language list entry the saved language means ("" is the system language)."""
    ids = [i["id"] for i in langs]
    if not language or language in ids:
        return language
    primary = (language or "").split("_")[0].split("-")[0].lower()
    return next((i for i in ids if i.lower() == primary), "en_US")


def logs_size():
    total = 0
    for dirpath, _dirs, files in os.walk(LOGS_DIR):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def environment():
    return [line.strip() for line in load_json_file(ENVAR_DIR, default=[]) if isinstance(line, str) and line.strip()]


def state(cfg=None, lists=None):
    cfg = cfg or ConfigManager()
    lists = lists or choices()
    conf = cfg.config
    values = {key: conf.get(key, "False") == "True" for key in BOOL_KEYS}
    for key in TEXT_KEYS:
        values[key] = str(conf.get(key, "")).strip('"')
    for key in CHOICE_KEYS:
        values[key] = str(conf.get(key, DEFAULTS.get(key, ""))).strip('"')
    values["language"] = language_value(values["language"], lists["language"])
    return {
        "version": VERSION,
        "values": values,
        "choices": lists,
        "defaults": dict(DEFAULTS),
        "environment": environment(),
        "logs_size": logs_size(),
        "available": {"mangohud": bool(shutil.which("mangohud")), "gamemode": bool(shutil.which("gamemoderun"))},
    }


def parse_bool(key, text):
    low = text.strip().lower()
    if low in ("true", "1", "yes", "on"):
        return "True"
    if low in ("false", "0", "no", "off"):
        return "False"
    raise BadValue(f"{key}: expected true or false, got {text!r}")


def parse(pairs, lists):
    """KEY=VALUE pairs -> (config changes, new environment or None). Raises BadValue."""
    changes, env = {}, None
    for pair in pairs:
        key, sep, value = pair.partition("=")
        key = key.strip()
        if not sep:
            raise BadValue(f"{pair!r}: expected KEY=VALUE")
        if key in BOOL_KEYS:
            changes[key] = parse_bool(key, value)
        elif key in CHOICE_KEYS:
            ids = [i["id"] for i in lists[key]]
            if value not in ids:
                raise BadValue(f"{key}: {value!r} is not one of the choices")
            changes[key] = value
        elif key == "default-prefix":
            path = os.path.expanduser(value.strip())
            if not path:
                raise BadValue("default-prefix: cannot be empty")
            changes[key] = path
        elif key == "steamgriddb-api-key":
            changes[key] = value.strip()
        elif key == "environment":
            try:
                lines = json.loads(value)
            except json.JSONDecodeError:
                raise BadValue("environment: expected a JSON list of NAME=value lines")
            if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
                raise BadValue("environment: expected a JSON list of NAME=value lines")
            env = [line.strip() for line in lines if line.strip()]
            for line in env:
                name, eq, _v = line.partition("=")
                if not eq or not name.strip() or any(c.isspace() for c in name.strip()):
                    raise BadValue(f"environment: {line!r} is not NAME=value")
        else:
            raise BadValue(f"{key}: unknown setting")
    return changes, env


def write_autostart(enabled, hidden):
    """The sign-in start entry, as the old Settings window wrote it."""
    path = PathManager.user_home('.config/autostart/tritron-launcher.desktop')
    if not enabled:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if IS_FLATPAK:
        exec_cmd, icon = "flatpak run com.choutes.TritronLauncher", "com.choutes.TritronLauncher"
    else:
        exec_cmd, icon = f"{LAUNCHER_PATH} {LAUNCHER_MODULE_ARGS}".strip(), "tritron-launcher"
    with open(path, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Tritron Launcher\n"
                f"Exec={exec_cmd}{' --hide' if hidden else ''}\nIcon={icon}\n"
                "Categories=Game;\nStartupWMClass=tritron-launcher\n")


def settings_set(pairs):
    cfg = ConfigManager()
    lists = choices()
    changes, env = parse(pairs, lists)
    for key, value in changes.items():
        cfg.config[key] = value
    cfg.save_config()
    if env is not None:
        save_json_file(env, ENVAR_DIR)
    if {"autostart-enabled", "minimized-startup-enabled", "system-tray"} & changes.keys():
        tray = cfg.config.get("system-tray") == "True"
        write_autostart(cfg.config.get("autostart-enabled") == "True",
                        tray and cfg.config.get("minimized-startup-enabled") == "True")
    return state(cfg, lists)


def clear_logs():
    shutil.rmtree(LOGS_DIR, ignore_errors=True)
    return state()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if not argv or argv[0] == "--settings-get":
            result = state()
        elif argv[0] == "--settings-set":
            if len(argv) < 2:
                raise BadValue("--settings-set needs KEY=VALUE")
            result = settings_set(argv[1:])
        elif argv[0] == "--clear-logs":
            result = clear_logs()
        else:
            raise BadValue(f"unknown option {argv[0]}")
    except BadValue as e:
        print(str(e), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
