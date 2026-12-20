"""
PyTorch RNN 入门学习脚本。

任务：
    用 RNN 学习正弦波序列。
    给模型连续 SEQ_LEN 个 sin 值，让它预测下一个 sin 值。

为什么用这个任务？
    1. 不需要下载数据集；
    2. 数据简单，方便观察 RNN 是否真的学到了序列规律；
    3. 能清楚看到 RNN 的输入形状是：batch_size, sequence_length, input_size。

RNN 核心思想：
    RNN 会按顺序读取序列。
    每读一个时间点，都会结合：
        - 当前输入
        - 上一步的隐藏状态 hidden state
    来更新自己的记忆，然后输出当前步的结果。

本脚本使用最早的 PyTorch RNN 结构 nn.RNN。
你也可以把 nn.RNN 换成 nn.GRU 或 nn.LSTM，观察效果差异。
"""

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import TensorDataset, DataLoader
from pathlib import Path


# =========================
# 1. 超参数配置
# =========================

SEQ_LEN = 20          # 输入序列长度：用连续 20 个点预测下一个点
INPUT_SIZE = 1        # 每个时间点只有 1 个数字：sin(x)
HIDDEN_SIZE = 32      # RNN 隐藏状态维度，可以理解为“记忆容量”
NUM_LAYERS = 1        # RNN 层数
OUTPUT_SIZE = 1       # 输出下一个时间点的 sin 值

TRAIN_SIZE = 4000     # 训练样本数量
TEST_SIZE = 1000      # 测试样本数量

BATCH_SIZE = 64       # 每批训练多少个样本
EPOCHS = 30           # 训练轮数
LEARNING_RATE = 1e-3  # 学习率

# 固定随机种子，方便结果复现
torch.manual_seed(0)


# =========================
# 2. 构造序列数据
# =========================

def make_sin_data(start, end, sample_count):
    """
    构造正弦波序列数据。

    参数：
        start, end:
            生成 x 的范围，例如 0 到 4π。
        sample_count:
            生成多少个样本。

    返回：
        x_data:
            形状为 [sample_count, SEQ_LEN, 1]
            表示 sample_count 个样本，每个样本有 SEQ_LEN 个时间点，每个时间点 1 个特征。

        y_data:
            形状为 [sample_count, 1]
            表示每个输入序列对应的下一个 sin 值。

    举例：
        如果 SEQ_LEN = 5：
        输入 x_data[i] = [sin(t0), sin(t1), sin(t2), sin(t3), sin(t4)]
        标签 y_data[i] = sin(t5)
    """

    # 多生成 SEQ_LEN 个点，保证最后一个样本也有对应的标签
    total_points = sample_count + SEQ_LEN

    # 在 start 到 end 之间均匀取 total_points 个点
    x = torch.linspace(start, end, total_points)

    # 计算这些点的 sin 值
    y = torch.sin(x)

    inputs = []
    labels = []

    for i in range(sample_count):
        # 取连续 SEQ_LEN 个点作为输入
        seq = y[i:i + SEQ_LEN]

        # 取紧接着的下一个点作为标签
        label = y[i + SEQ_LEN]

        inputs.append(seq)
        labels.append(label)

    # stack 后形状：[sample_count, SEQ_LEN]
    inputs = torch.stack(inputs)

    # RNN 要求最后一个维度是特征数，所以要加一维
    # [sample_count, SEQ_LEN] -> [sample_count, SEQ_LEN, 1]
    inputs = inputs.unsqueeze(-1)

    # labels 形状：[sample_count] -> [sample_count, 1]
    labels = torch.stack(labels).unsqueeze(-1)

    return inputs, labels


# 训练集使用 0 到 4π
train_x, train_y = make_sin_data(
    start=0,
    end=4 * torch.pi,
    sample_count=TRAIN_SIZE
)

# 测试集使用 4π 到 8π，避免和训练集完全重合
test_x, test_y = make_sin_data(
    start=4 * torch.pi,
    end=8 * torch.pi,
    sample_count=TEST_SIZE
)

print('训练集输入形状：', train_x.shape)
print('训练集标签形状：', train_y.shape)
print('测试集输入形状：', test_x.shape)
print('测试集标签形状：', test_y.shape)

# 预期输出大致是：
# 训练集输入形状： torch.Size([4000, 20, 1])
# 训练集标签形状： torch.Size([4000, 1])


# =========================
# 3. 用 DataLoader 按批次取数据
# =========================

train_dataset = TensorDataset(train_x, train_y)
test_dataset = TensorDataset(test_x, test_y)

train_loader = DataLoader(
    train_dataset,
    batch_size=BATCH_SIZE,
    shuffle=True
)

test_loader = DataLoader(
    test_dataset,
    batch_size=BATCH_SIZE,
    shuffle=False
)


# =========================
# 4. 定义 RNN 模型
# =========================

class SimpleRNN(nn.Module):
    """
    一个简单的 RNN 模型。

    输入：
        x 的形状是 [batch_size, SEQ_LEN, INPUT_SIZE]
        即: [批量大小，序列长度，每个时间步的特征数]

        本例中：
        batch_size = 一次训练多少个样本
        SEQ_LEN    = 每个样本包含多少个时间点
        INPUT_SIZE = 每个时间点有几个特征，本例中 sin 值只有一个特征

    输出：
        y 的形状是 [batch_size, OUTPUT_SIZE]
        即：[批量大小，输出维度]

        本例中 OUTPUT_SIZE = 1，表示预测下一个 sin 值。
    """

    def __init__(self):
        super(SimpleRNN, self).__init__()

        # PyTorch 的 RNN 层
        #
        # input_size:
        #     每个时间点输入几个数字。
        #     这里每个时间点只有一个 sin 值，所以是 1。
        #
        # hidden_size:
        #     RNN 隐藏状态的维度。
        #     可以理解为模型“记忆”的宽度。
        #
        # num_layers:
        #     RNN 层数。
        #     层数越多，理论上表达能力越强，但也更难训练。
        #
        # batch_first=True:
        #     输入形状采用 [batch_size, seq_len, input_size]
        #     如果不写这个参数，PyTorch 默认要求 [seq_len, batch_size, input_size]
        self.rnn = nn.RNN(
            input_size=INPUT_SIZE,
            hidden_size=HIDDEN_SIZE,
            num_layers=NUM_LAYERS,
            batch_first=True,
            nonlinearity='tanh'   # tanh表示激活函数为tanh
        )

        # RNN 每个时间步都会输出一个 hidden state。
        # 我们这里只预测下一个点，所以取最后一个时间步的输出，接一个全连接层。
        self.fc = nn.Linear(HIDDEN_SIZE, OUTPUT_SIZE)

    def forward(self, x):
        """
        前向传播。

        x: [batch_size, SEQ_LEN, 1]
        """

        # out 的形状：
        #     [batch_size, SEQ_LEN, HIDDEN_SIZE]
        # 表示每个时间点的隐藏状态输出。
        #
        # hidden 的形状：
        #     [num_layers, batch_size, HIDDEN_SIZE]
        # 表示最后时刻的隐藏状态。
        out, hidden = self.rnn(x)

        # 我们只取最后一个时间点的输出。
        # 因为要预测“这个序列之后的下一个值”。
        last_output = out[:, -1, :]

        # 用全连接层把 HIDDEN_SIZE 映射成 OUTPUT_SIZE
        y = self.fc(last_output)

        return y


# =========================
# 5. 训练函数
# =========================

def train_one_epoch(model, train_loader, criterion, optimizer, device, epoch, total_epochs):
    """
    训练一个 epoch。

    一个 epoch = 完整看过一遍训练集。
    """

    # 切换到训练模式
    model.train()

    running_loss = 0.0
    total_samples = 0

    for step, (x, y) in enumerate(train_loader, start=1):
        # 把数据放到 GPU 或 CPU
        x = x.to(device)
        y = y.to(device)

        # 清空上一轮残留的梯度
        optimizer.zero_grad()

        # 前向传播
        pred = model(x)

        # 计算损失
        # 回归任务用 MSELoss 比较合适
        loss = criterion(pred, y)

        # 反向传播，计算梯度
        loss.backward()

        # 更新模型参数
        optimizer.step()

        # 累计 loss
        batch_size = y.size(0)
        running_loss += loss.item() * batch_size
        total_samples += batch_size

        # 每隔一定 step 打印一次日志
        if step % 20 == 0 or step == len(train_loader):
            avg_loss = running_loss / total_samples
            print(
                f'Epoch [{epoch}/{total_epochs}] '
                f'Step [{step}/{len(train_loader)}] '
                f'Loss: {avg_loss:.6f}'
            )

    return running_loss / total_samples


# =========================
# 6. 测试函数
# =========================

@torch.no_grad()
def evaluate(model, test_loader, criterion, device):
    """
    在测试集上评估模型。

    使用 @torch.no_grad()：
        测试时不需要计算梯度，可以节省内存和计算量。
    """

    # 切换到评估模式
    model.eval()

    running_loss = 0.0
    total_samples = 0

    for x, y in test_loader:
        x = x.to(device)
        y = y.to(device)

        pred = model(x)
        loss = criterion(pred, y)

        batch_size = y.size(0)
        running_loss += loss.item() * batch_size
        total_samples += batch_size

    avg_loss = running_loss / total_samples

    # RMSE 是 MSE 的平方根，单位和原始数据更接近
    rmse = avg_loss ** 0.5

    return avg_loss, rmse


# =========================
# 7. 预测演示函数
# =========================

@torch.no_grad()
def show_prediction_example(model, device):
    """
    从测试集里拿一个样本，打印输入序列、真实值和预测值。
    """

    model.eval()

    x = test_x[0:1].to(device)   # 取第 1 个测试样本，保持 batch 维度
    y_true = test_y[0].item()    # 真实下一个 sin 值

    pred = model(x).item()

    print('\n预测示例：')
    print('输入序列 sin(t0~t19)：')
    print([round(v, 4) for v in x.cpu().squeeze(-1).squeeze(0).tolist()])
    print(f'真实下一个 sin 值：{y_true:.6f}')
    print(f'模型预测值：      {pred:.6f}')
    print(f'预测误差：        {abs(pred - y_true):.6f}')


# =========================
# 8. 主训练流程
# =========================

def main():
    # 有 GPU 就用 GPU，没有就用 CPU
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f'当前使用设备：{device}')

    # 创建模型
    model = SimpleRNN().to(device)

    # 回归任务用均方误差
    criterion = nn.MSELoss()

    # 优化器
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)

    print('\n开始训练 RNN...')

    best_test_loss = float('inf')

    # 模型保存路径
    try:
        script_dir = Path(__file__).resolve().parent
    except NameError:
        script_dir = Path.cwd()

    model_path = script_dir / 'rnn_sin_model.pth'

    for epoch in range(1, EPOCHS + 1):
        train_loss = train_one_epoch(
            model=model,
            train_loader=train_loader,
            criterion=criterion,
            optimizer=optimizer,
            device=device,
            epoch=epoch,
            total_epochs=EPOCHS
        )

        test_loss, test_rmse = evaluate(
            model=model,
            test_loader=test_loader,
            criterion=criterion,
            device=device
        )

        print(
            f'\nEpoch [{epoch}/{EPOCHS}] 完成：'
            f' Train Loss: {train_loss:.6f}'
            f' Test Loss: {test_loss:.6f}'
            f' Test RMSE: {test_rmse:.6f}'
        )

        # 保存测试 loss 最小的模型
        if test_loss < best_test_loss:
            best_test_loss = test_loss
            torch.save(model.state_dict(), model_path)
            print(f'已保存更好的模型：{model_path}')

    print('\n训练完成。')
    print(f'最佳 Test Loss：{best_test_loss:.6f}')
    print(f'最佳 Test RMSE：{best_test_loss ** 0.5:.6f}')

    # 打印一个预测示例
    show_prediction_example(model, device)

    print('\n练习建议：')
    print('1. 把 SEQ_LEN 改成 5 或 50，观察训练难度变化。')
    print('2. 把 HIDDEN_SIZE 改成 8 或 128，观察模型容量变化。')
    print('3. 把 nn.RNN 换成 nn.GRU 或 nn.LSTM，比较训练效果。')
    print('4. 把 nonlinearity 从 tanh 改成 relu，观察是否稳定。')


if __name__ == '__main__':
    main()
