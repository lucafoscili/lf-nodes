# Next release

Changes after [LF Nodes 5.4.0](5.4.0.md).

## Faster

- **Speech transcribe and Speech match** read a recording's prosody about four times
  faster, to the same numbers. librosa's pyin decoded its 870 pitch and voicing
  states densely, nine tenths of a reading; it now decodes through the core's
  sparse Viterbi, which weighs only the pitches a step can reach and finds the
  very same path. A library of 2,237 lines (5.7 hours of speech) went from 71
  minutes of prosody to 18, each of the 1,080 readings kept from before unchanged.

## Core

- `modules.utils.core.viterbi.decode`: a hidden Markov model's most likely state
  path over sparse transitions, bit for bit the dense max-product decode's path
  (ties to the lowest state), numpy alone; an input holding a NaN is refused.
