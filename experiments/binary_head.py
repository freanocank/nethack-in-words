"""Shared local character and frozen-encoder binary classifiers."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from experiments.round15.head import ngrams as character_ngrams
from experiments.round15.head import normalize, valid


@dataclass(frozen=True)
class BinaryHead:
    version: str
    light: Path
    weights: Path
    patterns: tuple
    scale: int

    def cues(self, text):
        clean = normalize(text)
        return [int(bool(pattern.search(clean))) for pattern in self.patterns]

    def ngrams(self, text, use_cues=True):
        grams = character_ngrams(text, False)
        if use_cues:
            grams.extend(f"cue:{i}" for i, flag in enumerate(self.cues(text)) if flag)
        return grams

    def load_light(self, path=None):
        """Standard library only. Exported cue weights already include any training scale."""
        doc = json.loads(Path(path or self.light).read_text(encoding="utf-8"))
        t, b, weights = doc["threshold"], doc["bias"], doc["weights"]
        use_cues = doc["use_cues"]
        if (
            doc["version"] != self.version
            or not 0.5 <= t <= 1
            or type(use_cues) is not bool
            or not math.isfinite(b)
            or not weights
            or not isinstance(weights, dict)
            or not all(math.isfinite(w) for w in weights.values())
        ):
            raise ValueError("Incompatible binary character classifier")

        def predict(text):
            if not valid(text):
                return 0.0
            logit = b + sum(weights.get(g, 0.0) for g in self.ngrams(text, use_cues))
            return 1.0 / (1.0 + math.exp(-max(-60.0, logit)))

        predict.threshold = t
        predict.use_cues = use_cues
        return predict

    def metadata(self):
        from experiments.round5.data import LEGACY, digest

        return {
            "task": self.version,
            "encoder": digest(LEGACY),
            "inputs": "pooled+lexical-v1",
        }

    def embed(self, encoder, texts):
        import torch

        hidden, mask, *_ = encoder.encode(texts)
        pooled, _ = encoder.features(hidden, mask)
        features = torch.nn.functional.layer_norm(pooled, (pooled.shape[-1],))
        flags = features.new_tensor([self.cues(t) for t in texts])
        return torch.cat([features, flags * self.scale], dim=1)

    def load(self, encoder, path=None):
        """Frozen MiniLM with one linear logit and the same optional lexical indicators."""
        import torch
        from safetensors import safe_open

        layer = torch.nn.Linear(
            encoder.bottom.config.hidden_size + len(self.patterns), 1
        )
        with safe_open(path or self.weights, framework="pt", device="cpu") as f:
            meta = f.metadata() or {}
            threshold = float(meta.pop("threshold", "nan"))
            if meta != self.metadata() or not 0.5 <= threshold <= 1.0:
                raise ValueError("Incompatible binary MiniLM classifier")
            state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118 - safe_open is not iterable
            if not all(torch.isfinite(t).all() for t in state.values()):
                raise ValueError("Invalid binary weights")
            layer.load_state_dict(state)
        layer.eval()

        @torch.inference_mode()
        def predict(text):
            if not valid(text):
                return 0.0
            return float(layer(self.embed(encoder, [text])).sigmoid()[0, 0])

        predict.threshold = threshold
        return predict
