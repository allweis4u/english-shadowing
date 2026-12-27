FROM python:3.12-slim

RUN pip install --no-cache-dir faster-whisper nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"   # 用顯示卡轉錄（CUDA 12 / cuDNN 9）
RUN pip install --no-cache-dir kokoro-onnx soundfile   # 小說轉語音（Kokoro，模型放 models/kokoro）
RUN pip install --no-cache-dir opencc-python-reimplemented   # 離線字典簡轉繁
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib \
    HF_HOME=/models \
    HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1

WORKDIR /srv
COPY app/ app/
EXPOSE 8770
CMD ["python", "app/server.py", "8770"]
