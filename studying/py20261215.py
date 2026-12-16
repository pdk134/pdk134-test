import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsRegressor
from sklearn.metrics import mean_absolute_error

# 1. 根据题目给出的 CSV 内容创建 weather_data.csv 文件
csv_data = """temperature,humidity,wind_speed,rain_probability,y
25,80,10,10,28
27,65,15,20,26
30,90,5,0,32
22,40,12,5,20
28,70,8,30,30
29,85,11,15,31
26,75,9,50,27
24,60,6,25,23
31,95,14,5,33
21,50,4,10,19
"""

with open("weather_data.csv", "w", encoding="utf-8") as f:
    f.write(csv_data)

# 2. 读取数据集
df = pd.read_csv("weather_data.csv")

# 3. 划分特征 X 和目标变量 y
X = df.drop("y", axis=1)
y = df["y"]

# 4. 划分训练集和测试集
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, random_state=42
)

# 5. 实例化并训练 KNN 回归模型
model = KNeighborsRegressor(n_neighbors=3)
model.fit(X_train, y_train)

# 6. 完成预测并输出预测结果
y_pred = model.predict(X_test)

result = pd.DataFrame({
    "真实值": y_test.values,
    "预测值": y_pred
})

print("测试集真实值与预测值：")
print(result)

# 7. 计算并输出平均绝对误差
mae = mean_absolute_error(y_test, y_pred)
print(f"平均绝对误差 MAE: {mae:.4f}")
