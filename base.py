import os
import time
import base64
from typing import Optional, Dict, Any
from datetime import datetime
from http import HTTPStatus
from dashscope import VideoSynthesis


class DashScopeClient:
    """阿里云DashScope视频生成API客户端"""
    
    def __init__(self, api_key: Optional[str] = None):
        """
        初始化DashScope客户端
        
        Args:
            api_key: API密钥，如果不提供则从环境变量DASHSCOPE_API_KEY获取
        """
        self.api_key = api_key or os.environ.get("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("API密钥未提供，请设置环境变量DASHSCOPE_API_KEY或传入api_key参数")
    
    def encode_image_file(self, image_path: str) -> str:
        """
        将图片文件编码为base64格式
        
        Args:
            image_path: 图片文件路径
            
        Returns:
            base64编码的图片数据
        """
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')
    
    def create_video_task(
        self, 
        prompt: str, 
        img_url: Optional[str] = None,
        img_path: Optional[str] = None,
        resolution: str = "720P",
        prompt_extend: bool = False,
        model: str = "wan2.2-i2v-plus"
    ) -> Dict[str, Any]:
        """
        创建视频生成任务
        
        Args:
            prompt: 文本提示词
            img_url: 图片URL（base64格式或网络URL）
            img_path: 本地图片文件路径
            resolution: 视频分辨率，支持 "720P", "1080P"
            prompt_extend: 是否启用提示词扩展
            model: 使用的模型名称
            
        Returns:
            API响应结果
        """
        # 处理图片输入
        if img_path and not img_url:
            # 从本地文件编码
            base64_image = self.encode_image_file(img_path)
            img_url = f"data:image/png;base64,{base64_image}"
        elif img_url and not img_url.startswith("data:image/"):
            # 如果是普通URL，保持原样；如果是base64但没有前缀，添加前缀
            if not img_url.startswith("http"):
                img_url = f"data:image/png;base64,{img_url}"
        
        print('Creating video with DashScope API...')
        
        try:
            # 使用SDK进行异步调用
            kwargs = {
                'api_key': self.api_key,
                'model': model,
                'prompt': prompt,
                'resolution': resolution,
                'prompt_extend': prompt_extend
            }
            
            # 如果提供了图片，添加到参数中
            if img_url:
                kwargs['img_url'] = img_url
            
            response = VideoSynthesis.async_call(**kwargs)
            
            if response.status_code == HTTPStatus.OK:
                result = {
                    "output": {
                        "task_id": response.output.task_id,
                        "task_status": response.output.task_status,
                        "video_url": response.output.video_url
                    },
                    "request_id": response.request_id
                }
                print(f"任务创建成功，任务ID: {result['output']['task_id']}")
                return response
            else:
                error_msg = f"API请求失败，状态码: {response.status_code}, 代码: {response.code}, 消息: {response.message}"
                print(error_msg)
                return {"success": False, "error": error_msg}
                
        except Exception as e:
            error_msg = f"创建任务异常: {str(e)}"
            print(error_msg)
            return {"success": False, "error": error_msg}
    
    def get_task_status(self, rsp):
        """
        查询任务状态
        
        Args:
            rsp: API响应对象
        
        Returns:
            任务状态信息
        """
        try:
            status = VideoSynthesis.fetch(rsp)
            if status.status_code == HTTPStatus.OK:
                print(status.output.task_status)
            else:
                print('Failed, status_code: %s, code: %s, message: %s' %
                    (status.status_code, status.code, status.message))
            return status
        except Exception as e:
            error_msg = f"查询任务状态异常: {str(e)}"
            print(error_msg)
            return None
    
    def wait_for_completion(self, rsp):
        """
        等待任务完成
        
        Args:
            task_id: 任务ID
            max_wait_time: 最大等待时间（秒）
            check_interval: 检查间隔（秒）
            
        Returns:
            最终任务结果
        """
        
        try:
            rsp = VideoSynthesis.wait(rsp)
            print(rsp)
            if rsp.status_code == HTTPStatus.OK:
                print(rsp.output.video_url)
                return rsp.output.video_url
            else:
                print('Failed, status_code: %s, code: %s, message: %s' %
                    (rsp.status_code, rsp.code, rsp.message))
                
        except Exception as e:
            error_msg = f"等待任务完成异常: {str(e)}"
            print(error_msg)
    
        return None

    def download_video(self, video_url: str, save_path: Optional[str] = None) -> str:
        """
        下载生成的视频
        
        Args:
            video_url: 视频下载URL
            save_path: 保存路径，如果不提供则自动生成
            
        Returns:
            保存的文件路径
        """
        if not save_path:
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            save_path = f"video/dashscope_output_{timestamp}.mp4"
        
        # 确保目录存在
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        try:
            import requests
            print(f"开始下载视频到: {save_path}")
            response = requests.get(video_url, timeout=300, stream=True)
            response.raise_for_status()
            
            with open(save_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            print(f"视频已下载到: {save_path}")
            return save_path
            
        except Exception as e:
            error_msg = f"下载视频失败: {str(e)}"
            print(error_msg)
            raise Exception(error_msg)


# 使用示例
if __name__ == "__main__":
    # 初始化客户端
    client = DashScopeClient()
    
    # 创建视频生成任务
    prompt = "一只猫在草地上奔跑"
    
    # 方式1: 使用本地图片文件
    # result = client.create_video_task(prompt, img_path="photos/1.jpg")
    
    # 方式2: 使用base64编码的图片
    # base64_image = client.encode_image_file("photos/1.jpg")
    # result = client.create_video_task(prompt, img_url=f"data:image/jpeg;base64,{base64_image}")
    
    # 方式3: 仅使用文本提示词
    result = client.create_video_task(prompt)
    
    if result.get("output", {}).get("task_id"):
        task_id = result["output"]["task_id"]
        print(f"任务ID: {task_id}")
        
        # 等待任务完成
        final_result = client.wait_for_completion(task_id)
        
        if final_result.get("output", {}).get("task_status") == "SUCCEEDED":
            # 获取视频URL并下载
            video_url = final_result["output"]["video_url"]
            downloaded_path = client.download_video(video_url)
            print(f"视频生成完成，保存在: {downloaded_path}")
        else:
            print("任务失败或超时")
    else:
        print("任务创建失败")