FROM node:20-alpine AS build
WORKDIR /app
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL
COPY web/frontend/package.json web/frontend/package-lock.json* ./
RUN npm install
COPY web/frontend .
RUN npm run build

# Desktop app zips, served from narna.org/dl/ so visitors never land on GitHub.
# ADD of the releases feed re-checks the URL on every build, so a new release
# busts the cache and the zips below are fetched again.
FROM alpine:3.20 AS downloads
RUN apk add --no-cache curl
ADD https://github.com/hanyangkai/narna/releases.atom /tmp/releases.atom
RUN mkdir -p /dl && cd /dl && \
    for f in NARNA-Desktop-macos.zip NARNA-Desktop-windows.zip; do \
      curl -fsSL --retry 3 -o "$f" "https://github.com/hanyangkai/narna/releases/latest/download/$f" \
        || { echo "WARN: could not fetch $f"; rm -f "$f"; }; \
    done && \
    latest_url=$(curl -fsSL -o /dev/null -w '%{url_effective}' https://github.com/hanyangkai/narna/releases/latest || true) && \
    version=${latest_url##*/} && \
    version=${version#v} && \
    win_sha="" && mac_sha="" && \
    if [ -f NARNA-Desktop-windows.zip ]; then win_sha=$(sha256sum NARNA-Desktop-windows.zip | awk '{print $1}'); fi && \
    if [ -f NARNA-Desktop-macos.zip ]; then mac_sha=$(sha256sum NARNA-Desktop-macos.zip | awk '{print $1}'); fi && \
    printf '%s\n' "{" \
      "  \"version\": \"${version}\"," \
      "  \"windows\": \"https://narna.org/dl/NARNA-Desktop-windows.zip\"," \
      "  \"macos\": \"https://narna.org/dl/NARNA-Desktop-macos.zip\"," \
      "  \"page\": \"https://narna.org/download\"," \
      "  \"sha256\": {\"windows\": \"${win_sha}\", \"macos\": \"${mac_sha}\"}" \
      "}" > latest.json && \
    ls -la /dl && cat latest.json

FROM nginx:alpine
COPY web/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY --from=downloads /dl /usr/share/nginx/html/dl
EXPOSE 80
