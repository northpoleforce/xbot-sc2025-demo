import os
import time  
import base64
import requests
import datetime

# 通过 pip install 'volcengine-python-sdk[ark]' 安装方舟SDK
from volcenginesdkarkruntime import Ark

print("----- Environment Variables -----")
# 打印当前环境变量中的 ARK_API_KEY
print(os.environ.get("ARK_API_KEY"))

# 请确保您已将 API Key 存储在环境变量 ARK_API_KEY 中
# 初始化Ark客户端，从环境变量中读取您的API Key
client = Ark(
    # 此为默认路径，您可根据业务所在地域进行配置
    base_url="https://ark.cn-beijing.volces.com/api/v3",
    # 从环境变量中获取您的 API Key。此为默认方式，您可根据需要进行修改
    api_key=os.environ.get("ARK_API_KEY"),
)

# 定义方法将指定路径图片转为Base64编码
def encode_image(image_path):
  with open(image_path, "rb") as image_file:
    return base64.b64encode(image_file.read()).decode('utf-8')

if __name__ == "__main__":
    image_path = "4.jpg"
    # 将图片转换为Base64编码
    base64_image = encode_image(image_path)

    print("----- create request -----")
    create_result = client.content_generation.tasks.create(
        model="doubao-seedance-1-0-pro-250528", # 模型 Model ID 已为您填入
        content=[
            {
                # 文本提示词与参数组合
                "type": "text",
                "text": (
                    "生成一段高质量的3D动画短片。请你大胆发挥想象，想象它在一个有趣的场景中做一件有趣的事情。"
                    "整个视频风格要像皮克斯动画一样，色彩鲜艳，充满童趣。主角形象要可爱，动作流畅自然，保持其原有特征，避免出现任何扭曲或怪异的形态。 "
                    # "这是一个斯巴达勇士，他拿起了他的长枪，准备冲向敌人"
                    "--resolution 480p "
                    "--duration 5 "
                    "--camerafixed false "
                    "--watermark true"
                )
            },
            { # 若仅需使用文本生成视频功能，可对该大括号内的内容进行注释处理，并删除上一行中大括号后的逗号。
                # 首帧图片URL
                "type": "image_url",
                "image_url": {
                # 需要注意：传入Base64编码前需要增加前缀 data:image/{图片格式};base64,{Base64编码}：
                # PNG图片："url":  f"data:image/png;base64,{base64_image}"
                # JPEG图片："url":  f"data:image/jpeg;base64,{base64_image}"
                # WEBP图片："url":  f"data:image/webp;base64,{base64_image}"
                    "url":  f"data:image/jpeg;base64,{base64_image}"
                }, 
            }
        ]
    )
    print(create_result)

    # 轮询查询部分
    print("----- polling task status -----")
    task_id = create_result.id
    while True:
        get_result = client.content_generation.tasks.get(task_id=task_id)
        status = get_result.status
        if status == "succeeded":
            print("----- task succeeded -----")
            print(get_result)
            # 提取视频URL并下载
            video_url = None
            # 兼容ContentGenerationTask对象格式
            if hasattr(get_result, "content") and hasattr(get_result.content, "video_url"):
                video_url = get_result.content.video_url
            elif isinstance(get_result, dict):
                video_url = get_result.get("content", {}).get("video_url")
            if video_url:
                print(f"视频URL: {video_url}")
                timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
                save_path = f"output_{timestamp}.mp4"
                print(f"正在下载视频到 {save_path} ...")
                response = requests.get(video_url)
                with open(save_path, "wb") as f:
                    f.write(response.content)
                print("视频已下载到", save_path)
            else:
                print("未找到视频URL，无法下载视频。")
            break
        elif status == "failed":
            print("----- task failed -----")
            print(f"Error: {get_result.error}")
            break
        else:
            print(f"Current status: {status}, Retrying after 3 seconds...")
            time.sleep(3)

# 更多操作请参考下述网址
# 查询视频生成任务列表：https://www.volcengine.com/docs/82379/1521675
# 取消或删除视频生成任务：https://www.volcengine.com/docs/82379/1521720