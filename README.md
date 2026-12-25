# Retry Policy Engine

Motor de politica de retentativas com backoff exponencial e jitter,
distinguindo excecoes retentaveis (falhas transitorias) de permanentes —
o mesmo padrao usado por SDKs de nuvem (boto3, clientes gRPC) para lidar
com falhas de rede sem sobrecarregar ainda mais um servico ja instavel.

## Funcionalidades

- `RetryPolicy(max_attempts, retryable_exceptions, ...)`: define quantas
  tentativas fazer e quais tipos de excecao justificam uma nova
  tentativa.
- `execute(operacao)`: executa a operacao, retentando automaticamente em
  caso de excecao retentavel, com atraso crescente entre tentativas;
  propaga imediatamente qualquer excecao fora da lista de retentaveis
  (sem consumir tentativas, pois repetir nao ajudaria); levanta
  `RetriesExhaustedError` (encadeando a excecao original via `__cause__`)
  se todas as tentativas se esgotarem.
- Backoff exponencial com jitter: o atraso cresce como
  `base_delay * multiplier^tentativa`, limitado por `max_delay`, com uma
  variacao aleatoria (jitter) para evitar que multiplos clientes
  retentem exatamente no mesmo instante (thundering herd).
- Log completo de tentativas (`AttemptLog`), util para diagnosticar
  falhas intermitentes.

## Problema resolvido / Arquitetura

Chamadas de rede falham por motivos transitorios (timeout, instabilidade
momentanea) que frequentemente se resolvem sozinhos com uma nova
tentativa — mas retentar erros permanentes (ex: credenciais invalidas,
payload malformado) apenas desperdica recursos sem nunca ter sucesso.
Este motor separa esses dois casos explicitamente pela lista de
`retryable_exceptions`. O backoff exponencial com jitter evita o
problema classico de "thundering herd": se centenas de clientes falharem
ao mesmo tempo (ex: o servico caiu por um instante) e todos retentarem
exatamente apos o mesmo atraso fixo, eles martelariam o servico de novo
simultaneamente assim que ele voltasse; o jitter aleatorio espalha essas
tentativas no tempo.

- `src/retry_policy/policy.py` — `RetryPolicy.execute`: loop de
  tentativas com `sleep_fn` e `rng` injetaveis para testes
  deterministicos (sem depender de tempo real ou aleatoriedade real).

## Instalacao

```powershell
pip install -r requirements.txt
```

## Uso

```python
import time
from retry_policy.policy import RetryPolicy, RetriesExhaustedError

policy = RetryPolicy(
    max_attempts=5,
    retryable_exceptions=(ConnectionError, TimeoutError),
    base_delay=1.0,
    sleep_fn=time.sleep,
)

try:
    resultado, log = policy.execute(lambda: chamar_api_externa())
except RetriesExhaustedError as e:
    print("desistiu apos todas as tentativas:", e.__cause__)
```

## Testes

```powershell
pytest -v
```

8 testes cobrindo sucesso na primeira tentativa, sucesso apos
retentativas, esgotamento de tentativas, propagacao imediata de erro
nao-retentavel, crescimento exponencial do atraso, limite maximo de
atraso e variacao do jitter dentro dos limites esperados.

## Limitacoes conhecidas

- Sincrono: nao oferece uma variante assincrona (`async`/`await`) para
  codigo baseado em `asyncio`.
- Nao implementa um circuit breaker integrado (ver o projeto separado
  `circuit-breaker-lib`) para parar de tentar completamente quando um
  servico esta consistentemente fora do ar, em vez de apenas espacar as
  tentativas.

## Licenca

MIT
