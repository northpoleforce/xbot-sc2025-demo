from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import time
import logging
from datetime import datetime
from typing import Optional, Dict, Any
from abc import ABC, abstractmethod
import requests
from http import HTTPStatus
import socket
import asyncio

# 导入SDK
try:
    from volcenginesdkarkruntime import Ark
except ImportError:
    Ark = None

from base import DashScopeClient

# 配置日志 - 添加过滤器来抑制连接错误
class ConnectionErrorFilter(logging.Filter):
    def filter(self, record):
        # 过滤掉常见的连接重置错误
        if record.levelno == logging.ERROR:
            message = record.getMessage()
            if any(error in message for error in [
                "WinError 10054",
                "远程主机强迫关闭了一个现有的连接",
                "ConnectionResetError",
                "_call_connection_lost"
            ]):
                return False
        return True

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 为asyncio日志添加过滤器
asyncio_logger = logging.getLogger('asyncio')
asyncio_logger.addFilter(ConnectionErrorFilter())

app = FastAPI(title="Video Generation API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 配置
VIDEO_DIR = "videos"
SUPPORTED_PROVIDERS = ["ark", "dashscope"]
DEFAULT_PROVIDER = "dashscope"

# 确保视频目录存在
os.makedirs(VIDEO_DIR, exist_ok=True)

class VideoProvider(ABC):
    """视频生成提供商的抽象基类"""
    
    @abstractmethod
    def generate_video(self, base64_image: str, **kwargs) -> Optional[str]:
        """生成视频并返回保存路径"""
        pass

class ArkProvider(VideoProvider):
    """Ark视频生成提供商"""
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("ARK_API_KEY")
        if not self.api_key:
            raise ValueError("ARK_API_KEY环境变量未设置")
        if Ark is None:
            raise ImportError("volcenginesdkarkruntime未安装")
    
    def generate_video(self, base64_image: str, **kwargs) -> Optional[str]:
        """使用Ark生成视频"""
        try:
            client = Ark(
                base_url="https://ark.cn-beijing.volces.com/api/v3",
                api_key=self.api_key,
            )
            
            # 创建任务
            create_result = client.content_generation.tasks.create(
                model="doubao-seedance-1-0-pro-250528",
                content=[
                    {
                        "type": "text",
                        "text": self._get_prompt()
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{base64_image}"
                        },
                    }
                ]
            )
            
            logger.info(f"Ark任务已创建，ID: {create_result.id}")
            
            # 等待任务完成
            return self._wait_for_completion(client, create_result.id)
            
        except Exception as e:
            logger.error(f"Ark视频生成失败: {str(e)}")
            return None
    
    def _get_prompt(self) -> str:
        """获取生成提示词"""
        return (
            "生成一段高质量的3D动画短片。请你大胆发挥想象，想象它在一个有趣的场景中做一件有趣的事情。"
            "整个视频风格要像皮克斯动画一样，色彩鲜艳，充满童趣。主角形象要可爱，动作流畅自然，保持其原有特征，避免出现任何扭曲或怪异的形态。 "
            "--resolution 480p "
            "--duration 5 "
            "--camerafixed false "
            "--watermark false"
        )
    
    def _wait_for_completion(self, client, task_id: str) -> Optional[str]:
        """等待任务完成并下载视频"""
        max_attempts = 100
        attempt = 0
        
        while attempt < max_attempts:
            try:
                get_result = client.content_generation.tasks.get(task_id=task_id)
                status = get_result.status
                
                if status == "succeeded":
                    video_url = self._extract_video_url(get_result)
                    if video_url:
                        return self._download_video(video_url, "ark")
                    else:
                        logger.error("未找到视频URL")
                        return None
                        
                elif status == "failed":
                    logger.error(f"Ark任务失败: {getattr(get_result, 'error', '未知错误')}")
                    return None
                else:
                    logger.info(f"当前状态: {status}, 等待中...")
                    time.sleep(3)
                    attempt += 1
                    
            except Exception as e:
                logger.error(f"查询任务状态失败: {str(e)}")
                return None
        
        logger.error("任务超时")
        return None
    
    def _extract_video_url(self, result) -> Optional[str]:
        """从结果中提取视频URL"""
        try:
            if hasattr(result, "content") and hasattr(result.content, "video_url"):
                return result.content.video_url
            elif hasattr(result, "content") and isinstance(result.content, list) and len(result.content) > 0:
                content_item = result.content[0]
                if hasattr(content_item, "video_url"):
                    return content_item.video_url
            elif isinstance(result, dict):
                content = result.get("content", {})
                if isinstance(content, dict):
                    return content.get("video_url")
                elif isinstance(content, list) and len(content) > 0:
                    return content[0].get("video_url")
            return None
        except Exception as e:
            logger.error(f"提取视频URL失败: {str(e)}")
            return None
    
    def _download_video(self, video_url: str, provider: str) -> str:
        """下载视频"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            filename = f"{provider}_output_{timestamp}.mp4"
            save_path = os.path.join(VIDEO_DIR, filename)
            
            VideoDownloader.download(video_url, save_path)
            return save_path
        except Exception as e:
            logger.error(f"下载视频失败: {str(e)}")
            raise

class DashScopeProvider(VideoProvider):
    """DashScope视频生成提供商"""
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("DASHSCOPE_API_KEY环境变量未设置")
    
    def generate_video(self, base64_image: str, **kwargs) -> Optional[str]:
        """使用DashScope生成视频"""
        try:
            client = DashScopeClient(self.api_key)
            
            print('main: Creating video with DashScope API...')

            # 创建视频生成任务
            rsp = client.create_video_task(
                prompt=self._get_prompt(),
                img_url=f"data:image/png;base64,{base64_image}",
                resolution="480P"
            )

            if rsp.status_code == HTTPStatus.OK:
                print(f"DashScope任务创建结果: {rsp}")
            else:
                print(f"DashScope任务创建失败: {rsp}")

            client.get_task_status(rsp)
            
            # 等待任务完成
            final_result = client.wait_for_completion(rsp)
            
            if final_result is None:
                logger.error("DashScope任务未返回有效结果")
                return None
            
            video_url = final_result
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            filename = f"dashscope_output_{timestamp}.mp4"
            save_path = os.path.join(VIDEO_DIR, filename)
            
            return client.download_video(video_url, save_path)
                
        except Exception as e:
            logger.error(f"DashScope视频生成失败: {str(e)}")
            return None
    
    def _get_prompt(self) -> str:
        """获取生成提示词"""
        return (
            "生成一段高质量的3D动画短片。请你大胆发挥想象，想象它在一个有趣的场景中做一件有趣的事情。"
            "整个视频风格要像皮克斯动画一样，色彩鲜艳，充满童趣。主角形象要可爱，动作流畅自然，保持其原有特征，避免出现任何扭曲或怪异的形态。"
        )

class VideoDownloader:
    """视频下载工具类"""
    
    @staticmethod
    def download(video_url: str, save_path: str, timeout: int = 300) -> None:
        """下载视频到指定路径"""
        try:
            logger.info(f"开始下载视频到: {save_path}")
            
            # 确保目录存在
            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            
            response = requests.get(video_url, timeout=timeout, stream=True)
            response.raise_for_status()
            
            with open(save_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            logger.info(f"视频下载完成: {save_path}")
            
        except Exception as e:
            logger.error(f"下载视频失败: {str(e)}")
            raise

class VideoGeneratorFactory:
    """视频生成器工厂类"""
    
    _providers = {
        "ark": ArkProvider,
        "dashscope": DashScopeProvider
    }
    
    @classmethod
    def create_provider(cls, provider_name: str, api_key: Optional[str] = None) -> VideoProvider:
        """创建视频生成提供商实例"""
        if provider_name not in cls._providers:
            raise ValueError(f"不支持的提供商: {provider_name}")
        
        provider_class = cls._providers[provider_name]
        return provider_class(api_key)
    
    @classmethod
    def get_supported_providers(cls) -> list:
        """获取支持的提供商列表"""
        return list(cls._providers.keys())

def parse_base64_image(image_data: str) -> str:
    """解析base64图片数据"""
    try:
        if "," in image_data:
            header, base64_image = image_data.split(",", 1)
            return base64_image
        return image_data
    except Exception as e:
        logger.error(f"解析base64图片数据失败: {str(e)}")
        raise ValueError("无效的图片数据格式")

@app.post("/process")
async def process_image(request: Request):
    """处理图片生成视频的API端点"""
    # 记录开始时间
    start_time = time.time()
    
    try:
        data = await request.json()
        image_data = data.get("image")
        provider_name = data.get("provider", DEFAULT_PROVIDER)
        
        logger.info(f"开始处理图片生成视频请求 - 提供商: {provider_name}")
        
        # 验证输入
        if not image_data:
            raise HTTPException(status_code=400, detail="缺少图片数据")
        
        if provider_name not in SUPPORTED_PROVIDERS:
            raise HTTPException(
                status_code=400, 
                detail=f"不支持的提供商: {provider_name}，支持的提供商: {SUPPORTED_PROVIDERS}"
            )
        
        # 解析图片数据
        try:
            base64_image = parse_base64_image(image_data)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        
        # 创建提供商并生成视频
        try:
            provider = VideoGeneratorFactory.create_provider(provider_name)
            save_path = provider.generate_video(base64_image)
            
            # 计算总耗时
            end_time = time.time()
            total_time = end_time - start_time
            
            if save_path and os.path.exists(save_path):
                video_filename = os.path.basename(save_path)
                logger.info(f"视频生成完成 - 提供商: {provider_name}, 文件: {video_filename}, 总耗时: {total_time:.2f}秒")
                return JSONResponse({
                    "success": True,
                    "video_url": f"/video/{video_filename}",
                    "provider": provider_name,
                    "processing_time": f"{total_time:.2f}s"
                })
            else:
                logger.error(f"视频生成失败 - 提供商: {provider_name}, 总耗时: {total_time:.2f}秒")
                return JSONResponse({
                    "success": False, 
                    "error": f"{provider_name}视频生成失败",
                    "processing_time": f"{total_time:.2f}s"
                })
        except Exception as e:
            # 计算失败时的耗时
            end_time = time.time()
            total_time = end_time - start_time
            logger.error(f"视频生成过程失败 - 提供商: {provider_name}, 错误: {str(e)}, 总耗时: {total_time:.2f}秒")
            return JSONResponse({
                "success": False, 
                "error": f"视频生成失败: {str(e)}",
                "processing_time": f"{total_time:.2f}s"
            }, status_code=500)
            
    except HTTPException:
        # HTTP异常时也计算耗时
        end_time = time.time()
        total_time = end_time - start_time
        logger.warning(f"请求验证失败 - 总耗时: {total_time:.2f}秒")
        raise
    except Exception as e:
        # 其他异常时计算耗时
        end_time = time.time()
        total_time = end_time - start_time
        logger.error(f"处理请求失败 - 错误: {str(e)}, 总耗时: {total_time:.2f}秒")
        return JSONResponse({
            "success": False, 
            "error": f"请求处理失败: {str(e)}",
            "processing_time": f"{total_time:.2f}s"
        }, status_code=500)

# 添加VideoStreamer类
class VideoStreamer:
    """视频流传输工具类"""
    
    @staticmethod
    def get_file_range_response(file_path: str, range_header: Optional[str] = None):
        """处理Range请求，返回部分内容响应"""
        file_size = os.path.getsize(file_path)
        
        if range_header:
            try:
                range_match = range_header.replace('bytes=', '')
                range_start, range_end = range_match.split('-')
                range_start = int(range_start) if range_start else 0
                range_end = int(range_end) if range_end else file_size - 1
                
                # 确保范围有效
                range_start = max(0, range_start)
                range_end = min(file_size - 1, range_end)
                content_length = range_end - range_start + 1
                
                def generate():
                    try:
                        with open(file_path, 'rb') as f:
                            f.seek(range_start)
                            remaining = content_length
                            while remaining > 0:
                                chunk_size = min(8192, remaining)
                                chunk = f.read(chunk_size)
                                if not chunk:
                                    break
                                remaining -= len(chunk)
                                yield chunk
                    except (OSError, IOError):
                        # 客户端断开连接时停止流传输
                        return
                
                headers = {
                    'Content-Range': f'bytes {range_start}-{range_end}/{file_size}',
                    'Accept-Ranges': 'bytes',
                    'Content-Length': str(content_length),
                }
                
                return StreamingResponse(
                    generate(),
                    status_code=206,
                    headers=headers,
                    media_type="video/mp4"
                )
            except (ValueError, IndexError):
                # Range头格式错误，返回完整文件
                pass
        
        # 没有Range请求或Range格式错误，返回完整文件
        def generate_full():
            try:
                with open(file_path, 'rb') as f:
                    while True:
                        chunk = f.read(8192)
                        if not chunk:
                            break
                        yield chunk
            except (OSError, IOError):
                return
        
        headers = {
            'Accept-Ranges': 'bytes',
            'Content-Length': str(file_size),
        }
        
        return StreamingResponse(
            generate_full(),
            headers=headers,
            media_type="video/mp4"
        )

@app.get("/video/{filename}")
def get_video(filename: str, request: Request):
    """获取视频文件 - 支持Range请求"""
    video_path = os.path.join(VIDEO_DIR, filename)
    if not os.path.exists(video_path):
        raise HTTPException(status_code=404, detail="文件未找到")
    
    # 获取Range头
    range_header = request.headers.get('range')
    
    try:
        return VideoStreamer.get_file_range_response(video_path, range_header)
    except Exception as e:
        logger.error(f"视频流传输失败: {str(e)}")
        # 降级到普通文件响应
        return FileResponse(video_path, media_type="video/mp4")

@app.get("/providers")
def get_providers():
    """获取支持的视频生成提供商"""
    return JSONResponse({
        "providers": VideoGeneratorFactory.get_supported_providers(),
        "default": DEFAULT_PROVIDER
    })

@app.get("/")
def index():
    """首页"""
    return FileResponse("index.html")

# 添加全局异常处理器
@app.exception_handler(ConnectionError)
async def connection_error_handler(request: Request, exc: ConnectionError):
    """处理连接错误"""
    # 不记录日志，直接返回，避免污染日志
    return JSONResponse(
        status_code=499,  # Client Closed Request
        content={"detail": "Client disconnected"}
    )

if __name__ == "__main__":
    import uvicorn
    
    # 配置uvicorn日志
    log_config = uvicorn.config.LOGGING_CONFIG
    log_config["loggers"]["uvicorn.access"]["level"] = "WARNING"
    
    uvicorn.run(
        app, 
        host="localhost", 
        port=7878,
        log_config=log_config
    )