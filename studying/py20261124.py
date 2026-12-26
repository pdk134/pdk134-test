import torch
import torch.nn as nn


class RNNModel(nn.Module):
    """基于 RNN 的简化情感分类模型：输入长度为 5 的词索引序列，输出二分类 logits。"""

    def __init__(self):
        super(RNNModel, self).__init__()

        # 词嵌入层：词表大小 10（索引 0~9），每个词映射为 8 维向量
        self.embedding = nn.Embedding(10, 8)

        # 循环网络层：输入维度 8，隐藏维度 16，1 层，batch_first=True
        self.rnn = nn.RNN(8, 16, num_layers=1, batch_first=True)

        # 全连接层：把最终隐藏状态 16 维映射到 2 个情感类别
        self.fc = nn.Linear(16, 2)

    def forward(self, x):
        """
        x: (batch_size, seq_len)，元素为词索引 0~9
        返回: logits，形状 (batch_size, 2)
        """
        # (batch, seq_len) -> (batch, seq_len, 8)
        emb = self.embedding(x)

        # output: (batch, seq_len, 16)；hn: (1, batch, 16)
        output, hn = self.rnn(emb)

        # 取最后一个时间步（最后一层）的隐藏状态 -> (batch, 16)
        last_hidden = hn[-1]

        # (batch, 16) -> (batch, 2)
        logits = self.fc(last_hidden)
        return logits


# ===== 测试 =====
model = RNNModel()
x = torch.randint(0, 10, (4, 5))    # 4 条样本，每条 5 个词，词索引 0~9
logits = model(x)
print("输入形状:", x.shape)         # torch.Size([4, 5])
print("输出 logits 形状:", logits.shape)  # torch.Size([4, 2])

# 若需得到预测类别：0 = 负面，1 = 正面
pred = logits.argmax(dim=1)
print("预测类别:", pred)