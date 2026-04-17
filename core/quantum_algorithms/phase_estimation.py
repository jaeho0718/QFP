from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Gate, Instruction

from core_api.quantum_algorithms.qft import QuantumFourierTransform

# 위상 추정을 위한 양자 회로를 생성 및 실행합니다.
class PhaseEstimation:
    def __init__(self, name: str, t: int, phase_threshold):
        '''
        양자 위상 추정 회로를 만들기 위한 객체입니다.

        적어도 1-e의 성공확률로 n비트 위상값을 얻기 위해서 t = n + upper[log(2+1/(2e))]로 설정하는 것이 좋습니다.
        :param name: 위상 추정 회로의 라벨
        :param t: 위상 추정에 사용할 큐비트 수
        :param phase_threshold: 수치적 정밀도 한계 내에서 0이 아닌 유의미한 회전으로 간주되는 RZ게이트의 최소 회전값. 이 임계값보다 작은 회전은 연산 효율화를 위해 무시(Skip)됩니다.
        '''
        self.name = name
        self.t = t
        self.qft = QuantumFourierTransform(t, phase_threshold=phase_threshold)

    def build_circuit(self, oracle: Gate, oracle_init_op: Instruction) -> QuantumCircuit:
        """
        측정 연산자를 제외한 위상 추정 양자 회로를 생성합니다.
        :param oracle: 적용할 오라클 게이트
        :param oracle_init_op: 오라클에 넣을 양자 레지스터의 초기화를 위한 연산자
        :return: 위상 추정을 위한 양자 회로
        """
        estimation_reg = QuantumRegister(self.t, name='qreg') # 위상 추정에 사용할 레지스터
        oracle_reg = QuantumRegister(oracle.num_qubits, name='oracle_reg') # 오라클에 입력할 큐비트 레지스터 수

        phase_est_cq = QuantumCircuit(estimation_reg, oracle_reg, name=self.name)
        # 각 레지스터 상태 초기화
        phase_est_cq.h(estimation_reg)
        phase_est_cq.append(oracle_init_op, [oracle_reg])

        # 제어 오라클 연산 적용
        for (j, est_qubit) in enumerate(estimation_reg[:]):
            q_idx = phase_est_cq.find_bit(est_qubit).index #QuantumCircuit에서 해당 큐비트의 인덱스를 찾습니다.
            control_oracle_cq = QuantumCircuit(oracle.num_qubits)
            for _ in range(0,2**j):
                control_oracle_cq.append(oracle, [oracle_reg]) # 2^j번 오라클 연산 적용
            phase_est_cq.append(
                control_oracle_cq.control(label='c_oracle'),
                [phase_est_cq[q_idx], oracle_reg]
            )

        # 역 양자 푸리에 변환을 통한 최종 위상 추정
        phase_est_cq.append(
            self.qft.build_inverse_gate(label='iqft'),
            [estimation_reg]
        )

        return phase_est_cq

    def build_instruction(self, oracle: Gate, oracle_init_op: Instruction)->Instruction:
        '''
        측정 연산자를 제외한 위상 추정 양자 연산자를 생성합니다.
        :param oracle: 적용할 오라클 게이트
        :param oracle_init_op: 오라클에 넣을 양자 레지스터의 초기화를 위한 연산자
        :return: 위상 추정을 위한 양자 연산자
        '''
        return self.build_circuit(oracle, oracle_init_op).to_instruction(label=self.name)