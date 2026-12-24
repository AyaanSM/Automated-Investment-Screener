"""Math for drawing holdings as a map, where ones that move together sit close. No Streamlit."""

import numpy as np
import pandas as pd


def correlation_map(corr_matrix):
    """Place each holding on a flat map (columns x and y) so that ones moving together sit close.

    Classical multidimensional scaling on the usual correlation distance, sqrt(2 * (1 - r)). Two
    dimensions can't hold every distance exactly, so read the map as a picture, not a measurement.
    """
    distance = 2 * (1 - corr_matrix.to_numpy(dtype=float))  # already squared
    centered = -0.5 * (
        distance - distance.mean(axis=0) - distance.mean(axis=1, keepdims=True) + distance.mean()
    )
    values, vectors = np.linalg.eigh(centered)
    points = vectors[:, -2:][:, ::-1] * np.sqrt(np.clip(values[-2:][::-1], 0, None))
    # An axis can come out mirrored on another machine. Pin its direction so the picture stays put.
    points *= np.where(points[np.abs(points).argmax(axis=0), [0, 1]] < 0, -1, 1)
    return pd.DataFrame(points, index=corr_matrix.index, columns=["x", "y"])


def keep_apart(spots, radius):
    """Nudge overlapping dots until they only touch, so that every name stays readable."""
    points, sizes = spots.to_numpy(copy=True), radius.reindex(spots.index).to_numpy()
    for _ in range(60):
        for a in range(len(points)):
            for b in range(a):
                gap = points[a] - points[b]
                distance = max(np.hypot(*gap), 1e-6)
                overlap = sizes[a] + sizes[b] - distance
                if overlap > 0:
                    points[a] += gap / distance * overlap / 2
                    points[b] -= gap / distance * overlap / 2
    return pd.DataFrame(points, index=spots.index, columns=spots.columns)
