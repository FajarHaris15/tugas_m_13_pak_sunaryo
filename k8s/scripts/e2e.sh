#!/usr/bin/env bash
# Uji end-to-end API Nilai.
# Jalankan setelah port-forward aktif di terminal lain:
#   kubectl port-forward svc/api-nilai 8081:80 -n kelas-devops
set -euo pipefail

BASE=${BASE:-http://localhost:8081}
EXPECT_VERSION=${EXPECT_VERSION:-1.0.0}
NIM="NIM-UJI-$(date +%s)"

echo "1. Cocokkan versi (harapan: $EXPECT_VERSION)"
BODY=$(curl -fs "$BASE/version")
echo "   $BODY"
echo "$BODY" | grep -q "\"version\": \"$EXPECT_VERSION\"" || { echo "GAGAL: versi tidak sesuai"; exit 1; }

echo "2. Buat record uji $NIM dengan nilai 90"
curl -fs -X POST "$BASE/nilai" -H "Content-Type: application/json" \
  -d "{\"nim\": \"$NIM\", \"nilai\": 90}" >/dev/null

echo "3. Baca kembali dan cocokkan nilai"
READ=$(curl -fs "$BASE/nilai/$NIM")
echo "   $READ"
echo "$READ" | grep -q "\"nilai\": 90" || { echo "GAGAL: nilai yang terbaca bukan 90"; exit 1; }

echo "LULUS: versi $EXPECT_VERSION berfungsi dan data $NIM tersimpan dengan benar"
