# NPOFile 後端（Django＋gunicorn），也當排程 container（supercronic）的映像檔。
# build context 是 repo 根目錄（要一起帶 crawler/ 與 deploy/ 的排程腳本）：
#   docker build -f server/Dockerfile .
# 支援 linux/amd64 與 linux/arm64（Apple Silicon）。
FROM python:3.12-slim-trixie

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Taipei

# postgresql-client：備份用的 pg_dump／pg_restore（trixie 是 17 版，可以備份 16 版的資料庫；
# 但 db 容器的 16 版 pg_restore 讀不了它匯出的檔，還原一律用這裡的 backup-db.sh restore，LK-341）
# libgl1、libglib2.0-0：自律聯盟財報的影像辨識（rapidocr 用到 OpenCV）需要（LK-25）
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client rclone curl tzdata libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

# supercronic：給 container 用的 cron（環境變數照常傳得進去、輸出到 stdout）
ARG TARGETARCH
ARG SUPERCRONIC_VERSION=v0.2.51
RUN set -eu; \
    case "${TARGETARCH:-amd64}" in \
      amd64) sha=1692066e350a88ff4d7d6474fe3c7a6c41ec5e89 ;; \
      arm64) sha=9d4c2000493215a1898502b2fc2dada3e8ea8c7a ;; \
      *) echo "不支援的架構：$TARGETARCH" >&2; exit 1 ;; \
    esac; \
    curl -fsSLo /usr/local/bin/supercronic \
      "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${TARGETARCH:-amd64}"; \
    echo "${sha}  /usr/local/bin/supercronic" | sha1sum -c -; \
    chmod +x /usr/local/bin/supercronic

RUN useradd --create-home --uid 1000 app

# Claude Code（LK-17、LK-160）：企業夥伴、新聞捐贈、銀行捐贈頁用 `claude -p` 整理；用 .env 的 ANTHROPIC_API_KEY 登入
# （照用量付費）。沒設金鑰就不會用到。
# LK-156：固定版本＋核對 SHA-256，不執行遠端安裝腳本。升級：改 CLAUDE_VERSION，兩個雜湊從
# https://downloads.claude.ai/claude-code-releases/<版本>/manifest.json 的 linux-x64、linux-arm64 checksum 抄過來。
ARG CLAUDE_VERSION=2.1.331
RUN set -eu; \
    case "${TARGETARCH:-amd64}" in \
      amd64) plat=linux-x64;   sha=4c00839cf46beb2b38ec310105f2d538f7f9321fe46c636299b74bcab94626b1 ;; \
      arm64) plat=linux-arm64; sha=3e5afea76cf6ed53f42076d8b175c4ee3d9ab34cd9b90452da115d21ad0d5d31 ;; \
      *) echo "不支援的架構：$TARGETARCH" >&2; exit 1 ;; \
    esac; \
    mkdir -p /home/app/.local/bin; \
    curl -fsSLo /home/app/.local/bin/claude \
      "https://downloads.claude.ai/claude-code-releases/${CLAUDE_VERSION}/${plat}/claude"; \
    echo "${sha}  /home/app/.local/bin/claude" | sha256sum -c -; \
    chmod +x /home/app/.local/bin/claude; \
    chown -R app:app /home/app/.local
ENV PATH="/home/app/.local/bin:${PATH}" \
    DISABLE_AUTOUPDATER=1

# 先裝套件（鎖檔沒變就用快取）。LK-156：映像只裝 requirements.lock（每個套件固定版本＋雜湊，對不上就失敗）；
# requirements.txt 是本機開發用的版本範圍，也是產生鎖檔的來源。
# 改了 requirements.txt 或 crawler/pyproject.toml 的相依套件 → `make lock-python` 重產鎖檔、一起提交。
# crawler 用 --no-deps --no-build-isolation 安裝：相依與建置用的 setuptools 都在鎖檔裡，不另外上網抓。
COPY crawler /app/crawler
COPY server/requirements.lock /app/server/requirements.lock
WORKDIR /app/server
RUN pip install --require-hashes --no-deps -r requirements.lock \
 && pip install --no-deps --no-build-isolation -e ../crawler \
 && pip check

COPY server /app/server
COPY deploy/run-job.sh deploy/backup-db.sh /app/deploy/
COPY docker/crontab docker/entrypoint.sh /app/docker/
RUN chmod +x /app/deploy/*.sh /app/docker/entrypoint.sh \
 && mkdir -p /app/server/staticfiles /backups /logs \
 && chown -R app:app /app /backups /logs

EXPOSE 8000
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "npofile.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", "--access-logfile", "-"]
