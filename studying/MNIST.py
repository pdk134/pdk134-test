"""
基于 CNN 的 MNIST 手写数字识别。

网络结构（输入 1 x 28 x 28）：
    输入:  1 x 28 x 28
    conv1: 10 x 24 x 24   (Conv2d 1->10, kernel_size=5)
    pool1: 10 x 12 x 12   (MaxPool2d kernel_size=2)
    conv2: 20 x 8 x 8     (Conv2d 10->20, kernel_size=5)
    pool2: 20 x 4 x 4     (MaxPool2d kernel_size=2)
    展平:  20 * 4 * 4 = 320
    fc1:   128
    fc2:   10            (10 个数字类别的 logits)

CrossEntropyLoss 内部会自动做 Softmax，所以 forward 最后不要手动加 Softmax。
"""

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader
from torchvision import datasets, transforms


# 数据集保存目录
DATA_ROOT = r'E:\ttkk\data'


class CNN(nn.Module):
    """两层卷积 + 两层全连接的 MNIST 分类器。"""

    def __init__(self):
        super(CNN, self).__init__()

        # 第一层卷积：1 个输入通道 -> 10 个输出通道，卷积核 5x5
        self.conv1 = nn.Conv2d(in_channels=1, out_channels=10, kernel_size=5)
        # 第二层卷积：10 个输入通道 -> 20 个输出通道，卷积核 5x5
        self.conv2 = nn.Conv2d(in_channels=10, out_channels=20, kernel_size=5)

        # 最大池化，kernel_size=2
        self.pool = nn.MaxPool2d(kernel_size=2)

        # ReLU 激活函数
        self.relu = nn.ReLU()

        # Dropout 防止过拟合
        self.dropout2d = nn.Dropout2d(p=0.25)
        self.dropout = nn.Dropout(p=0.5)

        # 两个线性层：展平后维度为 20 * 4 * 4 = 320
        self.fc1 = nn.Linear(20 * 4 * 4, 128)
        self.fc2 = nn.Linear(128, 10)

    def forward(self, x):
        # x: batch_size x 1 x 28 x 28
        x = self.conv1(x)
        x = self.relu(x)
        x = self.pool(x)
        x = self.dropout2d(x)

        x = self.conv2(x)
        x = self.relu(x)
        x = self.pool(x)
        x = self.dropout2d(x)

        # 展平成一维向量：batch_size x 320
        x = x.view(x.size(0), -1)

        x = self.fc1(x)
        x = self.relu(x)
        x = self.dropout(x)
        x = self.fc2(x)
        return x


def train_one_epoch(model, train_loader, criterion, optimizer, device, epoch, total_epochs):
    """训练一个 epoch。"""
    model.train()  # 训练模式：Dropout 生效

    running_loss = 0.0
    correct = 0
    total = 0

    for step, (images, labels) in enumerate(train_loader, start=1):
        images = images.to(device)
        labels = labels.to(device)

        optimizer.zero_grad()
        outputs = model(images)
        loss = criterion(outputs, labels)
        loss.backward()
        optimizer.step()

        batch_size = labels.size(0)
        running_loss += loss.item() * batch_size
        _, predicted = torch.max(outputs, dim=1)
        correct += (predicted == labels).sum().item()
        total += batch_size

        if step % 200 == 0 or step == len(train_loader):
            print(
                f'Epoch [{epoch}/{total_epochs}] '
                f'Step [{step}/{len(train_loader)}] '
                f'Loss: {running_loss / total:.4f}  '
                f'Acc: {correct / total * 100:.2f}%'
            )

    return running_loss / total, correct / total


@torch.no_grad()
def evaluate(model, test_loader, criterion, device):
    """在测试集上评估。"""
    model.eval()  # 评估模式：关闭 Dropout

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

    return running_loss / total, correct / total


def main():
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f'当前使用设备：{device}')

    transform = transforms.Compose([
        transforms.ToTensor(),
        transforms.Normalize(mean=(0.1307,), std=(0.3081,)),
    ])

    train_dataset = datasets.MNIST(
        root=DATA_ROOT, train=True, download=True, transform=transform
    )
    test_dataset = datasets.MNIST(
        root=DATA_ROOT, train=False, download=True, transform=transform
    )

    BATCH_SIZE = 64
    LEARNING_RATE = 1e-3
    EPOCHS = 5
    NUM_WORKERS = 0

    train_loader = DataLoader(
        train_dataset, batch_size=BATCH_SIZE, shuffle=True, num_workers=NUM_WORKERS
    )
    test_loader = DataLoader(
        test_dataset, batch_size=BATCH_SIZE, shuffle=False, num_workers=NUM_WORKERS
    )

    model = CNN().to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)
    scheduler = optim.lr_scheduler.StepLR(optimizer, step_size=3, gamma=0.5)

    best_acc = 0.0
    for epoch in range(1, EPOCHS + 1):
        train_loss, train_acc = train_one_epoch(
            model, train_loader, criterion, optimizer, device, epoch, EPOCHS
        )
        test_loss, test_acc = evaluate(model, test_loader, criterion, device)
        scheduler.step()

        print(
            f'\nEpoch [{epoch}/{EPOCHS}] 完成：'
            f'Train Loss: {train_loss:.4f}  Train Acc: {train_acc * 100:.2f}%  '
            f'Test Loss: {test_loss:.4f}  Test Acc: {test_acc * 100:.2f}%'
        )

        if test_acc > best_acc:
            best_acc = test_acc
            torch.save(model.state_dict(), 'mnist_cnn.pth')

    print(f'\n训练完成，最佳测试准确率：{best_acc * 100:.2f}%')


if __name__ == '__main__':
    main()
