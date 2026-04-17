from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Label, ListItem, ListView, Static

from ui.config import AppConfig
from ui.run_screen import RunScreen
from ui.settings_screen import SettingsScreen


BANNER = (
    " ███████╗ █████╗  ██████╗████████╗ ██████╗ ██████╗ \n"
    " ██╔════╝██╔══██╗██╔════╝╚══██╔══╝██╔═══██╗██╔══██╗\n"
    " █████╗  ███████║██║        ██║   ██║   ██║██████╔╝\n"
    " ██╔══╝  ██╔══██║██║        ██║   ██║   ██║██╔══██╗\n"
    " ██║     ██║  ██║╚██████╗   ██║   ╚██████╔╝██║  ██║\n"
    "  ╚═╝     ╚═╝  ╚═╝ ╚═════╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝\n"
    "      Quantum Factoring · Shor's Algorithm TUI"
)


class MainMenu(Screen):
    BINDINGS = [
        Binding("q", "quit", "종료", show=True),
        Binding("enter", "select", "선택", show=True),
    ]

    def compose(self) -> ComposeResult:
        yield Static(BANNER, id="app-banner")
        with Container(id="menu-container"):
            with Vertical(id="menu-box"):
                yield Label("▌ 메뉴를 선택하세요", id="menu-title")
                yield ListView(
                    ListItem(Label("▸  실행      N을 입력받아 소인수분해를 수행합니다"), id="menu-run"),
                    ListItem(Label("▸  설정      IBM API 키 · 시뮬레이터 옵션"), id="menu-settings"),
                    ListItem(Label("▸  종료      프로그램을 종료합니다"), id="menu-quit"),
                    id="main-menu-list",
                    initial_index=0,
                )
                yield Label("↑↓ 이동   Enter 선택   q 종료", id="menu-hint")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(ListView).focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        choice = event.item.id
        if choice == "menu-run":
            self.app.push_screen(RunScreen())
        elif choice == "menu-settings":
            self.app.push_screen(SettingsScreen())
        elif choice == "menu-quit":
            self.app.exit()

    def action_select(self) -> None:
        lv = self.query_one(ListView)
        if lv.highlighted_child is not None:
            lv.action_select_cursor()


class FactoringApp(App):
    CSS_PATH = "styles.tcss"
    TITLE = "Quantum Factoring"
    SUB_TITLE = "Shor's Algorithm · IBM Quantum"

    BINDINGS = [
        Binding("ctrl+c", "quit", "강제 종료", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.config: AppConfig = AppConfig.load()

    def on_mount(self) -> None:
        self.push_screen(MainMenu())


def run() -> None:
    FactoringApp().run()


if __name__ == "__main__":
    run()
