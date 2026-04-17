import operator
import random
from typing import Callable, Optional

from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister
from qiskit.circuit import Gate, AncillaRegister

from core.quantum_algorithms.qft import QuantumFourierTransform
from core.quantum_runtime import QuantumRuntime
from core.factoring_class import FactoringAlgorithm
from core.quantum_algorithms.phase_estimation import PhaseEstimation

import numpy as np
import logging
from fractions import Fraction

logger = logging.getLogger(__name__)

class QuantumFactoringAlgorithm(FactoringAlgorithm):

    def __init__(
            self,
            maximum_bits: int,
            phase_threshold,
            simulator: bool = False,
            circuit_observer: Optional[Callable[[int, int, QuantumCircuit], None]] = None,
            shots: int = 256,
            batch_size: int = 4,
            use_gpu: bool = False,
    ):
        """
        쇼어의 알고리즘을 이용하여 양자회로를 통해
        :param maximum_bits:
        :param phase_threshold: 수치적 정밀도 한계 내에서 0이 아닌 유의미한 회전으로 간주되는 RZ게이트의 최소 회전값. 이 임계값보다 작은 회전은 연산 효율화를 위해 무시됩니다.
        :param simulator: 로컬 시뮬레이터(AerSimulator) 사용 여부. False이면 IBM QPU.
        :param circuit_observer: 위수 탐색용 양자회로가 생성될 때마다 호출되는 콜백. (a, N, qc) 를 받는다.
        :param shots: 회로당 측정 횟수. 연분수 후처리에는 일반적으로 128~256이면 충분하며, IBM QPU 비용은 shots에 선형 비례함.
        :param batch_size: 한 번의 job에 묶어서 제출할 order-finding 회로 수. IBM QPU에서 job 오버헤드를 줄이기 위함.
        :param use_gpu: 로컬 시뮬레이터 실행 시 NVIDIA GPU 가속 사용 여부. simulator=True일 때만 효과가 있습니다.
        """
        self.maximum_bits = maximum_bits
        self.quantum_runtime = QuantumRuntime()
        self.phase_threshold = phase_threshold
        self.simulator = simulator
        self.circuit_observer = circuit_observer
        self.shots = shots
        self.batch_size = max(1, batch_size)
        self.use_gpu = use_gpu
        self._result_reg_name = 'result_reg'

    def _build_phi_add_circuit(self, base_qubits: int, a: int)->QuantumCircuit:
        """
        QFT기저에서 base qubits에 값 a를 더하는 연산 (빅 에디안 방식을 사용합니다.)

        반드시 푸리에 변환 후 사용해야함
        :param base_qubits: QFT 기저로 사용할 큐비트 수
        :param a: 더하고자 하는 값
        :return:
        """
        pi = np.pi
        qc = QuantumCircuit(base_qubits)

        for idx in range(base_qubits):
            angle = 0.0
            for k in range(base_qubits-idx):
                source_bit_idx = base_qubits-1-idx-k
                if (a >> source_bit_idx) & 1:
                    angle += 2*pi/(2**(k+1))
            if abs(angle) > self.phase_threshold:
                qc.p(angle, idx)

        return qc

    def _build_control_phi_add_circuit(self, base_qubits: int, a: int)->QuantumCircuit:
        """
        QFT기저에서 base qubits에 값 a를 더하는 연산 (빅 에디안 방식을 사용합니다.)

        반드시 푸리에 변환 후 사용해야함
        :param base_qubits: QFT 기저로 사용할 큐비트 수
        :param a: 더하고자 하는 값
        :return:
        """
        return self._build_phi_add_circuit(base_qubits, a).control()

    def _build_phi_mod_add_circuit(self, base_qubits: int, a: int, N: int)->QuantumCircuit:
        """
        base_quibts개의 기저를 가진 QFT기저에서 기저가 가진 값 b에 a+b (mod N) 연산을 수행합니다.
        [ctrl, target(base_qubits), anc]을 받습니다.
        :param base_qubits:
        :param a:
        :param N:
        :return:
        """
        ctrl_reg = QuantumRegister(1, name='ctrl')
        target_reg = QuantumRegister(base_qubits, name='target')
        anc_reg = AncillaRegister(1, name='anc')

        qc = QuantumCircuit(ctrl_reg, target_reg, anc_reg, name="phi_add a (mod N)")

        qft_builder = QuantumFourierTransform(base_qubits, self.phase_threshold)
        iqft_gate = qft_builder.build_inverse_gate(label='iqft')
        qft_gate = qft_builder.build_gate(label='qft')

        c_phi_add_a_gate = self._build_control_phi_add_circuit(base_qubits, a).to_gate()
        c_phi_sub_a_gate = c_phi_add_a_gate.inverse()
        c_phi_add_N_gate = self._build_control_phi_add_circuit(base_qubits, N).to_gate()
        phi_add_N_gate = self._build_phi_add_circuit(base_qubits, N).to_gate()
        phi_sub_N_gate = phi_add_N_gate.inverse()

        # 제어 큐비트가 1이면 a를 더함
        qc.append(c_phi_add_a_gate, [*ctrl_reg, *target_reg])

        # 캐리 감지를 위한 MSB비트
        msb_reg_idx = qc.find_bit(target_reg[0]).index

        # b+a값이 N보다 클 수 있으므로 b+a-N 수행
        qc.append(phi_sub_N_gate, list(target_reg))
        # MSB 비트의 확인을 위해 Ancilla qubit과 얽힘 생성
        qc.append(iqft_gate, list(target_reg))
        qc.cx(msb_reg_idx, anc_reg)
        qc.append(qft_gate, list(target_reg))
        # Ancilla qubit 값이 1이면 target_reg값이 N 보다 작다는 것이므로 다시 복구
        qc.append(c_phi_add_N_gate, [*anc_reg, *target_reg])

        # Ancilla qubit를 기존 값으로 다시 되돌림
        qc.append(c_phi_sub_a_gate, [*ctrl_reg, *target_reg])
        qc.append(iqft_gate, list(target_reg))
        qc.x(msb_reg_idx)
        qc.cx(msb_reg_idx, anc_reg)
        qc.x(msb_reg_idx)
        qc.append(qft_gate, list(target_reg))
        qc.append(c_phi_add_a_gate, [*ctrl_reg, *target_reg])

        return qc

    def _build_control_mod_add_circuit(self, base_qubits: int, a: int, N: int)->QuantumCircuit:
        ctrl_reg = QuantumRegister(1, name='ctrl')
        target_reg = QuantumRegister(base_qubits, name='target')
        anc_reg = AncillaRegister(1, name='anc')

        qc = QuantumCircuit(ctrl_reg, target_reg, anc_reg, name="control_add a (mod N)")

        qft_builder = QuantumFourierTransform(base_qubits, self.phase_threshold)
        iqft_gate = qft_builder.build_inverse_gate(label='iqft')
        qft_gate = qft_builder.build_gate(label='qft')

        qc.append(qft_gate, list(target_reg))
        qc.compose(
            self._build_phi_mod_add_circuit(base_qubits, a, N),
            [*ctrl_reg, *target_reg, *anc_reg],
            inplace=True
        )
        qc.append(iqft_gate, list(target_reg))
        return qc

    def _build_modular_gate(self, a: int, N: int) -> Gate:
        """
        |x> -> |ax (mod N)> 연산을 하는 게이트를 생성합니다.
        :param a:
        :param N:
        :return:
        """
        input_bit_cnt = self.get_bits_cnt(N)
        input_reg = QuantumRegister(input_bit_cnt, name='input')
        temp_reg = QuantumRegister(input_bit_cnt + 1, name='temp')
        ancilla_reg = AncillaRegister(2, name='ancilla')

        """
        값 a와 x에 대해 |x> -> |ax (mod N)> 구현
        x는 빅에디안 표기법으로 x_0*2^{n-1}+...+x_{n-1}*2^0으로 나타낼 수 있으며 따라서 ax (modN)을 합으로 분해할 수 있다.
        ax (mod N) = a*x_0*2^{n-1} (mod N) + ... + a*x_{n-1}*2^0 (mod N), 각 x_i는 제어큐비트로 동작
        temp_reg에 결과값 저장
        """
        oracle_gate = QuantumCircuit(input_reg, temp_reg, ancilla_reg)
        for idx in range(input_reg.size):
            weight = 2 ** (input_bit_cnt - 1 - idx)
            partial = (a * weight) % N  # a*x_{i}*2^{n-i-1}의 값을 고전적으로 계산하여 양자회로에서는 단순히 이를 더하는 방식으로 구현
            # x_{idx}를 제어 큐비트로하고 partial값을 더한뒤 다시 mod N을 하는 회로
            qc_mod_add_circuit = self._build_control_mod_add_circuit(temp_reg.size, partial, N)
            oracle_gate.compose(
                qc_mod_add_circuit,
                qubits=[input_reg[idx], *temp_reg, ancilla_reg[0]],
                inplace=True
            )

        # temp reg 결과값을 input_reg로 옮김
        for idx in range(input_reg.size):
            oracle_gate.swap(
                input_reg[idx],
                temp_reg[idx+1]
            )

        # temp reg 초기화, a의 역원을 다시 곱함
        a_inv = pow(a, -1, N)
        for idx in range(input_reg.size):
            weight = 2 ** (input_bit_cnt - 1 - idx)
            partial = (a_inv * weight) % N
            qc_mod_add__inverse_circuit = self._build_control_mod_add_circuit(temp_reg.size, partial, N).inverse()
            oracle_gate.compose(
                qc_mod_add__inverse_circuit,
                qubits=[input_reg[idx], *temp_reg, ancilla_reg[0]],
                inplace=True
            )

        return oracle_gate.to_gate(label="|a*a mod N>")

    def _get_minimum_qubits_for_high_precision(
            self,
            N: int,
            minimum_error_rate: float = 1/2
    )->int:
        """
        높은 정확성으로 N의 인수를 구하기 위해 필요한 최소 큐비트 수를 반환합니다.
        :param N: 정수
        :param minimum_error_rate: 최소 오류율
        :return:
        """
        n_bits_cnt = self.get_bits_cnt(N)
        return int(n_bits_cnt+np.ceil(np.log2(2+1/(2*minimum_error_rate))))

    def _build_ordering_find_qc(self, a: int, N: int)->QuantumCircuit:
        """
        a^r = 1 (mod N)을 만족하는 위수 r을 찾기 위한 양자 회로를 생성합니다.
        :param a:
        :param N:
        :return:
        """

        # 오라클 게이트
        oracle_gate = self._build_modular_gate(a, N)

        # 오라클 게이트 입력값 초기화 연산자
        input_reg = QuantumRegister(oracle_gate.num_qubits, name='input')
        oracle_initializer = QuantumCircuit(input_reg)
        oracle_initializer = oracle_initializer.to_instruction()

        estimation_qubits_cnt = self._get_minimum_qubits_for_high_precision(N)
        phase_estimation_builder = PhaseEstimation(
            'order_find_circuit',
            t=estimation_qubits_cnt,
            phase_threshold=self.phase_threshold
        )
        result_reg = ClassicalRegister(estimation_qubits_cnt, name=self._result_reg_name)
        qc = phase_estimation_builder.build_circuit(oracle_gate, oracle_initializer)
        qc.add_register(result_reg)
        qc.measure(range(estimation_qubits_cnt), result_reg)
        return qc

    def _log_metric(self, metric) -> None:
        usage_seconds = metric.get('usage', {}).get('seconds')
        timestamps = metric.get('timestamps', {})
        created = timestamps.get('created')
        running = timestamps.get('running')
        finished = timestamps.get('finished')
        logger.info(
            f'QPU 실행시간: {usage_seconds}s | created={created}, running={running}, finished={finished}'
        )

    def _extract_order_from_result(self, a: int, N: int, pub_result) -> Optional[int]:
        """
        SamplerV2 PUB 결과에서 측정 카운트를 파싱하여 a^r = 1 (mod N)을 만족하는 위수 r을 추출합니다.
        """
        estimation_qubits_cnt = self._get_minimum_qubits_for_high_precision(N)
        counts = getattr(pub_result.data, self._result_reg_name).get_counts()

        estimated_phases = []
        for bitstr, freq in counts.items():
            y = int(bitstr[::-1], 2)
            estimated_phases.append((y, freq))

        for y, freq in sorted(estimated_phases, key=lambda x: x[1], reverse=True):
            frac = Fraction(y, 2**estimation_qubits_cnt).limit_denominator(N)
            estimated_order = frac.denominator
            logger.debug(f'값: {y}, 빈도: {freq}, 추정된 위수값: {estimated_order}')
            if estimated_order > 0 and pow(a, estimated_order, N) == 1:
                logger.debug(f'추정된 위수값: {estimated_order}이 {a}^{estimated_order}=1 (mod {N})을 만족')
                return estimated_order
        return None

    def find_order(self, a: int, N: int)->int:
        """
        a^r = 1 (mod N)을 만족하는 위수 r을 찾습니다.
        :param a:
        :param N:
        :return:
        """
        logger.debug(f'{a}^r = 1 (mod {N})을 만족시키는 위수 r 탐색합니다.')

        qc = self._build_ordering_find_qc(a, N)

        if self.circuit_observer is not None:
            try:
                self.circuit_observer(a, N, qc)
            except Exception:
                logger.exception('circuit_observer 호출 중 오류')

        logger.debug('양자회로가 생성되어 실행됩니다.')

        (metric, result) = self.quantum_runtime.run(
            [qc], simulator=self.simulator, shots=self.shots, use_gpu=self.use_gpu
        )[0]

        logger.debug('실행이 완료되었습니다.')
        self._log_metric(metric)

        return self._extract_order_from_result(a, N, result[0])

    def _get_factor(self, N: int) -> int:
        """
        `FactoringAlgorithm._get_factor`의 양자 배치 버전.
        여러 a 후보에 대한 order-finding 회로를 한 번의 job으로 묶어 제출하여
        IBM QPU의 job 오버헤드/큐잉 비용을 절감합니다.
        """
        logger.debug(f'{N}의 인수 찾기 실행 (batch_size={self.batch_size})')

        if N < 4:
            logger.debug(f'{N}은 자명한 소수')
            return N
        if N % 2 == 0:
            return 2

        tried: set[int] = set()
        remaining = 4 * self.get_bits_cnt(N)

        while remaining > 0:
            # 1) gcd로 사전 필터링된 a 후보 수집
            candidates: list[int] = []
            target = min(self.batch_size, remaining)
            while len(candidates) < target and len(tried) < max(0, N - 3):
                a = random.randrange(2, N - 1)
                if a in tried:
                    continue
                tried.add(a)

                g = self.gcd(a, N)
                if g > 1:
                    logger.debug(f'gcd({a}, {N}) = {g}으로 {N}의 인수 발견')
                    return g
                candidates.append(a)

            if not candidates:
                break

            # 2) 후보별 회로 생성 후 단일 배치로 제출
            circuits = [self._build_ordering_find_qc(a, N) for a in candidates]
            if self.circuit_observer is not None:
                for a, qc in zip(candidates, circuits):
                    try:
                        self.circuit_observer(a, N, qc)
                    except Exception:
                        logger.exception('circuit_observer 호출 중 오류')

            logger.debug(f'{len(circuits)}개의 order-finding 회로를 배치 제출')
            results = self.quantum_runtime.run(
                circuits, simulator=self.simulator, shots=self.shots, use_gpu=self.use_gpu
            )

            # 3) 각 결과에서 위수를 추출하고 비자명한 인수 시도
            for a, (metric, result) in zip(candidates, results):
                self._log_metric(metric)
                remaining -= 1

                r = self._extract_order_from_result(a, N, result[0])
                if r is None or r % 2 != 0:
                    continue
                x = pow(a, r // 2, N)
                if x == N - 1:
                    logger.debug(f'{a}^({r}/2) = N-1 (mod {N})로 자명하므로 건너뜀')
                    continue
                for cand in (self.gcd(x - 1, N), self.gcd(x + 1, N)):
                    cand = int(cand)
                    logger.debug(f'gcd 검사: {cand}')
                    if 1 < cand < N:
                        return cand

        return N

