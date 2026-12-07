"""Empirical false-lock calibration for integer scores and score >= gate."""
import math
import numpy as np


def gate_for_scores(scores, rate):
    """Lowest integer gate meeting the rate on calibration negatives.

    Ties are rejected together. This bounds the observed calibration rate,
    not the false-lock probability on unseen frames.
    """
    if not math.isfinite(rate) or not 0 <= rate <= 1:
        raise ValueError('false-lock rate must be finite and between 0 and 1')
    scores = np.asarray(scores).reshape(-1)
    if not len(scores):
        raise ValueError('calibration requires subject-free samples without ignore regions')
    if not np.isfinite(scores).all() or not np.equal(scores, np.floor(scores)).all():
        raise ValueError('expected finite integer scores')
    ordered = np.sort(scores)[::-1]
    allowed = math.floor(rate * len(ordered))
    return int(ordered[-1]) if allowed == len(ordered) else int(ordered[allowed]) + 1
