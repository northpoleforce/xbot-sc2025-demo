from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import base64
import cv2
import numpy as np
import time
import os
from datetime import datetime
# 合并 test.py 相关依赖
import requests
# 通过 pip install 'volcengine-python-sdk[ark]' 安装方舟SDK
try:
    from volcenginesdkarkruntime import Ark
except ImportError:
    Ark = None


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

VIDEO_DIR = "videos"
os.makedirs(VIDEO_DIR, exist_ok=True)

def download_video(video_url, save_path):
    response = requests.get(video_url)
    with open(save_path, "wb") as f:
        f.write(response.content)
    print("视频已下载到", save_path)

# Ark SDK 生成视频并下载
def ark_generate_video(base64_image, api_key=None):
    if Ark is None:
        print("volcenginesdkarkruntime 未安装")
        return None
    # 读取API Key
    if api_key is None:
        api_key = os.environ.get("ARK_API_KEY")
    client = Ark(
        base_url="https://ark.cn-beijing.volces.com/api/v3",
        api_key=api_key,
    )
    create_result = client.content_generation.tasks.create(
        model="doubao-seedance-1-0-pro-250528",
        content=[
            {
                "type": "text",
                "text": (
                    "生成一段高质量的3D动画短片。请你大胆发挥想象，想象它在一个有趣的场景中做一件有趣的事情。"
                    "整个视频风格要像皮克斯动画一样，色彩鲜艳，充满童趣。主角形象要可爱，动作流畅自然，保持其原有特征，避免出现任何扭曲或怪异的形态。 "
                    "--resolution 480p "
                    "--duration 5 "
                    "--camerafixed false "
                    "--watermark false"
                )
            },
            {
                "type": "image_url",
                "image_url": {
                    "url":  f"data:image/png;base64,{base64_image}"
                },
            }
        ]
    )
    print("任务已创建，ID:", create_result.id)
    # 轮询任务状态
    task_id = create_result.id
    while True:
        get_result = client.content_generation.tasks.get(task_id=task_id)
        status = get_result.status
        if status == "succeeded":
            print("任务成功:", get_result)
            video_url = None
            if hasattr(get_result, "content") and hasattr(get_result.content, "video_url"):
                video_url = get_result.content.video_url
            elif isinstance(get_result, dict):
                video_url = get_result.get("content", {}).get("video_url")
            if video_url:
                timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
                save_path = f"video/output_{timestamp}.mp4"
                print(f"正在下载视频到 {save_path} ...")
                download_video(video_url, save_path)
                return save_path
            else:
                print("未找到视频URL，无法下载视频。")
                return None
        elif status == "failed":
            print("任务失败:", get_result.error)
            return None
        else:
            print(f"当前状态: {status}, 3秒后重试...")
            time.sleep(3)

@app.post("/process")
async def process_image(request: Request):
    data = await request.json()
    image_data = data.get("image")

    # return JSONResponse({
    #     "success": True,
    #     "video_url": "/video/output_20250803180730.mp4"
    # })

    if not image_data:
        return JSONResponse({"success": False, "error": "No image data"})
    try:
        if "," in image_data:
            _, base64_image = image_data.split(",", 1)
        else:
            base64_image = image_data
        # image_data 即为 base64 编码，直接调用 ark_generate_video
        save_path = ark_generate_video(base64_image)
        if save_path:
            video_filename = os.path.basename(save_path)
            return JSONResponse({
                "success": True,
                "video_url": f"/video/{video_filename}"
            })
        else:
            return JSONResponse({"success": False, "error": "视频生成失败"})
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)})

@app.get("/video/{filename}")
def get_video(filename: str):
    video_path = os.path.join(VIDEO_DIR, filename)
    if not os.path.exists(video_path):
        return JSONResponse({"success": False, "error": "File not found"}, status_code=404)
    return FileResponse(video_path, media_type="video/mp4")

@app.get("/")
def index():
    return FileResponse("index.html")