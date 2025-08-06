#!/usr/bin/env python3
"""测试图片调整功能"""

import os
import sys
from PIL import Image
import io

# 添加当前目录到路径
sys.path.append(os.path.dirname(__file__))

from main import resize_image_to_square, detect_image_type_and_encode

def test_resize_function():
    """测试图片调整功能"""
    # 测试用例1: 创建一个矩形图片 (宽 > 高)
    print("测试用例1: 宽图片 (800x600)")
    wide_image = Image.new('RGB', (800, 600), color=(255, 100, 100))  # 红色背景
    # 添加一些内容避免图片太单调
    from PIL import ImageDraw
    draw = ImageDraw.Draw(wide_image)
    draw.rectangle([100, 100, 300, 200], fill=(0, 255, 0))  # 绿色矩形
    draw.text((50, 50), "Wide Image Test", fill=(255, 255, 255))
    
    square_image1 = resize_image_to_square(wide_image, 1024)
    print(f"调整后尺寸: {square_image1.size}")
    
    # 测试用例2: 创建一个矩形图片 (高 > 宽)
    print("\n测试用例2: 高图片 (600x800)")
    tall_image = Image.new('RGB', (600, 800), color=(100, 100, 255))  # 蓝色背景
    draw2 = ImageDraw.Draw(tall_image)
    draw2.rectangle([100, 100, 200, 300], fill=(255, 255, 0))  # 黄色矩形
    draw2.text((50, 50), "Tall Image Test", fill=(255, 255, 255))
    
    square_image2 = resize_image_to_square(tall_image, 1024)
    print(f"调整后尺寸: {square_image2.size}")
    
    # 测试用例3: 已经是正方形的图片
    print("\n测试用例3: 正方形图片 (500x500)")
    square_original = Image.new('RGB', (500, 500), color=(100, 255, 100))  # 绿色背景
    draw3 = ImageDraw.Draw(square_original)
    draw3.rectangle([100, 100, 400, 400], fill=(255, 0, 255))  # 紫色矩形
    draw3.text((200, 50), "Square Image Test", fill=(255, 255, 255))
    
    square_image3 = resize_image_to_square(square_original, 1024)
    print(f"调整后尺寸: {square_image3.size}")
    
    # 保存测试结果
    os.makedirs("test_output", exist_ok=True)
    square_image1.save("test_output/wide_to_square.jpg", "JPEG", quality=95)
    square_image2.save("test_output/tall_to_square.jpg", "JPEG", quality=95)
    square_image3.save("test_output/square_to_square.jpg", "JPEG", quality=95)
    
    print("\n测试完成！结果已保存到 test_output/ 目录")

def test_complete_processing():
    """测试完整的图片处理流程"""
    print("\n=== 测试完整处理流程 ===")
    
    # 创建一个测试图片
    test_image = Image.new('RGB', (1200, 800), color=(200, 150, 100))
    draw = ImageDraw.Draw(test_image)
    draw.rectangle([200, 200, 800, 600], fill=(50, 50, 200))
    draw.text((400, 100), "Test Image Processing", fill=(255, 255, 255))
    
    # 转换为字节流
    buffer = io.BytesIO()
    test_image.save(buffer, format='PNG')
    image_data = buffer.getvalue()
    
    # 测试完整的处理流程
    try:
        mime_type, base64_data = detect_image_type_and_encode(image_data)
        print(f"处理成功: MIME类型={mime_type}, Base64长度={len(base64_data)}")
        print("完整处理流程测试通过！")
    except Exception as e:
        print(f"处理失败: {e}")

if __name__ == "__main__":
    test_resize_function()
    test_complete_processing()
