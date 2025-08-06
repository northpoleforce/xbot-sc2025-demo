import os
import glob
from PIL import Image
import datetime

def get_latest_image(directory="."):
    """
    获取指定目录中最新的图片文件
    """
    # 支持的图片格式
    image_extensions = ['*.jpg', '*.jpeg', '*.png', '*.bmp', '*.gif', '*.tiff', '*.webp']
    
    # 获取所有图片文件
    image_files = []
    for extension in image_extensions:
        image_files.extend(glob.glob(os.path.join(directory, extension)))
        image_files.extend(glob.glob(os.path.join(directory, extension.upper())))
    
    if not image_files:
        return None
    
    # 按修改时间排序，获取最新的文件
    latest_image = max(image_files, key=os.path.getmtime)
    return latest_image

def resize_if_small(image, min_size=300):
    """
    如果图片的高或宽小于指定尺寸，则等比例放大
    """
    width, height = image.size
    
    # 检查是否需要放大
    if width >= min_size and height >= min_size:
        return image
    
    # 计算缩放比例
    scale_factor = max(min_size / width, min_size / height)
    
    # 计算新尺寸
    new_width = int(width * scale_factor)
    new_height = int(height * scale_factor)
    
    # 使用高质量重采样进行缩放
    resized_image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
    
    return resized_image

def make_square(image):
    """
    将图片调整为1:1比例，不改变原内容比例，用透明背景填充
    """
    width, height = image.size
    
    # 如果已经是正方形，直接返回
    if width == height:
        return image
    
    # 计算正方形的边长（取较大的尺寸）
    square_size = max(width, height)
    
    # 创建一个透明的正方形背景
    # 如果原图有透明通道，保持透明；否则使用白色背景
    if image.mode in ('RGBA', 'LA'):
        square_image = Image.new('RGBA', (square_size, square_size), (255, 255, 255, 0))
    else:
        square_image = Image.new('RGB', (square_size, square_size), (255, 255, 255))
    
    # 计算居中位置
    x = (square_size - width) // 2
    y = (square_size - height) // 2
    
    # 将原图粘贴到正方形背景的中心
    if image.mode in ('RGBA', 'LA'):
        square_image.paste(image, (x, y), image)
    else:
        square_image.paste(image, (x, y))
    
    return square_image

def process_image(input_path, output_dir="."):
    """
    处理图片：读取、缩放、调整为正方形、保存
    """
    try:
        # 打开图片
        with Image.open(input_path) as img:
            print(f"原图尺寸: {img.size}")
            
            # 转换为RGB模式（如果需要）
            if img.mode not in ('RGB', 'RGBA'):
                img = img.convert('RGB')
            
            # 步骤1: 如果图片太小，等比例放大
            resized_img = resize_if_small(img, min_size=300)
            print(f"缩放后尺寸: {resized_img.size}")
            
            # 步骤2: 调整为1:1比例
            square_img = make_square(resized_img)
            print(f"调整为正方形后尺寸: {square_img.size}")
            
            # 步骤3: 生成时间戳文件名
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            output_filename = f"processed_{timestamp}.png"
            output_path = os.path.join(output_dir, output_filename)
            
            # 保存处理后的图片
            square_img.save(output_path, 'PNG', quality=95)
            print(f"处理后的图片已保存为: {output_path}")
            
            return output_path
            
    except Exception as e:
        print(f"处理图片时出错: {e}")
        return None

def main():
    """
    主函数
    """
    print("正在查找最新的图片...")
    
    # 获取当前目录最新的图片
    latest_image_path = get_latest_image()
    
    if latest_image_path is None:
        print("当前目录没有找到图片文件")
        return
    
    print(f"找到最新图片: {latest_image_path}")
    
    # 处理图片
    result = process_image(latest_image_path)
    
    if result:
        print("图片处理完成！")
    else:
        print("图片处理失败！")

if __name__ == "__main__":
    main()
