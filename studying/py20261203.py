# 工具函数
from datetime import datetime, timedelta
from openai import OpenAI
import os
import json

# 系统指令：约束模型必须走 ReAct 流程，禁止直接凭记忆回答天气数据
SYSTEM_PROMPT = """你是一个天气出行助手，必须通过调用工具获取真实数据后再作答。
禁止跳过工具直接给出天气数据或编造天气，违规回答视为无效。

可用工具（Action 只能取以下名称）：
1. get_tomorrow_date：无参数，返回明天的日期字符串（YYYY-MM-DD）。Action Input 固定写 无
2. get_weather：查询指定城市指定日期的天气。Action Input 必须是 JSON，如 {"city": "北京", "date": "2026-12-04"}

输出格式必须严格如下，一次只输出一步，不要输出 Observation：
Thought: 你的推理，说明当前已知什么、还缺什么
Action: 工具名
Action Input: 工具入参

当你已经拿到全部所需观测结果、可以回答用户时，输出：
Thought: 信息已足够
Answer: 给用户的最终回答（包含天气结论与出行建议）

规则：涉及天气必须先调用 get_weather 拿到结果；日期不明确时先调用 get_tomorrow_date；城市或日期缺失时在 Answer 中说明并追问。"""


# 调用大模型生成ReAct思考/行动文本
deepseek_client = OpenAI(
    api_key=os.environ.get("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

# 调用大模型生成ReAct思考/行动文本
def call_LLM(prompt):
    response = deepseek_client.chat.completions.create(
        model="deepseek-flash",
        messages=[
            {"role": "user", "content": prompt}
        ],
        stream=False,
    )
    return response.choices[0].message.content

def _build_prompt(question, context):
    """把系统指令、用户问题、历史轨迹拼成一次完整的 prompt"""
    prompt = SYSTEM_PROMPT + "\n\n用户问题：" + question + "\n"
    if context:
        prompt += "\n以下是此前的推理与工具观测结果，请在此基础上继续：\n" + context
    return prompt

def _parse_action_input(action, action_input):
    """把 Action Input 解析成可直接传给工具的参数"""
    text = (action_input or "").strip()
    if text in ("", "无", "None", "null", "{}"):
        return {}
    try:
        return json.loads(text)
    except Exception:
        # 容错：模型可能写成 北京, 2026-12-04 这种形式
        parts = [p.strip().strip('"\'') for p in text.replace("，", ",").split(",") if p.strip()]
        if action == "get_weather" and len(parts) >= 2:
            return {"city": parts[0], "date": parts[1]}
        return {}

def get_tomorrow_date():
    # 获取明日标准日期字符串
    tomorrow = datetime.now() + timedelta(days=1)
    return tomorrow.strftime("%Y-%m-%d")

# 模拟天气数据库
weather_db = {
    ("北京", "2026-06-17"): {
        "weather": "小雨",
        "temp": "18~24℃",
        "rain_prob": "80%"
    }
}

def get_weather(city, date):
    """根据城市+日期查询天气，无数据返回提示文本"""
    return weather_db.get((city, date), "未查询到该城市对应日期的天气信息")

# 工具注册字典
TOOLS = {
    "get_tomorrow_date": get_tomorrow_date,
    "get_weather": get_weather
}



def parse_model_output(output):
    """
    解析模型输出，提取 Thought, Action, Action Input
    不使用正则表达式，使用简单的字符串处理
    """
    thought = ""
    action = ""
    action_input = ""

    lines = output.split('\n')

    for line in lines:
        line = line.strip()
        if line.startswith('Thought:'):
            thought = line.replace('Thought:', '').strip()
        elif line.startswith('Action:'):
            action = line.replace('Action:', '').strip()
        elif line.startswith('Action Input:'):
            action_input = line.replace('Action Input:', '').strip()

    return thought, action, action_input

# ==================请按题目要求补全此处代码================
# 核心ReAct循环函数，需自行完成循环、工具调用、观测回传、终止判断逻辑
def react_solve(question, max_steps=6):
    context = ""              # 累积 Thought/Action/Action Input/Observation
    weather_checked = False   # 是否真正拿到过天气观测，用于拦截"跳过工具直接回答"

    for step in range(max_steps):
        # 1) 调 LLM 生成当前这一轮的推理内容
        output = call_LLM(_build_prompt(question, context))
        output = output.strip()

        # 2) 终止判断：出现 Answer: 且已取得天气数据
        if "Answer:" in output:
            answer = output.split("Answer:", 1)[1].strip()
            if answer and weather_checked:
                return answer
            if answer and not weather_checked:
                # 模型想跳过工具直接作答，强行拉回流程
                thought, _, _ = parse_model_output(output)
                context += (
                    f"\nThought: {thought}\n"
                    "Observation: 你还没有调用 get_weather 获取真实天气数据，不能直接回答。"
                    "请先按格式调用工具。\n"
                )
                continue

        # 3) 解析本轮输出
        thought, action, action_input = parse_model_output(output)

        # 4) 上下文累积本轮 Thought
        if thought:
            context += f"\nThought: {thought}\n"

        # 5) 工具调用分支：Action 缺失则给出纠偏提示
        if not action:
            context += (
                "\nObservation: 未检测到合法 Action。请严格按 "
                "Thought/Action/Action Input 格式输出，或直接输出 Answer。\n"
            )
            continue

        context += f"Action: {action}\nAction Input: {action_input}\n"

        # 6) 工具调度：名称匹配 → 参数解析 → 执行
        func = TOOLS.get(action)
        if func is None:
            observation = f"工具 {action} 不存在，可用工具为：{list(TOOLS.keys())}"
        else:
            try:
                kwargs = _parse_action_input(action, action_input)
                if action == "get_weather":
                    city = kwargs.get("city", "")
                    date = kwargs.get("date", "") or get_tomorrow_date()  # 日期缺失时兜底
                    if not city:
                        observation = "缺少参数 city，请补充城市名后重新调用 get_weather"
                    else:
                        observation = func(city, date)
                        weather_checked = True
                elif action == "get_tomorrow_date":
                    observation = func()
                else:
                    observation = str(func(**kwargs))
            except Exception as e:
                observation = f"工具执行异常：{e}"

        # 7) 把观测结果拼回上下文，进入下一轮
        context += f"Observation: {observation}\n"

    return "抱歉，多次尝试后仍未获取到可靠的天气数据，请稍后再试或补充城市与日期。"
# =======================================================

# 程序入口测试
if __name__ == "__main__":
    question = "我明天去北京出差，需要带雨伞吗？"
    final_answer = react_solve(question)
    print("最终出行建议：", final_answer)