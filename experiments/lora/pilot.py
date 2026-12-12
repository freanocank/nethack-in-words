"""Offline Qwen2.5-0.5B intent experiment. It never sends keys or opens a game."""

import argparse
import hashlib
import json
import math
import os
import random
import statistics
from pathlib import Path
from time import perf_counter

os.environ["HF_HUB_OFFLINE"] = "1"

import mlx.core as mx
import mlx.optimizers as optim
from mlx import nn
from mlx.utils import tree_flatten
from mlx_lm import load
from mlx_lm.models.cache import make_prompt_cache
from mlx_lm.tuner.lora import LoRALinear

ROOT = Path(__file__).resolve().parents[2]
BASE = Path.home() / "Models/local/Qwen2.5-0.5B-Instruct"
RUN = ROOT / ".local/lora"
PILOT = ROOT / ".local/pilot"
SEED = 721
LAYERS, RANK, SCALE = 16, 8, 4.0
PROJ = ("q_proj", "v_proj", "o_proj")
LR = 0.0006
MAX_TOKENS = 14
SYSTEM = """将游戏指令转为一行，仅输出下面一种形式。
背包/脚下/周围/装备/状态/上楼/下楼/捡起/存档/未知
移动 方位 次数
搜索/等待 次数
开门/关门 方位
脱下/穿上/吃/喝/读/丢下 物品
方位写东南西北八向，右为东上为北。次数写1到5，默认1。物品照抄原文。否定、假设、多个动作、不明确时输出未知。"""
NAMES = {
    "inventory": "背包",
    "look": "脚下",
    "around": "周围",
    "gear": "装备",
    "status": "状态",
    "ascend": "上楼",
    "descend": "下楼",
    "pickup": "捡起",
    "save": "存档",
    "unknown": "未知",
    "move": "移动",
    "wait": "等待",
    "search": "搜索",
    "open": "开门",
    "close": "关门",
    "takeoff": "脱下",
    "wear": "穿上",
    "eat": "吃",
    "drink": "喝",
    "read": "读",
    "drop": "丢下",
}
OPS = {v: k for k, v in NAMES.items()}
DIRS = {
    "n": "北",
    "ne": "东北",
    "e": "东",
    "se": "东南",
    "s": "南",
    "sw": "西南",
    "w": "西",
    "nw": "西北",
}
HEADINGS = {v: k for k, v in DIRS.items()}
ITEMS = {"takeoff", "wear", "eat", "drink", "read", "drop"}


def encode(label):
    parts = [NAMES[label["op"]]]
    if "direction" in label:
        parts.append(DIRS[label["direction"]])
    if "count" in label:
        parts.append(str(label["count"]))
    if "target" in label:
        parts.append(label["target"])
    return " ".join(parts)


def decode(raw, text):
    """Return None for invalid outputs. Keep model abstentions separate from failures."""
    parts = raw.strip().split()
    if not parts or parts[0] not in OPS:
        return None
    op = OPS[parts.pop(0)]
    label = {"op": op}
    if op in ("move", "open", "close"):
        if not parts or parts[0] not in HEADINGS:
            return None
        label["direction"] = HEADINGS[parts.pop(0)]
    if op in ("move", "wait", "search"):
        if not parts or parts[0] not in ("1", "2", "3", "4", "5"):
            return None
        label["count"] = int(parts.pop(0))
    if op in ITEMS:
        if not parts or parts[0] not in text:
            return None
        label["target"] = parts.pop(0)
    return label if not parts else None


def prompt(tokenizer, text):
    return tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
        tokenize=True,
        add_generation_prompt=True,
    )


def parameters(model):
    return dict(tree_flatten(model.trainable_parameters()))


def projections(model):
    for layer in model.layers[-LAYERS:]:
        for name in PROJ:
            yield layer.self_attn, name


def attach(model):
    model.freeze()
    for module, name in projections(model):
        setattr(module, name, LoRALinear.from_base(getattr(module, name), r=RANK, scale=SCALE))
    if not all(key.endswith(("lora_a", "lora_b")) for key in parameters(model)):
        raise RuntimeError("Found unfrozen base weights")


def load_intent_model(base=BASE, adapter=None):
    model, tokenizer = load(str(base))
    if model.model_type != "qwen2" or not model.args.tie_word_embeddings:
        raise ValueError("Use the Qwen2.5-0.5B-Instruct checkpoint")
    if adapter is not None:
        attach(model)
        weights = mx.load(str(adapter))
        if weights.keys() != parameters(model).keys():
            raise ValueError("Wrong adapter tensors")
        model.load_weights(list(weights.items()), strict=False)
        for module, name in projections(model):
            setattr(module, name, getattr(module, name).fuse())
    model.eval()
    mx.eval(model.parameters())
    return model, tokenizer


def sequence(tokenizer, row):
    text, label = row["text"], row["label"]
    output = encode(label)
    if decode(output, text) != label:
        raise ValueError(f"Invalid label {label!r}")
    prefix = prompt(tokenizer, text)
    answer = tokenizer.encode(output + "<|im_end|>", add_special_tokens=False)
    if len(answer) > MAX_TOKENS:
        raise ValueError("Target exceeds decoding budget")
    return prefix, answer


def batch(rows):
    """Right padding follows the answer. Only answer tokens, including EOS, incur loss."""
    length = max(len(p) + len(a) - 1 for p, a in rows)
    x, pos, y = [], [], []
    for i, (prefix, answer) in enumerate(rows):
        start = len(prefix) - 1
        x.append(prefix + answer[:-1] + [0] * (length - start - len(answer)))
        pos.extend(range(i * length + start, i * length + start + len(answer)))
        y.extend(answer)
    return mx.array(x), mx.array(pos), mx.array(y)


def loss(model, x, positions, y):
    # Qwen ties the LM head to the embedding. Skip the 152k-way projection of the prompt.
    h = model.model(x)
    h = h.reshape(-1, h.shape[-1])[positions]
    logits = model.model.embed_tokens.as_linear(h)
    return nn.losses.cross_entropy(logits.astype(mx.float32), y, reduction="mean")


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def train(args):
    mx.random.seed(SEED)
    rng = random.Random(SEED)
    model, tokenizer = load_intent_model(args.base)
    attach(model)
    model.train()
    rows = [sequence(tokenizer, row) for row in read_rows(args.train)]
    steps = args.epochs * math.ceil(len(rows) / args.batch)
    schedule = optim.cosine_decay(LR, steps, end=LR / 6)
    optimizer = optim.AdamW(learning_rate=schedule, weight_decay=0.01)
    grad_fn = nn.value_and_grad(model, loss)
    params = parameters(model)
    stats = {
        "seed": SEED,
        "train_sha256": digest(args.train),
        "rows": len(rows),
        "epochs": args.epochs,
        "batch": args.batch,
        "steps": steps,
        "layers": LAYERS,
        "projections": PROJ,
        "rank": RANK,
        "scale": SCALE,
        "lr": LR,
        "trainable": sum(value.size for value in params.values()),
        "losses": [],
    }
    print({k: v for k, v in stats.items() if k != "losses"}, flush=True)
    start = perf_counter()
    for _ in range(args.epochs):
        rng.shuffle(rows)
        for i in range(0, len(rows), args.batch):
            value, grads = grad_fn(model, *batch(rows[i : i + args.batch]))
            grads, _ = optim.clip_grad_norm(grads, 1.0)
            optimizer.update(model, grads)
            mx.eval(value, model.trainable_parameters(), optimizer.state)
            if not math.isfinite(value.item()):
                raise RuntimeError("Non-finite training loss")
            stats["losses"].append(value.item())
            step = len(stats["losses"])
            if step == 1 or step % 20 == 0 or step == steps:
                print(
                    f"{step}/{steps} loss={value.item():.4f} elapsed={perf_counter() - start:.1f}s",
                    flush=True,
                )
    stats["train_s"] = perf_counter() - start
    stats["peak_mb"] = round(mx.get_peak_memory() / 1e6)
    mx.save_safetensors(str(args.out / "adapter.safetensors"), parameters(model))
    dump(args.out / "train.json", stats)


def generate(model, tokenizer, text):
    ids = prompt(tokenizer, text)
    cache = make_prompt_cache(model)
    x = mx.array([ids])
    out = []
    for _ in range(MAX_TOKENS):
        h = model.model(x, cache=cache)[:, -1, :]
        logits = model.model.embed_tokens.as_linear(h)
        token = mx.argmax(logits, axis=-1).item()
        if token in tokenizer.eos_token_ids:
            raw = tokenizer.decode(out, skip_special_tokens=False)
            return decode(raw, text), raw, len(out) + 1
        out.append(token)
        x = mx.array([[token]])
    return None, tokenizer.decode(out), MAX_TOKENS


def build_parser(base=BASE, adapter=RUN / "adapter.safetensors"):
    model, tokenizer = load_intent_model(base, adapter)

    def suggest(text):
        if not isinstance(text, str) or not 1 <= len(text) <= 160 or "<|" in text:
            return {"op": "unknown"}
        label, _, _ = generate(model, tokenizer, text)
        return label or {"op": "unknown"}

    return suggest


def evaluate(args):
    train_inputs = {row["text"] for row in read_rows(args.train)}
    test = read_rows(args.test)
    if any(row["text"] in train_inputs for row in test):
        raise ValueError("Train/test overlap")
    use_adapter = args.command == "eval"
    adapter = args.out / "adapter.safetensors" if use_adapter else None
    model, tokenizer = load_intent_model(args.base, adapter)
    for phrase in ("背包", "往东走三步", "吃苹果"):
        generate(model, tokenizer, phrase)
    predictions = []
    for row in test:
        text, label = row["text"], row["label"]
        start = perf_counter()
        pred, raw, tokens = generate(model, tokenizer, text)
        ms = round(1000 * (perf_counter() - start), 3)
        predictions.append(
            {"text": text, "label": label, "pred": pred, "raw": raw, "tokens": tokens, "ms": ms}
        )
    times = sorted(item["ms"] for item in predictions)
    abstain = [item for item in predictions if item["label"]["op"] == "unknown"]
    metrics = {
        "test_sha256": digest(args.test),
        "rows": len(test),
        "exact": sum(item["pred"] == item["label"] for item in predictions),
        "op": sum((item["pred"] or {}).get("op") == item["label"]["op"] for item in predictions),
        "invalid": sum(item["pred"] is None for item in predictions),
        "negative": len(abstain),
        "false_positive": sum(
            bool(item["pred"] and item["pred"]["op"] != "unknown") for item in abstain
        ),
        "median_ms": statistics.median(times),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        "mean_tokens": statistics.mean(item["tokens"] for item in predictions),
    }
    print(metrics, flush=True)
    dump(args.out / f"{args.command}.json", {**metrics, "predictions": predictions})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["train", "base", "eval", "predict"])
    parser.add_argument("--base", type=Path, default=BASE)
    parser.add_argument("--train", type=Path, default=PILOT / "train.jsonl")
    parser.add_argument("--test", type=Path, default=PILOT / "test.jsonl")
    parser.add_argument("--out", type=Path, default=RUN)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--text", type=str)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    if args.command == "train":
        train(args)
    elif args.command == "predict":
        if not args.text:
            parser.error("predict requires --text")
        suggest = build_parser(args.base, args.out / "adapter.safetensors")
        print(json.dumps(suggest(args.text), ensure_ascii=False))
    else:
        evaluate(args)


if __name__ == "__main__":
    main()
