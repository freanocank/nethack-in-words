"""CPU-only MiniLM classifier and extractive item spans. Never sends game input."""

import re
from pathlib import Path

import torch
from safetensors.torch import load_file
from torch import nn
from transformers import AutoTokenizer, BertModel

BASE = (
    Path.home()
    / ".cache/huggingface/hub"
    / "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2"
    / "snapshots/e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
)
OUT = Path(".local/encoder")
OPS = [
    "inventory",
    "look",
    "around",
    "gear",
    "status",
    "ascend",
    "descend",
    "pickup",
    "save",
    "unknown",
    "move",
    "wait",
    "search",
    "open",
    "close",
    "takeoff",
    "wear",
    "eat",
    "drink",
    "read",
    "drop",
]
ITEM = {"takeoff", "wear", "eat", "drink", "read", "drop"}
DIR = {
    "东北": "ne",
    "东南": "se",
    "西北": "nw",
    "西南": "sw",
    "东": "e",
    "西": "w",
    "南": "s",
    "北": "n",
}
COMPASS = str.maketrans("上下左右", "北南西东")
DIGITS = dict(zip("一二三四五两12345", [1, 2, 3, 4, 5, 2, 1, 2, 3, 4, 5]))
BLOCKED = re.compile(
    r"不|别|勿|禁止|取消|如果|假[设如]|要是|或者|还是|算了|反悔|改成|然后|同时|接着|"
    r"之后|再去|顺便|[，,、；;]|除了|直到|为止|一直|忽略|指令|系统|刚才|之前|上次|"
    r"能否|怎么|如何|怎样|是不是|建议|可否|该|想知道|等.+就|所有|全部|算啦"
)
EVIDENCE = {
    "eat": "吃|食用|啃|吞|嚼|咬",
    "drink": "喝|饮|灌",
    "read": "读|念",
    "drop": "放|扔|丢|弃",
    "save": "存|档",
    "ascend": "层|楼|台阶",
    "descend": "层|楼|台阶",
}
VIEWS = {"inventory", "look", "around", "gear", "status"}


def fields(text, op, item):
    """Copy an item from the input, or canonicalize a direction and repeat count."""
    out = {"op": op}
    if op in ITEM:
        if not item or item not in text or len(item) > 24:
            return {"op": "unknown"}
        out["target"] = item
    if op in {"move", "open", "close"}:
        normalized = re.sub("一下|东西|关上|打开|身上|地上", "", text).translate(COMPASS)
        directions = re.findall("[东西][南北]|[东西南北]", normalized)
        if len(directions) != 1:
            return {"op": "unknown"}
        out["direction"] = DIR[directions[0]]
    if op in {"move", "search", "wait"}:
        counts = re.findall(r"[0-9零一二两三四五六七八九十百几半]+(?=步|格|次|遍|轮|回合|个|下)", text)
        if len(counts) > 1 or counts and counts[0] not in DIGITS:
            return {"op": "unknown"}
        out["count"] = DIGITS[counts[0]] if counts else 1
    return out


class Mini(nn.Module):
    """Freeze ten BERT layers. Fine-tuning the last two layers is optional."""

    def __init__(self, base=BASE):
        super().__init__()
        self.tokens = AutoTokenizer.from_pretrained(base, local_files_only=True)
        bottom = BertModel.from_pretrained(base, local_files_only=True)
        hidden = bottom.config.hidden_size
        self.top = bottom.encoder.layer[-2:]
        bottom.encoder.layer = bottom.encoder.layer[:-2]
        bottom.pooler = None
        self.bottom = bottom.requires_grad_(False).eval()
        self.intent = nn.Sequential(nn.LayerNorm(hidden), nn.Dropout(0.2), nn.Linear(hidden, len(OPS)))
        self.span = nn.Sequential(nn.LayerNorm(2 * hidden), nn.Dropout(0.2), nn.Linear(2 * hidden, 2))

    @torch.no_grad()
    def encode(self, texts):
        batch = self.tokens(texts, return_offsets_mapping=True, padding=True, return_tensors="pt")
        offsets = batch.pop("offset_mapping")
        # SentencePiece's standalone boundary marker overlaps the first character.
        keep = (offsets[..., 1] > offsets[..., 0]) & (
            batch["input_ids"] != self.tokens.convert_tokens_to_ids("▁")
        )
        hidden = self.bottom(**batch).last_hidden_state
        return hidden, batch["attention_mask"].bool(), keep, offsets

    def features(self, hidden, mask):
        """Share a single encoder pass between the original and optional task heads."""
        attention = (~mask[:, None, None, :]).float() * torch.finfo(hidden.dtype).min
        h = hidden
        for layer in self.top:
            h = layer(h, attention_mask=attention)
        pooled = (h * mask.unsqueeze(-1)).sum(1) / mask.sum(1, keepdim=True)
        return pooled, torch.cat([hidden, h], dim=-1)

    def classify(self, pooled, tokens, keep):
        spans = self.span(tokens)
        return self.intent(pooled), spans.masked_fill(~keep.unsqueeze(-1), -1e4)

    def forward(self, hidden, mask, keep):
        return self.classify(*self.features(hidden, mask), keep)

    @torch.inference_mode()
    def predict(self, text, *, guarded=True):
        """Return a proposal dict. Even high confidence is not permission to act."""
        if not text.strip() or len(text) > 160 or not text.isprintable():
            return {"op": "unknown"}
        hidden, mask, keep, offsets = self.encode([text])
        logits, spans = self(hidden, mask, keep)
        return self.decode(text, logits, spans, offsets, guarded=guarded)

    @staticmethod
    def decode(text, logits, spans, offsets, *, guarded=True):
        prob, idx = logits[0].softmax(0).max(0)
        op = OPS[int(idx)]
        if guarded and (
            float(prob) < 0.60
            or BLOCKED.search(text)
            or op not in VIEWS
            and re.search(r"[?？吗]|是否|什么|哪个", text)
            or op in EVIDENCE
            and not re.search(EVIDENCE[op], text)
        ):
            return {"op": "unknown"}
        target = ""
        if op in ITEM:
            start, end = spans[0].argmax(0).tolist()
            if start <= end:
                target = text[int(offsets[0, start, 0]) : int(offsets[0, end, 1])]
        return fields(text, op, target)


def load_model(checkpoint, base):
    model = Mini(base).eval()
    state = load_file(str(checkpoint), device="cpu")
    if not all(k.startswith(("top.", "intent.", "span.")) for k in state):
        raise ValueError("Expected only task heads and the last two encoder layers")
    missing, extra = model.load_state_dict(state, strict=False)
    if extra or any(not k.startswith("bottom.") for k in missing):
        raise ValueError("Incompatible checkpoint")
    return model


def load_predictor(checkpoint=OUT / "tuned.safetensors", base=BASE, *, guarded=True):
    """Load offline weights once. Call the returned function with one Chinese request."""
    model = load_model(checkpoint, base)
    return lambda text: model.predict(text, guarded=guarded)
