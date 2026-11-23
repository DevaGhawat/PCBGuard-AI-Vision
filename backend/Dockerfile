FROM python:3.11-slim-bookworm

WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.9.1 torchvision==0.24.1 \
    && pip install --no-cache-dir -r requirements.txt ultralytics==8.3.230 \
    && python -c "import cv2, torch; assert torch.version.cuda is None"
ENV YOLO_OFFLINE=true YOLO_AUTOINSTALL=false
COPY backend/app ./backend/app

CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
