"""Fit, export and check comparable linear character and MiniLM models."""

import json
from collections import Counter
from dataclasses import dataclass
from math import ceil
from statistics import median
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch import nn

from experiments.binary_head import BinaryHead
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round15.train import COST, CharacterModel, fit


@dataclass(frozen=True)
class Trainer:
    head: BinaryHead
    seed: int

    def character_features(self, train, dev, use_cues):
        sample = [self.head.ngrams(r["text"], use_cues) for r in train]
        counts = Counter(g for grams in sample for g in grams)
        alphabet = {
            g: i + 1
            for i, g in enumerate(sorted(g for g, n in counts.items() if n >= 3))
        }

        def build(rows):
            indices = []
            for grams in rows:
                ids = [alphabet[g] for g in grams if g in alphabet]
                # Repetition here is a fixed feature scale, folded into the exported weights.
                ids.extend(
                    alphabet[g]
                    for g in grams
                    if g.startswith("cue:") and g in alphabet
                    for _ in range(self.head.scale - 1)
                )
                indices.append(torch.tensor(ids, dtype=torch.long))
            return nn.utils.rnn.pad_sequence(indices, batch_first=True)

        x = build(sample)
        xd = build(self.head.ngrams(r["text"], use_cues) for r in dev)
        return alphabet, x, xd

    def train_light(self, out, train, dev, y, yd, use_cues):
        start = perf_counter()
        alphabet, x, xd = self.character_features(train, dev, use_cues)
        summary, state = fit(CharacterModel(len(alphabet)), x, y, xd, yd, dev, 0.015)
        doc = {
            "version": self.head.version,
            "threshold": summary["threshold"],
            "bias": float(state["bias"][0]),
            "use_cues": use_cues,
            "weights": {
                g: float(state["weights"][idx])
                * (self.head.scale if g.startswith("cue:") else 1)
                for g, idx in alphabet.items()
            },
        }
        path = out / ("char_cues.json" if use_cues else "char.json")
        path.write_text(
            json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        summary.update(
            file=path.name,
            parameters=len(alphabet) + 1,
            bytes=path.stat().st_size,
            seconds=round(perf_counter() - start, 3),
        )
        return summary

    @torch.no_grad()
    def encode(self, encoder, rows):
        ordered = sorted(range(len(rows)), key=lambda i: len(rows[i]["text"]))
        texts = [rows[i]["text"] for i in ordered]
        matrix = torch.cat(
            [
                self.head.embed(encoder, texts[i : i + 32])
                for i in range(0, len(texts), 32)
            ]
        )
        return matrix[torch.tensor(ordered).argsort()]

    def train_mini(self, out, train, dev, y, yd):
        start = perf_counter()
        encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
        x, xd = self.encode(encoder, train), self.encode(encoder, dev)
        torch.manual_seed(self.seed)
        layer = nn.Linear(x.shape[1], 1)
        summary, state = fit(layer, x, y, xd, yd, dev, 0.003)
        path = out / self.head.weights.name
        save_file(
            state,
            path,
            metadata={**self.head.metadata(), "threshold": str(summary["threshold"])},
        )
        summary.update(
            file=path.name,
            parameters=sum(t.numel() for t in state.values()),
            bytes=path.stat().st_size,
            seconds=round(perf_counter() - start, 3),
        )
        return summary

    def train(self, out, generate):
        torch.set_num_threads(2)
        out.mkdir(exist_ok=True, parents=True)
        train_rows, dev = generate()
        for split, rows in (("train", train_rows), ("dev", dev)):
            (out / f"{split}.jsonl").write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                encoding="utf-8",
            )
        y, yd = (
            torch.tensor([r["label"] for r in rows], dtype=torch.float32)
            for rows in (train_rows, dev)
        )
        models = {}
        for name, features in (("char", False), ("char_cues", True)):
            models[name] = self.train_light(out, train_rows, dev, y, yd, features)
        light = max(models, key=lambda k: (models[k]["benefit"], -models[k]["wrong"]))
        (out / self.head.light.name).write_bytes(
            (out / models[light]["file"]).read_bytes()
        )
        models["minilm"] = self.train_mini(out, train_rows, dev, y, yd)
        winner = max(models, key=lambda k: (models[k]["benefit"], -models[k]["wrong"]))
        report = {
            "seed": self.seed,
            "cost": COST,
            "train": len(y),
            "dev": len(yd),
            "light": light,
            "default": winner,
            "models": models,
            "sha256": {
                name: digest(out / name)
                for name in (
                    "train.jsonl",
                    "dev.jsonl",
                    self.head.light.name,
                    *(v["file"] for v in models.values()),
                )
            },
        }
        (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
        for name, model in models.items():
            print(name, {k: v for k, v in model.items() if k != "grid"})
        print("light", light, "default", winner)

    def benchmark(self, out):
        torch.set_num_threads(1)
        dev = [json.loads(row) for row in (out / "dev.jsonl").read_text().splitlines()]
        run = json.loads((out / "run.json").read_text())
        encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
        report = {"cpu_threads": 1, "n": len(dev), "warmup": 20, "models": {}}
        for name, model in run["models"].items():
            path = out / model["file"]
            predict = (
                self.head.load(encoder, path)
                if name == "minilm"
                else self.head.load_light(path)
            )
            for row in dev[:20]:
                predict(row["text"])
            times = []
            hits = wrong = 0
            for row in dev:
                start = perf_counter()
                score = predict(row["text"])
                times.append((perf_counter() - start) * 1000)
                if score >= predict.threshold:
                    hits += row["label"]
                    wrong += 1 - row["label"]
            if (hits, wrong) != (model["hits"], model["wrong"]):
                raise RuntimeError(f"{name} export drift on dev")
            report["models"][name] = {
                "hits": hits,
                "wrong": wrong,
                "median_ms": median(times),
                "p95_ms": sorted(times)[ceil(0.95 * len(times)) - 1],
            }
        (out / "latency.json").write_text(json.dumps(report, indent=2) + "\n")
        print(report)
