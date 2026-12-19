#!/usr/bin/env bash
# Build Pocket's native iOS library (PocketFlutter.xcframework) from the
# private Pocket checkout and put it in place of the open SDK's prebuilt one.
#
#   overlay_native_ios.sh <pocket-source> <pocket-open-sdk>
#
# The open SDK release BabyLink pins ships a prebuilt library; a fix in
# Pocket's native code (sdk/native) only reaches the app this way until a
# new open SDK is released. The Dart side and the bytecode ABI must match:
# the script refuses when the two revisions report different bytecode ABIs.
set -euo pipefail
src="$(cd "$1" && pwd)"
open_sdk="$(cd "$2" && pwd)"

abi_of() { grep -o "quickjs-bytecode-v1:[0-9a-f]*" "$1/sdk/packages/pocket_flutter/lib/src/pocket_host_sdk_identity.dart" | head -n 1; }
src_abi="$(abi_of "$src")"; open_abi="$(abi_of "$open_sdk")"
echo "bytecode ABI: Pocket $src_abi, open SDK $open_abi"
[[ -n "$src_abi" && "$src_abi" == "$open_abi" ]] || { echo "::error::Pocket and the open SDK disagree on the bytecode ABI"; exit 1; }

rustup target add aarch64-apple-ios aarch64-apple-ios-sim >/dev/null
cargo fetch --locked --manifest-path "$src/sdk/native/Cargo.toml"
(cd "$src/sdk" && bash scripts/build_native.sh ios)

built="$src/sdk/packages/pocket_flutter/ios/pocket_flutter/Frameworks/PocketFlutter.xcframework"
dst="$(find "$open_sdk" -path '*pocket_flutter/ios/pocket_flutter/Frameworks/PocketFlutter.xcframework' -not -path '*/.git/*' -maxdepth 8 | head -n 1)"
[[ -d "$built" && -n "$dst" ]] || { echo "::error::xcframework not found (built=$built dst=$dst)"; exit 1; }
rm -rf "$dst"
cp -R "$built" "$dst"
for lib in "$dst"/*/libpocket_flutter.a; do
  if xcrun nm -a "$lib" 2>/dev/null | grep -qi psm_on_stack; then has=", host stack switch present"; else has=""; fi
  echo "$(basename "$(dirname "$lib")"): $(wc -c < "$lib") bytes$has"
done
echo "PocketFlutter.xcframework from Pocket $(git -C "$src" rev-parse --short HEAD) is in place of the open SDK's"
