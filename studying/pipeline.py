"""使用 ModelScope 的 StructBERT 中文情感分类模型做推理。

该模型是 EasyNLP 格式：config.json 缺少 model_type，权重前缀为 encoder.，
无法直接交给 transformers.pipeline。本脚本先转换为标准 HuggingFace 格式再调用。
"""

import json
import shutil
from pathlib import Path

import torch  # 深度学习框架
from transformers import pipeline
from modelscope import snapshot_download

# 下载到指定路径
root_path = 'D:/gitProjects/data'
hf_dir = Path(root_path) / 'structbert-sentiment-hf'


def to_hf_format(src, dst):
    """把 EasyNLP/StructBERT 快照转成标准 transformers 目录。"""
    dst.mkdir(parents=True, exist_ok=True)

    # 1. config.json 补上 AutoConfig 必需的 model_type 及分类头信息
    cfg = json.loads((src / 'config.json').read_text(encoding='utf-8'))
    cfg.update({
        'model_type': 'bert',
        'architectures': ['BertForSequenceClassification'],
        'num_labels': 2,
        'id2label': {'0': '负面', '1': '正面'},
        'label2id': {'负面': 0, '正面': 1},
    })
    (dst / 'config.json').write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8'
    )

    # 2. 分词器词表
    shutil.copy(src / 'vocab.txt', dst / 'vocab.txt')

    # 3. 权重键名 encoder.* -> bert.*，与 HF BertForSequenceClassification 对齐
    sd = torch.load(src / 'pytorch_model.bin', map_location='cpu', weights_only=True)
    sd_hf = {
        ('bert.' + k[len('encoder.'):] if k.startswith('encoder.') else k): v
        for k, v in sd.items()
        if k != 'encoder.embeddings.position_ids'   # HF 不需要这个缓冲
    }
    torch.save(sd_hf, dst / 'pytorch_model.bin')


model_dir = snapshot_download(
    'iic/nlp_structbert_sentiment-classification_chinese-base',
    cache_dir=root_path
)

# 首次运行做一次格式转换，之后直接复用
if not (hf_dir / 'config.json').exists():
    print('正在转换为标准 HuggingFace 格式 ...')
    to_hf_format(Path(model_dir), hf_dir)

# 加载模型
model = pipeline('sentiment-analysis', model=str(hf_dir), tokenizer=str(hf_dir))

# 预测
result = model('今天天气不错')
print(result)
