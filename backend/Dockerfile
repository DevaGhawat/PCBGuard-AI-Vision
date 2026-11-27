FROM python:3.11-slim-bookworm AS provision
WORKDIR /app
COPY backend/app/provision_models.py ./
CMD ["python", "provision_models.py"]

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
RUN pip install --no-cache-dir ftfy==6.3.1 "clip @ https://codeload.github.com/ultralytics/CLIP/zip/7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40" \
    && python -c "import clip, torch; assert torch.version.cuda is None"
COPY backend/app ./backend/app

CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
