from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class Stage:
    key: str
    label: str
    progress: int


# 로그 메시지로부터 현재 단계를 추정하기 위한 패턴 테이블
STAGE_PATTERNS: list[tuple[re.Pattern[str], Stage]] = [
    (re.compile(r"인수 찾기 실행"), Stage("picking", "후보 a 선택 중", 5)),
    (re.compile(r"만족시키는 위수 r 탐색"), Stage("order_search", "위수 탐색 준비", 15)),
    (re.compile(r"측정 큐비트를 이용하여 위수를 추정"), Stage("circuit_build", "양자 회로 구성 중", 25)),
    (re.compile(r"양자회로가 생성되어 실행"), Stage("qpu_run", "QPU에서 실행 중", 60)),
    (re.compile(r"실행이 완료되었습니다"), Stage("post", "결과 해석 중", 85)),
    (re.compile(r"만족$"), Stage("verified", "위수 검증 완료", 95)),
]

# 디바이스 및 QPU 메트릭 추출 패턴
DEVICE_RE = re.compile(r"Quantum device:\s*([^,\s]+)")
SIMULATOR_RE = re.compile(r"use_simulator:\s*(True|False)")
MODE_RE = re.compile(r"mode:\s*(\w+)")
QUBITS_RE = re.compile(r"max_required_qubits:\s*(\d+)")
USAGE_RE = re.compile(r"QPU 실행시간:\s*(\S+)s")


class TUILogHandler(logging.Handler):
    """core 모듈의 로그를 받아 TUI 콜백으로 전달한다."""

    def __init__(
        self,
        on_message: Callable[[str, str], None],
        on_stage: Callable[[Stage], None],
        on_device: Callable[[dict[str, str]], None],
    ) -> None:
        super().__init__(level=logging.DEBUG)
        self.on_message = on_message
        self.on_stage = on_stage
        self.on_device = on_device
        self._device_info: dict[str, str] = {}

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
        except Exception:
            return

        self.on_message(record.levelname, msg)

        stage = self._match_stage(msg)
        if stage is not None:
            self.on_stage(stage)

        self._update_device(msg)

    def _match_stage(self, msg: str) -> Optional[Stage]:
        for pattern, stage in STAGE_PATTERNS:
            if pattern.search(msg):
                return stage
        return None

    def _update_device(self, msg: str) -> None:
        changed = False

        m = DEVICE_RE.search(msg)
        if m:
            self._device_info["backend"] = m.group(1).rstrip(",")
            changed = True
        m = SIMULATOR_RE.search(msg)
        if m:
            self._device_info["simulator"] = m.group(1)
            changed = True
        m = MODE_RE.search(msg)
        if m:
            self._device_info["mode"] = m.group(1)
            changed = True
        m = QUBITS_RE.search(msg)
        if m:
            self._device_info["qubits"] = m.group(1)
            changed = True
        m = USAGE_RE.search(msg)
        if m:
            self._device_info["qpu_seconds"] = m.group(1)
            changed = True

        if changed:
            self.on_device(dict(self._device_info))


def install(handler: logging.Handler) -> None:
    """core 패키지의 모든 로거에 핸들러를 부착한다."""
    root = logging.getLogger("core")
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)


def uninstall(handler: logging.Handler) -> None:
    logging.getLogger("core").removeHandler(handler)
