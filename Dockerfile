FROM python:3.11-slim-bookworm

WORKDIR /app

# System deps required by Playwright's Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnspr4 libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 \
    libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
    libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
    libatspi2.0-0 libwayland-client0 libatomic1 fonts-liberation wget ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps + Playwright browser
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install chromium

# Copy app
COPY . .

# Block deployments when application smoke tests fail.
RUN DISABLE_BACKGROUND_SYNC=1 python -m compileall -q app.py update_reviews.py isolated_fetch.py tests \
    && DISABLE_BACKGROUND_SYNC=1 python -m unittest discover -s tests -v \
    && DISABLE_BACKGROUND_SYNC=1 python -c "from isolated_fetch import run_fetch; assert run_fetch('probe') == {'title':'knyaz-test','text':'OK'}; print('KNYAZ_BROWSER_PROBE PASS')"

# One worker owns the daily sync scheduler; threaded requests keep admin responsive.
CMD gunicorn app:app --bind 0.0.0.0:${PORT:-8000} --workers 1 --worker-class gthread --threads 2 --timeout 300
