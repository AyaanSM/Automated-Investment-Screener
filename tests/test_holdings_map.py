import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import holdings_map


def test_correlation_map_puts_lookalikes_close():
    names = ["A", "B", "C"]
    corr = pd.DataFrame([[1, 0.9, 0], [0.9, 1, 0], [0, 0, 1]], index=names, columns=names)
    spots = holdings_map.correlation_map(corr)

    def distance(a, b):
        return np.hypot(*(spots.loc[a] - spots.loc[b]))

    # Three points always fit on a flat map, so the distances are exact here.
    assert distance("A", "B") == pytest.approx(np.sqrt(2 * 0.1))
    assert distance("A", "C") == pytest.approx(np.sqrt(2))


def test_keep_apart_leaves_dots_touching_at_most():
    spots = pd.DataFrame({"x": [0.0, 1.0, 50.0], "y": [0.0, 0.0, 0.0]}, index=["A", "B", "C"])
    moved = holdings_map.keep_apart(spots, pd.Series(5.0, index=spots.index))
    assert np.hypot(*(moved.loc["A"] - moved.loc["B"])) == pytest.approx(10)
    assert moved.loc["C"].tolist() == [50, 0]
