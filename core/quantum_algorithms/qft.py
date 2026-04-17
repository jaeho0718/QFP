from qiskit import QuantumCircuit
from qiskit.circuit import Gate
from qiskit.circuit.library import HGate, CPhaseGate
from qiskit.transpiler.passes.routing.algorithms.types import Swap
import numpy as np

class QuantumFourierTransform:
    def __init__(self, t: int, phase_threshold):
        """
        푸리에 변환 및 역 푸리에 변환을 수행하는 양자 게이트를 생성하는 객체입니다.
        빅 에디안을 사용합니다. 즉 큐비트 |t_0>, |t_1>, ..., |t_{n-1}>에 대해 t = t_0 * 2^{n-1} + t_1 * 2^{n-2} + ... + t_{n-1} * 2^0 으로 계산됩니다.
        :param t: 큐비트 수 입니다.
        :param phase_threshold: 수치적 정밀도 한계 내에서 0이 아닌 유의미한 회전으로 간주되는 위상게이트 최소 회전값. 이 임계값보다 작은 회전은 연산 효율화를 위해 무시됩니다.
        """
        self.t = t
        self.phase_threshold = phase_threshold

    def build_circuit(self)->QuantumCircuit:
        """
        푸리에 변환하는 양자 회로를 생성합니다.
        :return: QFT 회로
        """
        pi = np.pi
        qft_cq = QuantumCircuit(self.t)
        total_qubits = qft_cq.num_qubits

        for control_idx in range(total_qubits):
            qft_cq.append(HGate(), [control_idx])

            # control_idx에 해당하는 큐비트를 제어큐비트로 사용하는 회전 연산자 추가
            for dist in range(1, total_qubits-control_idx):
                target_idx = control_idx+dist
                phase = 2*pi/2**dist
                if abs(phase) < self.phase_threshold:
                    break
                qft_cq.append(
                    CPhaseGate(phase),
                    [control_idx, target_idx]
                )

        # 역순으로 되어있는 출력 비트를 다시 뒤집어줌
        for qubit_idx in range(total_qubits//2):
            target_idx = total_qubits-qubit_idx-1
            if target_idx == qubit_idx:
                break
            qft_cq.append(
                Swap(),
                [qubit_idx, target_idx]
            )

        return qft_cq

    def build_gate(self, label: str | None) -> Gate:
        return self.build_circuit().to_gate(label=label)

    def build_inverse_circuit(self)->QuantumCircuit:
        """
        역푸리에변환하는 양자회로를 생성합니다.
        :return: IQFT 회로
        """
        pi = np.pi
        iqft_cq = QuantumCircuit(self.t)
        total_qubits = iqft_cq.num_qubits

        for qubit_idx in range(total_qubits // 2):
            target_idx = total_qubits - qubit_idx - 1
            if target_idx == qubit_idx:
                break
            iqft_cq.append(Swap(), [qubit_idx, target_idx])

        for control_idx in range(total_qubits - 1, -1, -1):
            max_dist = total_qubits - control_idx - 1
            for dist in range(max_dist, 0, -1):
                target_idx = control_idx + dist
                phase = 2 * pi / 2 ** dist
                if abs(phase) < self.phase_threshold:
                    continue
                iqft_cq.append(
                    CPhaseGate(-phase),
                    [control_idx,target_idx]
                )  # 부호 반전

            iqft_cq.append(HGate(), [control_idx])

        return iqft_cq

    def build_inverse_gate(self, label: str | None)->Gate:
        return self.build_inverse_circuit().to_gate(label=label)