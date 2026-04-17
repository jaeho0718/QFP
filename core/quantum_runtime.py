from qiskit import QuantumCircuit
from qiskit_ibm_runtime import QiskitRuntimeService
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import SamplerV2, Batch
import logging

logger = logging.getLogger(__name__)

class QuantumRuntime:
    @staticmethod
    def register(token: str):
        """
        QuantumRuntime을 사용하기전 반드시 호출해야하는 함수입니다.
        :param token: IBM Quantum Cloud API Key
        :return:
        """
        QiskitRuntimeService.save_account(token, overwrite=True, set_as_default=True)
        logger.debug('IBM Quantum Cloud API Key 등록완료')

    def __init__(self):
        self.service = QiskitRuntimeService()

    def _get_backend(self, min_qubits: int, simulator: bool = False):
        """
        가장 빠르게 사용가능한 양자컴퓨터 백엔드를 불러옵니다.
        :param min_qubits: 필요한 최소 큐비트 수
        :param simulator: 시뮬레이터 사용 여부
        :return: 
        """
        backend = self.service.least_busy(
                operational=True,
                min_num_qubits=min_qubits,
                simulator=simulator
            )
        return backend

    def run(
            self,
            qcs: list[QuantumCircuit],
            simulator: bool = False,
            qc_optimization_level: int = 2,
            shots = 1000
    ):
        """
        전달받은 양자 회로를 양자 컴퓨터에서 실행합니다. 여러개의 양자회로를 받으면 배치 처리를 통해 보다 효율적으로 처리합니다.
        :param qcs: 실행하고자 하는 양자 회로
        :param simulator: 시뮬레이터 사용 여부
        :param qc_optimization_level: 최적화 단계 0~3, 단계가 높아질수록 변환이 느리지만 양자회로의 깊이는 낮아집니다.
        :param shots: 시도 횟수
        :return: [결과값]
        """
        if len(qcs) == 0:
            logger.debug('전달받은 회로가 없습니다.')
            return None

        max_required_qubits = max([qc.num_qubits for qc in qcs])
        backend = self._get_backend(min_qubits=max_required_qubits, simulator=simulator)
        pass_manager = generate_preset_pass_manager(
            backend=backend,
            optimization_level=qc_optimization_level
        )
        logger.debug(f'IBM Quantum device: {backend.name}, max_required_qubits: {max_required_qubits}, use_simulator: {simulator}')
        logger.debug(f'IBM Quantum status: {backend.status().to_dict()}')
        isa_qcs = pass_manager.run(qcs) # Backend 디바이스에 맞게 회로 변형

        if len(isa_qcs) == 1:
            logger.debug('단일 회로 실행')
            sampler = SamplerV2(backend)
            job = sampler.run(isa_qcs, shots=shots)
            return [(job.metrics(), job.result())]

        # 배치 작업
        jobs = []
        with Batch(backend=backend):
            sampler = SamplerV2()
            logger.debug(f'{len(isa_qcs)}개의 양자 회로 실행')
            for isa_qc in isa_qcs:
                job = sampler.run([isa_qc], shots=shots)
                jobs.append(job)

        return [(job.metrics(), job.result()) for job in jobs]
