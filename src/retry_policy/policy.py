import random
from dataclasses import dataclass, field
from typing import Callable, List, Tuple, Type


class RetriesExhaustedError(Exception):
    """Levantada quando todas as tentativas se esgotam; encadeia a ultima
    excecao real via `__cause__`."""


@dataclass
class AttemptLog:
    attempt_number: int
    succeeded: bool
    exception: Exception = None
    sleep_before_next: float = 0.0


class RetryPolicy:
    """Motor de politica de retentativas com backoff exponencial e jitter,
    distinguindo excecoes retentaveis de permanentes -- o mesmo padrao
    usado por SDKs de nuvem (ex: boto3, clientes gRPC) para lidar com
    falhas transitorias de rede sem martelar um servico ja sobrecarregado.

    - `retryable_exceptions`: tupla de tipos de excecao que justificam uma
      nova tentativa (ex: timeout de rede); qualquer outra excecao e
      propagada imediatamente, sem retry, pois repetir uma chamada que
      falhou por erro de validacao, por exemplo, nunca teria sucesso.
    - O atraso entre tentativas cresce exponencialmente
      (`base_delay * (multiplier ** tentativa)`), limitado por
      `max_delay`, com jitter aleatorio para evitar que varios clientes
      retentem exatamente no mesmo instante (thundering herd).
    """

    def __init__(
        self,
        max_attempts: int,
        retryable_exceptions: Tuple[Type[Exception], ...],
        base_delay: float = 1.0,
        multiplier: float = 2.0,
        max_delay: float = 60.0,
        jitter_ratio: float = 0.1,
        sleep_fn: Callable[[float], None] = None,
        rng: random.Random = None,
    ):
        self._max_attempts = max_attempts
        self._retryable_exceptions = retryable_exceptions
        self._base_delay = base_delay
        self._multiplier = multiplier
        self._max_delay = max_delay
        self._jitter_ratio = jitter_ratio
        self._sleep_fn = sleep_fn or (lambda seconds: None)
        self._rng = rng or random.Random()

    def _compute_delay(self, attempt_number: int) -> float:
        raw_delay = min(self._base_delay * (self._multiplier ** (attempt_number - 1)), self._max_delay)
        jitter = raw_delay * self._jitter_ratio
        return raw_delay + self._rng.uniform(-jitter, jitter)

    def execute(self, operation: Callable[[], object]) -> Tuple[object, List[AttemptLog]]:
        """Executa `operation`, retentando em caso de excecao retentavel,
        ate `max_attempts` tentativas. Retorna (resultado, log_de_tentativas).
        Levanta `RetriesExhaustedError` se todas as tentativas falharem, ou
        propaga imediatamente uma excecao nao retentavel."""
        log: List[AttemptLog] = []

        for attempt_number in range(1, self._max_attempts + 1):
            try:
                result = operation()
                log.append(AttemptLog(attempt_number=attempt_number, succeeded=True))
                return result, log
            except self._retryable_exceptions as exc:
                is_last_attempt = attempt_number == self._max_attempts
                if is_last_attempt:
                    log.append(AttemptLog(attempt_number=attempt_number, succeeded=False, exception=exc))
                    raise RetriesExhaustedError(
                        f"todas as {self._max_attempts} tentativas falharam"
                    ) from exc
                delay = self._compute_delay(attempt_number)
                log.append(
                    AttemptLog(attempt_number=attempt_number, succeeded=False, exception=exc, sleep_before_next=delay)
                )
                self._sleep_fn(delay)
            except Exception:
                raise  # excecao nao retentavel: propaga imediatamente, sem consumir tentativas

        raise RetriesExhaustedError("todas as tentativas falharam")  # inalcancavel, guarda de seguranca
