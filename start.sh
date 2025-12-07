#!/bin/bash
# ============================================
# Start Script - llama.cpp Server + Streamlit
# ============================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

print_status() { echo -e "${BLUE}[*]${NC} $1"; }
print_success() { echo -e "${GREEN}[+]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[!]${NC} $1"; }
print_error() { echo -e "${RED}[-]${NC} $1"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

LLAMA_PORT=8080
STREAMLIT_PORT=8501
MODEL_DIR="$SCRIPT_DIR/models"

echo ""
echo "============================================"
echo "  Qwen3-VL + FixDataStudio Baslatiyor"
echo "============================================"
echo ""

# ============================================
# MODEL DOSYALARINI BUL
# ============================================
print_status "Model dosyalari araniyor..."

# Oncelikle .model_paths dosyasini kontrol et
if [ -f "$MODEL_DIR/.model_paths" ]; then
    print_status "Kayitli model yollari yukleniyor..."
    source "$MODEL_DIR/.model_paths"
fi

# Ana model bul (kaydedilmemisse veya dosya yoksa)
if [ -z "$MAIN_MODEL" ] || [ ! -f "$MAIN_MODEL" ]; then
    print_status "Ana model dosyasi araniyor..."
    for f in "$MODEL_DIR"/*.gguf; do
        if [ -f "$f" ] && [[ "$f" != *"mmproj"* ]]; then
            # Platform bagimsiz boyut kontrolu
            SIZE_BYTES=$(stat -c%s "$f" 2>/dev/null || stat -f%z "$f" 2>/dev/null || echo "0")
            if [ "$SIZE_BYTES" -gt 10000000000 ]; then
                MAIN_MODEL="$f"
                break
            fi
        fi
    done
fi

# mmproj bul
if [ -z "$MMPROJ" ] || [ ! -f "$MMPROJ" ]; then
    print_status "Vision projector araniyor..."
    for f in "$MODEL_DIR"/*mmproj*.gguf; do
        if [ -f "$f" ]; then
            MMPROJ="$f"
            break
        fi
    done
fi

# Kontrol
if [ -z "$MAIN_MODEL" ] || [ ! -f "$MAIN_MODEL" ]; then
    print_error "Ana model bulunamadi!"
    print_warning "Once ./download_model.sh calistirin"
    echo ""
    echo "Mevcut GGUF dosyalari:"
    ls -la "$MODEL_DIR"/*.gguf 2>/dev/null || echo "Hic GGUF dosyasi yok"
    exit 1
fi

if [ -z "$MMPROJ" ] || [ ! -f "$MMPROJ" ]; then
    print_error "Vision projector bulunamadi!"
    print_warning "Once ./download_model.sh calistirin"
    echo ""
    echo "Mevcut mmproj dosyalari:"
    ls -la "$MODEL_DIR"/*mmproj* 2>/dev/null || echo "Hic mmproj dosyasi yok"
    exit 1
fi

print_success "Ana model: $(basename "$MAIN_MODEL")"
print_success "Vision projector: $(basename "$MMPROJ")"

# ============================================
# LLAMA-SERVER BUL
# ============================================
print_status "llama-server araniyor..."

LLAMA_SERVER=""
for path in \
    "$SCRIPT_DIR/llama-server" \
    "$SCRIPT_DIR/llama.cpp/build/bin/llama-server" \
    "$SCRIPT_DIR/llama.cpp/build/llama-server" \
    "$SCRIPT_DIR/llama.cpp/llama-server" \
    "/usr/local/bin/llama-server"; do
    if [ -f "$path" ]; then
        LLAMA_SERVER="$path"
        break
    fi
done

# Son carem: find ile ara
if [ -z "$LLAMA_SERVER" ]; then
    print_status "llama-server aranıyor (find ile)..."
    LLAMA_SERVER=$(find "$SCRIPT_DIR" -name "llama-server" -type f 2>/dev/null | head -1)
fi

if [ -z "$LLAMA_SERVER" ]; then
    print_error "llama-server bulunamadi!"
    print_warning "Once ./setup.sh calistirin"
    echo ""
    echo "Aranan konumlar:"
    echo "  $SCRIPT_DIR/llama-server"
    echo "  $SCRIPT_DIR/llama.cpp/build/bin/llama-server"
    echo "  $SCRIPT_DIR/llama.cpp/build/llama-server"
    exit 1
fi

# Calistirma izni ver
chmod +x "$LLAMA_SERVER" 2>/dev/null || true

print_success "llama-server: $LLAMA_SERVER"

# ============================================
# MEVCUT ISLEMLERI DURDUR
# ============================================
print_status "Mevcut islemler durduruluyor..."

pkill -f "llama-server" 2>/dev/null || true
pkill -f "streamlit" 2>/dev/null || true
sleep 2

# ============================================
# LLAMA.CPP SERVER BASLAT
# ============================================
print_status "llama.cpp server baslatiliyor..."

LLAMA_LOG="$SCRIPT_DIR/llama_server.log"

nohup "$LLAMA_SERVER" \
    -m "$MAIN_MODEL" \
    --mmproj "$MMPROJ" \
    -c 8192 \
    -ngl 999 \
    --host 0.0.0.0 \
    --port $LLAMA_PORT \
    -t 8 \
    --parallel 2 \
    > "$LLAMA_LOG" 2>&1 &

LLAMA_PID=$!
echo $LLAMA_PID > "$SCRIPT_DIR/llama_server.pid"

print_status "llama-server PID: $LLAMA_PID"

# ============================================
# MODEL YUKLENMESINI BEKLE
# ============================================
print_status "Model yukleniyor... (Bu 2-5 dakika surebilir)"

MAX_WAIT=900  # 15 dakika (buyuk model)
WAITED=0
CHECK_INTERVAL=5

while [ $WAITED -lt $MAX_WAIT ]; do
    # Process hala calisiyor mu?
    if ! kill -0 $LLAMA_PID 2>/dev/null; then
        print_error "llama-server coktu!"
        print_warning "Log kontrol edin: tail -100 $LLAMA_LOG"
        exit 1
    fi

    # Health check
    RESPONSE=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:$LLAMA_PORT/health" 2>/dev/null || echo "000")

    if [ "$RESPONSE" = "200" ]; then
        STATUS=$(curl -s "http://localhost:$LLAMA_PORT/health" 2>/dev/null | grep -o '"status":"[^"]*"' | cut -d'"' -f4 || echo "")

        if [ "$STATUS" = "ok" ]; then
            echo ""
            print_success "Model hazir!"
            break
        fi
    fi

    echo -ne "\r${YELLOW}[!]${NC} Model yukleniyor... ($WAITED/$MAX_WAIT saniye)  "
    sleep $CHECK_INTERVAL
    WAITED=$((WAITED + CHECK_INTERVAL))
done

if [ $WAITED -ge $MAX_WAIT ]; then
    print_error "Model $MAX_WAIT saniye icinde yuklenemedi!"
    print_warning "Log: tail -100 $LLAMA_LOG"
    exit 1
fi

# ============================================
# PYTHON ORTAMI
# ============================================
print_status "Python ortami aktif ediliyor..."

if [ -d "$SCRIPT_DIR/venv" ]; then
    source "$SCRIPT_DIR/venv/bin/activate"
else
    print_warning "venv bulunamadi, sistem Python kullaniliyor"
fi

# ============================================
# STREAMLIT BASLAT
# ============================================
print_status "Streamlit baslatiliyor..."

STREAMLIT_LOG="$SCRIPT_DIR/streamlit.log"

cd "$SCRIPT_DIR/app"
nohup streamlit run app.py \
    --server.port $STREAMLIT_PORT \
    --server.address 0.0.0.0 \
    --server.headless true \
    --browser.gatherUsageStats false \
    > "$STREAMLIT_LOG" 2>&1 &

STREAMLIT_PID=$!
echo $STREAMLIT_PID > "$SCRIPT_DIR/streamlit.pid"
cd "$SCRIPT_DIR"

sleep 3

# ============================================
# BILGI
# ============================================
echo ""
echo "============================================"
print_success "UYGULAMA BASARIYLA BASLATILDI!"
echo "============================================"
echo ""
echo -e "${CYAN}Streamlit UI:${NC}  http://localhost:$STREAMLIT_PORT"
echo -e "${CYAN}API Server:${NC}   http://localhost:$LLAMA_PORT"
echo ""

# IP adresi
IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "")
if [ -n "$IP" ]; then
    echo -e "${GREEN}RunPod Erisim:${NC}"
    echo "  http://$IP:$STREAMLIT_PORT"
    echo ""
fi

echo "Log dosyalari:"
echo "  tail -f $LLAMA_LOG"
echo "  tail -f $STREAMLIT_LOG"
echo ""
echo "Durdurmak icin: ./stop.sh"
echo "============================================"
