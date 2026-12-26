#!/usr/bin/env bash
# Builds build/package: the code plus its runtime dependencies, zipped by Terraform (archive_file).
# Wheels are chosen for the Lambda platform, not for the machine running this script (customer-cpf-authentication,
# D8): --only-binary refuses anything that would have to be compiled here, which keeps Windows, macOS and the runner
# producing the same package. --no-compile skips .pyc files, which embed timestamps and would change the zip hash
# (and redeploy the function) on every run.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
python="${PYTHON:-python3}"

rm -rf "$root/build"
mkdir -p "$root/build/package"
"$python" -m pip install --quiet --disable-pip-version-check --no-compile \
  --only-binary=:all: --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 \
  --target "$root/build/package" -r "$root/requirements.txt"
cp -R "$root/src/auth" "$root/build/package/"
find "$root/build/package" -name "__pycache__" -type d -prune -exec rm -rf {} +
echo "Package ready: build/package"
