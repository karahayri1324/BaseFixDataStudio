#!/bin/bash
# ============================================
# Stop Script - llama.cpp Server + Streamlit
# ============================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

print_status() { echo -e "[*] $1"; }
print_success() { echo -e "${GREEN}[+]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[!]${NC} $1"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo ""
echo "============================================"
echo "  Servisleri Durduruyor..."
echo "============================================"
echo ""

# Streamlit durdur
if [ -f "$SCRIPT_DIR/streamlit.pid" ]; then
    PID=$(cat "$SCRIPT_DIR/streamlit.pid")
    if kill -0 $PID 2>/dev/null; then
        kill $PID
        print_success "Streamlit durduruldu (PID: $PID)"
    fi
    rm -f "$SCRIPT_DIR/streamlit.pid"
fi

# llama-server durdur
if [ -f "$SCRIPT_DIR/llama_server.pid" ]; then
    PID=$(cat "$SCRIPT_DIR/llama_server.pid")
    if kill -0 $PID 2>/dev/null; then
        kill $PID
        print_success "llama-server durduruldu (PID: $PID)"
    fi
    rm -f "$SCRIPT_DIR/llama_server.pid"
fi

# Kalan islemleri temizle
pkill -f "llama-server" 2>/dev/null || true
pkill -f "streamlit" 2>/dev/null || true

echo ""
print_success "Tum servisler durduruldu"
echo ""
