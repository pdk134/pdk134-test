"""
基于 CNN 的 CIFAR-10 图片分类器。

功能：
1. 下载/加载 CIFAR-10 数据集
2. 定义一个简单但完整的卷积神经网络
3. 使用训练集训练模型
4. 使用测试集评估准确率
5. 保存训练好的模型参数

CIFAR-10 数据集说明：
- 一共 60000 张 32x32 彩色图片
- 50000 张训练集，10000 张测试集
- 10 个类别：飞机、汽车、鸟、猫、鹿、狗、青蛙、马、船、卡车
"""

import torch
import torch.nn as nn
import torch.optim as optim
import torchvision
import torchvision.transforms as transforms
from torch.utils.data import DataLoader
from pathlib import Path


# =========================
# 1. 数据集相关配置
# =========================

# 数据集保存目录。
# 你之前已经下载到了 E:\ttkk\data，所以这里保持不变。
DATA_ROOT = r'E:\ttkk\data'

# CIFAR-10 官方下载地址在国内可能很慢。
# 这里使用国内镜像；如果数据已经下载完成，这个地址就不会再被使用。
MIRROR = 'https://ai-atest.bj.bcebos.com/cifar-10-python.tar.gz'

# 不同 torchvision 版本中，CIFAR10 内部下载地址字段名可能不同。
# 这里用 setattr 做兼容处理：不管它叫 url 还是 urls，都改成国内镜像。
CIFAR10_CLASS = torchvision.datasets.CIFAR10

if hasattr(CIFAR10_CLASS, 'urls'):
    setattr(CIFAR10_CLASS, 'urls', [MIRROR])

if hasattr(CIFAR10_CLASS, 'url'):
    current_url = getattr(CIFAR10_CLASS, 'url')
    if isinstance(current_url, (list, tuple)):
        setattr(CIFAR10_CLASS, 'url', [MIRROR])
    else:
        setattr(CIFAR10_CLASS, 'url', MIRROR)


# =========================
# 2. 图片预处理
# =========================

# ToTensor：
#   把 PIL 图片或 numpy 图片转换成 torch.Tensor，
#   并把像素值从 [0, 255] 缩放到 [0, 1]。
#
# Normalize：
#   用 CIFAR-10 常用的均值和标准差做标准化。
#   标准化后，输入大致分布在 [-1, 1]，通常更利于神经网络训练。
transform = transforms.Compose([
    transforms.ToTensor(),
    transforms.Normalize(
        mean=(0.5, 0.5, 0.5),
        std=(0.5, 0.5, 0.5)
    )
])


# =========================
# 3. 定义 CNN 网络结构
# =========================

class Net(nn.Module):
    """
    一个简单的 CNN 分类器。

    输入图片尺寸：3 x 32 x 32
    输出：10 个类别的分数，也就是 logits。

    注意：
    CrossEntropyLoss 内部会自动做 Softmax，
    所以 forward() 最后不要手动加 Softmax。
    """

    def __init__(self):
        super(Net, self).__init__()

        # 特征提取部分：卷积层 + 激活函数 + 池化层
        #
        # 输入尺寸变化：
        # 输入:  3 x 32 x 32
        # 卷积1: 32 x 32 x 32
        # 池化1: 32 x 16 x 16
        # 卷积2: 64 x 16 x 16
        # 池化2: 64 x 8 x 8
        # 卷积3: 128 x 8 x 8
        # 池化3: 128 x 4 x 4
        self.features = nn.Sequential(
            nn.Conv2d(in_channels=3, out_channels=32, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(kernel_size=2),

            nn.Conv2d(in_channels=32, out_channels=64, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(kernel_size=2),

            nn.Conv2d(in_channels=64, out_channels=128, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(kernel_size=2),
        )

        # 分类部分：
        # 经过特征提取后，图片变成 128 x 4 x 4。
        # 展平后是 128 * 4 * 4 = 2048 个特征。
        # 最后输出 10 个数，分别代表 10 个类别的分数。
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Linear(128 * 4 * 4, 256),
            nn.ReLU(),
            nn.Dropout(p=0.25),
            nn.Linear(256, 10)
        )

    def forward(self, x):
        """
        前向传播。

        x 的形状：
            batch_size x 3 x 32 x 32

        返回值形状：
            batch_size x 10
        """
        x = self.features(x)
        x = self.classifier(x)
        return x


# =========================
# 4. 训练函数
# =========================

def train_one_epoch(model, train_loader, criterion, optimizer, device, epoch, total_epochs):
    """
    训练一个 epoch。

    epoch：完整过一遍训练集。
    batch：每次只拿一小批图片训练，避免一次性加载全部数据。
    """

    # 切换到训练模式：
    # Dropout 等层会在训练模式下生效。
    model.train()

    running_loss = 0.0
    correct = 0
    total = 0

    for step, (images, labels) in enumerate(train_loader, start=1):
        # 把数据放到 GPU 或 CPU 上
        images = images.to(device)
        labels = labels.to(device)

        # 清空上一次的梯度
        optimizer.zero_grad()

        # 前向传播，得到模型输出的 10 个类别分数
        outputs = model(images)

        # 计算损失。
        # CrossEntropyLoss 需要输入 logits，标签是类别编号。
        loss = criterion(outputs, labels)

        # 反向传播，计算梯度
        loss.backward()

        # 优化器根据梯度更新模型参数
        optimizer.step()

        # 统计当前 batch 的损失和正确数
        batch_size = labels.size(0)
        running_loss += loss.item() * batch_size

        # outputs 形状是 batch_size x 10
        # torch.max(outputs, dim=1) 返回每一行最大值和对应下标
        _, predicted = torch.max(outputs, dim=1)

        correct += (predicted == labels).sum().item()
        total += batch_size

        # 每 200 个 batch 打印一次，避免日志太多
        if step % 200 == 0 or step == len(train_loader):
            avg_loss = running_loss / total
            acc = correct / total
            print(
                f'Epoch [{epoch}/{total_epochs}] '
                f'Step [{step}/{len(train_loader)}] '
                f'Loss: {avg_loss:.4f}  '
                f'Acc: {acc * 100:.2f}%'
            )

    epoch_loss = running_loss / total
    epoch_acc = correct / total
    return epoch_loss, epoch_acc


# =========================
# 5. 测试/评估函数
# =========================

@torch.no_grad()
def evaluate(model, test_loader, criterion, device):
    """
    在测试集上评估模型。

    @torch.no_grad() 表示这一段不计算梯度。
    因为测试时不需要反向传播，这样可以节省显存和计算。
    """

    # 切换到评估模式：
    # Dropout 会关闭，BatchNorm 也会使用运行统计量。
    model.eval()

    running_loss = 0.0
    correct = 0
    total = 0

    for images, labels in test_loader:
        images = images.to(device)
        labels = labels.to(device)

        outputs = model(images)
        loss = criterion(outputs, labels)

        batch_size = labels.size(0)
        running_loss += loss.item() * batch_size

        _, predicted = torch.max(outputs, dim=1)
        correct += (predicted == labels).sum().item()
        total += batch_size

    avg_loss = running_loss / total
    acc = correct / total
    return avg_loss, acc


# =========================
# 6. 主流程
# =========================

def main():
    # 如果有 NVIDIA GPU 就用 GPU，否则用 CPU。
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f'当前使用设备：{device}')

    # 加载训练集和测试集
    train_dataset = torchvision.datasets.CIFAR10(
        root=DATA_ROOT,
        train=True,
        download=True,
        transform=transform
    )

    test_dataset = torchvision.datasets.CIFAR10(
        root=DATA_ROOT,
        train=False,
        download=True,
        transform=transform
    )

    # 查看数据集基本信息
    print('\n数据集信息：')
    print('类别列表：', train_dataset.classes)

    # data 是 numpy 数组，所以有 shape
    print('训练集图片数据形状：', train_dataset.data.shape)
    print('测试集图片数据形状：', test_dataset.data.shape)

    # targets 在新版 torchvision 中通常是 list，所以用 len()
    print('训练集标签数量：', len(train_dataset.targets))
    print('测试集标签数量：', len(test_dataset.targets))

    # 超参数
    BATCH_SIZE = 64       # 每批训练多少张图片
    LEARNING_RATE = 1e-3  # 学习率
    EPOCHS = 5            # 训练轮数；嫌慢可以改成 2，想提高准确率可以改成 10/20

    # Windows 下多进程 DataLoader 有时容易出问题，
    # 所以默认设置 0，稳定第一。
    # 如果你确认环境没问题，可以改成 2 或 4 来加快数据读取。
    NUM_WORKERS = 0

    pin_memory = True if device.type == 'cuda' else False

    # DataLoader 负责自动分批、打乱训练集
    train_loader = DataLoader(
        train_dataset,
        batch_size=BATCH_SIZE,
        shuffle=True,
        num_workers=NUM_WORKERS,
        pin_memory=pin_memory
    )

    test_loader = DataLoader(
        test_dataset,
        batch_size=BATCH_SIZE,
        shuffle=False,
        num_workers=NUM_WORKERS,
        pin_memory=pin_memory
    )

    # 创建模型、损失函数和优化器
    model = Net().to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # 学习率调度器：
    # 每训练 3 个 epoch，把学习率乘以 0.5。
    # 这有助于后期训练更稳定。
    scheduler = optim.lr_scheduler.StepLR(
        optimizer,
        step_size=3,
        gamma=0.5
    )

    print('\n开始训练...')

    best_acc = 0.0

    # 模型保存路径：
    # 保存到当前 Python 文件同目录下。
    try:
        script_dir = Path(__file__).resolve().parent
    except NameError:
        script_dir = Path.cwd()

    model_path = script_dir / 'cifar10_cnn.pth'

    for epoch in range(1, EPOCHS + 1):
        train_loss, train_acc = train_one_epoch(
            model=model,
            train_loader=train_loader,
            criterion=criterion,
            optimizer=optimizer,
            device=device,
            epoch=epoch,
            total_epochs=EPOCHS
        )

        test_loss, test_acc = evaluate(
            model=model,
            test_loader=test_loader,
            criterion=criterion,
            device=device
        )

        # 每个 epoch 结束后更新学习率
        scheduler.step()

        print(
            f'\nEpoch [{epoch}/{EPOCHS}] 完成：'
            f'Train Loss: {train_loss:.4f}  '
            f'Train Acc: {train_acc * 100:.2f}%  '
            f'Test Loss: {test_loss:.4f}  '
            f'Test Acc: {test_acc * 100:.2f}%'
        )

        # 只保存测试准确率最高的模型参数
        if test_acc > best_acc:
            best_acc = test_acc
            torch.save(model.state_dict(), model_path)
            print(f'已保存更好的模型：{model_path}')

    print('\n训练完成。')
    print(f'最佳测试准确率：{best_acc * 100:.2f}%')
    print(f'模型参数已保存到：{model_path}')


if __name__ == '__main__':
    main()
