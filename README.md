# 소인수분해 시뮬레이터
```
    ███████╗ █████╗  ██████╗████████╗ ██████╗ ██████╗
    ██╔════╝██╔══██╗██╔════╝╚══██╔══╝██╔═══██╗██╔══██╗
    █████╗  ███████║██║        ██║   ██║   ██║██████╔╝
    ██╔══╝  ██╔══██║██║        ██║   ██║   ██║██╔══██╗
    ██║     ██║  ██║╚██████╗   ██║   ╚██████╔╝██║  ██║
    ╚═╝     ╚═╝  ╚═╝ ╚═════╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝
       Quantum Factoring · Shor's Algorithm TUI
```
쇼어(Shor) 알고리즘을 이용하여 정수 `N`의 소인수분해를 수행하는 TUI 프로그램입니다.
Qiskit `AerSimulator`를 통해 로컬 컴퓨터에서 실행할 수 있으며, 설정에서 IBM Cloud API Key를
등록하면 실제 IBM Quantum QPU에서도 실행됩니다.

![메인 화면](images/main.png)


## 설치 방법

Python 3.14 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
# 의존성 설치
uv sync

# 실행
uv run python main.py
```

### NVIDIA GPU 가속 (선택)

로컬 시뮬레이터에서 CUDA 가속을 사용하려면 `gpu` extras를 설치합니다.

```bash
uv sync --extra gpu
```

설치 후 설정 화면에서 **NVIDIA GPU 가속 사용** 스위치를 켜면 적용됩니다.

## 사용법

```bash
uv run python main.py
```

메인 메뉴에서 방향키(↑/↓)로 항목을 이동하고 `Enter`로 선택, `q`로 종료합니다.

- **실행**: 분해할 정수 `N`을 입력하면 쇼어 알고리즘으로 소인수분해를 수행합니다.
  진행되는 동안 양자회로 생성, QPU/시뮬레이터 실행, 위수(order) 추출 과정이 로그로
  표시됩니다.
- **설정**: IBM Cloud API Key, 실행 모드, 양자 회로 파라미터를 조정합니다.
  설정은 `~/.factoring_program/config.json`에 저장됩니다.

### 설정 항목
![설정 화면](images/settings.png)


| 항목 | 설명                                      |
| --- |-----------------------------------------|
| `IBM API Key` | IBM Cloud API 토큰. 값이 있으면 실제 QPU에서 실행 가능 |
| `로컬 시뮬레이터` | 켜면 `AerSimulator`로 실행, 끄면 IBM QPU로 제출   |
| `NVIDIA GPU 가속` | 로컬 시뮬레이터에서 `qiskit-aer-gpu` 사용          |
| `Phase threshold` | 이 값 이하의 회전(P) 게이트는 무시하여 회로 단순화          |
| `최대 비트 수` | 분해 대상 `N`의 최대 허용 비트 수                   |

IBM QPU를 사용하려면 [IBM Quantum Platform](https://quantum.ibm.com/)에서 발급받은
API 토큰을 설정에 입력하고 **로컬 시뮬레이터** 스위치를 끄면 됩니다.

## 쇼어 알고리즘 구현

쇼어 알고리즘은 $N$의 소인수를 $O((\log N)^3)$ 시간에 찾는 양자 알고리즘이며,
핵심 부품은 **주기(위수) 찾기(order finding)** 입니다.

핵심 관계식:

$$
a^r \equiv 1 \pmod{N}, \quad \gcd(a, N) = 1
$$

$x = a^{r/2} \pmod{N}$ 일 때, $\gcd(x - 1,\ N)$ 과 $\gcd(x + 1,\ N)$ 이 $N$ 의 비자명 인수 후보입니다.

### 모듈 구성

- [core/factoring_class.py](core/factoring_class.py) — `FactoringAlgorithm` 추상 클래스.
  고전부(무작위 $a$ 선택, $\gcd$, $x = a^{r/2} \bmod N$ 평가, 재귀 분해)를 담당.
- [core/quantum_algorithms/quantum_factoring.py](core/quantum_algorithms/quantum_factoring.py)
  — `QuantumFactoringAlgorithm`. 양자부(위수 찾기 회로 구성 및 실행)를 담당.
- [core/quantum_algorithms/phase_estimation.py](core/quantum_algorithms/phase_estimation.py)
  — 양자 위상 추정(QPE) 회로 빌더.
- [core/quantum_algorithms/qft.py](core/quantum_algorithms/qft.py) — QFT / 역 QFT 게이트.
- [core/quantum_runtime.py](core/quantum_runtime.py) — 로컬 `AerSimulator` 또는 IBM
  `SamplerV2`로 회로를 제출하는 실행기.

### 전체 흐름

1. **고전 분해 루프** — `FactoringAlgorithm.factor`에서 스택 기반으로 $N$을 반복 분해합니다.
2. **인수 1회 탐색** — `_get_factor(N)`:
   1. $N$이 짝수/자명수이면 즉시 반환.
   2. 무작위 $a \in [2,\ N-1)$ 를 뽑아 $\gcd(a, N) > 1$ 이면 그대로 인수로 반환.
   3. 아니면 `find_order(a, N)`으로 양자 위수 탐색.
   4. 반환된 $r$이 짝수이고 $a^{r/2} \not\equiv -1 \pmod{N}$ 이면
      $\gcd(a^{r/2} \pm 1,\ N)$ 이 비자명 인수인지 확인.
3. **양자 위수 찾기** — `QuantumFactoringAlgorithm.find_order`에서
   `_build_ordering_find_qc`로 회로를 구성하고 실행, 결과 측정값에서 위수를 추출.
4. **배치 실행** — IBM QPU의 job 오버헤드를 줄이기 위해 여러 후보 $a$에 대한
   위수 찾기 회로를 `batch_size` 단위로 묶어 하나의 job으로 제출합니다
   (`QuantumFactoringAlgorithm._get_factor`).

### 양자 회로 구성

위수 찾기는 **단위 연산자 $U_a : |x\rangle \mapsto |ax \bmod N\rangle$** 의
고유값 위상을 QPE로 추정하는 방식으로 구현했습니다.

#### 1. 모듈러 덧셈 $\phi\mathrm{ADD}(a)$

QFT 기저에서의 덧셈은 위상 게이트만으로 구현됩니다. 각 큐비트 $\text{idx}$ 에 다음 회전을
누적합니다.

$$
\phi(\text{idx}) = \sum_{k=0}^{n - \text{idx} - 1} \frac{2\pi}{2^{k+1}} \cdot a_{n-1-\text{idx}-k}
$$

여기서 $a_j$ 는 $a$ 의 $j$ 번째 비트입니다. `phase_threshold` 보다 작은 회전은
생략하여 회로를 단순화합니다
([_build_phi_add_circuit](core/quantum_algorithms/quantum_factoring.py:51)).

#### 2. 모듈러 덧셈 $\phi\mathrm{ADD}(a)\ \bmod\ N$

캐리를 감지하기 위해 ancilla 큐비트와 얽힘을 만들어
$[b + a - N] \to [b + a \pmod N]$ 을 복구합니다
([_build_phi_mod_add_circuit](core/quantum_algorithms/quantum_factoring.py:85)).
해당 회로는 Beauregard(2003) 방식을 따릅니다.

#### 3. 모듈러 곱셈 $|x\rangle \to |ax \bmod N\rangle$

$x$ 를 빅엔디언 비트로 분해하여

$$
ax \bmod N = \left( \sum_{i=0}^{n-1} x_i \cdot \bigl( a \cdot 2^{n-1-i} \bmod N \bigr) \right) \bmod N
$$

각 $x_i$ 를 제어 큐비트로 하여 사전 계산된
$\text{partial} = (a \cdot 2^{n-1-i}) \bmod N$ 을 누적 합산합니다.
이후 `temp_reg` 와 `input_reg` 를 swap 한 뒤, $a^{-1} \bmod N$ 을 이용해
`temp_reg` 를 초기 상태로 되돌립니다
([_build_modular_gate](core/quantum_algorithms/quantum_factoring.py:156)).

#### 4. 양자 위상 추정 (QPE)

정밀도 큐비트 수는

$$
t = \lceil \log_2 N \rceil + \left\lceil \log_2 \left( 2 + \frac{1}{2\varepsilon} \right) \right\rceil
$$

로 설정합니다 ($\varepsilon$ 은 최소 오류율, 기본 $1/2$,
[_get_minimum_qubits_for_high_precision](core/quantum_algorithms/quantum_factoring.py:207)).
[PhaseEstimation](core/quantum_algorithms/phase_estimation.py) 가 $U_a$ 를 제어
반복 적용한 뒤 역 QFT 로 위상을 읽어냅니다.

#### 5. 연분수로 위수 추출

측정된 비트열 $y$ 에 대해 $\dfrac{y}{2^t} \approx \dfrac{s}{r}$ 이 되므로, 연분수 전개
(`Fraction(y, 2^t).limit_denominator(N)`)의 분모를 후보 $r$ 로 보고
$a^r \equiv 1 \pmod{N}$ 을 만족하는 첫 값을 반환합니다
([_extract_order_from_result](core/quantum_algorithms/quantum_factoring.py:259)).

### 실행 백엔드

[QuantumRuntime](core/quantum_runtime.py)가 `simulator` 플래그에 따라 분기합니다.

- **로컬**: `AerSimulator` (옵션으로 GPU).
- **IBM QPU**: `QiskitRuntimeService` → 가장 한가한 백엔드 선택 →
  `SamplerV2`로 회로 배치 제출. 실행 시간·큐 메트릭이 로그로 출력됩니다.
