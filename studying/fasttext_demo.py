import fasttext
import os
import jieba
def model_train():
    all_corpus = []
    source_path = os.path.join(os.path.dirname(__file__), 'data/jay_chou_lyrics.txt')
    data_file_path = os.path.join(os.path.dirname(__file__), 'data/jay_chou_lyrics_cut.txt')
    
    with open(source_path, 'r', encoding='utf-8') as f:
        for line in f:
            all_corpus.append(jieba.lcut(line.strip()))

    with open(data_file_path, 'w', encoding='utf-8') as f:
        for line in all_corpus:
            f.write(' '.join(line)+' ')

    model = fasttext.train_unsupervised(data_file_path)

    # 如果model目录不存在，则创建一个空目录
    if not os.path.exists('model'):
        os.mkdir('model')

    model.save_model('model/jay_chou_lyrics.bin')
    print('模型保存成功')
# model_train()
# 加载模型
model = fasttext.load_model('model/jay_chou_lyrics.bin')
print('模型加载成功')

# 预测
print(model.get_nearest_neighbors('我'))
    