

import os
import re
import requests
import gi
import tarfile
import shutil
import threading
import time
import warnings

from tritron_launcher.proton_downloader import (
    CONFIGS, StreamProgress, select_asset, get_tar_mode, ensure_latest,
    ReleaseApiError, raise_for_api_status,
)

warnings.filterwarnings('ignore', category=DeprecationWarning)

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk, GLib, Gio, Pango
from tritron_launcher.language_config import *
from tritron_launcher.core import github_api_headers, load_json_file
from tritron_launcher.config_manager import ConfigManager
from tritron_launcher.path_manager import COMPATIBILITY_DIR, COMPATIBILITY_DIRS, GAMES_JSON
from tritron_launcher.utils import widget_children, run_in_background, idle_add_while_open, IdComboBox, set_button_progress, clear_button_progress

GLib.set_prgname("com.choutes.TritronLauncher")

_ = setup_gettext('tritron-launcher')

RELEASES_PER_PAGE = 100

VARIANTS = {
    "cachyos": {
        "tab_label": "Proton-CachyOS",
        "api_url": "https://api.github.com/repos/CachyOS/proton-cachyos/releases",
        "tag_prefix": "cachyos-",
        "archive_ext": ("x86_64.tar.xz",),
        "installed_prefixes": ("proton-cachyos",),
        "tag_to_display": lambda tag: f"Proton-CachyOS-{tag.removeprefix('cachyos-')}",
    },
    "ge": {
        "tab_label": "GE-Proton",
        "api_url": "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases",
        "tag_prefix": "GE-Proton",
        "archive_ext": (".tar.gz", ".tar.xz"),
        "installed_prefixes": ("ge-proton",),
        "min_version": (9, 1),
        "tag_to_display": lambda tag: tag,
    },
    "dw": {
        "tab_label": "DW-Proton",
        "api_url": "https://dawn.wine/api/v1/repos/dawn-winery/dwproton/releases",
        "tag_prefix": "dwproton-",
        "archive_ext": ("x86_64.tar.xz",),
        "installed_prefixes": ("dwproton", "dw-proton-"),
        "tag_to_display": lambda tag: f"DW-Proton-{tag.removeprefix('dwproton-')}",
    },
    "wineland": {
        "tab_label": "Proton-Wineland",
        "api_url": "https://api.github.com/repos/nanomatters/proton-cachyos/releases",
        "tag_prefix": "",
        "archive_ext": ("x86_64.tar.xz",),
        "installed_prefixes": ("proton-wineland",),
        "tag_to_display": lambda tag: f"Proton-Wineland-{tag.removeprefix('cachyos-wineland-').removeprefix('wineland-')}",
    },
    "em": {
        "tab_label": "Proton-EM",
        "api_url": "https://api.github.com/repos/Etaash-mathamsetty/Proton/releases",
        "tag_prefix": "EM-",
        "archive_ext": (".tar.xz",),
        "installed_prefixes": ("proton-em",),
        "tag_to_display": lambda tag: f"proton-{tag}",
    },
    "sarek": {
        "tab_label": "Proton-Sarek",
        "api_url": "https://api.github.com/repos/pythonlover02/Proton-Sarek/releases",
        "tag_prefix": "Proton-Sarek",
        "archive_ext": (".tar.gz",),
        "installed_prefixes": ("proton-sarek",),
        "tag_to_display": lambda tag: tag,
    },
    "luxtorpeda": {
        "tab_label": "Luxtorpeda",
        "api_url": "https://api.github.com/repos/luxtorpeda-dev/luxtorpeda/releases",
        "tag_prefix": "v",
        "archive_ext": (".tar.xz",),
        "installed_prefixes": ("luxtorpeda",),
        # One folder for every version, so only the newest release is offered.
        "install_dir": "luxtorpeda",
        "latest_only": True,
        "tag_to_display": lambda tag: f"Luxtorpeda {tag}",
    },
}

# Folders in the compatibility tools directory that are not Proton builds.
NOT_PROTON = ("LegacyRuntime", "UMU-Latest")


def folder_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def human_size(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("B", "KB") else f"{size:.1f} {unit}"
        size /= 1024


def is_compat_tool(path):
    return (path / "compatibilitytool.vdf").is_file() or (path / "proton").is_file()


class _DownloadCancelled(Exception):
    pass


class ProtonDownloader(Gtk.Box):
    def __init__(self, on_close):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.on_close = on_close

        self.closed_event = threading.Event()
        self.fetched_variants = set()
        self.fetching_variants = set()


        self.view_stack = Gtk.Stack()
        self.view_stack.set_halign(Gtk.Align.FILL)
        self.view_stack.set_valign(Gtk.Align.FILL)
        self.view_stack.set_vhomogeneous(False)
        self.view_stack.set_vexpand(True)
        self.view_stack.set_hexpand(True)

        self.tab_switcher = IdComboBox()
        self.tab_switcher.set_hexpand(True)
        self.tab_switcher.set_margin_start(10)
        self.tab_switcher.set_margin_end(10)
        self.tab_switcher.connect("changed", self.on_tab_switcher_changed)

        content_scroll = Gtk.ScrolledWindow()
        content_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content_scroll.set_size_request(420, 500)
        content_scroll.set_vexpand(True)
        content_scroll.set_child(self.view_stack)

        box_tabs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_tabs.set_margin_top(10)
        box_tabs.set_margin_start(10)
        box_tabs.set_margin_end(10)
        box_tabs.set_margin_bottom(10)
        box_tabs.append(self.tab_switcher)
        box_tabs.append(content_scroll)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_hexpand(True)
        self.search_entry.set_placeholder_text(_("Search every Proton build"))
        self.search_entry.connect("search-changed", self.on_search_changed)

        install_file_button = Gtk.Button(label=_("Install from file"))
        install_file_button.set_tooltip_text(_("Install a Proton build from a .tar.gz, .tar.xz or .tar.zst file"))
        install_file_button.connect("clicked", self.on_install_file_clicked)

        box_search = Gtk.Box(spacing=10)
        box_search.set_margin_start(10)
        box_search.set_margin_end(10)
        box_search.append(self.search_entry)
        box_search.append(install_file_button)
        box_tabs.prepend(box_search)

        self.append(box_tabs)

        self.releases = {}
        self.grids = {}
        self.status_rows = {}

        self.installed_grid = Gtk.Grid(row_spacing=5, column_spacing=12, hexpand=True)
        self.installed_status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.installed_status.add_css_class("dim-label")
        installed_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        installed_page.set_valign(Gtk.Align.START)
        installed_page.set_margin_start(10)
        installed_page.set_margin_end(10)
        installed_page.set_margin_bottom(10)
        installed_page.append(self.installed_grid)
        installed_page.append(self.installed_status)
        self.view_stack.add_titled(installed_page, "installed", _("Installed"))
        self.tab_switcher.append("installed", _("Installed"))

        self.search_grid = Gtk.Grid(row_spacing=5, column_spacing=20, hexpand=True)
        self.search_status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.search_status.add_css_class("dim-label")
        search_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        search_page.set_valign(Gtk.Align.START)
        search_page.set_margin_start(10)
        search_page.set_margin_end(10)
        search_page.set_margin_bottom(10)
        search_page.append(self.search_grid)
        search_page.append(self.search_status)
        self.view_stack.add_named(search_page, "search")

        for key, variant in VARIANTS.items():
            grid = Gtk.Grid()
            grid.set_hexpand(True)
            grid.set_row_spacing(5)
            grid.set_column_spacing(20)

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.set_valign(Gtk.Align.START)
            page.set_margin_start(10)
            page.set_margin_end(10)
            page.set_margin_bottom(10)
            page.append(grid)
            page.append(self.build_status_row(key))

            self.view_stack.add_titled(page, key, variant["tab_label"])

            self.tab_switcher.append(key, variant["tab_label"])

            self.grids[key] = grid

        for key in self.grids:
            if key in CONFIGS:
                self.add_latest_row(key)
            for path in self.find_installed(key):
                self.add_installed_row(self.grids[key], path)

        self.refresh_installed()
        self.tab_switcher.set_active(0)

    def cancel(self):
        self.closed_event.set()
        self.on_close(self)

    def on_tab_switcher_changed(self, combo):
        key = combo.get_active_id()
        if self.search_entry.get_text().strip():
            self.search_entry.set_text("")
        self.view_stack.set_visible_child_name(key)
        if key == "installed":
            self.refresh_installed()
        else:
            self.ensure_releases_fetched(key)

    # Installed: every compatibility tool on this PC, with its size and the games using it.

    def refresh_installed(self):
        grid = self.installed_grid
        while grid.get_first_child():
            grid.remove(grid.get_first_child())

        games = load_json_file(GAMES_JSON, [])
        default_runner = ConfigManager().config.get("default-runner", "Choutes Proton").strip('"')

        seen = {}
        for compat_dir in COMPATIBILITY_DIRS:
            if not compat_dir.is_dir():
                continue
            for folder in compat_dir.iterdir():
                if folder.is_dir() and folder.name not in NOT_PROTON and folder.name not in seen:
                    seen[folder.name] = folder

        def natural_key(name):
            return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]

        names = sorted(seen, key=natural_key, reverse=True)
        self.installed_status.set_label("" if names else _("No Proton build is installed yet. Pick one from the list above."))
        self.installed_status.set_visible(not names)

        for row, name in enumerate(names):
            folder = seen[name]
            used = sum(1 for g in games if isinstance(g, dict) and g.get("runner", "").strip('"') == name)

            title = Gtk.Label(label=name, xalign=0, hexpand=True)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            info = Gtk.Label(xalign=0)
            info.add_css_class("dim-label")
            info.add_css_class("caption")
            parts = []
            if name == default_runner:
                parts.append(_("Default"))
            if used:
                parts.append(_("Used by 1 game") if used == 1 else _("Used by %d games") % used)
            info.set_label(" · ".join(parts + ["…"]))
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text.append(title)
            text.append(info)
            grid.attach(text, 0, row, 1, 1)

            default_button = Gtk.Button(label=_("Use as default"))
            default_button.set_sensitive(name != default_runner)
            default_button.connect("clicked", self.on_use_default_clicked, name)
            grid.attach(default_button, 1, row, 1, 1)

            remove_button = Gtk.Button()
            self.set_button_label(remove_button, _("Remove"))
            remove_button.set_size_request(120, -1)
            writable = os.access(folder.parent, os.W_OK)
            remove_button.set_sensitive(writable and name != default_runner)
            if not writable:
                remove_button.set_tooltip_text(_("Installed with ChoutesOS"))
            elif used:
                remove_button.set_tooltip_text(_("Games using it switch to the default Proton"))
            remove_button.connect("clicked", self.on_installed_tool_remove_clicked, folder)
            grid.attach(remove_button, 2, row, 1, 1)

            run_in_background(self.measure_size, folder, info, parts)

    def measure_size(self, folder, label, parts):
        size = human_size(folder_size(folder))
        idle_add_while_open(self.closed_event, label.set_label, " · ".join(parts + [size]))

    def on_use_default_clicked(self, _button, name):
        cfg = ConfigManager()
        cfg.config["default-runner"] = name
        cfg.save_config()
        self.refresh_installed()

    def on_installed_tool_remove_clicked(self, _button, folder):
        try:
            shutil.rmtree(folder)
        except OSError as e:
            print(f"Error removing {folder}: {e}")
        self.refresh_installed()

    # Install from file

    def on_install_file_clicked(self, button):
        tar_filter = Gtk.FileFilter()
        tar_filter.set_name(_("Proton archives"))
        for pattern in ("*.tar.gz", "*.tar.xz", "*.tar.zst", "*.tgz", "*.txz"):
            tar_filter.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(tar_filter)

        dialog = Gtk.FileDialog(title=_("Install from file"), modal=True)
        dialog.set_filters(filters)
        dialog.set_default_filter(tar_filter)
        dialog.open(self.get_root(), None, self.on_install_file_chosen, button)

    def on_install_file_chosen(self, dialog, result, button):
        try:
            path = dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        button.set_sensitive(False)
        self.installed_status.set_visible(False)

        def worker():
            try:
                name = install_archive(path)
                message = _("%s is installed.") % name
            except Exception as e:
                message = _("Could not install this file: %s") % e
            idle_add_while_open(self.closed_event, done, message)

        def done(message):
            button.set_sensitive(True)
            self.tab_switcher.set_active(0)
            self.refresh_installed()
            self.installed_status.set_label(message)
            self.installed_status.set_visible(True)

        run_in_background(worker)

    # Search across every source

    def on_search_changed(self, entry):
        query = entry.get_text().strip().lower()
        if not query:
            self.view_stack.set_visible_child_name(self.tab_switcher.get_active_id())
            return
        self.view_stack.set_visible_child_name("search")
        for key in VARIANTS:
            self.ensure_releases_fetched(key)
        self.refresh_search()

    def refresh_search(self):
        query = self.search_entry.get_text().strip().lower()
        if not query:
            return
        grid = self.search_grid
        while grid.get_first_child():
            grid.remove(grid.get_first_child())

        words = query.split()
        found = 0
        for key, variant in VARIANTS.items():
            for release in self.releases.get(key, []):
                name = variant["tag_to_display"](release["tag_name"])
                haystack = f"{name} {variant['tab_label']}".lower()
                if all(word in haystack for word in words):
                    installed = self.get_installed_path(release["tag_name"], variant).exists()
                    self.add_release_to_grid(release, grid, variant, installed, source=variant["tab_label"])
                    found += 1
                    if found >= 200:
                        break

        loading = bool(self.fetching_variants)
        if found:
            self.search_status.set_label(_("Still loading some sources…") if loading else "")
        else:
            self.search_status.set_label(_("Searching…") if loading else _("No Proton build matches your search."))
        self.search_status.set_visible(bool(self.search_status.get_label()))

    def build_status_row(self, key):
        spinner = Gtk.Spinner()
        spinner.set_size_request(32, 32)

        label = Gtk.Label()
        label.set_wrap(True)
        label.set_justify(Gtk.Justification.CENTER)

        retry_button = Gtk.Button(label=_("Retry"))
        retry_button.set_halign(Gtk.Align.CENTER)
        retry_button.connect("clicked", lambda _button: self.fetch_releases(key))

        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        row.set_halign(Gtk.Align.CENTER)
        row.set_margin_top(20)
        row.append(spinner)
        row.append(label)
        row.append(retry_button)
        row.set_visible(False)

        row.spinner = spinner
        row.label = label
        row.retry_button = retry_button
        row.source = None
        self.status_rows[key] = row
        return row

    def show_status(self, key, text, source, loading=False, retry=False, tooltip=None):
        row = self.status_rows[key]
        row.source = source
        row.label.set_label(text)
        row.label.set_tooltip_text(tooltip)
        row.label.set_visible(bool(text))
        row.spinner.set_visible(loading)
        row.spinner.set_spinning(loading)
        row.retry_button.set_visible(retry)
        row.set_visible(True)

    def hide_status(self, key, source):
        row = self.status_rows[key]
        if row.source == source:
            row.spinner.set_spinning(False)
            row.set_visible(False)
            row.source = None

    def show_error(self, key, error, failure, source, retry=False):
        tooltip = None
        if isinstance(error, ReleaseApiError) and error.rate_limited:
            if error.reset_time:
                reset = time.strftime("%H:%M", time.localtime(error.reset_time))
                text = _("GitHub rate limit reached until %s") % reset
            else:
                text = _("GitHub rate limit reached")
            if not os.environ.get("GITHUB_TOKEN", "").strip():
                tooltip = _("Set the GITHUB_TOKEN environment variable to raise the limit")
        elif isinstance(error, (requests.ConnectionError, requests.Timeout)):
            text = _("Could not reach the server")
        else:
            text = failure
            tooltip = str(error)
        self.show_status(key, text, source, retry=retry, tooltip=tooltip)

    def ensure_releases_fetched(self, key):
        if key is None or key in self.fetched_variants or key in self.fetching_variants:
            return
        self.fetch_releases(key)

    def fetch_releases(self, key):
        self.fetching_variants.add(key)
        self.show_status(key, "", "list", loading=True)
        run_in_background(self.fetch_releases_worker, key, self.closed_event)

    def fetch_releases_worker(self, key, closed_event):
        try:
            releases = self.fetch_releases_from_url(VARIANTS[key], closed_event)
        except (ReleaseApiError, requests.RequestException) as e:
            idle_add_while_open(closed_event, self.on_releases_failed, key, e)
        else:
            idle_add_while_open(closed_event, self.on_releases_fetched, key, releases)

    def on_releases_failed(self, key, error):
        self.fetching_variants.discard(key)
        self.refresh_search()
        self.show_error(key, error, _("Could not load releases"), "list", retry=True)

    def on_releases_fetched(self, key, releases):
        self.fetching_variants.discard(key)
        self.fetched_variants.add(key)

        grid = self.grids[key]
        variant = VARIANTS[key]
        if variant.get("latest_only"):
            releases = releases[:1]
        self.releases[key] = releases

        # Drop the rows shown while loading, keeping the Latest row.
        keep_rows = 1 if key in CONFIGS else 0
        while len(widget_children(grid)) > keep_rows * 2:
            grid.remove_row(keep_rows)

        paths = [self.get_installed_path(release["tag_name"], variant) for release in releases]
        installed_paths = {path for path in paths if path.exists()}
        installed = [release for release, path in zip(releases, paths) if path in installed_paths]
        available = [release for release, path in zip(releases, paths) if path not in installed_paths]

        for release in installed:
            self.add_release_to_grid(release, grid, variant, True)
        for path in self.find_installed(key):
            if path not in installed_paths:
                self.add_installed_row(grid, path)
        for release in available:
            self.add_release_to_grid(release, grid, variant, False)

        self.hide_status(key, "list")
        self.refresh_search()

    def fetch_releases_from_url(self, variant, closed_event):
        releases = []
        seen_tags = set()
        url = variant["api_url"]
        params = {"per_page": RELEASES_PER_PAGE}
        prefix = variant["tag_prefix"]

        while url and not closed_event.is_set():
            response = requests.get(url, params=params, headers=github_api_headers(url), timeout=30)
            raise_for_api_status(response.status_code, response.headers)

            for release in response.json():
                tag_name = release["tag_name"]
                if tag_name in seen_tags:
                    continue
                seen_tags.add(tag_name)

                if not tag_name.startswith(prefix):
                    continue

                if "min_version" in variant:
                    try:
                        version_str = tag_name.replace(prefix, "")
                        major, minor = map(int, version_str.split("-"))
                        if (major, minor) < variant["min_version"]:
                            continue
                    except Exception:
                        continue

                assets = release.get("assets", [])
                has_valid_asset = any(asset["name"].endswith(variant["archive_ext"]) for asset in assets)
                if not has_valid_asset:
                    continue

                releases.append(release)

            # Servers may return fewer releases per page than requested
            # (dawn.wine caps pages at 30), so follow the Link header.
            url = response.links.get("next", {}).get("url")
            params = None

        return releases

    def find_installed(self, key):
        prefixes = VARIANTS[key]["installed_prefixes"]
        latest_dirs = {cfg["dir"] for cfg in CONFIGS.values()}

        found = []
        for compat_dir in COMPATIBILITY_DIRS:
            if not compat_dir.is_dir():
                continue
            for folder in compat_dir.iterdir():
                if (folder.is_dir() and folder.name not in latest_dirs
                        and folder.name.lower().startswith(prefixes)):
                    found.append(folder)

        def natural_key(path):
            return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path.name)]

        return sorted(found, key=natural_key, reverse=True)

    def add_installed_row(self, grid, path):
        row_index = len(widget_children(grid)) // 2

        label = Gtk.Label(label=path.name, xalign=0)
        label.set_halign(Gtk.Align.START)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        grid.attach(label, 0, row_index, 1, 1)

        button = Gtk.Button()
        self.set_button_label(button, _("Remove"))
        button.connect("clicked", self.on_installed_remove_clicked, grid, path)
        button.set_size_request(120, -1)
        grid.attach(button, 1, row_index, 1, 1)

    def on_installed_remove_clicked(self, button, grid, path):
        try:
            shutil.rmtree(path)
        except OSError as e:
            print(f"Error removing {path}: {e}")
            return
        _column, row, _width, _height = grid.query_child(button)
        grid.remove_row(row)

    def add_release_to_grid(self, release, grid, variant, is_installed, source=None):
        tag_name = release["tag_name"]
        display_tag_name = variant["tag_to_display"](tag_name)

        row_index = len(widget_children(grid)) // 2

        label = Gtk.Label(label=display_tag_name, xalign=0)
        label.set_halign(Gtk.Align.START)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        details = [source] if source else []
        published = release.get("published_at") or ""
        if published:
            details.append(published[:10])
        asset = select_asset(release.get("assets", []), variant["archive_ext"])
        if asset and asset.get("size"):
            details.append(human_size(asset["size"]))
        if details:
            info = Gtk.Label(label=" · ".join(details), xalign=0)
            info.add_css_class("dim-label")
            info.add_css_class("caption")
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text.append(label)
            text.append(info)
            grid.attach(text, 0, row_index, 1, 1)
        else:
            grid.attach(label, 0, row_index, 1, 1)

        button = Gtk.Button()
        self.set_button_label(button, _("Remove") if is_installed else _("Download"))
        button.connect("clicked", self.on_button_clicked, release, variant)
        button.set_size_request(120, -1)
        button.download_cancel_event = None
        grid.attach(button, 1, row_index, 1, 1)

    def add_latest_row(self, kind):
        cfg = CONFIGS[kind]
        grid = self.grids[kind]
        proton_dir = COMPATIBILITY_DIR / cfg["dir"]

        label = Gtk.Label(label=f"{cfg['label']} Latest", xalign=0)
        label.set_halign(Gtk.Align.START)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        grid.attach(label, 0, 0, 1, 1)

        button = Gtk.Button()
        self.set_button_label(button, _("Remove") if proton_dir.exists() else _("Download"))
        button.connect("clicked", self.on_latest_clicked, kind)
        button.set_size_request(120, -1)
        button.download_cancel_event = None
        grid.attach(button, 1, 0, 1, 1)

    def on_latest_clicked(self, button, kind):
        if button.download_cancel_event is not None:
            button.download_cancel_event.set()
            return

        proton_dir = COMPATIBILITY_DIR / CONFIGS[kind]["dir"]
        if proton_dir.exists():
            shutil.rmtree(proton_dir, ignore_errors=True)
            self.set_button_label(button, _("Download"))
            return

        closed_event = self.closed_event
        cancel_event = threading.Event()
        button.download_cancel_event = cancel_event

        self.hide_status(kind, "latest")
        self.set_button_label(button, _("Cancel"))
        set_button_progress(button, 0)

        def finish(new_label):
            clear_button_progress(button)
            button.download_cancel_event = None
            self.set_button_label(button, new_label)

        def worker():
            last_pct = [-1]

            def _progress(frac):
                if cancel_event.is_set() or closed_event.is_set():
                    raise _DownloadCancelled()
                pct = int(frac * 100)
                if pct != last_pct[0]:
                    last_pct[0] = pct
                    idle_add_while_open(closed_event, set_button_progress, button, frac)

            try:
                ensure_latest(kind, _progress)
            except _DownloadCancelled:
                pass
            except Exception as e:
                idle_add_while_open(closed_event, self.show_error, kind, e, _("Download failed"), "latest")
            idle_add_while_open(closed_event, finish, _("Remove") if proton_dir.exists() else _("Download"))

        run_in_background(worker)

    def get_installed_path(self, tag_name, variant):
        display_name = variant["tag_to_display"](tag_name)
        if "install_dir" in variant:
            return COMPATIBILITY_DIR / variant["install_dir"]

        for compat_dir in COMPATIBILITY_DIRS:
            for name in (tag_name, display_name):
                p = compat_dir / name
                if p.exists():
                    return p

        pattern = re.compile(f"(?:{re.escape(tag_name)}|{re.escape(display_name)})(?!\\d)", re.IGNORECASE)
        for compat_dir in COMPATIBILITY_DIRS:
            if not compat_dir.exists():
                continue
            for folder in compat_dir.iterdir():
                if not folder.is_dir():
                    continue
                if pattern.search(folder.name):
                    return folder

        return COMPATIBILITY_DIR / display_name

    def set_button_label(self, button, label):
        button.set_label(label)
        if label == _("Remove"):
            button.add_css_class("destructive-action")
        else:
            button.remove_css_class("destructive-action")

    def on_button_clicked(self, widget, release, variant):
        if widget.download_cancel_event is not None:
            widget.download_cancel_event.set()
            return

        tag_name = release["tag_name"]
        version_path = self.get_installed_path(tag_name, variant)

        if version_path.exists():
            self.on_remove_clicked(widget, release, variant)
        else:
            self.on_download_clicked(widget, release, variant)

    def on_download_clicked(self, widget, release, variant):
        selected_asset = select_asset(release["assets"], variant["archive_ext"])

        if selected_asset:
            self.download_and_extract(
                selected_asset["browser_download_url"],
                selected_asset["name"],
                release["tag_name"],
                widget,
                variant,
            )
        else:
            print(release['tag_name'])

    def download_and_extract(self, url, filename, tag_name, button, variant):
        closed_event = self.closed_event
        cancel_event = threading.Event()
        button.download_cancel_event = cancel_event

        self.set_button_label(button, _("Cancel"))
        set_button_progress(button, 0)

        def finish(new_label):
            clear_button_progress(button)
            button.download_cancel_event = None
            self.set_button_label(button, new_label)

        def worker():
            try:
                COMPATIBILITY_DIR.mkdir(parents=True, exist_ok=True)

                response = requests.get(url, stream=True, timeout=30)
                response.raise_for_status()
                total_size = int(response.headers.get("content-length", 0))

                last_pct = [-1]

                def _progress(frac):
                    if cancel_event.is_set() or closed_event.is_set():
                        raise _DownloadCancelled()
                    pct = int(frac * 100)
                    if pct != last_pct[0]:
                        last_pct[0] = pct
                        idle_add_while_open(closed_event, set_button_progress, button, frac)

                stream = StreamProgress(response.raw, total_size, _progress)

                with tarfile.open(fileobj=stream, mode=get_tar_mode(filename)) as tar:
                    tar.extractall(path=COMPATIBILITY_DIR, filter="fully_trusted")

                idle_add_while_open(closed_event, finish, _("Remove"))
                idle_add_while_open(closed_event, self.refresh_installed)

            except _DownloadCancelled:
                version_path = self.get_installed_path(tag_name, variant)
                if version_path.exists():
                    shutil.rmtree(version_path, ignore_errors=True)
                idle_add_while_open(closed_event, finish, _("Download"))

            except Exception as e:
                print(f"Error during download/extraction: {e}")
                idle_add_while_open(closed_event, finish, _("Download"))

        run_in_background(worker)

    def on_remove_clicked(self, widget, release, variant):
        tag_name = release["tag_name"]
        version_path = self.get_installed_path(tag_name, variant)
        if version_path.exists():
            try:
                shutil.rmtree(version_path)
                self.set_button_label(widget, _("Download"))
            except Exception:
                pass


def install_archive(path):
    """Unpack a Proton build archive into the compatibility tools folder. Returns its folder name."""
    name = os.path.basename(path)
    with tarfile.open(path, mode="r:*") as tar:
        members = tar.getmembers()
        tops = {m.name.split("/", 1)[0] for m in members if m.name.strip("/")}
        if len(tops) != 1:
            raise ValueError(_("the archive must hold one folder"))
        top = tops.pop()
        target = COMPATIBILITY_DIR / top
        if target.exists():
            raise ValueError(_("%s is already installed") % top)
        COMPATIBILITY_DIR.mkdir(parents=True, exist_ok=True)
        tmp = COMPATIBILITY_DIR / f".{top}.installing"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            # A file the user picked: refuse links and paths that leave the folder.
            tar.extractall(path=tmp, filter="data")
            if not is_compat_tool(tmp / top):
                raise ValueError(_("%s is not a Proton build") % name)
            os.rename(tmp / top, target)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return top
