# Please install OpenAI SDK first: `pip3 install openai`
import os
from openai import OpenAI

def parse_history(history):
    labels = {
        "system": "系统",
        "user": "用户",
        "assistant": "助手",
    }

    for index, message in enumerate(history, 1):
        role = labels.get(message["role"], message["role"])
        print(f"[{index}] {role}: {message['content']}")


def call_api(usr_prompt,system_prompt):
    messages_list=[]
    system_message = {"role": "system", "content": f"{system_prompt}"}
    messages_list.append(system_message)
    try:
        api_key = os.environ.get('DEEPSEEK_API_KEY') 
        if api_key is None:
            raise Exception("DEEPSEEK_API_KEY is not set")
            exit(1)
    except Exception as e:
        print(e)
    client = OpenAI(
        api_key=api_key,
        base_url="https://api.deepseek.com",
    )
    user_message={"role": "user", "content": f"{usr_prompt}"}
    messages_list.append(user_message)
    response = client.chat.completions.create(
        model="deepseek-flash",
        messages=messages_list,
        stream=False,
        reasoning_effort="high",
        extra_body={"thinking": {"type": "enabled"}},
    )

    content = response.choices[0].message.content
    return content


if __name__ == "__main__":
    # 系统提示词
    system_prompt = """你是一个文本分类助手。

    请从以下四个标签中选择一个：
    新闻资讯、科技数码、娱乐体育、生活日常。

    要求：
    - 只输出标签
    - 不要解释
    - 不要输出多余内容

    示例：

    文本：市政府发布通知，明日城区将进行交通管制。
    标签：新闻资讯

    文本：新款手机发布，搭载新一代 AI 芯片。
    标签：科技数码

    文本：昨晚的足球比赛中，主队在第 89 分钟完成绝杀。
    标签：娱乐体育

    文本：今天中午吃什么？我想吃一点清淡的。
    标签：生活日常
    """
    user_prompts = [
        "一部新电影上映三天票房突破五亿。",
        "气象台发布暴雨预警，明天部分地区可能有强降雨。",
        "昨晚篮球比赛最后一秒完成反超，现场观众都沸腾了。",
        "新款手机系统更新后，用户反馈耗电问题有所改善。",
        "最近总是睡不好，有什么简单的方法能改善吗？",
        "某城市地铁新线路开通，首日客流量超过预期。",
        "今晚吃什么？想吃清淡一点但又不想太麻烦。",
        "一家科技公司发布新模型，支持本地部署和多轮对话。", 
    ]

    for user_prompt in user_prompts:
        content = call_api(user_prompt,system_prompt)
        print(f"文本：{user_prompt}")
        print(f"标签：{content}")



