import random
from abc import ABC, abstractmethod
import numpy as np

class FactoringAlgorithm(ABC):
    @staticmethod
    def gcd(a: int, b: int)->int:
        '''
        방향키a 와 b의 최대 공약수를 얻습니다. 시간 복잡도는 O(L^3)입니다.
        :param a:
        :param b:
        :return:
        '''
        return np.gcd(a, b)

    @staticmethod
    def get_bits_cnt(n: int)->int:
        return n.bit_length()

    @abstractmethod
    def find_order(self, a: int, N: int)->int:
        """
        a^r = 1 (mod N)을 만족하는 위수 r을 찾습니다.
        :param a:
        :param N:
        :return:
        """
        pass

    def _get_factor(self, N: int) -> int:
        """
        N의 인수를 반환합니다.
        :param N:
        :return:
        """
        if N < 4:
            return N
        if N % 2 == 0:  # 짝수이면 인수 2 반환
            return 2

        tried = set()
        max_attempts = 4 * self.get_bits_cnt(N)
        for _ in range(max_attempts):
            a = random.randrange(2, N - 1)
            if a in tried:
                continue
            tried.add(a)

            g = self.gcd(a, N)
            if g > 1:
                return g

            r = self.find_order(a, N)
            if r is None or r % 2 != 0:
                continue
            x = pow(a, r // 2, N)
            if x == N - 1:  # trivial 케이스
                continue
            for cand in (self.gcd(x - 1, N), self.gcd(x + 1, N)):
                cand = int(cand)
                if 1 < cand < N:
                    return cand

        return N

    def factor(self, N: int) -> list[int]:
        if N < 2:
            return []

        result: list[int] = []
        stack = [N]
        while stack:
            n = stack.pop()
            if n == 1:
                continue
            d = self._get_factor(n)
            if d == n: # 더이상 분해 불가능할 시
                result.append(n)
                continue
            stack.append(d)
            stack.append(n // d)

        result.sort()
        return result