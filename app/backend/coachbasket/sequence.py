"""Modèle séquentiel (GRU) sur la séquence de squelettes d'un tir. PyTorch est optionnel."""
import numpy as np

from .config import KEY_JOINTS, L_AN, L_EL, L_HIP, L_KN, L_SH, L_WR, R_AN, R_EL, R_HIP, R_KN, R_SH, R_WR
from .geometry import angle

SEQ_LEN = 48
N_FEATURES = len(KEY_JOINTS) * 2 + 4


def sequence_features(kp):
    """kp : (N,33,3) en px -> (SEQ_LEN, N_FEATURES) centré sur le bassin, à l'échelle du tronc."""
    xy = np.asarray(kp, dtype=np.float32)[..., :2]
    mid_hip = (xy[:, L_HIP] + xy[:, R_HIP]) / 2
    mid_sh = (xy[:, L_SH] + xy[:, R_SH]) / 2
    torso = np.nanmedian(np.linalg.norm(mid_sh - mid_hip, axis=1))
    torso = torso if torso and np.isfinite(torso) and torso > 0 else 1.0
    pts = (xy[:, KEY_JOINTS] - mid_hip[:, None, :]) / torso
    pts[..., 1] *= -1  # y vers le haut
    angs = np.stack([
        angle(xy[:, R_SH], xy[:, R_EL], xy[:, R_WR]), angle(xy[:, L_SH], xy[:, L_EL], xy[:, L_WR]),
        angle(xy[:, R_HIP], xy[:, R_KN], xy[:, R_AN]), angle(xy[:, L_HIP], xy[:, L_KN], xy[:, L_AN]),
    ], axis=1) / 180.0
    f = np.concatenate([pts.reshape(len(xy), -1), angs], axis=1)
    # interpolation des trous, puis rééchantillonnage
    for j in range(f.shape[1]):
        col = f[:, j]
        ok = np.isfinite(col)
        f[:, j] = np.interp(np.arange(len(col)), np.where(ok)[0], col[ok]) if ok.any() else 0.0
    if len(f) == 1:
        f = np.repeat(f, 2, axis=0)
    x_old = np.linspace(0, 1, len(f))
    x_new = np.linspace(0, 1, SEQ_LEN)
    return np.stack([np.interp(x_new, x_old, f[:, j]) for j in range(f.shape[1])], axis=1).astype(np.float32)


def build_network(n_classes, hidden=64):
    import torch.nn as nn

    class GRUClassifier(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(N_FEATURES, hidden, num_layers=2, batch_first=True, dropout=0.2, bidirectional=True)
            self.head = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Dropout(0.2), nn.Linear(hidden, n_classes))

        def forward(self, x):
            out, _ = self.gru(x)
            return self.head(out.mean(dim=1))

    return GRUClassifier()


class SequenceModel:
    def __init__(self, net, classes, version, mean, std):
        self.net, self.classes, self.version = net, classes, version
        self.mean, self.std = np.asarray(mean, np.float32), np.asarray(std, np.float32)

    @classmethod
    def load(cls, path):
        import torch
        ck = torch.load(path, map_location="cpu", weights_only=False)
        net = build_network(len(ck["classes"]), ck.get("hidden", 64))
        net.load_state_dict(ck["state_dict"])
        net.eval()
        return cls(net, ck["classes"], ck.get("version", "sequence"), ck["mean"], ck["std"])

    def predict_proba(self, kp):
        import torch
        x = (sequence_features(kp) - self.mean) / self.std
        with torch.no_grad():
            p = torch.softmax(self.net(torch.from_numpy(x[None])), dim=1)[0].numpy()
        return {c: round(float(v), 3) for c, v in zip(self.classes, p)}
