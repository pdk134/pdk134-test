import torch
import torch.nn as nn


class SimpleNet(nn.Module):
    def __init__(self):
        super(SimpleNet, self).__init__()
        # 输入层 5 → 隐藏层 3，输出层 3 → 2
        self.hidden = nn.Linear(5, 3)
        self.output = nn.Linear(3, 2)

        # 隐藏层权重：Kaiming 正态分布初始化（适配 ReLU）
        nn.init.kaiming_normal_(self.hidden.weight, nonlinearity='relu')
        # 输出层权重：Xavier 均匀分布初始化
        nn.init.xavier_uniform_(self.output.weight)
        # 两个线性层的偏置初始化为 0
        nn.init.zeros_(self.hidden.bias)
        nn.init.zeros_(self.output.bias)

    def forward(self, x):
        x = torch.relu(self.hidden(x))   # 隐藏层 + ReLU 激活
        x = self.output(x)               # 输出层（线性）
        return x


# 测试网络
model = SimpleNet()
x = torch.randn(4, 5)          # 批量大小 4，输入特征 5
out = model(x)
print("输出形状:", out.shape)
print("隐藏层权重初始化方式: Kaiming 正态")
print("输出层权重初始化方式: Xavier 均匀")
