#!/usr/bin/env bash
# 生成本地开发用自签证书（输出到 certs/，已加入 .gitignore）。
#
# 用途：前后端本地 HTTPS 联调（uvicorn --ssl-certfile 与 Vite server.https 共用同一套证书）。
# 不安装系统信任链、不改 hosts；浏览器首次访问需点一次"高级 → 继续前往"，curl 需带 -k。
#
# 用法：./scripts/gen-dev-cert.sh
# 可用 CERT_DAYS 覆盖有效期（默认 3650 天）。
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CERT_DIR="$PROJECT_ROOT/certs"
CERT_FILE="$CERT_DIR/localhost.pem"
KEY_FILE="$CERT_DIR/localhost-key.pem"
DAYS="${CERT_DAYS:-3650}"

command -v openssl >/dev/null 2>&1 || {
  printf '%s\n' '未找到 openssl，请先安装（macOS 系统自带）。' >&2
  exit 1
}

mkdir -p "$CERT_DIR"

# SAN 必须包含 localhost / 127.0.0.1 / ::1，否则 Chrome 会拒绝连接。
CONF="$(mktemp)"
trap 'rm -f "$CONF"' EXIT
cat > "$CONF" <<'EOF'
[req]
distinguished_name = dn
prompt = no

[dn]
CN = localhost

[v3_req]
subjectAltName = DNS:localhost, IP:127.0.0.1, IP:::1
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
EOF

openssl req -x509 -newkey rsa:2048 -sha256 -nodes \
  -days "$DAYS" \
  -keyout "$KEY_FILE" -out "$CERT_FILE" \
  -config "$CONF" -extensions v3_req >/dev/null 2>&1

chmod 600 "$KEY_FILE"

printf '已生成（有效期 %s 天）：\n  证书 %s\n  私钥 %s\n' "$DAYS" "$CERT_FILE" "$KEY_FILE"
