from __future__ import annotations

import time
from typing import Optional

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Input,
    Label,
    ProgressBar,
    RichLog,
    Static,
)
from textual.worker import Worker, WorkerState

from ui.log_capture import Stage, TUILogHandler, install, uninstall


class RunScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "뒤로", show=True),
        Binding("ctrl+r", "focus_input", "입력", show=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._handler: Optional[TUILogHandler] = None
        self._worker: Optional[Worker] = None
        self._start_ts: Optional[float] = None

    def compose(self) -> ComposeResult:
        yield Static(" 실행 · 소인수분해", id="app-banner")
        with Vertical(id="run-layout"):
            with Horizontal(id="run-input-row"):
                yield Label("N =")
                yield Input(
                    placeholder="분해할 양의 정수를 입력하세요 (예: 15, 21, 35)",
                    id="n-input",
                )
                yield Button("실행", id="run-btn", variant="primary")

            with Horizontal(id="top-row"):
                with Vertical(id="status-panel", classes="panel"):
                    yield Label("◆ 상태 & 디바이스", classes="panel-title")
                    yield Static(self._render_device({}), id="device-info")
                    yield Static(" ", id="status-sep")
                    yield Label("대기 중 — N을 입력하고 실행을 눌러주세요.", id="stage-label")
                    yield ProgressBar(total=100, show_eta=False, id="progress-bar")

                with Vertical(id="log-panel", classes="panel"):
                    yield Label("◆ 로그", classes="panel-title")
                    yield RichLog(
                        highlight=False,
                        markup=True,
                        wrap=True,
                        id="log-view",
                        auto_scroll=True,
                    )
                    yield Label("결과", id="result-label")
                    yield Static("—", id="result-text")

            with Vertical(id="circuit-panel", classes="panel"):
                yield Label("◆ 양자 회로", classes="panel-title")
                yield RichLog(
                    highlight=False,
                    markup=False,
                    wrap=False,
                    max_lines=2000,
                    id="circuit-view",
                    auto_scroll=False,
                )

        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#n-input", Input).focus()

    # ─── actions ───────────────────────────────────────────────

    def action_back(self) -> None:
        if self._worker and self._worker.state == WorkerState.RUNNING:
            self._log("warn", "실행이 진행 중입니다. 중단 후 메뉴로 돌아갑니다.")
            self._worker.cancel()
        self._teardown_log_handler()
        self.app.pop_screen()

    def action_focus_input(self) -> None:
        self.query_one("#n-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "n-input":
            self._start_factoring()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run-btn":
            self._start_factoring()

    # ─── workflow ──────────────────────────────────────────────

    def _start_factoring(self) -> None:
        if self._worker and self._worker.state == WorkerState.RUNNING:
            self._log("warn", "이미 실행 중입니다.")
            return

        raw = self.query_one("#n-input", Input).value.strip()
        try:
            n = int(raw)
        except ValueError:
            self._log("error", f"'{raw}'은(는) 유효한 정수가 아닙니다.")
            return
        if n < 2:
            self._log("error", "2 이상의 정수를 입력해주세요.")
            return

        self._reset_panels()
        self._install_log_handler()

        cfg = self.app.config  # type: ignore[attr-defined]
        if not cfg.use_simulator and not cfg.ibm_api_key:
            self._log(
                "error",
                "IBM QPU 모드인데 API 키가 비어있습니다. 설정 화면에서 등록하거나 로컬 시뮬레이터로 전환하세요.",
            )
            self._teardown_log_handler()
            return

        self._update_stage(Stage("start", "초기화 중", 2))
        self._start_ts = time.monotonic()
        self._worker = self.run_worker(
            self._factor_job(n, cfg),
            name="factor",
            thread=True,
            exclusive=True,
        )

    def _factor_job(self, n: int, cfg):
        app = self.app

        def on_circuit(a: int, N: int, qc) -> None:
            # 회로는 깊이가 커서 텍스트 변환 비용이 있으므로 워커 스레드에서 렌더링한 뒤 UI 스레드로 전달한다.
            # Textual이 stdout을 _PrintCapture로 가로채면 qiskit TextDrawing이 encoding 속성 접근에 실패하므로,
            # 렌더링 동안만 실제 stdout을 복원한다.
            import sys
            saved_stdout = sys.stdout
            sys.stdout = sys.__stdout__
            try:
                text = qc.draw(output="text", fold=-1).single_string()
            except Exception as e:
                text = f"(회로 렌더 실패: {e})"
            finally:
                sys.stdout = saved_stdout
            header = (
                f"위수 탐색 회로  a={a}, N={N}  "
                f"qubits={qc.num_qubits}, depth={qc.depth()}, size={qc.size()}"
            )
            app.call_from_thread(self._show_circuit, header, text)

        def job():
            from core.quantum_runtime import QuantumRuntime
            from core.quantum_algorithms.quantum_factoring import (
                QuantumFactoringAlgorithm,
            )

            # IBM QPU 모드인 경우에만 API 키 등록. 로컬 시뮬레이터는 인증 불필요.
            if not cfg.use_simulator and cfg.ibm_api_key:
                QuantumRuntime.register(cfg.ibm_api_key)

            algo = QuantumFactoringAlgorithm(
                maximum_bits=cfg.maximum_bits,
                phase_threshold=cfg.phase_threshold,
                simulator=cfg.use_simulator,
                circuit_observer=on_circuit,
                use_gpu=cfg.use_gpu,
            )
            return algo.factor(n)

        return job

    def _show_circuit(self, header: str, text: str) -> None:
        view = self.query_one("#circuit-view", RichLog)
        view.write(header)
        view.write("─" * max(len(header), 40))
        view.write(text)
        view.write("")

    # ─── worker events ─────────────────────────────────────────

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name != "factor":
            return
        state = event.state
        if state == WorkerState.SUCCESS:
            result = event.worker.result
            self._finish_success(result)
        elif state == WorkerState.ERROR:
            self._finish_error(event.worker.error)
        elif state == WorkerState.CANCELLED:
            self._update_stage(Stage("cancelled", "취소됨", 0))
            self._teardown_log_handler()

    def _finish_success(self, factors) -> None:
        elapsed = time.monotonic() - (self._start_ts or time.monotonic())
        self._update_stage(Stage("done", "완료", 100))
        result_text = self.query_one("#result-text", Static)
        if not factors:
            result_text.update("[red]결과 없음[/red]")
        else:
            pretty = " × ".join(str(f) for f in factors)
            n_val = 1
            for f in factors:
                n_val *= f
            result_text.update(f"{n_val} = {pretty}   [dim]({elapsed:.1f}s)[/dim]")
        self._log("info", f"소인수분해 완료: {factors}")
        self._teardown_log_handler()

    def _finish_error(self, err: BaseException | None) -> None:
        self._update_stage(Stage("error", "오류 발생", 0))
        self.query_one("#result-text", Static).update(
            f"[red]실행 실패: {err}[/red]"
        )
        self._log("error", f"예외: {err!r}")
        self._teardown_log_handler()

    # ─── log handler glue ──────────────────────────────────────

    def _install_log_handler(self) -> None:
        if self._handler is not None:
            return
        app = self.app
        self._handler = TUILogHandler(
            on_message=lambda lvl, msg: app.call_from_thread(self._log, lvl.lower(), msg),
            on_stage=lambda stage: app.call_from_thread(self._update_stage, stage),
            on_device=lambda info: app.call_from_thread(self._update_device, info),
        )
        install(self._handler)

    def _teardown_log_handler(self) -> None:
        if self._handler is not None:
            uninstall(self._handler)
            self._handler = None

    # ─── view updates ──────────────────────────────────────────

    def _reset_panels(self) -> None:
        self.query_one("#progress-bar", ProgressBar).update(progress=0)
        self.query_one("#stage-label", Label).update("시작 중…")
        self.query_one("#device-info", Static).update(self._render_device({}))
        self.query_one("#result-text", Static).update("—")
        self.query_one("#log-view", RichLog).clear()
        self.query_one("#circuit-view", RichLog).clear()

    def _update_stage(self, stage: Stage) -> None:
        self.query_one("#stage-label", Label).update(f"[b]{stage.label}[/b]")
        bar = self.query_one("#progress-bar", ProgressBar)
        bar.update(progress=stage.progress)

    def _update_device(self, info: dict) -> None:
        self.query_one("#device-info", Static).update(self._render_device(info))

    def _render_device(self, info: dict) -> str:
        backend = info.get("backend", "—")
        mode = info.get("mode")
        simulator = info.get("simulator")
        qubits = info.get("qubits", "—")
        qpu_seconds = info.get("qpu_seconds", "—")

        if mode == "local":
            mode_text = "로컬 시뮬레이터 (AerSimulator)"
        elif mode == "ibm":
            mode_text = "IBM 시뮬레이터" if simulator == "True" else "IBM QPU"
        else:
            mode_text = "—"

        return (
            f"[#8a8a84]백엔드   [/#8a8a84] [b]{backend}[/b]\n"
            f"[#8a8a84]모드     [/#8a8a84] {mode_text}\n"
            f"[#8a8a84]큐비트   [/#8a8a84] {qubits}\n"
            f"[#8a8a84]실행 시간[/#8a8a84] {qpu_seconds}s"
        )

    def _log(self, level: str, msg: str) -> None:
        log = self.query_one("#log-view", RichLog)
        color = {
            "debug": "#8a8a84",
            "info": "#7fb77e",
            "warn": "#e0c97f",
            "warning": "#e0c97f",
            "error": "#e57373",
            "critical": "#e57373",
        }.get(level, "#e8e8e3")
        log.write(f"[{color}][{level.upper():5}][/{color}] {msg}")
