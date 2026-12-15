"""Compare the frozen classifier to updating the final two MiniLM layers."""

import argparse
import json
from copy import deepcopy
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import load_file, save_file
from torch import nn

from experiments.binary_train import Trainer
from experiments.encoder.model import BASE, load_model
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round15.train import calibrate
from experiments.round45.data import HEAD, OUT, SEED, generate


def cache(encoder, rows):
    texts = [r["text"] for r in rows]
    chunks = [encoder.encode(texts[i : i + 48])[:2] for i in range(0, len(texts), 48)]
    result = []
    for tensors in zip(*chunks, strict=True):
        result.append(
            nn.utils.rnn.pad_sequence(
                [v for batch in tensors for v in batch], batch_first=True
            )
        )
    flags = torch.tensor([HEAD.cues(t) for t in texts], dtype=torch.float32)
    target = torch.tensor([r["label"] for r in rows], dtype=torch.float32)
    return *result, flags * HEAD.scale, target


def predict(encoder, head, batch, idx):
    x, mask, cues, _ = batch
    width = int(mask[idx].sum(1).max())
    pooled = encoder.features(x[idx, :width], mask[idx, :width])[0]
    z = nn.functional.layer_norm(pooled, (pooled.shape[-1],))
    return head(torch.cat((z, cues[idx]), 1)).flatten()


def fit_top(out):
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    path = out / "top.safetensors"
    if path.exists():
        raise FileExistsError(path)
    start = perf_counter()
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    encoder.top.requires_grad_(True)
    head = nn.Linear(encoder.bottom.config.hidden_size + len(HEAD.patterns), 1)
    train, dev = (cache(encoder, rows) for rows in generate())
    optimizer = torch.optim.AdamW(
        [
            dict(params=encoder.top.parameters(), lr=2e-5),
            dict(params=head.parameters(), lr=0.002),
        ]
    )
    best, history = None, []
    for epoch in range(1, 6):
        encoder.top.train()
        for idx in torch.randperm(len(train[-1])).split(48):
            optimizer.zero_grad(set_to_none=True)
            loss = nn.functional.binary_cross_entropy_with_logits(
                predict(encoder, head, train, idx), train[-1][idx]
            )
            loss.backward()
            optimizer.step()
        encoder.eval()
        with torch.no_grad():
            scores = torch.cat(
                [
                    predict(encoder, head, dev, idx).sigmoid()
                    for idx in torch.arange(len(dev[-1])).split(48)
                ]
            )
        cut, grid = calibrate(scores, dev[-1])
        score = dict(epoch=epoch, threshold=cut, **grid[cut])
        print(score, flush=True)
        history.append(score)
        rank = (score["benefit"], -score["wrong"], cut, -epoch)
        if best is None or rank > best[0]:
            state = {f"top.{k}": v for k, v in encoder.top.state_dict().items()}
            state.update(head.state_dict())
            best = rank, score, deepcopy(state)
    _, chosen, state = best
    save_file(state, path)
    report = dict(
        seed=SEED,
        encoder=digest(LEGACY),
        chosen=chosen,
        history=history,
        parameters=sum(t.numel() for t in state.values()),
        seconds=round(perf_counter() - start, 3),
        sha256=digest(path),
    )
    (out / "top.json").write_text(json.dumps(report, indent=2) + "\n")
    torch.set_num_threads(1)
    score = load_tuned(out)
    rows = generate()[1]
    for row in rows[:20]:
        score(row["text"])
    times = []
    counts = [0, 0]
    for row in rows:
        start = perf_counter()
        value = score(row["text"])
        times.append((perf_counter() - start) * 1000)
        if value >= score.threshold:
            counts[row["label"]] += 1
    if counts != [chosen["wrong"], chosen["hits"]]:
        raise ValueError(f"Export mismatch {counts}")
    report["latency_ms"] = timing(times)
    print(report["latency_ms"])
    (out / "top.json").write_text(json.dumps(report, indent=2) + "\n")


def load_tuned(out):
    # Load an independent encoder. Never replace layers used by another task.
    info = json.loads((out / "top.json").read_text())
    path = out / "top.safetensors"
    if info["sha256"] != digest(path) or info["encoder"] != digest(LEGACY):
        raise ValueError("Mismatched model")
    model = load_model(LEGACY, BASE).eval()
    head = nn.Linear(model.bottom.config.hidden_size + len(HEAD.patterns), 1)
    state = load_file(path)
    model.top.load_state_dict(
        {k[4:]: v for k, v in state.items() if k.startswith("top.")}
    )
    head.load_state_dict({k: v for k, v in state.items() if not k.startswith("top.")})

    @torch.inference_mode()
    def score(text):
        return float(head(HEAD.embed(model, [text])).sigmoid()[0, 0])

    score.threshold = info["chosen"]["threshold"]
    return score


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--only-top", action="store_true")
    args = parser.parse_args()
    if not args.only_top:
        args.output.mkdir(parents=True)
        trainer = Trainer(HEAD, SEED)
        trainer.train(args.output, generate)
        trainer.benchmark(args.output)
    fit_top(args.output)
