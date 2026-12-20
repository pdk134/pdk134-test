"""
RNN 歌词生成器学习脚本（重点：数据集构建）

任务：
    用 RNN / GRU / LSTM 学习词级语言模型。
    用 jieba 分词，每个词对应一个 embedding 向量（词向量）。
    给模型 SEQ_LEN 个词，让它预测下一个词，反复采样生成新歌词。

本脚本重点放在「数据集部分」：
    1. 从本地目录读取歌词文件；
    2. 从本地目录随机抽取 10 首歌（可复现）；
    3. 清洗歌词：去掉 [00:12.00] 时间轴、[作词:xxx] 标签、空白行等；
    4. 把 10 首歌拼成语料，按「歌」划分训练集 / 验证集，避免 leakage；
    5. 用 jieba 分词，建立词表 word <-> id；
    6. 用滑动窗口把长文本切成 (x, y) 训练样本；
    7. 用 DataLoader 按 batch 取数据。

为什么要按「歌」划分训练 / 验证集？
    如果随机切词，验证集里会出现训练集的相邻窗口，分数虚高。
    按歌划分更能检验模型是否学会了「写歌词」而不是「背上下文」。

歌词文件放哪里？
    studying/data/jay_lyrics/歌名.txt
    例如：studying/data/jay_lyrics/七里香.txt

运行：
    python studying/rnn_lyrics_generator.py

    或直接用命令行指定开头：
    python studying/rnn_lyrics_generator.py --seed-text "窗外的麻雀"

所有超参数都在脚本顶部的「全局配置」区修改。
首次运行会训练并保存模型到 studying/lyrics_rnn.pth，之后运行直接加载它生成。
生成结果保存到 studying/generated_lyrics.txt。
"""

from __future__ import annotations  # 为了支持 IDE 类型提示

import argparse  # 命令行参数解析
import math # 数学函数
import random # 随机数生成
import re # 正则表达式
from dataclasses import dataclass # 数据类
from pathlib import Path # 路径操作
from typing import List, Optional, Sequence, Tuple # 类型注解

import jieba # 中文分词
import torch # 深度学习框架
import torch.nn as nn # 神经网络模块
import torch.optim as optim # 优化器
from torch.utils.data import DataLoader, Dataset # 数据集


# =========================
# 0. 全局配置
# =========================

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LYRICS_DIR = SCRIPT_DIR / "data" / "jay_lyrics"
CHECKPOINT_PATH = SCRIPT_DIR / "lyrics_rnn.pth"


# 清洗歌词时允许保留的字符：中文、英文、数字、常见中英文标点。
# 换行在正则里单独处理，模型需要它来学习分行。
ALLOWED_PUNCT = "，。！？、；：…—,.!?;:'\"()《》 "

# 训练与生成的全部参数（内置，不需命令行传入）
N_SONGS = 10
VAL_SONGS = 1
SEQ_LEN = 12
STRIDE = 1
BATCH_SIZE = 64
EPOCHS = 60
LR = 1e-3
PATIENCE = 8
EMBEDDING_DIM = 64
HIDDEN_SIZE = 64
NUM_LAYERS = 1
RNN_TYPE = "lstm"
DROPOUT = 0.5
GENERATE_LEN = 200
TEMPERATURE = 0.8
TOP_K = 10
OUTPUT_PATH = SCRIPT_DIR / "generated_lyrics.txt"


@dataclass
class Song:
    """一首歌的极小数据结构。"""
    title: str
    text: str
    source: str = ""


class Tokenizer:
    """
    词级词表：用 jieba 分词，每个词对应一个 embedding 向量。

    换行作为独立 token，生成时才能一句一句分行。
    """
    def __init__(self, text: str):
        # 代码看到这里，下次再看
        tokens = [t for line in text.split("\n") for t in jieba.lcut(line)]
        self.tokens = sorted(set(tokens) | set(text))
        self.stoi = {token: i for i, token in enumerate(self.tokens)}
        self.itos = {i: token for token, i in self.stoi.items()}

    @classmethod
    def from_tokens(cls, tokens: Sequence[str]) -> "Tokenizer":
        """从 checkpoint 恢复词表，无需重新读语料。"""
        tokenizer = cls.__new__(cls)
        tokenizer.tokens = list(tokens)
        tokenizer.stoi = {t: i for i, t in enumerate(tokenizer.tokens)}
        tokenizer.itos = {i: t for t, i in tokenizer.stoi.items()}
        return tokenizer

    def __len__(self) -> int:
        return len(self.tokens)

    def encode(self, text: str) -> List[int]:
        tokens: List[str] = []
        for i, line in enumerate(text.split("\n")):
            if i > 0:
                tokens.append("\n")
            tokens.extend(jieba.lcut(line))
        return [self.stoi[t] for t in tokens if t in self.stoi]

    def decode(self, ids: Sequence[int]) -> str:
        return "".join(self.itos[int(i)] for i in ids)


class LyricsDataset(Dataset[Tuple[torch.Tensor, torch.Tensor]]):
    """
    滑动窗口数据集。

    假设 seq_len = 4，语料编码后是 [我, 想, 说, 你, 好, 吗]：
        x = [我, 想, 说, 你]   y = [想, 说, 你, 好]
        x = [想, 说, 你, 好]   y = [说, 你, 好, 吗]

    y 不是「只预测最后一个词」，而是每个时间步都预测下一个词。
    这样一条样本能产生 seq_len 个监督信号，训练效率更高。
    """
    def __init__(self, text: str, tokenizer: Tokenizer, seq_len: int, stride: int = 1):
        self.tokenizer = tokenizer
        self.seq_len = seq_len
        self.stride = stride
        self.data = tokenizer.encode(text)

        if len(self.data) <= seq_len:
            raise ValueError(
                f"语料太短：{len(self.data)} 个 token，seq_len={seq_len}。"
                f"请减少 --seq-len 或增加歌词数量。"
            )

        # range 的终点是 len(data) - seq_len（不含），
        # 保证 start + seq_len + 1 <= len(data)，不会越界。
        self.starts = list(range(0, len(self.data) - seq_len, stride))

    def __len__(self) -> int:
        return len(self.starts)

    def __getitem__(self, index: int) -> Tuple[torch.Tensor, torch.Tensor]:
        start = self.starts[index]
        x = self.data[start:start + self.seq_len]
        y = self.data[start + 1:start + self.seq_len + 1]
        return (
            torch.tensor(x, dtype=torch.long),
            torch.tensor(y, dtype=torch.long),
        )


# =========================
# 1. 数据集部分：读取 / 清洗 / 抽样 / 划分
# =========================

def read_text_file(path: Path) -> str:
    """兼容 utf-8 / utf-8-sig / gbk，避免 Windows 记事本编码坑。"""
    for encoding in ("utf-8-sig", "gbk", "utf-8"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


def clean_lyrics(raw: str, title: str = "") -> str:
    """
    清洗歌词文本。

    主要处理：
        - BOM 头；
        - [00:12.34] 这种 LRC 时间轴；
        - [作词:方文山] / [专辑:xxx] 这类元信息标签；
        - 多余空格、连续空行；
        - 标题行、歌手行、"歌词" 字样；
        - 不在白名单里的特殊符号。
    """
    text = raw.replace("\ufeff", "")

    # 去掉所有 [....] 标签（时间轴 + 元信息）
    text = re.sub(r"\[[^\]\n]*\]", "", text)
    text = re.sub(r"https?://\S+", "", text)

    # 统一空白
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)

    # 只保留允许的字符
    pattern = r"[^\u4e00-\u9fffA-Za-z0-9\n" + re.escape(ALLOWED_PUNCT) + r"]"
    text = re.sub(pattern, "", text)

    lines = [line.strip() for line in text.split("\n")]
    lines = [
        line for line in lines
        if line and line != title and "周杰伦" not in line and "歌词" not in line
    ]
    return "\n".join(lines).strip()


def load_songs_from_dir(
    lyrics_dir: Path,
    n_songs: int = 10
) -> List[Song]:
    """
    从目录里随机抽 n_songs 首歌。

    逻辑：
        1. 扫描 txt / lrc / lyric 文件；
        2. 如果候选歌单命中数量 >= n_songs，就只在候选歌单里抽；
           命中不足时使用「目录里所有文件」，避免误删用户自己的歌；
        3. random.shuffle + 截取，保证同样的 seed 结果可复现；
        4. 逐个读取并清洗。
    """
    if not lyrics_dir.exists():
        return []

    files = [
        p for p in lyrics_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".txt", ".lrc", ".lyric"}
    ]

    if not files:
        return []


    songs: List[Song] = []
    for path in files:
        raw = read_text_file(path)
        songs.append(Song(
            title=path.stem.strip(),
            text=clean_lyrics(raw, path.stem.strip()),
            source=str(path),
        ))

    # 统一按标题排序，打印时更好读；抽样随机性已经由 shuffle 决定。
    songs.sort(key=lambda s: s.title)
    return songs


def build_corpus(songs: Sequence[Song]) -> str:
    """把多首歌拼成一整段语料。"""
    return "\n".join(song.text for song in songs if song.text)


def split_songs(
    songs: Sequence[Song],
    val_size: int = 1,
    seed: int = 42,
) -> Tuple[List[Song], List[Song]]:
    """
    按「歌」划分训练 / 验证集。

    不要在 token 层面随机切分，否则验证窗口和训练窗口高度重叠。
    """
    songs = list(songs)
    if len(songs) <= 1:
        return songs, []

    index = list(range(len(songs)))
    random.Random(seed).shuffle(index)
    val_count = min(max(0, val_size), len(songs) - 1)
    val_index = set(index[:val_count])

    train_songs = [s for i, s in enumerate(songs) if i not in val_index]
    val_songs = [s for i, s in enumerate(songs) if i in val_index]
    return train_songs, val_songs


def inspect_dataset(
    mode: str,
    songs: Sequence[Song],
    tokenizer: Tokenizer,
    corpus: str,
    train_songs: Sequence[Song],
    val_songs: Sequence[Song],
    train_ds: LyricsDataset,
    val_ds: Optional[LyricsDataset],
) -> None:
    """把数据集的关键信息打印出来，方便你检查每一步是否符合预期。"""
    print("\n" + "=" * 60)
    print("数据集检查")
    print("=" * 60)
    print(f"语料来源       : {mode}")
    print(f"抽到的歌曲数   : {len(songs)}")
    for song in songs:
        print(f"  - {song.title:<12} {len(song.text):>5} 字  <- {song.source}")

    print(f"\n语料总字符数   : {len(corpus)}")
    print(f"词表大小       : {len(tokenizer)}")
    print(f"seq_len        : {SEQ_LEN}")
    print(f"stride         : {STRIDE}")
    print(f"训练集歌曲     : {[s.title for s in train_songs]}")
    print(f"验证集歌曲     : {[s.title for s in val_songs]}")
    print(f"训练样本数     : {len(train_ds)}")
    print(f"验证样本数     : {len(val_ds) if val_ds else 0}")

    x, y = train_ds[0]
    x_text = tokenizer.decode(x.tolist()).replace(chr(10), "\\n")
    y_text = tokenizer.decode(y.tolist()).replace(chr(10), "\\n")
    print("\n一条训练样本（\\n 表示换行）：")
    print(f"  x = {x_text}")
    print(f"  y = {y_text}")
    print("  含义：x 的第 i 个 token -> y 的第 i 个 token（即下一个 token）")
    print("=" * 60 + "\n")


# =========================
# 2. 模型部分
# =========================

class LyricsRNN(nn.Module):
    """
    词级语言模型。

    embedding: [B, T]    -> [B, T, E]
    rnn      : [B, T, E] -> [B, T, H]
    fc       : [B, T, H] -> [B, T, V]

    B=batch_size, T=seq_len, E=embedding_dim, H=hidden_size, V=vocab_size
    """
    def __init__(
        self,
        vocab_size: int,
        embedding_dim: int = 64,
        hidden_size: int = 64,
        num_layers: int = 1,
        rnn_type: str = "lstm",
        dropout: float = 0.5,
    ):
        super().__init__()
        self.rnn_type = rnn_type.lower()
        if self.rnn_type not in {"rnn", "gru", "lstm"}:
            raise ValueError(f"不支持的 rnn_type: {rnn_type}")

        self.embedding = nn.Embedding(vocab_size, embedding_dim)
        rnn_cls = {"rnn": nn.RNN, "gru": nn.GRU, "lstm": nn.LSTM}[self.rnn_type]
        self.rnn = rnn_cls(
            input_size=embedding_dim,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fc = nn.Linear(hidden_size, vocab_size)

    def forward(self, x: torch.Tensor, hidden=None):
        emb = self.embedding(x)
        out, hidden = self.rnn(emb, hidden)
        logits = self.fc(out)
        return logits, hidden


# =========================
# 3. 训练部分
# =========================

def run_epoch(
    model: LyricsRNN,
    loader: DataLoader[Tuple[torch.Tensor, torch.Tensor]],
    criterion: nn.Module,
    optimizer: Optional[optim.Optimizer],
    device: torch.device,
    training: bool,
) -> float:
    model.train(training)
    context = torch.enable_grad() if training else torch.no_grad()
    total_loss = 0.0
    total_tokens = 0

    with context:
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            if training and optimizer is not None:
                optimizer.zero_grad()

            logits, _ = model(x)
            # CrossEntropyLoss 接受 [N, C] 和 [N]
            loss = criterion(
                logits.reshape(-1, logits.size(-1)),
                y.reshape(-1),
            )

            if training and optimizer is not None:
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)
                optimizer.step()

            n = y.numel()
            total_loss += loss.item() * n
            total_tokens += n

    return total_loss / max(total_tokens, 1)


def train_model(
    train_ds: LyricsDataset,
    val_ds: Optional[LyricsDataset],
    tokenizer: Tokenizer,
    device: torch.device,
) -> LyricsRNN:
    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, drop_last=False)
    val_loader = (
        DataLoader(val_ds, batch_size=BATCH_SIZE, shuffle=False)
        if val_ds else None
    )

    model = LyricsRNN(
        vocab_size=len(tokenizer),
        embedding_dim=EMBEDDING_DIM,
        hidden_size=HIDDEN_SIZE,
        num_layers=NUM_LAYERS,
        rnn_type=RNN_TYPE,
        dropout=DROPOUT,
    ).to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LR)

    print(f"\n开始训练：{EPOCHS} epochs, 模型={RNN_TYPE.upper()}, 设备={device}")
    best_loss = float("inf")
    bad_epochs = 0

    for epoch in range(1, EPOCHS + 1):
        train_loss = run_epoch(model, train_loader, criterion, optimizer, device, training=True)

        if val_loader:
            val_loss = run_epoch(model, val_loader, criterion, None, device, training=False)
            tag = f"Val Loss: {val_loss:.4f} | Val PPL: {math.exp(min(val_loss, 20)):.2f}"
            score = val_loss
        else:
            tag = "Val: 无"
            score = train_loss

        if epoch == 1 or epoch % 5 == 0 or epoch == EPOCHS:
            print(
                f"Epoch [{epoch:>3}/{EPOCHS}] "
                f"Train Loss: {train_loss:.4f} | Train PPL: {math.exp(min(train_loss, 20)):.2f} | {tag}"
            )

        if score < best_loss - 1e-4:
            best_loss = score
            bad_epochs = 0
            torch.save({
                "model_state": model.state_dict(),
                "tokens": tokenizer.tokens,
                "config": {
                    "embedding_dim": EMBEDDING_DIM,
                    "hidden_size": HIDDEN_SIZE,
                    "num_layers": NUM_LAYERS,
                    "rnn_type": RNN_TYPE,
                    "dropout": DROPOUT,
                },
            }, CHECKPOINT_PATH)
        else:
            bad_epochs += 1
            if PATIENCE > 0 and bad_epochs >= PATIENCE:
                print(f"\n早停：连续 {bad_epochs} 轮没有改善，停止训练。")
                break

    print(f"\n训练完成，最佳 Loss: {best_loss:.4f}")
    print(f"模型已保存：{CHECKPOINT_PATH}")

    # 加载保存时的最佳权重，而不是最后一轮可能已过拟合的权重
    checkpoint = torch.load(CHECKPOINT_PATH, map_location=device)
    model.load_state_dict(checkpoint["model_state"])
    return model


# =========================
# 4. 生成部分
# =========================

@torch.no_grad()
def sample_lyrics(
    model: LyricsRNN,
    tokenizer: Tokenizer,
    seed_text: str,
    max_new_tokens: int,
    temperature: float,
    top_k: int,
    device: torch.device,
) -> str:
    """
    逐词采样。

    temperature 越小越保守（爱重复常见词），越大越随机。
    top_k 只从概率最高的 k 个词里采样，避免生成乱码。
    """
    model.eval()
    ids = tokenizer.encode(seed_text)
    if not ids:
        ids = [random.randrange(len(tokenizer))]

    x = torch.tensor([ids], dtype=torch.long, device=device)
    logits, hidden = model(x)
    next_logits = logits[:, -1, :]

    output = list(ids)

    for _ in range(max_new_tokens):
        probs = torch.softmax(next_logits / temperature, dim=-1)

        if top_k > 0:
            k = min(top_k, probs.size(-1))
            top_values, top_indices = torch.topk(probs, k, dim=-1)
            filtered = torch.zeros_like(probs).scatter_(-1, top_indices, top_values)
            probs = filtered / filtered.sum()

        next_id = int(torch.multinomial(probs, 1).item())
        output.append(next_id)

        x = torch.tensor([[next_id]], dtype=torch.long, device=device)
        logits, hidden = model(x, hidden)
        next_logits = logits[:, -1, :]

    return tokenizer.decode(output)


# =========================
# 5. main
# =========================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RNN 歌词生成器学习脚本（数据集为核心）")
    parser.add_argument("--seed-text", type=str, default=None, help="生成时的开头文字（不传则交互输入）")
    return parser.parse_args()


def main() -> None:
    # 优先接收命令行参数
    args = parse_args()
    # 设置随机种子
    random.seed(42)
    torch.manual_seed(42)
    # 优先使用 GPU 训练，没有则 CPU
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # ---------- 1. 读取歌词 ----------
    songs = load_songs_from_dir(DEFAULT_LYRICS_DIR, N_SONGS)


    if not songs:
        raise FileNotFoundError(
            f"没有找到歌词文件。请把 {N_SONGS} 个 txt 放到：\n"
            f"  {DEFAULT_LYRICS_DIR}\n"
            f"文件名建议用歌名，例如：{DEFAULT_LYRICS_DIR / '七里香.txt'}"
        )

    if len(songs) < N_SONGS:
        print(f"[提示] 当前只有 {len(songs)} 首歌，少于 {N_SONGS} 首，已全部使用。")
    songs = songs[:N_SONGS]

    # ---------- 2. 构建语料 & 词表 ----------
    corpus = build_corpus(songs)
    print(f"语料长度：{len(corpus)}")
 
    tokenizer = Tokenizer(corpus)
    print(f"词表大小：{len(tokenizer)}")

    # ---------- 3. 加载已有模型，或构建数据集并训练 ----------
    if CHECKPOINT_PATH.exists():
        checkpoint = torch.load(CHECKPOINT_PATH, map_location=device)
        tokenizer = Tokenizer.from_tokens(checkpoint["tokens"])
        model = LyricsRNN(vocab_size=len(tokenizer), **checkpoint["config"]).to(device)
        model.load_state_dict(checkpoint["model_state"])
        print(f"已加载模型：{CHECKPOINT_PATH}")
    else:
        train_songs, val_songs = split_songs(songs, VAL_SONGS, 42)
        train_text = build_corpus(train_songs)
        val_text = build_corpus(val_songs)

        # 验证集太短就直接不用，避免滑动窗口报错
        if len(tokenizer.encode(val_text or "")) <= SEQ_LEN:
            val_text = ""
            val_songs = []

        train_ds = LyricsDataset(train_text, tokenizer, SEQ_LEN, STRIDE)
        val_ds = LyricsDataset(val_text, tokenizer, SEQ_LEN, STRIDE) if val_text else None

        inspect_dataset(
            mode="本地歌词文件",
            songs=songs,
            tokenizer=tokenizer,
            corpus=corpus,
            train_songs=train_songs,
            val_songs=val_songs,
            train_ds=train_ds,
            val_ds=val_ds,
        )

        model = train_model(train_ds, val_ds, tokenizer, device)

    # ---------- 4. 生成并保存到文件 ----------
    if args.seed_text:
        seed_text = args.seed_text
    else:
        seed_text = input("请输入歌词开头：").strip()
        if not seed_text:
            raise ValueError("歌词开头不能为空。")

    result = sample_lyrics(
        model=model,
        tokenizer=tokenizer,
        seed_text=seed_text,
        max_new_tokens=GENERATE_LEN,
        temperature=TEMPERATURE,
        top_k=TOP_K,
        device=device,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        f"开头：{seed_text}\n{'-' * 40}\n{result}\n",
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print(f"生成结果（开头：{seed_text}）")
    print("=" * 60)
    print(result)
    print("=" * 60)
    print(f"已保存到：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()
