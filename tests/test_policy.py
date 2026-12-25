import random

import pytest

from retry_policy.policy import RetryPolicy, RetriesExhaustedError


class TransientError(Exception):
    pass


class PermanentError(Exception):
    pass


def test_succeeds_on_first_attempt_without_retry():
    policy = RetryPolicy(max_attempts=3, retryable_exceptions=(TransientError,))
    result, log = policy.execute(lambda: "sucesso")
    assert result == "sucesso"
    assert len(log) == 1
    assert log[0].succeeded is True


def test_retries_on_transient_error_then_succeeds():
    attempts = {"count": 0}

    def flaky_operation():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise TransientError("falha temporaria")
        return "sucesso"

    sleeps = []
    policy = RetryPolicy(
        max_attempts=5,
        retryable_exceptions=(TransientError,),
        base_delay=1.0,
        sleep_fn=lambda s: sleeps.append(s),
        rng=random.Random(0),
    )
    result, log = policy.execute(flaky_operation)

    assert result == "sucesso"
    assert attempts["count"] == 3
    assert len(log) == 3
    assert len(sleeps) == 2  # dormiu entre as duas primeiras tentativas falhas


def test_exhausting_all_retries_raises_retries_exhausted_error():
    policy = RetryPolicy(max_attempts=3, retryable_exceptions=(TransientError,), base_delay=0.01, rng=random.Random(0))

    def always_fails():
        raise TransientError("sempre falha")

    with pytest.raises(RetriesExhaustedError) as exc_info:
        policy.execute(always_fails)
    assert isinstance(exc_info.value.__cause__, TransientError)


def test_non_retryable_exception_propagates_immediately():
    attempts = {"count": 0}

    def operation():
        attempts["count"] += 1
        raise PermanentError("erro de validacao, nunca vai funcionar")

    policy = RetryPolicy(max_attempts=5, retryable_exceptions=(TransientError,))
    with pytest.raises(PermanentError):
        policy.execute(operation)
    assert attempts["count"] == 1  # nao tentou de novo


def test_delay_grows_exponentially_between_attempts():
    delays = []
    policy = RetryPolicy(
        max_attempts=4,
        retryable_exceptions=(TransientError,),
        base_delay=1.0,
        multiplier=2.0,
        jitter_ratio=0.0,  # desliga jitter para comparacao exata
        sleep_fn=lambda s: delays.append(s),
    )

    def always_fails():
        raise TransientError()

    with pytest.raises(RetriesExhaustedError):
        policy.execute(always_fails)

    assert delays == [1.0, 2.0, 4.0]


def test_delay_is_capped_at_max_delay():
    delays = []
    policy = RetryPolicy(
        max_attempts=5,
        retryable_exceptions=(TransientError,),
        base_delay=10.0,
        multiplier=10.0,
        max_delay=20.0,
        jitter_ratio=0.0,
        sleep_fn=lambda s: delays.append(s),
    )

    def always_fails():
        raise TransientError()

    with pytest.raises(RetriesExhaustedError):
        policy.execute(always_fails)

    assert all(d <= 20.0 for d in delays)


def test_attempt_log_records_each_attempt_outcome():
    attempts = {"count": 0}

    def flaky_operation():
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise TransientError()
        return "ok"

    policy = RetryPolicy(max_attempts=3, retryable_exceptions=(TransientError,), base_delay=0.01)
    _, log = policy.execute(flaky_operation)

    assert log[0].succeeded is False
    assert isinstance(log[0].exception, TransientError)
    assert log[1].succeeded is True


def test_jitter_keeps_delay_within_expected_bounds():
    policy = RetryPolicy(
        max_attempts=2,
        retryable_exceptions=(TransientError,),
        base_delay=10.0,
        jitter_ratio=0.5,
        rng=random.Random(1),
    )
    delay = policy._compute_delay(attempt_number=1)
    assert 5.0 <= delay <= 15.0
