"""gauntlet.splits — purged walk-forward splitter (Phase 1 E2).

Purged walk-forward cross-validation per KUBERA_V2_DESIGN.md §4 (tiered test #1):
the timeline is cut into K+1 contiguous blocks; fold k tests on block k+1 and
trains on everything before it (expanding window), with train samples inside
the embargo gap before the test boundary purged to kill label leakage across
the boundary (López de Prado, Advances in Financial ML, ch. 7).

Pure function of the time index — deterministic, no RNG, no DB access.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_EMBARGO = pd.Timedelta(hours=24)  # 24h gap for hourly data


def purged_walk_forward_splits(
    index: pd.DatetimeIndex,
    n_folds: int = 3,
    embargo: pd.Timedelta = DEFAULT_EMBARGO,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return ``n_folds`` (train_idx, test_idx) positional-index pairs.

    Layout: ``index`` is cut into ``n_folds + 1`` near-equal contiguous blocks.
    Fold k (k = 1..n_folds) tests on block k and trains on all rows strictly
    before the test window whose timestamp is <= test_start - embargo
    (rows within the embargo gap are purged from train).

    Properties guaranteed (and tested): train/test never overlap, train is
    expanding across folds, test windows are disjoint, contiguous and ordered,
    output is deterministic.

    Raises ValueError on an unsorted index, n_folds < 1, or when any fold
    would end up with an empty train or test set.
    """
    if n_folds < 1:
        raise ValueError(f"n_folds must be >= 1, got {n_folds}")
    if not index.is_monotonic_increasing:
        raise ValueError("index must be sorted ascending (time order)")

    n = len(index)
    # n_folds + 1 blocks: block 0 is the seed train window, blocks 1..K test.
    boundaries = np.linspace(0, n, n_folds + 2, dtype=int)

    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(1, n_folds + 1):
        test_start_pos, test_end_pos = boundaries[k], boundaries[k + 1]
        test_idx = np.arange(test_start_pos, test_end_pos)
        if len(test_idx) == 0:
            raise ValueError(
                f"fold {k}: empty test window ({n} rows / {n_folds} folds)"
            )

        test_start_ts = index[test_start_pos]
        candidate = np.arange(0, test_start_pos)  # expanding window
        # Purge: drop train rows within the embargo gap of the test boundary.
        keep = index[candidate] <= test_start_ts - embargo
        train_idx = candidate[np.asarray(keep)]
        if len(train_idx) == 0:
            raise ValueError(
                f"fold {k}: train empty after {embargo} embargo purge — "
                "index too short for this fold/embargo configuration"
            )
        folds.append((train_idx, test_idx))
    return folds
