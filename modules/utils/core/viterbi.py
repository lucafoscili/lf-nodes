"""The most likely state path of a hidden Markov model whose transitions are sparse, decoded in log space.

A dense max-product decode weighs every state against every other at each step, ``S * S`` sums a step. Most models'
transitions reach a few states each (a pitch tracker's move a few bins at most), so ``decode`` weighs only the states a
transition reaches, and the rest only when they could matter: every transition outside a state's reach holds the
matrix's smallest entry, ``floor``, so none of them can beat the best reachable one while the best previous value plus
``floor`` stays below it; a state where that does not hold is weighed against all, as a dense decode does. The path is
the dense decode's own, bit for bit: the same sums in the same order, the lowest state taken on a tie. A NaN would void
that bound, and is refused.

Owns: decoding a hidden Markov model's most likely state path over sparse transitions (decode).
"""
from __future__ import annotations

import numpy as np


def decode(log_prob: np.ndarray, log_trans: np.ndarray, log_init: np.ndarray) -> np.ndarray:
    """The most likely state at each step of ``log_prob`` (shape ``(steps, states)``, each step's log-likelihood of each
    state), with ``log_trans[i, j]`` the log probability of moving from state ``i`` to ``j`` and ``log_init`` the first
    step's log prior. Equal to a dense max-product decode's path, ties going to the lowest state, in time and memory
    that grow with the transitions above the matrix's smallest entry rather than with ``states * states``. Refused
    where the shapes disagree or any input holds a NaN."""
    log_prob = np.asarray(log_prob, dtype=np.float64)
    log_trans = np.asarray(log_trans, dtype=np.float64)
    steps, states = log_prob.shape
    if log_trans.shape != (states, states) or np.shape(log_init) != (states,):
        raise ValueError(f"log_trans must be ({states}, {states}) and log_init ({states},) for {states} states, "
                         f"not {log_trans.shape} and {np.shape(log_init)}.")
    for name, values in (("log_prob", log_prob), ("log_trans", log_trans), ("log_init", log_init)):
        if np.isnan(values).any():
            raise ValueError(f"{name} holds a NaN, which no state path can be weighed against.")
    if steps == 0:
        return np.empty(0, dtype=np.intp)
    floor = log_trans.min()
    reach = log_trans > floor
    width = max(1, int(reach.sum(axis=0).max()))
    # Each state's sources in rising order, padded with -inf moves from state 0, which never win
    sources = np.zeros((states, width), dtype=np.intp)
    weights = np.full((states, width), -np.inf)
    for state in range(states):
        (found,) = np.nonzero(reach[:, state])
        sources[state, :found.size] = found
        weights[state, :found.size] = log_trans[found, state]
    rows = np.arange(states)
    back = np.empty((steps, states), dtype=np.uint16 if states <= np.iinfo(np.uint16).max else np.intp)
    value = log_prob[0] + log_init
    for step in range(1, steps):
        weighed = value[sources] + weights
        best_source = weighed.argmax(axis=1)
        best = weighed[rows, best_source]
        back[step] = sources[rows, best_source]
        # States the moves from outside their reach could beat or tie: weighed against every state, as a dense decode
        for state in np.flatnonzero(best <= value.max() + floor):
            every = value + log_trans[:, state]
            back[step, state] = source = every.argmax()
            best[state] = every[source]
        value = log_prob[step] + best
    path = np.empty(steps, dtype=np.intp)
    path[-1] = value.argmax()
    for step in range(steps - 1, 0, -1):
        path[step - 1] = back[step, path[step]]
    return path
