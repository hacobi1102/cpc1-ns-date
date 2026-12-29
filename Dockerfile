FROM python:3.11-slim

# Cài đặt tzdata, Chromium, ChromeDriver và các thư viện cần thiết cho Selenium
RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    chromium \
    chromium-driver \
    fonts-liberation \
    libnss3 \
    libatk-bridge2.0-0 \
    libgtk-3-0 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    libpangocairo-1.0-0 \
    libcups2 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Thiết lập múi giờ Việt Nam (Asia/Ho_Chi_Minh) và biến môi trường
ENV TZ=Asia/Ho_Chi_Minh
ENV CHROME_BIN=/usr/bin/chromium
ENV CHROMEDRIVER_PATH=/usr/bin/chromedriver
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Copy requirements và cài đặt dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy toàn bộ source code
COPY . .

# Tạo thư mục data
RUN mkdir -p data

# Expose port (mặc định 8000)
EXPOSE 8000

# Chạy FastAPI với Uvicorn, tương thích biến $PORT động trên Railway
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
