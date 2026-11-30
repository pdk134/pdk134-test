import pandas as pd
import matplotlib.pyplot as plt
orders = [
    {"category": "图书", "amount": 120},
    {"category": "文具", "amount": 80},
    {"category": "图书", "amount": 200},
    {"category": "数码", "amount": 500},
    {"category": "文具", "amount": 150}
]

df = pd.DataFrame(orders)
amount_by_category = df.groupby("category").sum()
output = amount_by_category.query("amount > 200")
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.bar(output.index, output["amount"])
plt.show()