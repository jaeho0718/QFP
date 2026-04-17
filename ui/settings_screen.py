from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, Label, Static, Switch

from ui.config import CONFIG_PATH, AppConfig


class SettingsScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "뒤로", show=True),
        Binding("ctrl+s", "save", "저장", show=True),
    ]

    def compose(self) -> ComposeResult:
        cfg: AppConfig = self.app.config  # type: ignore[attr-defined]
        yield Static(" 설정", id="app-banner")
        with Vertical(id="settings-layout"):
            with Vertical(id="settings-form"):
                yield Label("◆ IBM Quantum", classes="section-title")

                yield Label("API Key")
                yield Input(
                    value=cfg.ibm_api_key,
                    placeholder="IBM Cloud API 토큰을 붙여넣으세요",
                    password=True,
                    id="api-key-input",
                )

                yield Label("◆ 실행 모드", classes="section-title")

                with Horizontal():
                    yield Label("로컬 시뮬레이터(AerSimulator)로 실행  ", id="sim-label")
                    yield Switch(value=cfg.use_simulator, id="sim-switch")

                with Horizontal():
                    yield Label("NVIDIA GPU 가속 사용 (qiskit-aer-gpu 필요)  ", id="gpu-label")
                    yield Switch(value=cfg.use_gpu, id="gpu-switch")

                yield Label("◆ 양자 회로 파라미터", classes="section-title")

                yield Label("Phase threshold (RZ 게이트 무시 임계값)")
                yield Input(
                    value=str(cfg.phase_threshold),
                    id="phase-threshold-input",
                )

                yield Label("최대 비트 수 (maximum_bits)")
                yield Input(
                    value=str(cfg.maximum_bits),
                    id="max-bits-input",
                )

                yield Static(f"[dim]설정 파일: {CONFIG_PATH}[/dim]")
                yield Static("", id="settings-status")

                with Horizontal(id="settings-buttons"):
                    yield Button("취소 (Esc)", id="cancel-btn")
                    yield Button("저장 (Ctrl+S)", id="save-btn", variant="primary")

        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#api-key-input", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save-btn":
            self.action_save()
        elif event.button.id == "cancel-btn":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()

    def action_save(self) -> None:
        status = self.query_one("#settings-status", Static)
        cfg: AppConfig = self.app.config  # type: ignore[attr-defined]

        api_key = self.query_one("#api-key-input", Input).value.strip()
        use_sim = self.query_one("#sim-switch", Switch).value
        use_gpu = self.query_one("#gpu-switch", Switch).value

        try:
            phase = float(self.query_one("#phase-threshold-input", Input).value)
        except ValueError:
            status.update("[#e57373]Phase threshold는 숫자여야 합니다.[/#e57373]")
            return

        try:
            max_bits = int(self.query_one("#max-bits-input", Input).value)
            if max_bits < 2:
                raise ValueError
        except ValueError:
            status.update("[#e57373]최대 비트 수는 2 이상의 정수여야 합니다.[/#e57373]")
            return

        cfg.ibm_api_key = api_key
        cfg.use_simulator = use_sim
        cfg.use_gpu = use_gpu
        cfg.phase_threshold = phase
        cfg.maximum_bits = max_bits
        cfg.save()

        status.update(f"[#7fb77e]저장되었습니다 → {CONFIG_PATH}[/#7fb77e]")
