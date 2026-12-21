import jieba.posseg as pseg

sentence = '我喜欢吃苹果。'

words = pseg.lcut(sentence)

print(words)

list1=['红','黄','绿','蓝']
tensor = [0 for _ in range(len(list1))]
for i in  range(len(list1)):    
    tensor = [0 for _ in range(len(list1))]
    tensor[i] = 1
    print(list1[i],'对应的张量是：',tensor)


from tensorflow.keras.preprocessing import Tokenizer
import joblib