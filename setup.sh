#!/bin/bash
# ============================================
# RunPod Setup Script for Qwen3-VL + FixDataStudio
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

echo ""
echo "============================================"
echo "  Qwen3-VL + FixDataStudio Setup"
echo "  RunPod Deployment"
echo "============================================"
echo ""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# PATH ayarla - pip kurulumu icin
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

# ============================================
# 1. SISTEM PAKETLERI - DUZGUN KURULUM
# ============================================
print_status "Sistem paketleri kuruluyor..."

# APT guncelle ve ZORLA kur
apt-get update -y
apt-get install -y git build-essential python3 python3-pip python3-venv curl wget libcurl4-openssl-dev ninja-build

# CMAKE - Oncelik sirasina gore kur
if ! command -v cmake &> /dev/null; then
    print_status "cmake kuruluyor..."
    # Yontem 1: apt ile
    apt-get install -y cmake 2>/dev/null || true
fi

if ! command -v cmake &> /dev/null; then
    print_warning "cmake apt ile kurulamadi, pip ile kuruluyor..."
    # Yontem 2: pip ile
    pip3 install cmake --break-system-packages 2>/dev/null || pip3 install cmake
    export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v cmake &> /dev/null; then
    # Yontem 3: snap ile
    print_warning "cmake pip ile kurulamadi, snap deneniyor..."
    snap install cmake --classic 2>/dev/null || true
fi

# Son kontrol
if ! command -v cmake &> /dev/null; then
    print_error "cmake kurulamadi! Manuel olarak kurun:"
    print_error "apt-get install cmake VEYA pip3 install cmake"
    exit 1
fi

print_success "Sistem paketleri hazir"
cmake --version

# ============================================
# 2. CUDA KONTROLU VE PATH AYARLARI
# ============================================
print_status "CUDA kontrol ediliyor..."

if command -v nvidia-smi &> /dev/null; then
    GPU_INFO=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo "GPU bulunamadi")
    print_success "GPU bulundu: $GPU_INFO"
    CUDA_VERSION=$(nvidia-smi | grep "CUDA Version" | awk '{print $9}' 2>/dev/null || echo "N/A")
    print_status "CUDA Version: $CUDA_VERSION"
else
    print_error "NVIDIA GPU bulunamadi!"
    exit 1
fi

# CUDA PATH ayarlari - nvcc bulunamiyorsa ayarla
if ! command -v nvcc &> /dev/null; then
    print_status "nvcc PATH'e ekleniyor..."

    # Olasi CUDA konumlari
    for cuda_path in /usr/local/cuda /usr/local/cuda-12 /usr/local/cuda-12.4 /usr/local/cuda-11 /opt/cuda; do
        if [ -d "$cuda_path" ]; then
            export CUDA_HOME="$cuda_path"
            export PATH="$cuda_path/bin:$PATH"
            export LD_LIBRARY_PATH="$cuda_path/lib64:$LD_LIBRARY_PATH"
            print_success "CUDA_HOME ayarlandi: $cuda_path"
            break
        fi
    done
fi

# nvcc kontrol
if command -v nvcc &> /dev/null; then
    print_success "nvcc bulundu: $(nvcc --version | grep release | awk '{print $6}')"
else
    print_error "nvcc bulunamadi!"
    print_warning "CUDA Toolkit kurulu olmayabilir."
    print_warning "Deneyin: apt-get install -y nvidia-cuda-toolkit"

    # Son carem: nvidia-cuda-toolkit kur
    print_status "nvidia-cuda-toolkit kuruluyor..."
    apt-get install -y nvidia-cuda-toolkit 2>/dev/null || true

    # Tekrar kontrol
    if ! command -v nvcc &> /dev/null; then
        print_error "nvcc hala bulunamadi. CUDA olmadan derleme yapilacak..."
        NO_CUDA=true
    fi
fi

# ============================================
# 3. LLAMA.CPP KURULUMU
# ============================================
print_status "llama.cpp kontrol ediliyor..."

LLAMA_DIR="$SCRIPT_DIR/llama.cpp"

if [ ! -d "$LLAMA_DIR" ]; then
    print_status "llama.cpp indiriliyor..."
    git clone --depth 1 https://github.com/ggerganov/llama.cpp.git "$LLAMA_DIR"
fi

# Derleme
print_status "llama.cpp derleniyor (CUDA destekli)..."
cd "$LLAMA_DIR"

# Eski build'i temizle
rm -rf build 2>/dev/null || true
mkdir -p build
cd build

# CMAKE - CUDA AYARLARI (Ninja varsa kullan)
CMAKE_GENERATOR=""
if command -v ninja &> /dev/null; then
    CMAKE_GENERATOR="-G Ninja"
    print_status "Ninja build sistemi kullaniliyor (daha hizli)"
fi

# CUDA varsa CUDA ile derle, yoksa CPU-only
if [ "$NO_CUDA" = true ]; then
    print_warning "CPU-only derleme yapiliyor (CUDA yok)"
    cmake .. $CMAKE_GENERATOR \
        -DCMAKE_BUILD_TYPE=Release \
        -DLLAMA_CURL=ON
else
    # CUDA derleyici yolunu belirt
    NVCC_PATH=$(which nvcc 2>/dev/null || echo "")
    if [ -n "$NVCC_PATH" ]; then
        print_status "CUDA derleyici: $NVCC_PATH"
        cmake .. $CMAKE_GENERATOR \
            -DGGML_CUDA=ON \
            -DCMAKE_BUILD_TYPE=Release \
            -DLLAMA_CURL=ON \
            -DCMAKE_CUDA_COMPILER="$NVCC_PATH" \
            -DCMAKE_CUDA_ARCHITECTURES="80;86;89;90"
    else
        # nvcc yolu bilinmiyor ama CUDA var, varsayilan dene
        cmake .. $CMAKE_GENERATOR \
            -DGGML_CUDA=ON \
            -DCMAKE_BUILD_TYPE=Release \
            -DLLAMA_CURL=ON \
            -DCMAKE_CUDA_ARCHITECTURES="80;86;89;90"
    fi
fi

if [ $? -ne 0 ]; then
    print_error "cmake konfigurasyonu basarisiz!"
    print_warning "CUDA olmadan tekrar denenecek..."

    # CUDA olmadan tekrar dene
    rm -rf *
    cmake .. $CMAKE_GENERATOR \
        -DCMAKE_BUILD_TYPE=Release \
        -DLLAMA_CURL=ON

    if [ $? -ne 0 ]; then
        print_error "cmake konfigurasyonu tamamen basarisiz!"
        exit 1
    fi
    print_warning "CPU-only derleme yapilacak"
fi

# Derleme - tum CPU kullan
print_status "Derleme basliyor... (5-10 dakika surebilir)"
cmake --build . --config Release -j $(nproc)

if [ $? -ne 0 ]; then
    print_error "Derleme basarisiz!"
    exit 1
fi

cd "$SCRIPT_DIR"

# Binary kontrol - tum olasi konumlari ara
LLAMA_SERVER_BIN=""
for path in \
    "$LLAMA_DIR/build/bin/llama-server" \
    "$LLAMA_DIR/build/llama-server" \
    "$LLAMA_DIR/llama-server"; do
    if [ -f "$path" ]; then
        LLAMA_SERVER_BIN="$path"
        break
    fi
done

if [ -n "$LLAMA_SERVER_BIN" ]; then
    print_success "llama.cpp basariyla derlendi: $LLAMA_SERVER_BIN"
    ln -sf "$LLAMA_SERVER_BIN" "$SCRIPT_DIR/llama-server"
    chmod +x "$SCRIPT_DIR/llama-server"
else
    print_error "llama.cpp derlemesi basarisiz!"
    print_error "Build dizinini kontrol edin:"
    find "$LLAMA_DIR" -name "llama-server" -type f 2>/dev/null || echo "llama-server bulunamadi"
    ls -la "$LLAMA_DIR/build/" 2>/dev/null || true
    exit 1
fi

# ============================================
# 4. PYTHON ORTAMI
# ============================================
print_status "Python ortami hazirlaniyor..."

if [ ! -d "$SCRIPT_DIR/venv" ]; then
    python3 -m venv "$SCRIPT_DIR/venv"
fi

source "$SCRIPT_DIR/venv/bin/activate"

pip install --upgrade pip -q
print_status "Python paketleri yukleniyor..."
pip install -r "$SCRIPT_DIR/requirements.txt" -q

print_success "Python ortami hazir"

# ============================================
# 5. MODEL INDIRME
# ============================================
print_status "Model kontrol ediliyor..."

MODEL_DIR="$SCRIPT_DIR/models"
mkdir -p "$MODEL_DIR"

# Model dosyalarini kontrol et - herhangi bir buyuk GGUF ve mmproj var mi?
FOUND_MAIN=""
FOUND_MMPROJ=""

# Ana model bul (10GB'dan buyuk, mmproj olmayan)
for f in "$MODEL_DIR"/*.gguf; do
    if [ -f "$f" ] && [[ "$f" != *"mmproj"* ]]; then
        SIZE_BYTES=$(stat -c%s "$f" 2>/dev/null || stat -f%z "$f" 2>/dev/null || echo "0")
        if [ "$SIZE_BYTES" -gt 10000000000 ]; then
            FOUND_MAIN="$f"
            break
        fi
    fi
done

# mmproj bul
for f in "$MODEL_DIR"/*mmproj*.gguf; do
    if [ -f "$f" ]; then
        FOUND_MMPROJ="$f"
        break
    fi
done

if [ -n "$FOUND_MAIN" ] && [ -n "$FOUND_MMPROJ" ]; then
    print_success "Model dosyalari mevcut:"
    print_success "  Ana model: $(basename "$FOUND_MAIN")"
    print_success "  Vision: $(basename "$FOUND_MMPROJ")"
else
    print_warning "Model dosyalari bulunamadi. Indirme baslatiliyor..."
    print_warning "Bu islem 30-60 dakika surebilir!"
    echo ""
    bash "$SCRIPT_DIR/download_model.sh"
fi

# ============================================
# 6. DIZIN YAPISI
# ============================================
mkdir -p "$SCRIPT_DIR/data"
mkdir -p "$SCRIPT_DIR/state/outputs"

# ============================================
# TAMAMLANDI
# ============================================
echo ""
echo "============================================"
print_success "KURULUM TAMAMLANDI!"
echo "============================================"
echo ""
echo "Sonraki adimlar:"
echo ""
echo "1. Dataset'inizi yukleyin:"
echo "   cp /path/to/dataset.json $SCRIPT_DIR/data/"
echo "   cp -r /path/to/images/ $SCRIPT_DIR/data/"
echo ""
echo "2. Uygulamayi baslatin:"
echo "   ./start.sh"
echo ""
echo "3. Tarayicinizda acin:"
echo "   http://localhost:8501"
echo ""
echo "============================================"
