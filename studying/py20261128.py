import torch

# 1. 定义输入数据和真实标签（y = 2x + 1）
x = torch.tensor([1., 2., 3., 4.])
y = torch.tensor([3., 5., 7., 9.])

# 2. 初始化参数 w 和 b，设置 requires_grad=True
w = torch.tensor(0.0, requires_grad=True)
b = torch.tensor(0.0, requires_grad=True)

# 3. 损失函数：均方误差（手写）
def mse_loss(y_pred, y_true):
    return ((y_pred - y_true) ** 2).mean()

# 4. 超参数
learning_rate = 0.01
epochs = 100

# 5. 梯度下降训练
for epoch in range(epochs):
    # 前向传播：计算预测值
    y_pred = w * x + b

    # 计算损失
    loss = mse_loss(y_pred, y)

    # 反向传播：计算梯度
    loss.backward()

    # 更新参数（必须在 no_grad 下进行，避免构建计算图）
    with torch.no_grad():
        w -= learning_rate * w.grad
        b -= learning_rate * b.grad

    # 清空梯度，否则会累加
    w.grad.zero_()
    b.grad.zero_()

    # 每 10 轮打印一次
    if (epoch + 1) % 10 == 0:
        print(f"Epoch {epoch+1:3d}: loss={loss.item():.6f}, "
              f"w={w.item():.4f}, b={b.item():.4f}")

print(f"\n训练结束: w={w.item():.4f}, b={b.item():.4f}")
