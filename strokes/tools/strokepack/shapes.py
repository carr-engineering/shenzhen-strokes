"""The stroke shape model: clusters of alike strokes, each with a mean and its main directions of change.

A stroke is coded as its cluster, whole-number amounts of that cluster's directions, and a position.
Errors across the edge count fully, errors along it (which the eye cannot see) only a little, except
at corners and tips.
"""
from __future__ import annotations

import numpy as np

import shape

POINTS = 2 * shape.SIDE + shape.MED
ALONG, MEDIAN = 0.25, 0.3


def frames(mu):
    """Per point 2x2 weighting around a mean stroke."""
    out = np.empty((POINTS, 2, 2))
    S = shape.SIDE
    for a, b in ((0, S), (S, 2 * S), (2 * S, POINTS)):
        m = mu[a:b]
        d = np.gradient(m, axis=0)
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
        n = np.stack([-d[:, 1], d[:, 0]], 1)
        turn = np.zeros(len(m))
        e = np.diff(m, axis=0)
        h = np.arctan2(e[:, 1], e[:, 0])
        turn[1:-1] = np.abs((np.diff(h) + np.pi) % (2 * np.pi) - np.pi)
        turn[[0, -1]] = 1.5
        along = np.clip(ALONG + 1.1 * turn, 0, 1)[:, None, None]
        g = MEDIAN if a == 2 * S else 1.0
        out[a:b] = g * (n[:, :, None] * n[:, None, :] + along * d[:, :, None] * d[:, None, :])
    return out


def weigh(F, Y):
    return np.einsum("nij,mnj->mni", F, Y).reshape(len(Y), -1)


PLAIN = np.eye(2)[None] * np.r_[np.ones(2 * shape.SIDE), np.full(shape.MED, MEDIAN)][:, None, None]


def across(mu, R):
    """Residuals R of strokes near mean mu, without what only slides points along the edge."""
    return np.einsum("nij,mnj->mni", frames(mu) @ np.linalg.inv(PLAIN), R)


class Cluster:
    def __init__(self, Y, D, r, cut, plain=False):
        self.mu = Y.mean(0)
        self.F = PLAIN if plain else frames(self.mu)
        Z = weigh(self.F, (Y - self.mu)[r.choice(len(Y), min(len(Y), 2500), False)])
        _, s, vt = np.linalg.svd(Z, full_matrices=False)
        sd = s / np.sqrt(len(Z))
        m = max(1, int((sd > D * cut).sum()))
        self.B, self.sd = vt[:m], sd[:m]

    def cost(self, Y, D, share):
        """Bits to code each row of Y with this cluster, plus what the dropped directions cost in accuracy."""
        d = (Y - self.mu).reshape(len(Y), -1)
        P = d @ np.einsum("mni,nij->mnj", self.B.reshape(len(self.B), POINTS, 2), self.F).reshape(len(self.B), -1).T
        G = np.einsum("nki,nkj->nij", self.F, self.F)
        x, y = d[:, ::2], d[:, 1::2]
        rest = (x * x) @ G[:, 0, 0] + (y * y) @ G[:, 1, 1] + 2 * (x * y) @ G[:, 0, 1] - (P * P).sum(1)
        sd = np.maximum(self.sd / D, 0.2)
        return np.log2(1 + sd * 2.0).sum() + np.abs(P) @ (0.9 / D / sd) + rest * (4 / (D * D)) - np.log2(share)

    def freeze(self, D):
        """Round to what the file stores: mean, and directions scaled so that amounts are whole numbers."""
        G = np.linalg.inv(self.F)
        B = np.einsum("nij,mnj->mni", G, self.B.reshape(len(self.B), POINTS, 2)) * D
        amp = np.maximum(self.sd / D, 0.4)
        self.shift = np.clip(np.round(np.log2(amp * 2.4 / 0.45)), 0, 12).astype(int)   # step = 2^-shift units
        self.zb = np.round(B * 2.0 ** self.shift[:, None, None]).astype(int)
        self.zm = np.round(self.mu * 2).astype(int)
        self.mean = self.zm / 2.0
        self.dirs = self.zb * 2.0 ** -self.shift[:, None, None]
        A = weigh(self.F, self.dirs)
        self.inv = np.linalg.pinv(A.T)

    def amounts(self, Y):
        P = weigh(self.F, Y - self.mean) @ self.inv.T
        return (np.sign(P) * np.floor(np.abs(P) + 0.42)).astype(int)      # small amounts lean to zero

    def rebuild(self, q):
        return np.einsum("im,mnk->ink", q.astype(float), self.dirs) + self.mean


def nearest(X, M, D):
    share = 1 / len(M)
    return np.stack([m.cost(X, D, share) for m in M], 1).argmin(1)


def train(X, k, D, cut=0.4, rounds=5, sample=12000, seed=0, plain=False):
    r = np.random.default_rng(seed)
    Xs = X[r.choice(len(X), min(sample, len(X)), False)]
    Z = Xs[:, ::4].reshape(len(Xs), -1)
    C = Z[r.choice(len(Z), k, False)]
    for _ in range(10):
        a = np.argmin((Z**2).sum(1)[:, None] - 2 * Z @ C.T + (C**2).sum(1), 1)
        C = np.array([Z[a == j].mean(0) if (a == j).any() else Z[r.integers(len(Z))] for j in range(k)])
    for _ in range(rounds):
        keep = [j for j in range(a.max() + 1) if (a == j).sum() >= 40]
        M = [Cluster(Xs[a == j], D, r, cut, plain) for j in keep]
        share = [(a == j).mean() for j in keep]
        a = np.stack([m.cost(Xs, D, s) for m, s in zip(M, share)], 1).argmin(1)
    a = np.concatenate([np.stack([m.cost(X[i: i + 8000], D, s) for m, s in zip(M, share)], 1).argmin(1)
                        for i in range(0, len(X), 8000)])
    _, a = np.unique(a, return_inverse=True)
    M = [Cluster(X[a == j], D, r, cut, plain) for j in range(a.max() + 1)]
    for m in M:
        m.freeze(D)
    return M, a
