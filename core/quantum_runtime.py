import time

from qiskit import QuantumCircuit, transpile
from qiskit_ibm_runtime import QiskitRuntimeService
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import SamplerV2, Batch
import logging

logger = logging.getLogger(__name__)

class QuantumRuntime:
    @staticmethod
    def register(token: str):
        """
        IBM Cloud QPU를 사용하기 위해 API 키를 등록합니다. 로컬 시뮬레이터만 사용할 경우 호출할 필요가 없습니다.
        :param token: IBM Quantum Cloud API Key
        :return:
        """
        QiskitRuntimeService.save_account(token, overwrite=True, set_as_default=True)
        logger.debug('IBM Quantum Cloud API Key 등록완료')

    def __init__(self):
        # IBM 서비스는 실제로 IBM 경로에서 실행할 때만 필요하므로 지연 초기화한다.
        self._service = None

    @property
    def service(self) -> QiskitRuntimeService:
        if self._service is None:
            self._service = QiskitRuntimeService()
        return self._service

    def _get_ibm_backend(self, min_qubits: int, simulator: bool = False):
        """
        가장 빠르게 사용가능한 IBM Quantum 백엔드를 불러옵니다.
        :param min_qubits: 필요한 최소 큐비트 수
        :param simulator: IBM 시뮬레이터 백엔드 사용 여부 (IBM Cloud 상)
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
        전달받은 양자 회로를 실행합니다. simulator=True 이면 로컬 AerSimulator에서,
        아니면 IBM Quantum 하드웨어에서 실행합니다. 여러개의 양자회로를 받으면 배치 처리합니다.
        :param qcs: 실행하고자 하는 양자 회로
        :param simulator: True 이면 로컬 시뮬레이터(AerSimulator)에서 실행. False 이면 IBM QPU.
        :param qc_optimization_level: 최적화 단계 0~3
        :param shots: 시도 횟수
        :return: [(metrics, result)]
        """
        if len(qcs) == 0:
            logger.debug('전달받은 회로가 없습니다.')
            return None

        max_required_qubits = max(qc.num_qubits for qc in qcs)

        if simulator:
            return self._run_local(qcs, max_required_qubits, qc_optimization_level, shots)
        return self._run_ibm(qcs, max_required_qubits, qc_optimization_level, shots)

    def _run_local(
            self,
            qcs: list[QuantumCircuit],
            max_required_qubits: int,
            qc_optimization_level: int,
            shots: int,
    ):
        """
        로컬 AerSimulator에서 회로를 실행합니다. IBM 인증 정보가 필요하지 않습니다.
        """
        from qiskit_aer import AerSimulator
        from qiskit_aer.primitives import SamplerV2 as AerSamplerV2

        backend = AerSimulator()
        logger.debug(
            f'Quantum device: {backend.name}, max_required_qubits: {max_required_qubits}, '
            f'use_simulator: True, mode: local'
        )

        isa_qcs = transpile(qcs, backend=backend, optimization_level=qc_optimization_level)

        results = []
        sampler = AerSamplerV2()
        logger.debug(f'{len(isa_qcs)}개의 양자 회로를 로컬 시뮬레이터에서 실행')
        for isa_qc in isa_qcs:
            t_created = time.time()
            job = sampler.run([isa_qc], shots=shots)
            t_running = time.time()
            result = job.result()
            t_finished = time.time()
            metric = {
                'usage': {'seconds': round(t_finished - t_running, 3)},
                'timestamps': {
                    'created': t_created,
                    'running': t_running,
                    'finished': t_finished,
                },
            }
            results.append((metric, result))
        return results

    def _run_ibm(
            self,
            qcs: list[QuantumCircuit],
            max_required_qubits: int,
            qc_optimization_level: int,
            shots: int,
    ):
        """
        IBM Quantum Runtime을 통해 실제 QPU 또는 IBM 시뮬레이터에서 실행합니다.
        """
        backend = self._get_ibm_backend(min_qubits=max_required_qubits, simulator=False)
        pass_manager = generate_preset_pass_manager(
            backend=backend,
            optimization_level=qc_optimization_level
        )
        logger.debug(
            f'Quantum device: {backend.name}, max_required_qubits: {max_required_qubits}, '
            f'use_simulator: False, mode: ibm'
        )
        logger.debug(f'IBM Quantum status: {backend.status().to_dict()}')
        isa_qcs = pass_manager.run(qcs)  # Backend 디바이스에 맞게 회로 변형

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
