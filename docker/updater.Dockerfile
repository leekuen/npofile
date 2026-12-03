# 自動更新服務：docker CLI（含 compose plugin）＋ git＋curl（查 GitHub 上的 CI 結果，LK-202）。支援 linux/amd64 與 linux/arm64。
FROM docker:29.8-cli
RUN apk add --no-cache git tzdata curl
ENV TZ=Asia/Taipei
