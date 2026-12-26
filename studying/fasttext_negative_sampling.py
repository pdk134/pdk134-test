"""
fastText 负采样（Negative Sampling）原理 + 案例讲解
====================================================
纯 Python 实现，不依赖 fasttext / numpy / torch，可直接运行。

本脚本把原理拆成 4 步，并结合一个小语料逐项演示：
  1. fastText 的词表示：词向量 = 词本身 + 字符 n-gram（子词）向量之和
  2. 负采样的动机与采样分布：用 sqrt(count) 建采样表（fastText 源码 pow(count, 0.5)）
  3. 负采样损失函数与梯度推导
  4. 案例演练：打印一次采样过程、训练前后损失与词向量相似度变化
"""

import math
import random
from collections import Counter

random.seed(42)

# ============================================================
# 0. 案例语料：分词后的中文句子（英文语料同理，按空格切词即可）
# ============================================================
CORPUS = [
    ["我", "喜欢", "吃", "苹果"],
    ["我", "喜欢", "吃", "香蕉"],
    ["我", "喜欢", "喝", "牛奶"],
    ["苹果", "和", "香蕉", "是", "水果"],
    ["牛奶", "和", "苹果", "都", "好喝"],
    ["吃", "苹果", "很", "开心"],
    ["吃", "香蕉", "很", "开心"],
    ["喝", "牛奶", "很", "开心"],
]

DIM = 6          # 向量维度（教学用小维度，方便观察）
WINDOW = 1       # 上下文窗口大小
NEG_K = 5        # 每个正样本抽 5 个负样本（fastText 默认 -neg 5）
LR = 0.05        # 学习率
EPOCHS = 100     # 训练轮数
N_MIN = N_MAX = 3  # 字符 n-gram 长度范围

# 统计词频与构建词表
word_counts = Counter(w for sent in CORPUS for w in sent)
vocab = sorted(word_counts.keys())
word2id = {w: i for i, w in enumerate(vocab)}
print("词表大小 |V| =", len(vocab))
print("词频：", dict(word_counts))
print()


# ============================================================
# 1. fastText 的子词（subword）表示
# ============================================================
def char_ngrams(word, n_min=N_MIN, n_max=N_MAX):
    """给词加上边界符 < >，再滑动截取字符 n-gram。"""
    padded = "<" + word + ">"
    grams = []
    for n in range(n_min, n_max + 1):
        if len(padded) < n:
            grams.append(padded)
        else:
            grams.extend(padded[i:i + n] for i in range(len(padded) - n + 1))
    return grams


print("=" * 60)
print("第 1 步：fastText 的子词表示")
print("=" * 60)
for w in ["苹果", "苹果树", "香蕉"]:
    print(f"  「{w}」 -> {char_ngrams(w)}")
print("  说明：「苹果」与「苹果树」共享 <苹果 这个子词，")
print("        因此形态/构词相近的词能学到相近向量，未登录词也能拼出向量。")
print("  注意：fastText 中中心词向量由子词向量求和得到，而输出（上下文）词向量按整词存储。")
print()

# 输入层参数：每个子词一个向量；输出层参数：每个词一个向量
all_grams = sorted({g for w in vocab for g in char_ngrams(w)})
gram2id = {g: i for i, g in enumerate(all_grams)}
WI = [[random.uniform(-0.2, 0.2) for _ in range(DIM)] for _ in all_grams]  # 子词向量
WO = [[random.uniform(-0.2, 0.2) for _ in range(DIM)] for _ in vocab]      # 输出词向量


def hidden(word):
    """中心词向量 = 该词所有子词向量之和（fastText 的核心做法）。"""
    h = [0.0] * DIM
    for g in char_ngrams(word):
        v = WI[gram2id[g]]
        for d in range(DIM):
            h[d] += v[d]
    return h


# ============================================================
# 2. 负采样分布：按词频的平方根建采样表
# ============================================================
class NegativeSampler:
    """
    fastText 源码 NegativeSamplingLoss 的构造方式：
        weight[i] = pow(count[i], 0.5)
    再按 weight 占比把每个词的 id 重复填入一张大表，采样时 uniform 抽一个下标。
    对比：word2vec 论文用 count^0.75；fastText 用 count^0.5（更平缓）。
    """

    def __init__(self, counts, power=0.5, table_size=10_000):
        weights = [c ** power for c in counts]
        total = sum(weights)
        self.table = []
        for i, w in enumerate(weights):
            self.table.extend([i] * int(w / total * table_size))

    def sample(self, exclude, k):
        """抽 k 个负样本（fastText 的 getNegative 会跳过目标词）。"""
        excluded = {exclude} if isinstance(exclude, int) else set(exclude)
        out = []
        while len(out) < k:
            idx = random.choice(self.table)
            if idx not in excluded:
                out.append(idx)
        return out


counts = [word_counts[w] for w in vocab]
sampler = NegativeSampler(counts)
prob = [c ** 0.5 / sum(x ** 0.5 for x in counts) for c in counts]

print("=" * 60)
print("第 2 步：负采样分布（为什么要按词频开方？）")
print("=" * 60)
print("  完整 softmax 要对全部 |V| 个词打分，词表百万级时开销巨大；")
print("  负采样只让模型区分「1 个真实上下文词 vs k 个随机噪声词」，")
print(f"  每次只需 {NEG_K + 1} 次点积，而不是 |V| 次。")
print("  采样概率 ∝ count^0.5：高频词更容易被当负样本，但不会过分集中。")
for w, c, p in zip(vocab, counts, prob):
    print(f"    {w:<4s} count={c:<2d}  P(neg)≈{p:.3f}")
print()


# ============================================================
# 3. 负采样损失函数与梯度
# ============================================================
def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


def softplus(x):
    """log(1 + exp(x))，数值稳定；-log(sigmoid(x)) == softplus(-x)"""
    if x > 20:
        return x
    if x < -20:
        return math.exp(x)
    return math.log1p(math.exp(x))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def pair_loss_and_grad(center, context, update=True, neg_ids=None):
    """
    对 (中心词 center, 真实上下文 context) 计算 SGNS 损失与梯度：
        L = -log σ(u_c · h) - Σ_j log σ(-u_{n_j} · h)
    梯度：
        ∂L/∂u_c     = (σ(s) - 1) · h
        ∂L/∂u_{n_j} = σ(s_j) · h
        ∂L/∂h       = (σ(s) - 1) · u_c + Σ_j σ(s_j) · u_{n_j}
    其中 h 是子词向量之和，故 ∂L/∂h 再均摊回各子词向量。
    """
    ctx_id = word2id[context]
    if neg_ids is None:
        neg_ids = sampler.sample(ctx_id, NEG_K)
    h = hidden(center)

    s_pos = dot(WO[ctx_id], h)
    loss = softplus(-s_pos)                 # 等价于 -log(sigmoid(s_pos))，避免 log(0)
    grad_h = [(sigmoid(s_pos) - 1) * x for x in WO[ctx_id]]

    # 记录本轮采样明细，供案例打印
    detail = {"pos": (context, s_pos), "negs": []}

    if update:
        g_pos = (sigmoid(s_pos) - 1) * LR
        for d in range(DIM):
            WO[ctx_id][d] += g_pos * h[d]

    for nid in neg_ids:
        s_neg = dot(WO[nid], h)
        loss += softplus(s_neg)             # 等价于 -log(sigmoid(-s_neg))
        g_neg = sigmoid(s_neg)
        detail["negs"].append((vocab[nid], s_neg))
        for d in range(DIM):
            grad_h[d] += g_neg * WO[nid][d]
        if update:
            # SGD: u_neg -= lr * σ(s_neg) * h，把负样本推远
            for d in range(DIM):
                WO[nid][d] -= g_neg * LR * h[d]

    if update:
        # 梯度裁剪：限制隐藏层梯度范数，避免小语料 + 子词共享导致的震荡
        norm = math.sqrt(dot(grad_h, grad_h)) + 1e-12
        scale = min(1.0, 1.0 / norm)
        grams = char_ngrams(center)
        for g in grams:
            gid = gram2id[g]
            for d in range(DIM):
                WI[gid][d] -= LR * scale * grad_h[d] / len(grams)

    return loss, detail


def cosine(a, b):
    return dot(a, b) / (math.sqrt(dot(a, a)) * math.sqrt(dot(b, b)) + 1e-12)


# ============================================================
# 4. 案例演练
# ============================================================
def make_pairs():
    """按窗口 WINDOW 生成 (中心词, 上下文词) 正样本对。"""
    pairs = []
    for sent in CORPUS:
        for i, center in enumerate(sent):
            for j in range(max(0, i - WINDOW), min(len(sent), i + WINDOW + 1)):
                if i != j:
                    pairs.append((center, sent[j]))
    return pairs


pairs = make_pairs()


# 先按 sqrt(count) 分布抽好一批固定负样本：
# 真实 fastText 每轮重新采样且只排除当前目标词；这里为便于教学观察收敛，
# 固定样本并额外排除该中心词的所有真实上下文，避免小词表中出现矛盾标签。
pos_contexts = {}
for c, ctx in pairs:
    pos_contexts.setdefault(c, set()).add(word2id[ctx])

_state = random.getstate()
random.seed(999)
CASES = [(c, ctx, sampler.sample(pos_contexts[c], NEG_K)) for c, ctx in pairs]
random.setstate(_state)


print("=" * 60)
print("第 3 步：案例 — 以「我 喜欢 吃 苹果」为例")
print("=" * 60)
print(f"  句子：{' '.join(CORPUS[0])} ，窗口 = {WINDOW}")
first_sent = CORPUS[0]
first_pairs = [(first_sent[i], first_sent[j])
               for i in range(len(first_sent))
               for j in range(max(0, i - WINDOW), min(len(first_sent), i + WINDOW + 1))
               if i != j]
print(f"  该句生成的正样本对：{first_pairs}")
print()

# 取第一个正样本 ("我", "喜欢") 展示一次完整的负采样过程
loss0, detail0 = pair_loss_and_grad("我", "喜欢", update=False, neg_ids=CASES[0][2])
print("  单次采样明细（中心词「我」，真实上下文「喜欢」）：")
print(f"    正样本  ({detail0['pos'][0]:<3s}) 点积 = {detail0['pos'][1]:+.4f}  -> 希望 σ 越大越好（推近）")
for nw, s in detail0["negs"]:
    print(f"    负样本  ({nw:<3s}) 点积 = {s:+.4f}  -> 希望 σ 越小越好（推远）")
print(f"    该样本损失 = {loss0:.4f}")
print()

print("=" * 60)
print("第 4 步：训练过程（SGD + 负采样）")
print("=" * 60)
print("  目标：最大化正样本点积、最小化负样本点积，即最小化上面的损失")

for epoch in range(1, EPOCHS + 1):
    total_loss = 0.0
    for center, context, neg_ids in CASES:
        loss, _ = pair_loss_and_grad(center, context, update=True, neg_ids=neg_ids)
        total_loss += loss
    avg_loss = total_loss / len(CASES)
    if epoch in (1, 20, 40, 60, 80, EPOCHS):
        print(f"  epoch {epoch:3d} | 平均损失 = {avg_loss:.4f}")

# 用同一组固定负样本对比训练前后该样本的损失
loss_after, _ = pair_loss_and_grad("我", "喜欢", update=False, neg_ids=CASES[0][2])
print()
print(f"  同一正样本（含相同负样本）的损失：{loss0:.4f} -> {loss_after:.4f}")
print()
print("=" * 60)
print("总结：fastText 负采样 = 子词求和表示中心词 + 按 sqrt(count) 抽负样本")
print("      + 用 k+1 个 sigmoid 二分类损失替代全词表 softmax。")
print("=" * 60)
