"""Train a character classifier and two MiniLM variants on identical utterances."""

import argparse
import json
from pathlib import Path

import torch

from experiments.encoder import branch
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round15.head import ngrams
from stock_goal import mask

LABELS = ("stop", "total")
HERE = Path(__file__).parent
SEED = 6201


def corpus(dev, blocked):
    if dev:
        starts = ("麻烦", "请你", "那我想", "先给我")
        verbs = ("从地面捡些口粮", "拿地上的口粮", "")
        places = ("手头", "背包", "手上")
        forms = (
            "P最终要有Q P合计正好Q P凑到Q就行 补齐P的Q 把P里凑足Q 算上现在的P要Q",
            "P目前是Q P一共能有Q吗 P最少也要Q P还少Q P可以有Q吗 P要额外加Q",
        )
    else:
        starts = (
            "",
            "帮我",
            "麻烦你",
            "请",
            "我要",
            "这次",
            "换成",
            "那就",
            "现在",
            "给我",
        )
        verbs = (
            "从地上捡点口粮",
            "从脚下拿口粮",
            "捡起地上的口粮",
            "从地上拾口粮",
            "用脚下的口粮",
            "捡完以后",
            "",
        )
        places = ("身上", "背包里", "手里")
        forms = (
            "P凑够Q P补到Q 让P最后有Q P总共是Q就好 P加起来要有Q 算上已有的P总计Q 把P的补到Q P一共要有Q 捡到P有Q为止 P算上原来的合计Q P正好要Q P总数改为Q 让P补足Q P共Q就够了",
            "P再多Q P现在是Q P补到Q吗 P还差Q 算上已有的P有Q吗 P再拿Q P一共捡Q P不要补到Q P至少有Q P总共要Q左右 P原本就有Q P补到Q再吃掉 P再添Q P最多要Q",
        )
    rows = {}
    for i, prefix in enumerate(starts):
        for j, verb in enumerate(verbs):
            for place in places:
                for label, patterns in zip(("total", "stop"), forms, strict=True):
                    for k, s in enumerate(patterns.split()):
                        line = (
                            prefix
                            + verb
                            + ("," if verb and (i + j + k) % 2 else "")
                            + s.replace("P", place).replace("Q", "两份")
                        )
                        text = mask(line)
                        if key(text) not in blocked:
                            assert rows.setdefault(text, label) == label
    return sorted(rows.items(), key=lambda r: len(r[0]))


def fit_light(out, train, dev):
    import numpy as np
    from scipy.optimize import minimize
    from scipy.sparse import csr_matrix
    from scipy.special import expit

    vocab = sorted({g for s, _ in train for g in ngrams(s, False)})
    index = {g: i for i, g in enumerate(vocab)}

    def matrix(rows):
        cols = []
        pointers = [0]
        for s, _ in rows:
            cols.extend(index[g] for g in ngrams(s, False) if g in index)
            cols.append(len(vocab))
            pointers.append(len(cols))
        return csr_matrix(
            (np.ones(len(cols)), cols, pointers), shape=(len(rows), len(vocab) + 1)
        )

    x = matrix(train)
    y = np.array([float(label == "total") for _, label in train])

    def objective(w):
        z = x @ w
        return np.logaddexp(0, z).sum() - y @ z + 0.5 * (w @ w), x.T @ (
            expit(z) - y
        ) + w

    result = minimize(
        objective,
        np.zeros(x.shape[1]),
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 400},
    )
    assert result.success, result.message
    w = result.x.round(7)
    p = expit(matrix(dev) @ w)
    gold = np.array([label == "total" for _, label in dev])
    grid = [
        dict(
            threshold=t,
            hits=int(((p >= t) & gold).sum()),
            wrong=int(((p >= t) & ~gold).sum()),
        )
        for t in (0.5, 0.6, 0.75, 0.85, 0.9, 0.95, 0.98, 0.99, 0.995)
    ]
    selected = max(grid, key=lambda r: (r["hits"] - 100 * r["wrong"], r["threshold"]))
    path = out / "light.json"
    path.write_text(
        json.dumps(
            dict(
                version="pack-top-up-v1",
                threshold=selected["threshold"],
                bias=w[-1],
                weights=dict(zip(vocab, w[:-1], strict=True)),
            ),
            ensure_ascii=False,
        )
    )
    return dict(
        selected=selected,
        params=len(w),
        grid=grid,
        bytes=path.stat().st_size,
        sha256=digest(path),
    )


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    out = p.parse_args().out
    out.mkdir()
    reserved = {
        key(mask(s))
        for path in HERE.glob("*.tsv")
        for l in path.read_text().splitlines()
        for s in l.split("\t")[-2:]
    }
    dev = corpus(True, reserved)
    train = corpus(False, reserved | {key(s) for s, _ in dev})
    info = dict(labels=LABELS, seed=SEED, base=digest(LEGACY))
    for split, rows in (("train", train), ("dev", dev)):
        path = out / (split + ".json")
        path.write_text(json.dumps(rows, ensure_ascii=False))
        info[split] = dict(
            rows=len(rows),
            positive=sum(y == "total" for _, y in rows),
            sha256=digest(path),
        )
    info["light"] = fit_light(out, train, dev)
    torch.set_num_threads(2)
    enc = load_model(LEGACY, BASE).requires_grad_(False)
    training, validation = [
        list(branch.batches(enc, rows, LABELS)) for rows in (train, dev)
    ]
    for mode in ("frozen", "tuned"):
        info[mode] = branch.fit(
            out,
            mode,
            enc,
            training,
            validation,
            labels=LABELS,
            seed=SEED,
            costly_from=1,
        )
    (out / "training.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
