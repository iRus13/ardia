#!/bin/bash
set -euo pipefail
umask 077

: "${ARDIA_APPLE_CERTIFICATE_BASE64:?Add the Apple certificate environment secret}"
: "${ARDIA_APPLE_CERTIFICATE_PASSWORD:?Add the Apple certificate password environment secret}"
: "${ARDIA_SPARKLE_PRIVATE_KEY:?Add the existing Sparkle key environment secret}"
work="$(mktemp -d)"
keychain="$work/release.keychain-db"
cleanup() {
  security delete-keychain "$keychain" >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT

if ! printf '%s' "$ARDIA_APPLE_CERTIFICATE_BASE64" | base64 -D > "$work/release.p12"; then
  echo "The Apple certificate secret is not a Base64-encoded .p12."
  exit 1
fi
printf '%s' "$ARDIA_SPARKLE_PRIVATE_KEY" > "$work/sparkle-key"
unset ARDIA_APPLE_CERTIFICATE_BASE64 ARDIA_SPARKLE_PRIVATE_KEY
keychain_password="$(openssl rand -hex 24)"
security create-keychain -p "$keychain_password" "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
security import "$work/release.p12" -k "$keychain" -P "$ARDIA_APPLE_CERTIFICATE_PASSWORD" -T /usr/bin/codesign >/dev/null
unset ARDIA_APPLE_CERTIFICATE_PASSWORD
security set-key-partition-list -S apple-tool:,apple: -s -k "$keychain_password" "$keychain" >/dev/null
identity="$(security find-identity -v -p codesigning "$keychain" | awk '/Apple Development: .*[(]UBF423M99G[)]/{print $2}')"
if [[ ! "$identity" =~ ^[0-9A-Fa-f]{40}$ ]]; then
  echo "The .p12 needs the current Ardia Apple Development identity and its private key."
  exit 1
fi
cp /usr/bin/true "$work/identity-test"
/usr/bin/codesign --force --keychain "$keychain" --sign "$identity" --timestamp=none \
  --identifier com.ardia.browser "$work/identity-test"
/usr/bin/codesign --verify --strict -R='anchor apple generic and certificate leaf[subject.OU] = "427N5X4FWU" and certificate 1[field.1.2.840.113635.100.6.2.1] exists' \
  "$work/identity-test"

curl --fail --silent --show-error --location --max-time 120 --max-filesize 33554432 \
  -o "$work/sparkle.tar.xz" 'https://github.com/sparkle-project/Sparkle/releases/download/2.9.6/Sparkle-2.9.6.tar.xz'
printf '%s  %s\n' '52bf9e88cdd972fc0c81501377a880e90d47031bd8ca5462488f843e2609e192' "$work/sparkle.tar.xz" | shasum -a 256 -c
tar -xOf "$work/sparkle.tar.xz" ./bin/sign_update > "$work/sign_update"
chmod 700 "$work/sign_update"
# Suppress tool diagnostics here because malformed secret formats may be echoed.
if ! "$work/sign_update" --verify --ed-key-file "$work/sparkle-key" appcast.xml >/dev/null 2>&1; then
  echo "The Sparkle secret did not verify the current signed custom feed."
  exit 1
fi
echo 'Apple signing and the existing Sparkle update key both verified.'

if [[ "$#" -eq 2 ]]; then
  python3 tools/package-macos-candidate.py "$1" "$2" "$work/sign_update" "$work/sparkle-key" "$keychain" "$identity"
elif [[ "$#" -ne 0 ]]; then
  echo 'Provide both the compiled candidate directory and signed output directory.'
  exit 2
fi
