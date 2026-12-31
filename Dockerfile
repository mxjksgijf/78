FROM python:3.11-slim

# نصب ffmpeg و ابزارهای مورد نیاز
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# تنظیم دایرکتوری کاری
WORKDIR /app

# کپی و نصب وابستگی‌ها
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# کپی بقیه‌ی فایل‌های پروژه
COPY . .

# ساخت پوشه دانلود با دسترسی مناسب
RUN mkdir -p downloads && chmod -R 777 /app

# پورت پیش‌فرض Hugging Face Spaces
ENV PORT=7860
EXPOSE 7860

CMD ["python", "main.py"]
