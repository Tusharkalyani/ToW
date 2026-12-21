FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    HF_HOME=/home/user/.cache/huggingface \
    EASYOCR_MODULE_PATH=/home/user/.EasyOCR \
    PORT=7860

# System libraries needed for OpenCV headless, PyTorch/NumPy OpenMP, Tesseract OCR fallback, and fallback TTF font.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgomp1 \
    tesseract-ocr \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs containers as non-root UID 1000.
RUN useradd -m -u 1000 user

WORKDIR /app

# Install CPU-only PyTorch wheels first so the image skips multi-GB CUDA libraries.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    "torch>=2.4.0" \
    "torchvision>=0.19.0"

COPY requirements-docker.txt ./
RUN pip install --no-cache-dir -r requirements-docker.txt \
    && python -c "import cv2; assert hasattr(cv2, 'aruco'), 'cv2.aruco missing in opencv-python-headless'"

COPY --chown=user:user pyproject.toml ./
COPY --chown=user:user app ./app

# Pre-create writable runtime and ML cache directories for UID 1000.
RUN mkdir -p /app/.dataset_cache /app/.runtime_styles /app/.runtime_jobs \
    /home/user/.cache/huggingface /home/user/.EasyOCR \
    && chown -R user:user /app /home/user

USER user

EXPOSE 7860

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
