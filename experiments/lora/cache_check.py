"""Post-hoc paired replay. Only the fixed system message may enter the prefix cache."""

import json
import math
import statistics
from time import perf_counter

import mlx.core as mx
from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache

from experiments.lora import pilot


def cached_generator(model, tokenizer):
    # Stop at the system message terminator, before any part of the user request.
    template = pilot.prompt(tokenizer, "")
    end = tokenizer.encode("<|im_end|>", add_special_tokens=False)
    if len(end) != 1:
        raise ValueError("Qwen chat template required")
    head = template[: template.index(end[0]) + 1]
    cache = make_prompt_cache(model)
    mx.eval(model.model(mx.array([head]), cache=cache))
    mx.eval([layer.state for layer in cache])

    def generate(text):
        ids = pilot.prompt(tokenizer, text)
        if ids[: len(head)] != head:
            raise ValueError("Prefix does not match")
        x = mx.array([ids[len(head) :]])
        out = []
        try:
            for _ in range(pilot.MAX_TOKENS):
                h = model.model(x, cache=cache)[:, -1, :]
                logits = model.model.embed_tokens.as_linear(h)
                token = mx.argmax(logits, axis=-1).item()
                if token in tokenizer.eos_token_ids:
                    raw = tokenizer.decode(out, skip_special_tokens=False)
                    return pilot.decode(raw, text), raw, len(out) + 1
                out.append(token)
                x = mx.array([[token]])
            return None, tokenizer.decode(out), pilot.MAX_TOKENS
        finally:
            trim_prompt_cache(cache, cache[0].offset - len(head))

    return generate, len(head)


def main():
    model, tokenizer = pilot.load_intent_model(adapter=pilot.RUN / "adapter.safetensors")
    cached, length = cached_generator(model, tokenizer)
    fns = {"full": lambda text: pilot.generate(model, tokenizer, text), "cached": cached}
    rows = []
    # Interleave two implementations, reversing order every other sample.
    for phrase in ("背包", "往东走三步", "吃苹果"):
        for fn in fns.values():
            fn(phrase)
    for i, item in enumerate(pilot.read_rows(pilot.PILOT / "test.jsonl")):
        row = {"text": item["text"]}
        for key in list(fns)[:: -1 if i % 2 else 1]:
            start = perf_counter()
            pred, raw, tokens = fns[key](item["text"])
            elapsed = 1000 * (perf_counter() - start)
            row[key] = {"pred": pred, "raw": raw, "tokens": tokens, "ms": round(elapsed, 3)}
        rows.append(row)
    report = {"prefix_tokens": length, "rows": len(rows)}
    for key in fns:
        times = sorted(r[key]["ms"] for r in rows)
        report[key] = {
            "median_ms": statistics.median(times),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
            "under_100ms": sum(t < 100 for t in times),
        }
    report["same_raw"] = sum(r["full"]["raw"] == r["cached"]["raw"] for r in rows)
    report["same_label"] = sum(r["full"]["pred"] == r["cached"]["pred"] for r in rows)
    print(json.dumps(report, ensure_ascii=False))
    pilot.dump(pilot.RUN / "cache_check.json", {**report, "predictions": rows})


if __name__ == "__main__":
    main()
