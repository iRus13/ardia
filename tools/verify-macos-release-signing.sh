#!/bin/bash
set +x
set -euo pipefail
umask 077

if [[ "$#" -ne 0 && "$#" -ne 2 ]]; then
  echo 'Provide both the compiled candidate directory and signed output directory.'
  exit 2
fi
: "${ARDIA_DEVELOPER_TEAM_ID:?Set the expected Developer ID team}"
: "${ARDIA_DEVELOPER_ID_P12_BASE64:?Add a Developer ID Application certificate environment secret}"
: "${ARDIA_DEVELOPER_ID_P12_PASSWORD:?Add the Developer ID certificate password environment secret}"
: "${ARDIA_NOTARY_KEY_BASE64:?Add the App Store Connect team API key environment secret}"
: "${ARDIA_NOTARY_KEY_ID:?Add the App Store Connect key ID}"
: "${ARDIA_NOTARY_ISSUER_ID:?Add the App Store Connect issuer ID}"
: "${ARDIA_SPARKLE_PRIVATE_KEY:?Add the existing Sparkle key environment secret}"
if [[ ! "$ARDIA_DEVELOPER_TEAM_ID" =~ ^[A-Z0-9]{10}$ ||
      ! "$ARDIA_NOTARY_KEY_ID" =~ ^[A-Z0-9]{10}$ ||
      ! "$ARDIA_NOTARY_ISSUER_ID" =~ ^[A-Fa-f0-9]{8}(-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}$ ]]; then
  echo 'Invalid team, key ID or issuer ID.'
  exit 1
fi

# Keep credentials out of child environments, including repository utilities.
export -n ARDIA_DEVELOPER_ID_P12_BASE64 ARDIA_DEVELOPER_ID_P12_PASSWORD ARDIA_NOTARY_KEY_BASE64 \
  ARDIA_NOTARY_KEY_ID ARDIA_NOTARY_ISSUER_ID ARDIA_SPARKLE_PRIVATE_KEY
work="$(mktemp -d)"
keychain="$work/release.keychain-db"
cleanup() {
  security delete-keychain "$keychain" >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT

printf '%s' "$ARDIA_DEVELOPER_ID_P12_BASE64" | /usr/bin/base64 -D > "$work/release.p12"
printf '%s' "$ARDIA_NOTARY_KEY_BASE64" | /usr/bin/base64 -D > "$work/notary.p8"
printf '%s' "$ARDIA_SPARKLE_PRIVATE_KEY" > "$work/sparkle-key"
unset ARDIA_DEVELOPER_ID_P12_BASE64 ARDIA_NOTARY_KEY_BASE64 ARDIA_SPARKLE_PRIVATE_KEY
keychain_password="$(openssl rand -hex 24)"
security create-keychain -p "$keychain_password" "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
if ! security import "$work/release.p12" -k "$keychain" -P "$ARDIA_DEVELOPER_ID_P12_PASSWORD" \
    -T /usr/bin/codesign >/dev/null 2>&1; then
  echo 'Could not import the Developer ID certificate into the temporary keychain.'
  exit 1
fi
unset ARDIA_DEVELOPER_ID_P12_PASSWORD
rm -f "$work/release.p12"
security set-key-partition-list -S apple-tool:,apple: -s -k "$keychain_password" "$keychain" >/dev/null
unset keychain_password
identity="$(security find-identity -v -p codesigning "$keychain" | awk -v team="$ARDIA_DEVELOPER_TEAM_ID" \
  '$0 ~ ("\"Developer ID Application: .*[(]" team "[)]\"$") {print $2}')"
if [[ ! "$identity" =~ ^[0-9A-Fa-f]{40}$ ]]; then
  echo 'Expected exactly one valid Developer ID Application identity for the configured team.'
  exit 1
fi
cp /usr/bin/true "$work/identity-test"
/usr/bin/codesign --force --keychain "$keychain" --sign "$identity" --timestamp --options runtime \
  --identifier com.ardia.browser "$work/identity-test"
/usr/bin/codesign --verify --strict --requirement \
  "=anchor apple generic and certificate leaf[subject.OU] = \"$ARDIA_DEVELOPER_TEAM_ID\" and certificate 1[field.1.2.840.113635.100.6.2.6] exists and certificate leaf[field.1.2.840.113635.100.6.1.13] exists" \
  "$work/identity-test"

if ! /usr/bin/xcrun notarytool history --key "$work/notary.p8" --key-id "$ARDIA_NOTARY_KEY_ID" \
    --issuer "$ARDIA_NOTARY_ISSUER_ID" --output-format json >/dev/null 2>&1; then
  echo 'Apple did not confirm access to the notary service.'
  exit 1
fi
curl --fail --silent --show-error --location --proto '=https' --max-time 120 --max-filesize 33554432 \
  -o "$work/sparkle.tar.xz" 'https://github.com/sparkle-project/Sparkle/releases/download/2.9.6/Sparkle-2.9.6.tar.xz'
printf '%s  %s\n' '52bf9e88cdd972fc0c81501377a880e90d47031bd8ca5462488f843e2609e192' "$work/sparkle.tar.xz" | shasum -a 256 -c
tar -xOf "$work/sparkle.tar.xz" ./bin/sign_update > "$work/sign_update"
chmod 700 "$work/sign_update"
# Suppress tool diagnostics here because malformed secret formats may be echoed.
if ! "$work/sign_update" --verify --ed-key-file "$work/sparkle-key" appcast.xml >/dev/null 2>&1; then
  echo "The Sparkle secret did not verify the current signed custom feed."
  exit 1
fi
echo 'Verified Developer ID Application signing, notary access and the existing Sparkle update key.'

if [[ "$#" -eq 2 ]]; then
  # The private directory and its files stay private. App resources must be readable.
  umask 022
  python3 -IB tools/package-macos-candidate.py "$1" "$2" "$work/sign_update" "$work/sparkle-key" \
    "$keychain" "$identity" "$ARDIA_DEVELOPER_TEAM_ID" "$work/notary.p8" "$ARDIA_NOTARY_KEY_ID" "$ARDIA_NOTARY_ISSUER_ID"
fi
