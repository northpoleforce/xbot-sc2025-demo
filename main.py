from fastapi import FastAPI, Request, HTTPException, File, UploadFile, Form
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import time
import logging
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
from abc import ABC, abstractmethod
import requests
from http import HTTPStatus
import socket
import asyncio
import base64
import imghdr
from PIL import Image
import io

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
DEFAULT_PROVIDER = "ark"

# 确保视频目录存在
os.makedirs(VIDEO_DIR, exist_ok=True)

def resize_image_to_square(image: Image.Image, target_size: int = 1024) -> Image.Image:
    """将图片调整为正方形，保持内容不变形"""
    try:
        # 获取原始尺寸
        original_width, original_height = image.size
        logger.info(f"原始图片尺寸: {original_width}x{original_height}")
        
        # 如果已经是正方形，只需要调整大小
        if original_width == original_height:
            resized_image = image.resize((target_size, target_size), Image.LANCZOS)
            logger.info(f"图片已是正方形，直接调整为: {target_size}x{target_size}")
            return resized_image
        
        # 确定较大的边作为正方形的边长
        max_dimension = max(original_width, original_height)
        
        # 创建正方形画布，使用白色背景
        square_image = Image.new('RGB', (max_dimension, max_dimension), 'white')
        
        # 计算居中位置
        x_offset = (max_dimension - original_width) // 2
        y_offset = (max_dimension - original_height) // 2
        
        # 将原图粘贴到正方形画布的中心
        square_image.paste(image, (x_offset, y_offset))
        
        # 调整到目标尺寸
        final_image = square_image.resize((target_size, target_size), Image.LANCZOS)
        
        logger.info(f"图片调整完成: {original_width}x{original_height} -> {target_size}x{target_size} (正方形)")
        return final_image
        
    except Exception as e:
        logger.error(f"图片尺寸调整失败: {str(e)}")
        # 如果调整失败，返回原图
        return image

def detect_image_type_and_encode(image_data: bytes) -> Tuple[str, str]:
    """检测图片类型并转换为base64编码"""
    try:
        # 使用PIL检测图片格式
        image = Image.open(io.BytesIO(image_data))
        image_format = image.format.lower() if image.format else None
        
        # 如果PIL无法检测，使用imghdr
        if not image_format:
            image_format = imghdr.what(None, h=image_data)
        
        if not image_format:
            raise ValueError("无法识别的图片格式")
        
        # 将图片格式映射到MIME类型
        format_mime_map = {
            'jpeg': 'image/jpeg',
            'jpg': 'image/jpeg', 
            'png': 'image/png',
            'gif': 'image/gif',
            'webp': 'image/webp',
            'bmp': 'image/bmp'
        }
        
        mime_type = format_mime_map.get(image_format, 'image/jpeg')
        
        # 调整图片为正方形
        square_image = resize_image_to_square(image)
        
        # 将处理后的图片转换为字节流
        output_buffer = io.BytesIO()
        # 保存为JPEG格式以确保兼容性
        square_image.save(output_buffer, format='JPEG', quality=95)
        processed_image_data = output_buffer.getvalue()
        
        # 转换为base64
        base64_image = base64.b64encode(processed_image_data).decode('utf-8')
        
        logger.info(f"图片格式检测: {image_format}, MIME类型: {mime_type}, 已调整为正方形")
        return 'image/jpeg', base64_image  # 统一返回JPEG格式
        
    except Exception as e:
        logger.error(f"图片处理失败: {str(e)}")
        raise ValueError(f"图片处理失败: {str(e)}")

def merge_prompts(user_prompt: str) -> str:
    """合并用户提示词和基础提示词"""
    # 基础提示词设为空字符串，如果用户没有输入提示词，将使用默认的简单提示词
    base_prompt = ""
    
    if user_prompt.strip():
        merged_prompt = f"{base_prompt}{user_prompt.strip()}"
    else:
        # 如果用户没有输入提示词，使用默认的简单提示词
        merged_prompt = "Generate a natural video animation from this image"
    
    # 添加技术参数
    merged_prompt += (
        " --resolution 480p "
        "--duration 5 "
        "--camerafixed false "
        "--watermark false"
    )
    
    logger.info(f"合并后的提示词: {merged_prompt}")
    return merged_prompt

class VideoProvider(ABC):
    """视频生成提供商的抽象基类"""
    
    @abstractmethod
    def generate_video(self, base64_image: str, prompt: str, **kwargs) -> Optional[str]:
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
    
    def generate_video(self, base64_image: str, prompt: str, mime_type: str = "image/jpeg", **kwargs) -> Optional[str]:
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
                        "text": prompt
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{base64_image}"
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
    
    def generate_video(self, base64_image: str, prompt: str, mime_type: str = "image/jpeg", **kwargs) -> Optional[str]:
        """使用DashScope生成视频"""
        try:
            client = DashScopeClient(self.api_key)
            
            print('main: Creating video with DashScope API...')

            # 创建视频生成任务，使用传入的提示词
            rsp = client.create_video_task(
                prompt=prompt,
                img_url=f"data:{mime_type};base64,{base64_image}",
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

class VideoGeneratorService:
    """视频生成服务类"""
    
    def __init__(self, default_provider: str = DEFAULT_PROVIDER):
        self.default_provider = default_provider
    
    async def process_image_to_video(self, image: UploadFile, prompt: str = "") -> Optional[str]:
        """处理图片生成视频"""
        try:
            # 读取图片数据
            image_data = await image.read()
            
            # 检测图片类型并编码
            mime_type, base64_image = detect_image_type_and_encode(image_data)
            
            # 合并提示词
            merged_prompt = merge_prompts(prompt)
            
            # 创建视频生成提供商
            provider = VideoGeneratorFactory.create_provider(self.default_provider)
            
            # 生成视频，传递MIME类型
            save_path = provider.generate_video(base64_image, merged_prompt, mime_type=mime_type)
            
            return save_path
            
        except Exception as e:
            logger.error(f"视频生成服务失败: {str(e)}")
            raise

# 创建服务实例
video_service = VideoGeneratorService()

@app.post("/process")
async def process_image(
    image: UploadFile = File(..., description="上传的图片文件"),
    prompt: str = Form("", description="用户提示词")
):
    """处理图片生成视频的API端点"""
    # 记录开始时间
    start_time = time.time()
    
    try:
        logger.info(f"开始处理图片生成视频请求 - 文件: {image.filename}, 提示词长度: {len(prompt)}")
        
        # 验证图片文件
        if not image.content_type or not image.content_type.startswith('image/'):
            raise HTTPException(status_code=400, detail="请上传有效的图片文件")
        
        # 验证文件大小 (限制为10MB)
        max_size = 10 * 1024 * 1024  # 10MB
        if image.size and image.size > max_size:
            raise HTTPException(status_code=400, detail="图片文件过大，请上传小于10MB的图片")
        
        # 处理图片生成视频
        try:
            save_path = await video_service.process_image_to_video(image, prompt)
            
            # 计算总耗时
            end_time = time.time()
            total_time = end_time - start_time
            
            if save_path and os.path.exists(save_path):
                video_filename = os.path.basename(save_path)
                logger.info(f"视频生成完成 - 文件: {video_filename}, 总耗时: {total_time:.2f}秒")
                return JSONResponse({
                    "success": True,
                    "video_url": f"/video/{video_filename}",
                    "processing_time": f"{total_time:.2f}s",
                    "prompt_used": merge_prompts(prompt)
                })
            else:
                logger.error(f"视频生成失败 - 总耗时: {total_time:.2f}秒")
                return JSONResponse({
                    "success": False, 
                    "error": "视频生成失败",
                    "processing_time": f"{total_time:.2f}s"
                })
        except Exception as e:
            # 计算失败时的耗时
            end_time = time.time()
            total_time = end_time - start_time
            logger.error(f"视频生成过程失败 - 错误: {str(e)}, 总耗时: {total_time:.2f}秒")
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

LATEST_VIDEO_PATH = 'latest_video.txt'

def save_latest_video_url(video_url: str):
    with open(LATEST_VIDEO_PATH, 'w', encoding='utf-8') as f:
        f.write(video_url)

def get_latest_video_url():
    if os.path.exists(LATEST_VIDEO_PATH):
        with open(LATEST_VIDEO_PATH, 'r', encoding='utf-8') as f:
            return f.read().strip()
    return None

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

@app.get("/show")
def show_page():
    """展示页"""
    return FileResponse("show.html")

@app.get("/test")
def test_page():
    return FileResponse("image-to-video.html")

# 添加全局异常处理器
@app.exception_handler(ConnectionError)
async def connection_error_handler(request: Request, exc: ConnectionError):
    """处理连接错误"""
    # 不记录日志，直接返回，避免污染日志
    return JSONResponse(
        status_code=499,  # Client Closed Request
        content={"detail": "Client disconnected"}
    )

# 推送接口
@app.post('/push_video')
async def push_video(data: dict):
    video_url = data.get('video_url')
    if not video_url:
        return JSONResponse({'success': False, 'error': '缺少视频地址'}, status_code=400)
    save_latest_video_url(video_url)
    return JSONResponse({'success': True})

# 展示页轮询接口
@app.get('/latest_video')
async def latest_video():
    video_url = get_latest_video_url()
    if video_url:
        return JSONResponse({'success': True, 'video_url': video_url})
    else:
        return JSONResponse({'success': False, 'video_url': None})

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