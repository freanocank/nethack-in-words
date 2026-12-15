"""Train one regularized multinomial character model. No evaluation text is read."""

import argparse
import json
import random
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from scipy.special import log_softmax

from spoken_actions import LABELS, features

# Last two forms in each family are reserved for development.
FORMS = {
    "wait": "原地等#轮 等待#回合 等上#个回合 在这待#轮 在这里站着等#轮 就地待上#回合 原地耗#轮 在这儿歇#回合 干等#轮 待上#个回合 原地站着耗#轮 在这等#回合",
    "search": "找#遍 原地搜#次 搜上#遍 就在这搜#次 仔细搜查#次 在这里搜寻#次 搜索#次 好好找找#遍 找上#次 原地仔细搜索#次 这儿搜一搜#遍 就地找#次",
    "around": "看看周围 观察下四周 瞄一眼附近 周边都有些啥 看周围的情况 附近有什么东西 瞅瞅我旁边 四周有什么 扫一眼身边 瞧一下附近的环境 这里四周有啥 看我周围有些什么",
    "inventory": "翻下背包 查物品栏 看看身上带了啥 打开背包看看东西 瞧一眼包里的东西 随身带了什么 翻翻我的包裹 给我瞅瞅物品栏 看背包装了啥 身上带着什么 背包里都有什么 瞅下我的行囊",
    "gear": "查看装备 瞧瞧我穿了什么 看穿戴情况 身上戴着什么 穿的都有什么 看下这身装备 看看身上穿着些什么 我装备了啥 看看都穿戴了啥 瞅瞅装备 我戴了什么东西 查身上的装备",
    "look": "看脚下 看地上有啥 我脚下有什么东西 看脚边放了什么 瞅瞅地面 低头看看 看看脚底下的东西 地上是什么 瞧眼脚下 低头看一眼地面 瞅瞅脚下有什么 看脚边的物品",
    "sack_contents": "查看麻袋 瞧瞧我的麻袋 麻袋里面有什么 翻翻随身麻袋 看看那只麻袋装的东西 查看麻袋清单 看下麻袋里有啥 瞅瞅麻袋里头 这只麻袋都装了啥 打开麻袋看看 瞧一眼我背的麻袋 麻袋里有什么东西",
    "takeoff": "脱掉@ 把@摘下来 把身上的@脱了 把戴着的@给摘掉 @帮我脱掉 先把那顶@拿下来 摘了我头上的@ @给我取下来 将@给脱下 去掉身上这件@ 把我戴的那顶@取下 将那件@脱下来",
    "wear": "戴上@ 把@穿上 把那顶@戴好 穿回我的@ 重新戴上@ 换上@ @给我穿起来 @帮我戴起来 拿@穿上 把@给穿好 将@戴回去 这件@先穿上",
    "drop_some": "放下#份@ 把#份@放脚下 把#个@丢到地上 #个@扔脚边 给我搁下#份@ 放#份@到地面 把#份@放在地上 撂下#个@ 将#个@放到脚边 扔下#份@ 把#个@丢在地面 脚下放#份@",
    "pickup_some": "捡起#个@ 收起地上的#份@ 地上捡#份@ 拾取#份@ 帮我把#个@捡起来 拿起脚下的#份@ 脚下的@捡#份 拾起#个@ 地上拿#个@ 捡回来#份@ 我脚边的#个@捡起来 地面上的@收#份",
    "stash_some": "存#份@进麻袋 把#个@放到麻袋 往麻袋里塞#份@ 将#份@装进麻袋 麻袋里放#个@ 收#份@进我的麻袋 拿#份@放进麻袋 把#份@塞到麻袋里 给麻袋装#个@ 往麻袋里存#个@ #份@帮我塞进麻袋 放#个@到随身麻袋",
    "retrieve_some": "从麻袋取出#份@ 麻袋里拿#份@ 给我从麻袋掏#个@ 麻袋里的@取#份 从我的麻袋里面拿出#个@ 从麻袋拿#份@出来 麻袋帮我取出#个@ 随身麻袋里掏出#份@ 麻袋取#份@ 从麻袋掏#份@出来 那只麻袋里取#个@ 从麻袋里拿出来#份@",
}


def samples(dev):
    r = random.Random(541 + dev)
    prefixes = (
        "请 请你 帮我 替我 给我 麻烦 麻烦你 你 你先 先 我想 赶紧 就 咱们 现在 劳驾",
        "请帮忙 麻烦帮我 顺便 咱 你给我 直接 这就 帮忙",
    )[dev].split()
    suffixes = (
        "吧 呀 呗 一下 就好 就行 啊 好了 给我 下",
        "就可以啦 吧 就行了 好啦 去吧",
    )[dev].split()
    negatives = (
        "别% 不要% %吗 %好不好 他说% 过会儿% 我考虑% 已经% 你说% 为什么% %之后再走 如果% %有用吗 下次% %怎么样 刚才% %了么 %的话 先不% %再出发",
        "她想% %有意思吗 考虑一下% 也许% %可以么 暂时别% 如果要% %会怎样",
    )[dev].split()
    data = {}
    for label, forms in FORMS.items():
        pool = forms.split()[-2:] if dev else forms.split()[:-2]
        seen = set()
        while len(seen) < (48 if dev else 260):
            s = (r.choice(prefixes) if r.random() < 0.9 else "") + r.choice(pool)
            if r.random() < 0.87:
                s += r.choice(suffixes)
            if s in data:
                continue
            data[s] = label
            seen.add(s)
            data[r.choice(negatives).replace("%", s)] = "reject"
    return data


def matrix(data, vocab):
    rows, cols = [], []
    for i, text in enumerate(data):
        for f in sorted(features(text)):
            if f in vocab:
                rows.append(i)
                cols.append(vocab[f])
    x = csr_matrix((np.ones(len(cols)), (rows, cols)), shape=(len(data), len(vocab)))
    return x, np.array([LABELS.index(op) for op in data.values()])


def main(out):
    train, dev = samples(False), samples(True)
    assert not train.keys() & dev.keys()
    vocab = {
        f: i for i, f in enumerate(sorted(set().union(*(features(t) for t in train))))
    }
    x, y = matrix(train, vocab)
    idx = np.arange(len(y))
    n = len(LABELS)

    def loss(w):
        weights = w.reshape(-1, n)
        logp = log_softmax(x @ weights, axis=1)
        cost = -logp[idx, y].sum() + 0.06 * (w @ w)
        delta = np.exp(logp)
        delta[idx, y] -= 1
        return cost, (x.T @ delta).ravel() + 0.12 * w

    fit = minimize(loss, np.zeros(n * len(vocab)), jac=True, method="L-BFGS-B")
    assert fit.success, fit.message
    weights = fit.x.reshape(-1, n).round(6)
    dx, dy = matrix(dev, vocab)
    probs = np.exp(log_softmax(dx @ weights, axis=1))
    guesses = probs.argmax(axis=1)
    trials = []
    for threshold in (0.5, 0.65, 0.75, 0.85, 0.9, 0.95, 0.98, 0.99, 0.995):
        accept = (guesses != 0) & (probs.max(axis=1) >= threshold)
        good = int((accept & (guesses == dy)).sum())
        bad = int((accept & (guesses != dy)).sum())
        trials.append(
            dict(threshold=threshold, good=good, bad=bad, utility=good - 25 * bad)
        )
    choice = max(trials, key=lambda t: t["utility"])
    summary = dict(
        train=len(train),
        dev=len(dev),
        positives=int((dy != 0).sum()),
        features=len(vocab),
        steps=fit.nit,
        trials=trials,
        choice=choice,
    )
    print(json.dumps(summary, indent=2))
    out.mkdir()
    (out / "training.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / "model.json").write_text(
        json.dumps(
            dict(
                labels=LABELS,
                threshold=choice["threshold"],
                weights=dict(zip(vocab, weights.tolist())),
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    main(p.parse_args().output)
