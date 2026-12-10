import torch

# 张量的索引
# 创建一个形状为(2, 6)的张量
x = torch.arange(12).reshape(2,6)
print(x)
print(x.shape)
print(x[[0, 1], [2, 3]])
