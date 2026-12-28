"""Bandit v2 multilingual inference. Adapted from kwatcharasupat/bandit-v2
(Apache-2.0). Fixed architecture, stereo channels as a batch, bounded windows.
"""
from functools import cache
import math
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from torch import nn

WEIGHT = Path(__file__).resolve().parents[1] / "models/bandit/checkpoint-multi.ckpt"
STEMS = ("speech", "music", "sfx")


class ResidualGRU(nn.Module):
    def __init__(self):
        super().__init__()
        self.norm = nn.LayerNorm(128)
        self.rnn = nn.GRU(128, 256, batch_first=True, bidirectional=True)
        self.fc = nn.Linear(512, 128)

    def forward(self, x):
        y, _ = self.rnn(self.norm(x).flatten(0, 1))
        return (x + self.fc(y).reshape_as(x)).transpose(1, 2)


class Bandit(nn.Module):
    def __init__(self, state):
        super().__init__()
        self.register_buffer("window", state["model.stft.window"])

        def load(module, prefix):
            module.load_state_dict({k: state[f"model.{prefix}.{k}"] for k in module.state_dict()})
            return module

        self.blocks = nn.Sequential(*(load(ResidualGRU(), f"tf_model.seqband.{2*i}") for i in range(16)))
        self.encoders = nn.ModuleList()
        self.masks = nn.ModuleDict({key: nn.ModuleList() for key in STEMS})
        self.bands = []
        # Logarithmically spaced overlapping bands, from bin 1 to Nyquist.
        for i, center in enumerate(np.geomspace(1, 1024, 64)):
            weight = state[f"model.mask_estim.speech.freq_weights/{i}"].float()
            start = math.floor(center / 2**(10/64))
            self.bands.append(slice(start, start + len(weight)))
            self.register_buffer(f"weight_{i}", weight)
            width = 2 * len(weight)
            layer = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, 128))
            self.encoders.append(load(layer, f"band_split.norm_fc_modules.{i}.combined"))
            for key in STEMS:
                head = nn.Sequential(nn.LayerNorm(128), nn.Sequential(nn.Linear(128, 512), nn.Tanh()),
                                     nn.Sequential(nn.Linear(512, 2 * width), nn.GLU()))
                self.masks[key].append(load(head, f"mask_estim.{key}.norm_mlp.{i}.combined"))

    def forward(self, x):
        spec = torch.stft(x, 2048, 512, window=self.window, return_complex=True).transpose(1, 2)
        scale = self.window.norm()
        features = torch.view_as_real(spec / scale)
        encoded = torch.stack([layer(features[:, :, band].flatten(2))
                               for layer, band in zip(self.encoders, self.bands)], dim=1)
        q = self.blocks(encoded)
        outputs = []
        for heads in self.masks.values():
            mask = torch.zeros_like(spec)
            for i, (head, band) in enumerate(zip(heads, self.bands)):
                values = torch.view_as_complex(head(q[:, i]).unflatten(-1, (-1, 2)))
                mask[:, :, band] += values * getattr(self, f"weight_{i}")
            outputs.append(torch.istft((spec * mask).transpose(1, 2), 2048, 512,
                                       window=self.window, length=x.size(-1)))
        return torch.stack(outputs)

    @torch.inference_mode()
    def separate(self, path):
        audio, rate = sf.read(path, dtype="float32", always_2d=True)
        chunk, hop = 8 * rate, 2 * rate
        pad = chunk - hop
        padded = np.pad(audio.T, ((0, 0), (pad, pad + (-len(audio)) % hop)), mode="reflect")
        out = np.zeros((len(STEMS), 2, len(audio)), dtype=np.float32)
        window = torch.hann_window(chunk, device=self.window.device) * (2 * hop / chunk)
        for pos in range(0, padded.shape[1] - chunk + 1, hop):
            x = torch.from_numpy(padded[:, pos:pos + chunk]).to(window.device)
            y = self(x) * window
            start = pos - pad
            lo, hi = max(0, start), min(len(audio), start + chunk)
            out[:, :, lo:hi] += y[:, :, lo-start:hi-start].cpu().numpy()
        return {key: data.T for key, data in zip(STEMS, out)}


@cache
def load_bandit():
    state = torch.load(WEIGHT, weights_only=True, map_location="cpu", mmap=True)["state_dict"]
    return Bandit(state).eval().to("cuda")
