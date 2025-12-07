#!/bin/bash
# ============================================
# Qwen3-VL 235B IQ4_XS Model Download Script
# ============================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

print_status() { echo -e "${BLUE}[*]${NC} $1"; }
print_success() { echo -e "${GREEN}[+]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[!]${NC} $1"; }
print_error() { echo -e "${RED}[-]${NC} $1"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL_DIR="$SCRIPT_DIR/models"
mkdir -p "$MODEL_DIR"

# PATH ayarla
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

echo ""
echo "============================================"
echo "  Qwen3-VL 235B Model Indirme"
echo "============================================"
echo ""

# ============================================
# HUGGINGFACE CLI KURULUMU
# ============================================
print_status "HuggingFace CLI kontrol ediliyor..."

# Pip ile kur (venv varsa onu kullan, yoksa sistem pip)
if [ -d "$SCRIPT_DIR/venv" ]; then
    source "$SCRIPT_DIR/venv/bin/activate"
fi

# huggingface-cli kur
pip install -q huggingface_hub[cli] 2>/dev/null || pip install -q huggingface_hub[cli] --break-system-packages 2>/dev/null || pip install -q huggingface_hub --break-system-packages 2>/dev/null || pip install -q huggingface_hub

# huggingface-cli kontrol
if ! command -v huggingface-cli &> /dev/null; then
    print_warning "huggingface-cli PATH'de bulunamadi, python -m ile kullanilacak"
    HF_CLI="python3 -m huggingface_hub.commands.huggingface_cli"
else
    HF_CLI="huggingface-cli"
fi

print_success "HuggingFace CLI hazir"

# ============================================
# MODEL BILGILERI
# ============================================
# Bartowski'nin GGUF reposu - en guncel ve guvenilir
HF_REPO="bartowski/Qwen3-VL-235B-A22B-Instruct-GGUF"

# Dosya isimleri
MAIN_MODEL_FILE="Qwen3-VL-235B-A22B-Instruct-IQ4_XS.gguf"
MMPROJ_FILE="mmproj-Qwen3-VL-235B-A22B-Instruct-f16.gguf"

# Alternatif dosya isimleri (repo yapisina gore)
ALT_MAIN_MODEL="Qwen3-VL-235B-A22B-Instruct-IQ4_XS/Qwen3-VL-235B-A22B-Instruct-IQ4_XS-00001-of-00003.gguf"

echo "Hedef dizin: $MODEL_DIR"
echo "HuggingFace Repo: $HF_REPO"
echo ""

# ============================================
# ANA MODEL INDIRME
# ============================================
MAIN_MODEL_PATH="$MODEL_DIR/$MAIN_MODEL_FILE"

if [ -f "$MAIN_MODEL_PATH" ]; then
    MAIN_SIZE=$(du -h "$MAIN_MODEL_PATH" | cut -f1)
    print_success "Ana model zaten mevcut: $MAIN_MODEL_FILE ($MAIN_SIZE)"
else
    print_status "Ana model indiriliyor..."
    print_warning "Boyut: ~60GB - Bu islem uzun surebilir!"
    echo ""

    # Oncelik sirasina gore dene
    DOWNLOAD_SUCCESS=false

    # Yontem 1: Direkt dosya ismi ile
    print_status "Yontem 1: Direkt dosya indirme deneniyor..."
    if $HF_CLI download "$HF_REPO" "$MAIN_MODEL_FILE" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
        print_success "Ana model indirildi!"
        DOWNLOAD_SUCCESS=true
    fi

    # Yontem 2: Pattern ile
    if [ "$DOWNLOAD_SUCCESS" = false ]; then
        print_status "Yontem 2: Pattern ile indirme deneniyor..."
        if $HF_CLI download "$HF_REPO" --include "*IQ4_XS*.gguf" --exclude "*mmproj*" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
            print_success "Ana model indirildi (pattern ile)!"
            DOWNLOAD_SUCCESS=true
        fi
    fi

    # Yontem 3: Tum GGUF'lari indir
    if [ "$DOWNLOAD_SUCCESS" = false ]; then
        print_status "Yontem 3: Tum GGUF dosyalari indiriliyor..."
        if $HF_CLI download "$HF_REPO" --include "*.gguf" --exclude "*mmproj*" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
            print_success "Ana model indirildi (tum GGUF)!"
            DOWNLOAD_SUCCESS=true
        fi
    fi

    if [ "$DOWNLOAD_SUCCESS" = false ]; then
        print_error "Ana model indirilemedi!"
        print_warning "Manuel indirme:"
        print_warning "$HF_CLI download $HF_REPO --local-dir $MODEL_DIR"
        exit 1
    fi

    # Split dosyalari birlestir gerekirse
    if ls "$MODEL_DIR"/*-00001-of-*.gguf 1>/dev/null 2>&1; then
        print_status "Split dosyalar tespit edildi, birlestiriliyor..."
        cd "$MODEL_DIR"
        # Split dosyalari sirali birlestir
        SPLIT_BASE=$(ls *-00001-of-*.gguf | head -1 | sed 's/-00001-of-.*//')
        if [ -n "$SPLIT_BASE" ]; then
            cat "${SPLIT_BASE}"-*-of-*.gguf > "${SPLIT_BASE}.gguf" 2>/dev/null || true
            print_success "Dosyalar birlestirildi: ${SPLIT_BASE}.gguf"
        fi
        cd "$SCRIPT_DIR"
    fi
fi

# ============================================
# VISION PROJECTOR INDIRME
# ============================================
# mmproj dosyasi var mi kontrol et
MMPROJ_EXISTS=false
for f in "$MODEL_DIR"/*mmproj*.gguf; do
    if [ -f "$f" ]; then
        MMPROJ_EXISTS=true
        print_success "Vision projector zaten mevcut: $(basename "$f")"
        break
    fi
done

if [ "$MMPROJ_EXISTS" = false ]; then
    print_status "Vision projector indiriliyor..."
    echo ""

    MMPROJ_DOWNLOAD_SUCCESS=false

    # Farkli isim kombinasyonlarini dene
    print_status "Yontem 1: f16 mmproj deneniyor..."
    if $HF_CLI download "$HF_REPO" "$MMPROJ_FILE" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
        print_success "Vision projector indirildi (f16)!"
        MMPROJ_DOWNLOAD_SUCCESS=true
    fi

    if [ "$MMPROJ_DOWNLOAD_SUCCESS" = false ]; then
        print_status "Yontem 2: Q8_0 mmproj deneniyor..."
        if $HF_CLI download "$HF_REPO" "mmproj-Qwen3-VL-235B-A22B-Instruct-Q8_0.gguf" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
            print_success "Vision projector indirildi (Q8_0)!"
            MMPROJ_DOWNLOAD_SUCCESS=true
        fi
    fi

    if [ "$MMPROJ_DOWNLOAD_SUCCESS" = false ]; then
        print_status "Yontem 3: Pattern ile indirme deneniyor..."
        if $HF_CLI download "$HF_REPO" --include "*mmproj*" --local-dir "$MODEL_DIR" --local-dir-use-symlinks False 2>/dev/null; then
            print_success "Vision projector indirildi (pattern ile)!"
            MMPROJ_DOWNLOAD_SUCCESS=true
        fi
    fi

    if [ "$MMPROJ_DOWNLOAD_SUCCESS" = false ]; then
        print_error "Vision projector indirilemedi!"
        print_warning "Manuel indirme deneyin:"
        print_warning "$HF_CLI download $HF_REPO --include '*mmproj*' --local-dir $MODEL_DIR"
        exit 1
    fi
fi

# ============================================
# DOGRULAMA
# ============================================
echo ""
print_status "Model dosyalari dogrulaniyor..."

# Ana model bul (10GB'dan buyuk, mmproj olmayan)
FOUND_MAIN=""
for f in "$MODEL_DIR"/*.gguf; do
    if [ -f "$f" ] && [[ "$f" != *"mmproj"* ]]; then
        # Boyut kontrolu - platform bagimsiz
        SIZE_BYTES=$(stat -c%s "$f" 2>/dev/null || stat -f%z "$f" 2>/dev/null || echo "0")
        if [ "$SIZE_BYTES" -gt 10000000000 ]; then
            FOUND_MAIN="$f"
            break
        fi
    fi
done

# mmproj bul
FOUND_MMPROJ=""
for f in "$MODEL_DIR"/*mmproj*.gguf; do
    if [ -f "$f" ]; then
        FOUND_MMPROJ="$f"
        break
    fi
done

if [ -n "$FOUND_MAIN" ] && [ -n "$FOUND_MMPROJ" ]; then
    echo ""
    echo "============================================"
    print_success "TUM MODELLER HAZIR!"
    echo "============================================"
    echo ""

    # Boyut hesapla - platform bagimsiz
    MAIN_SIZE=$(du -h "$FOUND_MAIN" 2>/dev/null | cut -f1 || echo "N/A")
    MMPROJ_SIZE=$(du -h "$FOUND_MMPROJ" 2>/dev/null | cut -f1 || echo "N/A")

    echo "Ana model:        $(basename "$FOUND_MAIN") ($MAIN_SIZE)"
    echo "Vision projector: $(basename "$FOUND_MMPROJ") ($MMPROJ_SIZE)"
    echo ""

    # start.sh icin dogru isimleri kaydet
    echo "MAIN_MODEL=\"$FOUND_MAIN\"" > "$MODEL_DIR/.model_paths"
    echo "MMPROJ=\"$FOUND_MMPROJ\"" >> "$MODEL_DIR/.model_paths"

    print_success "Model yollari kaydedildi: $MODEL_DIR/.model_paths"
else
    print_error "Model dosyalari eksik!"
    echo ""
    echo "Bulunan dosyalar:"
    ls -la "$MODEL_DIR"/*.gguf 2>/dev/null || echo "Hic GGUF dosyasi yok"
    echo ""

    if [ -z "$FOUND_MAIN" ]; then
        print_error "Ana model bulunamadi (10GB+ GGUF dosyasi gerekli)"
    fi
    if [ -z "$FOUND_MMPROJ" ]; then
        print_error "Vision projector bulunamadi (*mmproj*.gguf dosyasi gerekli)"
    fi
    exit 1
fi
