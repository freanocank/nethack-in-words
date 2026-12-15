"""Fine-tune two MiniLM blocks and one logit on the same splits as the frozen probe."""

import json
import random
from copy import deepcopy
from time import perf_counter

import torch
from safetensors import safe_open
from safetensors.torch import save_file
from torch import nn

from experiments.encoder.model import BASE, load_model
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round15.head import valid
from experiments.round15.train import calibrate
from experiments.round37.head import HEAD, OUT, TUNED
from experiments.round37.train import SEED


def network():
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    layer = nn.Linear(encoder.bottom.config.hidden_size + len(HEAD.patterns), 1)
    return encoder, layer


def inputs(encoder, texts):
    hidden, mask, *_ = encoder.encode(texts)
    flags = hidden.new_tensor([HEAD.cues(s) for s in texts])
    return hidden, mask, flags * HEAD.scale


def logits(encoder, layer, batch):
    hidden, mask, flags = batch
    pooled, _ = encoder.features(hidden, mask)
    features = nn.functional.layer_norm(pooled, (pooled.shape[-1],))
    return layer(torch.cat([features, flags], dim=1)).flatten()


def batches(encoder, rows):
    ordered = sorted(rows, key=lambda r: len(r["text"]))
    for i in range(0, len(rows), 32):
        part = ordered[i : i + 32]
        yield (
            inputs(encoder, [r["text"] for r in part]),
            torch.tensor([r["label"] for r in part], dtype=torch.float32),
        )


def metadata():
    return {**HEAD.metadata(), "inputs": "last-two-trained+pooled+lexical-v1"}


def load(path=TUNED):
    encoder, layer = network()
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1:
            raise ValueError("Wrong tuned model")
        state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118
        if not all(torch.isfinite(w).all() for w in state.values()):
            raise ValueError("Nonfinite weights")
        nn.ModuleDict({"top": encoder.top, "head": layer}).load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not valid(text):
            return 0.0
        return float(logits(encoder, layer, inputs(encoder, [text])).sigmoid()[0])

    predict.threshold = threshold
    return predict


def train():
    if TUNED.exists():
        raise FileExistsError(TUNED)
    started = perf_counter()
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    rng = random.Random(SEED)
    report = json.loads((OUT / "run.json").read_text())
    encoder, layer = network()

    def rows(split):
        path = OUT / (split + ".jsonl")
        if digest(path) != report["sha256"][path.name]:
            raise ValueError("Changed split")
        return [json.loads(line) for line in path.read_text().splitlines()]

    train = list(batches(encoder, rows("train")))
    dev = rows("dev")
    validation = list(batches(encoder, dev))
    labels = torch.cat([y for _, y in validation])
    blocks = nn.ModuleDict({"top": encoder.top, "head": layer}).requires_grad_(True)
    optim = torch.optim.AdamW(
        [
            dict(params=encoder.top.parameters(), lr=4e-5),
            dict(params=layer.parameters(), lr=0.001),
        ]
    )
    history = []
    best = None
    for epoch in range(1, 7):
        rng.shuffle(train)
        blocks.train()
        for x, y in train:
            optim.zero_grad(set_to_none=True)
            loss = nn.functional.binary_cross_entropy_with_logits(
                logits(encoder, layer, x), y
            )
            loss.backward()
            nn.utils.clip_grad_norm_(blocks.parameters(), 1.0)
            optim.step()
        blocks.eval()
        with torch.no_grad():
            scores = torch.cat(
                [logits(encoder, layer, x).sigmoid() for x, _ in validation]
            )
        cut, grid = calibrate(scores, labels)
        row = dict(epoch=epoch, threshold=cut, **grid[cut])
        print(row, flush=True)
        history.append(row)
        rank = (row["benefit"], -row["wrong"], cut, -epoch)
        if best is None or rank > best[0]:
            best = rank, row, deepcopy(blocks.state_dict())
    _, selected, state = best
    save_file(
        state, TUNED, metadata={**metadata(), "threshold": str(selected["threshold"])}
    )
    info = dict(
        seed=SEED,
        parameters=sum(t.numel() for t in state.values()),
        seconds=round(perf_counter() - started, 3),
        history=history,
        selected=selected,
        sha256=digest(TUNED),
    )
    del blocks, encoder, layer, optim, train, validation
    torch.set_num_threads(1)
    predict = load()
    for r in dev[:20]:
        predict(r["text"])
    times = []
    hits = wrong = 0
    for r in dev:
        t = perf_counter()
        score = predict(r["text"])
        times.append((perf_counter() - t) * 1000)
        if score >= predict.threshold:
            hits += r["label"]
            wrong += 1 - r["label"]
    if (hits, wrong) != (selected["hits"], selected["wrong"]):
        raise ValueError("Export drift")
    info["single_thread_ms"] = timing(times)
    (OUT / "tuning.json").write_text(json.dumps(info, indent=2) + "\n")
    print(info)


if __name__ == "__main__":
    train()
