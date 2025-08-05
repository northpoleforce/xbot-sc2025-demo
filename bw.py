import cv2

# 输入视频路径
input_path = "WeChat_20250802150700.mp4"
# 输出视频路径
output_path = "WeChat_20250802150700_bw.mp4"

# 打开视频
cap = cv2.VideoCapture(input_path)

# 获取视频参数
fourcc = cv2.VideoWriter_fourcc(*'mp4v')
fps = cap.get(cv2.CAP_PROP_FPS)
width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

# 创建 VideoWriter 对象
out = cv2.VideoWriter(output_path, fourcc, fps, (width, height), isColor=False)

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        break
    # 转为灰度图
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # 二值化
    _, bw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    # 写入新视频
    out.write(bw)

cap.release()
out.release()
print("处理完成，输出文件为:", output_path)