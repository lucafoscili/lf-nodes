"""The core's sparse Viterbi decode: the dense max-product decode's path, bit for bit, whatever the transitions."""
from __future__ import annotations

import numpy as np
import pytest

from modules.utils.core import viterbi

TINY = np.finfo(np.float64).tiny


def dense(log_prob, log_trans, log_init):
    """The dense decode, every state weighed against every other at each step (librosa's ``_viterbi``, 0.11)."""
    steps, states = log_prob.shape
    value = np.zeros((steps, states))
    back = np.zeros((steps, states), dtype=np.intp)
    value[0] = log_prob[0] + log_init
    for step in range(1, steps):
        weighed = value[step - 1] + log_trans.T
        for state in range(states):
            back[step, state] = weighed[state].argmax()
            value[step, state] = log_prob[step, state] + weighed[state, back[step, state]]
    path = np.zeros(steps, dtype=np.intp)
    path[-1] = value[-1].argmax()
    for step in range(steps - 2, -1, -1):
        path[step] = back[step + 1, path[step + 1]]
    return path


def banded(states, width, rng):
    """A row-normalised band of moves at most ``width`` states apart, in log space with the dense decoders' floor."""
    near = np.abs(np.subtract.outer(np.arange(states), np.arange(states))) <= width
    trans = np.where(near, rng.uniform(0.2, 1.0, (states, states)), 0.0)
    return np.log(trans / trans.sum(axis=1, keepdims=True) + TINY)


@pytest.mark.parametrize("seed", range(6))
def test_decode_is_the_dense_path_over_banded_moves(seed):
    rng = np.random.default_rng(seed)
    states, steps = 40, 120
    log_trans = banded(states, 3, rng)
    # Sparse evidence: most states unlikely at each step, as a pitch tracker's candidates are
    prob = np.where(rng.random((steps, states)) < 0.1, rng.random((steps, states)), 0.0)
    log_prob = np.log(prob + TINY)
    log_init = np.log(np.full(states, 1 / states))
    assert np.array_equal(viterbi.decode(log_prob, log_trans, log_init), dense(log_prob, log_trans, log_init))


def test_decode_takes_a_move_outside_the_reach_when_the_evidence_leaves_no_other():
    """Evidence that jumps further than any move reaches: the only path leaves the band, through the floor."""
    states = 30
    log_trans = banded(states, 2, np.random.default_rng(7))
    prob = np.zeros((6, states))
    prob[:3, 4] = 1.0
    prob[3:, 25] = 1.0
    log_prob = np.log(prob + TINY)
    log_init = np.log(np.full(states, 1 / states))
    path = viterbi.decode(log_prob, log_trans, log_init)
    assert np.array_equal(path, dense(log_prob, log_trans, log_init))
    assert list(path) == [4, 4, 4, 25, 25, 25]


def test_decode_breaks_ties_to_the_lowest_state_as_the_dense_decode_does():
    states = 12
    log_trans = banded(states, 1, np.random.default_rng(3))
    log_trans = np.log(np.where(np.exp(log_trans) > 2 * TINY, 1.0, 0.0) + TINY)  # unnormalised, equal moves
    log_prob = np.zeros((8, states))  # every state as likely at every step
    log_init = np.zeros(states)
    assert np.array_equal(viterbi.decode(log_prob, log_trans, log_init), dense(log_prob, log_trans, log_init))


def test_decode_weighs_every_state_where_a_move_outside_the_reach_only_ties():
    """From state 1 the best reachable move to 2 ties with the floor's move from state 0: the dense decode takes the
    lower, 0, so the tie must be weighed against every state."""
    log_trans = np.array([[-1.0, -1.0, -4.0], [-4.0, -1.0, -1.0], [-4.0, -4.0, -1.0]])
    log_prob = np.array([[0.0, -3.0, -50.0], [-50.0, -50.0, 0.0]])
    log_init = np.zeros(3)
    path = viterbi.decode(log_prob, log_trans, log_init)
    assert np.array_equal(path, dense(log_prob, log_trans, log_init)) and list(path) == [0, 2]


@pytest.mark.parametrize("where", ["log_prob", "log_trans", "log_init"])
def test_decode_refuses_a_nan(where):
    """A NaN voids the bound the sparse decode rests on (a NaN transition made its path all zeros), so it says so."""
    inputs = {"log_prob": np.zeros((4, 3)), "log_trans": np.log(np.full((3, 3), 1 / 3)), "log_init": np.zeros(3)}
    inputs[where].flat[1] = np.nan
    with pytest.raises(ValueError, match=f"{where} holds a NaN"):
        viterbi.decode(inputs["log_prob"], inputs["log_trans"], inputs["log_init"])


@pytest.mark.parametrize("seed", range(3))
def test_decode_is_the_dense_path_over_dense_moves(seed):
    rng = np.random.default_rng(seed)
    states, steps = 15, 50
    trans = rng.random((states, states))
    log_trans = np.log(trans / trans.sum(axis=1, keepdims=True))
    log_prob = np.log(rng.random((steps, states)))
    log_init = np.log(rng.dirichlet(np.ones(states)))
    assert np.array_equal(viterbi.decode(log_prob, log_trans, log_init), dense(log_prob, log_trans, log_init))


def test_decode_of_one_step_and_of_none():
    log_trans = np.log(np.full((3, 3), 1 / 3))
    assert list(viterbi.decode(np.log([[0.2, 0.5, 0.3]]), log_trans, np.zeros(3))) == [1]
    assert viterbi.decode(np.zeros((0, 3)), log_trans, np.zeros(3)).size == 0


def test_decode_refuses_shapes_that_do_not_agree():
    with pytest.raises(ValueError, match="log_trans must be"):
        viterbi.decode(np.zeros((4, 3)), np.zeros((2, 2)), np.zeros(3))
