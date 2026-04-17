import time

from qiskit import QuantumCircuit, transpile
from qiskit_ibm_runtime import QiskitRuntimeService
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import SamplerV2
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

    @staticmethod
    def _build_aer_backend(use_gpu: bool):
        """
        AerSimulator 백엔드를 생성합니다. use_gpu=True 이면 'GPU' 디바이스를 시도하고,
        GPU를 지원하지 않는 환경에서는 CPU로 자동 폴백합니다.
        :return: (backend, device_label) 튜플. device_label은 'GPU' 또는 'CPU'.
        """
        from qiskit_aer import AerSimulator

        if not use_gpu:
            return AerSimulator(), 'CPU'

        try:
            backend = AerSimulator(device='GPU')
            available = backend.available_devices()
            if 'GPU' not in available:
                logger.warning(
                    f'GPU 가속이 요청되었지만 이 환경에서는 사용 불가합니다 (available={available}). '
                    f'CPU로 폴백합니다. qiskit-aer-gpu 설치 및 NVIDIA 드라이버를 확인하세요.'
                )
                return AerSimulator(), 'CPU'
            logger.info('NVIDIA GPU 가속으로 AerSimulator를 실행합니다.')
            return backend, 'GPU'
        except Exception as e:
            logger.warning(f'GPU AerSimulator 초기화 실패 ({e!r}). CPU로 폴백합니다.')
            return AerSimulator(), 'CPU'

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
            shots = 1000,
            use_gpu: bool = False,
    ):
        """
        전달받은 양자 회로를 실행합니다. simulator=True 이면 로컬 AerSimulator에서,
        아니면 IBM Quantum 하드웨어에서 실행합니다. 여러개의 양자회로를 받으면 배치 처리합니다.
        :param qcs: 실행하고자 하는 양자 회로
        :param simulator: True 이면 로컬 시뮬레이터(AerSimulator)에서 실행. False 이면 IBM QPU.
        :param qc_optimization_level: 최적화 단계 0~3
        :param shots: 시도 횟수
        :param use_gpu: True 이면 로컬 시뮬레이터에서 NVIDIA GPU 가속을 사용합니다. (qiskit-aer-gpu 필요)
        :return: [(metrics, result)]
        """
        if len(qcs) == 0:
            logger.debug('전달받은 회로가 없습니다.')
            return None

        max_required_qubits = max(qc.num_qubits for qc in qcs)

        if simulator:
            return self._run_local(qcs, max_required_qubits, qc_optimization_level, shots, use_gpu)
        return self._run_ibm(qcs, max_required_qubits, qc_optimization_level, shots)

    def _run_local(
            self,
            qcs: list[QuantumCircuit],
            max_required_qubits: int,
            qc_optimization_level: int,
            shots: int,
            use_gpu: bool = False,
    ):
        """
        로컬 AerSimulator에서 회로를 실행합니다. IBM 인증 정보가 필요하지 않습니다.
        use_gpu=True 이면 NVIDIA GPU 가속(device='GPU')을 시도하고, 사용 불가 시 CPU로 폴백합니다.
        """
        from qiskit_aer import AerSimulator
        from qiskit_aer.primitives import SamplerV2 as AerSamplerV2

        backend, device_label = self._build_aer_backend(use_gpu)
        logger.debug(
            f'Quantum device: {backend.name}, max_required_qubits: {max_required_qubits}, '
            f'use_simulator: True, mode: local, device: {device_label}'
        )

        isa_qcs = transpile(qcs, backend=backend, optimization_level=qc_optimization_level)

        sampler_options = None
        if device_label == 'GPU':
            sampler_options = {'backend_options': {'device': 'GPU'}}
        sampler = AerSamplerV2(options=sampler_options) if sampler_options else AerSamplerV2()
        logger.debug(f'{len(isa_qcs)}개의 양자 회로를 로컬 시뮬레이터에서 단일 job으로 실행')
        t_created = time.time()
        job = sampler.run(isa_qcs, shots=shots)
        t_running = time.time()
        primitive_result = job.result()
        t_finished = time.time()
        metric = {
            'usage': {'seconds': round(t_finished - t_running, 3)},
            'timestamps': {
                'created': t_created,
                'running': t_running,
                'finished': t_finished,
            },
        }
        return [(metric, [primitive_result[i]]) for i in range(len(isa_qcs))]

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

        # 모든 PUB을 단일 job으로 제출하여 job 오버헤드/큐잉 비용을 최소화
        sampler = SamplerV2(backend)
        logger.debug(f'{len(isa_qcs)}개의 양자 회로를 단일 job으로 제출')
        job = sampler.run(isa_qcs, shots=shots)
        primitive_result = job.result()
        metric = job.metrics()
        return [(metric, [primitive_result[i]]) for i in range(len(isa_qcs))]
