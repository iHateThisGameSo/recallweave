"""Project-level champion and contender controls for Settings."""
import json

from . import boundary, model_roles, providers
from .widgets import Gtk, column, field, label


def destination_name(route):
    # The full ID is persisted by previous versions in routing, privacy and history.
    if route.startswith(providers.AGY_PREFIX):
        return "Gemini · AGY OAuth"
    name = route.rsplit(" · ", 1)[0]
    return name.split("#", 1)[0] if route.startswith(providers.CODEX_PREFIX) else name


def load(folder, project):
    try:
        value = json.loads((folder / f"models-{project}.json").read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Invalid project model settings.")
    return value


class ModelSettings:
    def __init__(self, pane, folder, project):
        self.path = folder / f"models-{project}.json"
        self.overrides = load(folder, project)
        self.rows = {}
        routes = providers.routes()[2:]
        if not routes:
            pane.add(label("Enable a provider in Connections to choose its models."))
            return

        pane.add(label("Auto uses the destinations enabled in Routing for this project."))
        selector = Gtk.ComboBoxText()
        field(pane, "_Destination", selector)
        stack = Gtk.Stack()
        pane.pack_start(stack, False, False, 0)
        for route in routes:
            selector.append(route, destination_name(route))
            page = column(8)
            stack.add_named(page, route)
            config = model_roles.resolve(route, self.overrides)
            names = providers.model_options(route)["models"][1:]
            champion = Gtk.ComboBoxText()
            for name in names:
                champion.append(name, name)
            champion.set_active_id(config["champion"])
            field(page, "Champion (preferred model)", champion)
            checks = {}
            if len(names) > 1:
                page.add(label("Contenders available to Auto"))
                for name in names:
                    check = Gtk.CheckButton(label=name)
                    check.set_no_show_all(True)
                    check.set_active(name in config["contenders"] or name == config["champion"])
                    checks[name] = check
                    page.add(check)
                champion.connect("changed", self._champion_changed, checks)
                self._champion_changed(champion, checks)
            preference = Gtk.Entry()
            preference.set_max_length(300)
            preference.set_text(config["use_for"])
            field(page, "When Auto should prefer this destination", preference)
            self.rows[route] = (champion, checks, preference)

        selector.connect("changed", lambda combo: stack.set_visible_child_name(combo.get_active_id()))
        selector.set_active(0)

    @staticmethod
    def _champion_changed(combo, checks):
        for name, check in checks.items():
            selected = name == combo.get_active_id()
            if selected:
                check.set_active(True)
            check.set_visible(not selected)

    def save(self):
        values = self.overrides.copy()
        for route, (champion, checks, preference) in self.rows.items():
            name = champion.get_active_id()
            contenders = [n for n, check in checks.items() if n != name and check.get_active()]
            values[route] = dict(champion=name, contenders=contenders, use_for=preference.get_text().strip())
        boundary.ensure_persistable([entry["use_for"] for route, entry in values.items() if route in self.rows])
        pending = self.path.with_suffix(".tmp")
        pending.write_text(json.dumps(values))
        pending.replace(self.path)
