"""
RNN 歌词生成器学习脚本（重点：数据集构建）

任务：
    用 RNN / GRU / LSTM 学习字符级语言模型。
    给模型 SEQ_LEN 个字符，让它预测下一个字符，反复采样生成新歌词。

本脚本重点放在「数据集部分」：
    1. 从本地目录读取周杰伦歌词 txt 文件；
    2. 从候选歌单中随机抽取 10 首（可复现）；
    3. 清洗歌词：去掉 [00:12.00] 时间轴、[作词:xxx] 标签、空白行等；
    4. 把 10 首歌拼成语料，按「歌」划分训练集 / 验证集，避免 leakage；
    5. 建立字符词表 char <-> id；
    6. 用滑动窗口把长文本切成 (x, y) 训练样本；
    7. 用 DataLoader 按 batch 取数据。

为什么要按「歌」划分训练 / 验证集？
    如果随机切字符，验证集里会出现训练集的相邻窗口，分数虚高。
    按歌划分更能检验模型是否学会了「写歌词」而不是「背上下文」。

歌词文件放哪里？
    studying/data/jay_lyrics/歌名.txt
    例如：studying/data/jay_lyrics/七里香.txt

运行示例：
    # 只看数据集构建过程，不训练
    python studying/rnn_lyrics_generator.py --inspect-data

    # 用本地 10 首歌词训练并生成
    python studying/rnn_lyrics_generator.py --epochs 80 --generate-len 200

    # 没有歌词文件时，用内置演示语料跑通流程（非真实歌词）
    python studying/rnn_lyrics_generator.py --demo --epochs 5 --generate-len 120

    # 强制要求必须有本地歌词文件
    python studying/rnn_lyrics_generator.py --strict
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset


# =========================
# 0. 全局配置
# =========================

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LYRICS_DIR = SCRIPT_DIR / "data" / "jay_lyrics"
CHECKPOINT_PATH = SCRIPT_DIR / "lyrics_rnn.pth"

# 候选歌单：目录里如果有这些名字的 txt，就只从它们里面随机抽 10 首。
# 如果你用了别的歌名，也没有关系：没有任何匹配时会自动改为「目录下全部 txt」。
CANDIDATE_SONGS: Tuple[str, ...] = (
    "七里香", "青花瓷", "夜曲", "晴天", "夜的钢琴曲",
    "稻香", "双截棍", "以父之名", "东风破", "简单爱",
    "听妈妈的话", "千里之外", "告白气球", "烟花易冷", "红尘客栈",
)

# 允许的字符：中文、英文、数字、换行，以及常见中英文标点。
# 保留换行非常重要，否则模型学不到「一句一句写」的感觉。
ALLOWED_PUNCT = "，。！？、；：…—,.!?;:'\"()《》 "


@dataclass
class Song:
    """一首歌的极小数据结构。"""
    title: str
    text: str
    source: str = ""


class CharTokenizer:
    """
    字符级词表。

    和分词器不同，这里一个汉字/标点/换行就是一个 token。
    对中文歌词来说，字符级建模简单直接，非常适合入门。
    """
    def __init__(self, text: str):
        self.chars: List[str] = sorted(set(text))
        self.stoi: Dict[str, int] = {c: i for i, c in enumerate(self.chars)}
        self.itos: Dict[int, str] = {i: c for c, i in self.stoi.items()}

    def __len__(self) -> int:
        return len(self.chars)

    def encode(self, text: str) -> List[int]:
        # 语料外字符直接丢弃，避免生成时出现未知符号。
        return [self.stoi[c] for c in text if c in self.stoi]

    def decode(self, ids: Sequence[int]) -> str:
        return "".join(self.itos[int(i)] for i in ids)


class LyricsDataset(Dataset):
    """
    滑动窗口数据集。

    假设 seq_len = 4，语料编码后是 [我, 想, 说, 你, 好, 吗]：
        x = [我, 想, 说, 你]   y = [想, 说, 你, 好]
        x = [想, 说, 你, 好]   y = [说, 你, 好, 吗]

    注意 y 不是「只预测最后一个字」，而是每个时间步都预测下一个字。
    这样一条样本能产生 seq_len 个监督信号，训练效率更高。
    """
    def __init__(self, text: str, tokenizer: CharTokenizer, seq_len: int, stride: int = 1):
        self.tokenizer = tokenizer
        self.seq_len = seq_len
        self.stride = stride
        self.data = tokenizer.encode(text)

        if len(self.data) <= seq_len:
            raise ValueError(
                f"语料太短：{len(self.data)} 个字符，seq_len={seq_len}。"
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
    n_songs: int = 10,
    seed: int = 42,
    preferred_titles: Optional[Sequence[str]] = None,
) -> List[Song]:
    """
    从目录里随机抽 n_songs 首歌。

    逻辑：
        1. 扫描 txt / lrc / lyric 文件；
        2. 如果文件名命中候选歌单，就只在候选歌单里抽；
           如果没有任何命中，就退化为「目录里所有文件」；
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

    if preferred_titles:
        title_set = set(preferred_titles)
        matched = [p for p in files if p.stem.strip() in title_set]
        if matched:  # 有命中才过滤，否则尊重用户自己的命名
            files = matched

    rng = random.Random(seed)
    rng.shuffle(files)
    picked = files[:n_songs]

    songs: List[Song] = []
    for path in picked:
        raw = read_text_file(path)
        songs.append(Song(
            title=path.stem.strip(),
            text=clean_lyrics(raw, path.stem.strip()),
            source=str(path),
        ))

    # 统一按标题排序，打印时更好读；抽样随机性已经由 shuffle 决定。
    songs.sort(key=lambda s: s.title)
    return songs


def load_songs_from_json(path: Path) -> List[Song]:
    """
    可选：从一个 json 文件读取歌词，格式二选一：

        {"七里香": "歌词文本...", "青花瓷": "歌词文本..."}

    或：

        [{"title": "七里香", "lyrics": "歌词文本..."}]
    """
    data = json.loads(read_text_file(path))
    songs: List[Song] = []

    if isinstance(data, dict):
        for title, lyrics in data.items():
            songs.append(Song(title=title, text=clean_lyrics(str(lyrics), title), source=str(path)))
    elif isinstance(data, list):
        for item in data:
            title = str(item.get("title", "未命名"))
            lyrics = item.get("lyrics", item.get("text", ""))
            songs.append(Song(title=title, text=clean_lyrics(str(lyrics), title), source=str(path)))

    return songs


def demo_songs() -> List[Song]:
    """
    内置演示语料：全部为原创示例文本，不是真实歌词。
    仅用于在没有歌词文件时跑通整个 pipeline。
    """
    raw = [
        ("演示曲01", "风从窗前轻轻走过\n把白云推向远方的山坡\n我在路上数着脚印\n等一颗星落入河"),
        ("演示曲02", "夏天的风穿过小巷\n树影摇晃像旧时光\n你说远方有海浪\n我说这里就有光"),
        ("演示曲03", "雨落在青石板的街\n灯影把夜色慢慢叠\n一把伞遮住两个季节\n脚步声写成诗篇"),
        ("演示曲04", "月亮挂在屋檐\n猫在墙头看天\n我把心事折成小船\n漂向无声的夜"),
        ("演示曲05", "春天的花会开\n候鸟会回来\n我们在人群中走散\n又在回忆里相逢"),
        ("演示曲06", "时钟走得很慢\n茶香绕着窗栏\n一页没写完的信\n放在旧书里面"),
        ("演示曲07", "火车穿过原野\n带走一整个夏天\n站台上的告白\n被风吹成落叶"),
        ("演示曲08", "云在山顶停留\n溪水唱着歌走\n我背着小小的梦\n不问归途有多久"),
        ("演示曲09", "雪落满整个城\n脚印一步一步深\n炉火映着谁的影\n把寒冬变暖春"),
        ("演示曲10", "清晨的第一道光\n照进半开的窗\n我把昨天的疑问\n交给今天的太阳"),
    ]
    return [Song(title=t, text=clean_lyrics(text, t), source="内置演示语料") for t, text in raw]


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

    不要在字符层面随机切分，否则验证窗口和训练窗口高度重叠。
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
    tokenizer: CharTokenizer,
    corpus: str,
    train_songs: Sequence[Song],
    val_songs: Sequence[Song],
    train_ds: LyricsDataset,
    val_ds: Optional[LyricsDataset],
    args: argparse.Namespace,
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
    print(f"seq_len        : {args.seq_len}")
    print(f"stride         : {args.stride}")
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
    print("  含义：x 的第 i 个字符 -> y 的第 i 个字符（即下一个字符）")
    print("=" * 60 + "\n")


# =========================
# 2. 模型部分
# =========================

class LyricsRNN(nn.Module):
    """
    字符级语言模型。

    embedding: [B, T]    -> [B, T, E]
    rnn      : [B, T, E] -> [B, T, H]
    fc       : [B, T, H] -> [B, T, V]

    B=batch_size, T=seq_len, E=embedding_dim, H=hidden_size, V=vocab_size
    """
    def __init__(
        self,
        vocab_size: int,
        embedding_dim: int = 64,
        hidden_size: int = 128,
        num_layers: int = 2,
        rnn_type: str = "lstm",
        dropout: float = 0.2,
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
    loader: DataLoader,
    criterion: nn.Module,
    optimizer: Optional[torch.optim.Optimizer],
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
            if training:
                optimizer.zero_grad()

            logits, _ = model(x)
            # CrossEntropyLoss 接受 [N, C] 和 [N]
            loss = criterion(
                logits.reshape(-1, logits.size(-1)),
                y.reshape(-1),
            )

            if training:
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)
                optimizer.step()

            n = y.numel()
            total_loss += loss.item() * n
            total_tokens += n

    return total_loss / max(total_tokens, 1)


def train_model(
    args: argparse.Namespace,
    train_ds: LyricsDataset,
    val_ds: Optional[LyricsDataset],
    tokenizer: CharTokenizer,
    device: torch.device,
) -> LyricsRNN:
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, drop_last=False)
    val_loader = (
        DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)
        if val_ds else None
    )

    model = LyricsRNN(
        vocab_size=len(tokenizer),
        embedding_dim=args.embedding_dim,
        hidden_size=args.hidden_size,
        num_layers=args.num_layers,
        rnn_type=args.rnn_type,
        dropout=args.dropout,
    ).to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)

    print(f"\n开始训练：{args.epochs} epochs, 模型={args.rnn_type.upper()}, 设备={device}")
    best_loss = float("inf")

    for epoch in range(1, args.epochs + 1):
        train_loss = run_epoch(model, train_loader, criterion, optimizer, device, training=True)

        if val_loader:
            val_loss = run_epoch(model, val_loader, criterion, None, device, training=False)
            tag = f"Val Loss: {val_loss:.4f} | Val PPL: {math.exp(min(val_loss, 20)):.2f}"
            score = val_loss
        else:
            tag = "Val: 无（语料太短）"
            score = train_loss

        if epoch == 1 or epoch % 5 == 0 or epoch == args.epochs:
            print(
                f"Epoch [{epoch:>3}/{args.epochs}] "
                f"Train Loss: {train_loss:.4f} | Train PPL: {math.exp(min(train_loss, 20)):.2f} | {tag}"
            )

        if score < best_loss:
            best_loss = score
            torch.save({
                "model_state": model.state_dict(),
                "chars": tokenizer.chars,
                "config": {
                    "embedding_dim": args.embedding_dim,
                    "hidden_size": args.hidden_size,
                    "num_layers": args.num_layers,
                    "rnn_type": args.rnn_type,
                    "dropout": args.dropout,
                },
                "seq_len": args.seq_len,
            }, CHECKPOINT_PATH)

    print(f"\n训练完成，最佳 Loss: {best_loss:.4f}")
    print(f"模型已保存：{CHECKPOINT_PATH}")
    return model


# =========================
# 4. 生成部分
# =========================

@torch.no_grad()
def sample_lyrics(
    model: LyricsRNN,
    tokenizer: CharTokenizer,
    seed_text: str,
    max_new_chars: int,
    temperature: float,
    top_k: int,
    device: torch.device,
) -> str:
    """
    逐字符采样。

    temperature 越小越保守（爱重复常见字），越大越随机。
    top_k 只从概率最高的 k 个字符里采样，避免生成乱码。
    """
    model.eval()
    ids = tokenizer.encode(seed_text)
    if not ids:
        ids = [random.randrange(len(tokenizer))]

    x = torch.tensor([ids], dtype=torch.long, device=device)
    logits, hidden = model(x)
    next_logits = logits[:, -1, :]

    output = list(ids)

    for _ in range(max_new_chars):
        probs = torch.softmax(next_logits / temperature, dim=-1)

        if top_k > 0:
            k = min(top_k, probs.size(-1))
            top_values, top_indices = torch.topk(probs, k, dim=-1)
            filtered = torch.zeros_like(probs).scatter_(-1, top_indices, top_values)
            probs = filtered / filtered.sum()

        next_id = torch.multinomial(probs, 1).item()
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
    parser.add_argument("--lyrics-dir", type=Path, default=DEFAULT_LYRICS_DIR, help="歌词 txt 目录")
    parser.add_argument("--songs-json", type=Path, default=None, help="可选：从 json 读取歌词")
    parser.add_argument("--n-songs", type=int, default=10, help="随机抽取多少首歌")
    parser.add_argument("--val-songs", type=int, default=1, help="留几首歌做验证集")
    parser.add_argument("--seed", type=int, default=42, help="随机种子，保证抽样可复现")

    parser.add_argument("--seq-len", type=int, default=20, help="用多少个字符预测下一个字符")
    parser.add_argument("--stride", type=int, default=1, help="滑动窗口步长，调大可减少样本数")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--lr", type=float, default=2e-3)

    parser.add_argument("--embedding-dim", type=int, default=64)
    parser.add_argument("--hidden-size", type=int, default=128)
    parser.add_argument("--num-layers", type=int, default=2)
    parser.add_argument("--rnn-type", choices=["rnn", "gru", "lstm"], default="lstm")
    parser.add_argument("--dropout", type=float, default=0.2)

    parser.add_argument("--seed-text", type=str, default=None, help="生成时的开头文字")
    parser.add_argument("--generate-len", type=int, default=200, help="生成多少个字符")
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--top-k", type=int, default=10)

    parser.add_argument("--inspect-data", action="store_true", help="只构建并检查数据集，不训练")
    parser.add_argument("--demo", action="store_true", help="强制使用内置演示语料")
    parser.add_argument("--strict", action="store_true", help="找不到歌词文件时直接报错")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # ---------- 1. 读取歌词 ----------
    mode = "本地歌词文件"
    songs: List[Song] = []

    if args.songs_json and args.songs_json.exists():
        songs = load_songs_from_json(args.songs_json)
        mode = f"json: {args.songs_json}"
    elif not args.demo:
        songs = load_songs_from_dir(
            lyrics_dir=args.lyrics_dir,
            n_songs=args.n_songs,
            seed=args.seed,
            preferred_titles=CANDIDATE_SONGS,
        )

    if not songs:
        if args.strict:
            raise FileNotFoundError(
                f"没有找到歌词文件。请把 {args.n_songs} 个 txt 放到：\n"
                f"  {args.lyrics_dir}\n"
                f"文件名建议用歌名，例如：{args.lyrics_dir / '七里香.txt'}\n"
                f"或者使用 --songs-json 指定歌词 json。"
            )
        print(f"[提示] {args.lyrics_dir} 中没有可用歌词，改用内置演示语料（非真实歌词）。")
        print("[提示] 放入歌词文件后去掉 --demo 即可用真实语料训练。")
        songs = demo_songs()
        mode = "内置演示语料（原创示例，非真实歌词）"

    if len(songs) < args.n_songs:
        print(f"[提示] 当前只有 {len(songs)} 首歌，少于 {args.n_songs} 首，已全部使用。")
    songs = songs[:args.n_songs]

    # ---------- 2. 构建语料 & 词表 ----------
    corpus = build_corpus(songs)
    tokenizer = CharTokenizer(corpus)

    # ---------- 3. 按歌划分训练 / 验证集 ----------
    train_songs, val_songs = split_songs(songs, args.val_songs, args.seed)
    train_text = build_corpus(train_songs)
    val_text = build_corpus(val_songs)

    # 验证集太短就直接不用，避免滑动窗口报错
    if len(tokenizer.encode(val_text or "")) <= args.seq_len:
        val_text = ""
        val_songs = []

    train_ds = LyricsDataset(train_text, tokenizer, args.seq_len, args.stride)
    val_ds = LyricsDataset(val_text, tokenizer, args.seq_len, args.stride) if val_text else None

    inspect_dataset(
        mode=mode,
        songs=songs,
        tokenizer=tokenizer,
        corpus=corpus,
        train_songs=train_songs,
        val_songs=val_songs,
        train_ds=train_ds,
        val_ds=val_ds,
        args=args,
    )

    if args.inspect_data:
        return

    # ---------- 4. 训练 ----------
    if args.epochs <= 0:
        print("--epochs <= 0，跳过训练。")
        return

    model = train_model(args, train_ds, val_ds, tokenizer, device)

    # ---------- 5. 生成 ----------
    if args.seed_text:
        seed_text = args.seed_text
    else:
        lines = [line for line in train_text.split("\n") if line]
        seed_text = random.choice(lines) if lines else train_text[:args.seq_len]

    result = sample_lyrics(
        model=model,
        tokenizer=tokenizer,
        seed_text=seed_text,
        max_new_chars=args.generate_len,
        temperature=args.temperature,
        top_k=args.top_k,
        device=device,
    )

    print("\n" + "=" * 60)
    print(f"生成结果（开头：{seed_text}）")
    print("=" * 60)
    print(result)
    print("=" * 60)


if __name__ == "__main__":
    main()
