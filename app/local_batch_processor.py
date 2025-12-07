"""
Local Batch Processor Module
Yerel Qwen3-VL modeli ile batch işleme
llama.cpp server üzerinden API kullanır
"""

import json
import time
import requests
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Callable
from datetime import datetime
from dataclasses import dataclass, asdict

from dataset_handler import DatasetHandler
from prompt_builder import (
    SYSTEM_PROMPT,
    get_problematic_underlines,
    needs_fixing,
    parse_fixed_response,
    apply_fixes_to_response,
    build_user_prompt_for_regions
)


@dataclass
class LocalProcessingState:
    """Yerel işleme durumu"""
    total_items: int = 0
    processed_items: int = 0
    current_item_index: int = 0
    current_item_id: str = ""
    status: str = "idle"  # idle, processing, paused, completed, error
    started_at: Optional[str] = None
    last_updated: Optional[str] = None
    error_message: Optional[str] = None
    errors: List[Dict] = None  # Hatalı item'lar
    fixed_items: Dict[str, str] = None  # item_id -> fixed_response
    items_to_process: List[str] = None  # İşlenecek item ID'leri

    def __post_init__(self):
        if self.errors is None:
            self.errors = []
        if self.fixed_items is None:
            self.fixed_items = {}
        if self.items_to_process is None:
            self.items_to_process = []


class LocalProgressTracker:
    """Yerel işleme için progress tracker"""

    def __init__(self, state_dir: str = None, auto_save_interval: int = 10):
        # state_dir belirtilmemisse, script'in calistigi klasorun ust klasorunu kullan
        if state_dir is None:
            # app/ klasorundeyiz, bir ust klasore cik
            script_dir = Path(__file__).parent.parent
            state_dir = script_dir / "state"
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.progress_file = self.state_dir / "local_progress.json"
        self.output_dir = self.state_dir / "outputs"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.auto_save_interval = auto_save_interval  # Her N item'da bir otomatik kaydet
        self.state = LocalProcessingState()
        self._load_state()

    def _load_state(self):
        """Mevcut durumu dosyadan yükle"""
        if self.progress_file.exists():
            try:
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.state = LocalProcessingState(
                        total_items=data.get('total_items', 0),
                        processed_items=data.get('processed_items', 0),
                        current_item_index=data.get('current_item_index', 0),
                        current_item_id=data.get('current_item_id', ''),
                        status=data.get('status', 'idle'),
                        started_at=data.get('started_at'),
                        last_updated=data.get('last_updated'),
                        error_message=data.get('error_message'),
                        errors=data.get('errors', []),
                        fixed_items=data.get('fixed_items', {}),
                        items_to_process=data.get('items_to_process', [])
                    )
            except Exception:
                self.state = LocalProcessingState()

    def _save_state(self):
        """Durumu dosyaya kaydet"""
        self.state.last_updated = datetime.now().isoformat()
        with open(self.progress_file, 'w', encoding='utf-8') as f:
            json.dump(asdict(self.state), f, ensure_ascii=False, indent=2)

    def reset(self):
        """Durumu sıfırla"""
        self.state = LocalProcessingState()
        self._save_state()

    def start_processing(self, total_items: int, items_to_process: List[str]):
        """İşlemi başlat"""
        self.state.total_items = total_items
        self.state.items_to_process = items_to_process
        self.state.processed_items = 0
        self.state.current_item_index = 0
        self.state.status = "processing"
        self.state.started_at = datetime.now().isoformat()
        self.state.error_message = None
        self.state.errors = []
        self.state.fixed_items = {}
        self._save_state()

    def update_current_item(self, index: int, item_id: str):
        """Şu anki item'ı güncelle"""
        self.state.current_item_index = index
        self.state.current_item_id = item_id
        self._save_state()

    def add_fixed_item(self, item_id: str, fixed_response: str):
        """Düzeltilmiş item ekle"""
        self.state.fixed_items[item_id] = fixed_response
        self.state.processed_items = len(self.state.fixed_items)
        self._save_state()

        # Otomatik ara kayıt
        if self.state.processed_items % self.auto_save_interval == 0:
            self._auto_save_output()

    def add_error(self, item_id: str, error_msg: str):
        """Hata ekle"""
        self.state.errors.append({
            'item_id': item_id,
            'error': error_msg,
            'timestamp': datetime.now().isoformat()
        })
        self._save_state()

    def set_paused(self):
        """Duraklatıldı"""
        self.state.status = "paused"
        self._save_state()

    def set_completed(self):
        """Tamamlandı"""
        self.state.status = "completed"
        self._save_state()

    def set_error(self, error_message: str):
        """Hata durumu"""
        self.state.status = "error"
        self.state.error_message = error_message
        self._save_state()

    def get_state(self) -> LocalProcessingState:
        """Mevcut durumu döndür"""
        return self.state

    def get_fixed_items(self) -> Dict[str, str]:
        """Düzeltilmiş item'ları döndür"""
        return self.state.fixed_items

    def _auto_save_output(self):
        """Otomatik ara kayıt - işlenen sonuçları dosyaya yaz"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = self.output_dir / f"partial_results_{self.state.processed_items}items.json"

        # Sadece fixed_items'ı kaydet
        output_data = {
            "timestamp": timestamp,
            "processed_items": self.state.processed_items,
            "total_items": self.state.total_items,
            "status": self.state.status,
            "fixed_items": self.state.fixed_items
        }

        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)

    def save_current_results(self, filename: str = None) -> str:
        """Mevcut sonuçları manuel olarak kaydet"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"results_{timestamp}_{self.state.processed_items}items.json"

        output_file = self.output_dir / filename

        output_data = {
            "timestamp": datetime.now().isoformat(),
            "processed_items": self.state.processed_items,
            "total_items": self.state.total_items,
            "status": self.state.status,
            "errors_count": len(self.state.errors),
            "fixed_items": self.state.fixed_items
        }

        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)

        return str(output_file)

    def get_output_dir(self) -> Path:
        """Output klasörünü döndür"""
        return self.output_dir

    def can_resume(self) -> bool:
        """Devam edilebilir mi?"""
        return (self.state.status in ["paused", "error"] and
                self.state.current_item_index < self.state.total_items)

    def get_resume_index(self) -> int:
        """Devam edilecek indeks"""
        return self.state.current_item_index


class LocalBatchProcessor:
    """Yerel Qwen3-VL modeli için batch işlemci"""

    def __init__(
        self,
        dataset_handler: DatasetHandler,
        progress_tracker: LocalProgressTracker,
        server_url: str = "http://localhost:8080",
        max_tokens: int = 8000,
        temperature: float = 0.7,
        timeout: int = 300,  # 5 dakika timeout
        max_retries: int = 3
    ):
        self.dataset_handler = dataset_handler
        self.progress_tracker = progress_tracker
        self.server_url = server_url.rstrip('/')
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max_retries
        self._stop_requested = False

    def check_server_health(self) -> Tuple[bool, str]:
        """Server bağlantısını kontrol et"""
        try:
            # Önce /health endpoint'ini dene
            response = requests.get(
                f"{self.server_url}/health",
                timeout=10
            )
            if response.status_code == 200:
                data = response.json() if response.text else {}
                status = data.get('status', 'unknown')
                if status == 'ok':
                    return True, "Server bağlı ve model hazır"
                elif status == 'loading model':
                    return False, "Server bağlı ama model hala yükleniyor... Lütfen bekleyin."
                else:
                    return True, f"Server bağlı (durum: {status})"

            if response.status_code == 503:
                return False, "Model yükleniyor... Lütfen birkaç dakika bekleyin."

            # /v1/models endpoint'ini dene
            response = requests.get(
                f"{self.server_url}/v1/models",
                timeout=10
            )
            if response.status_code == 200:
                return True, "Server bağlı ve hazır"

            return False, f"Server yanıt verdi ama durum kodu: {response.status_code}"

        except requests.exceptions.ConnectionError:
            return False, "Server'a bağlanılamadı. run_server.sh çalıştırıldığından emin olun."
        except requests.exceptions.Timeout:
            return False, "Server yanıt vermedi (timeout)"
        except Exception as e:
            return False, f"Bağlantı hatası: {str(e)}"

    def wait_for_model_ready(self, max_wait: int = 300, check_interval: int = 5) -> Tuple[bool, str]:
        """Model hazır olana kadar bekle"""
        import time
        waited = 0
        while waited < max_wait:
            is_ready, msg = self.check_server_health()
            if is_ready:
                return True, msg
            if "yükleniyor" in msg.lower() or "loading" in msg.lower():
                time.sleep(check_interval)
                waited += check_interval
            else:
                return False, msg
        return False, f"Model {max_wait} saniye içinde hazır olmadı"

    def _build_messages(self, image_base64: Optional[str], problematic_regions: List[Dict]) -> List[Dict]:
        """API için messages listesi oluştur"""
        user_content = []

        # Görsel varsa ekle
        if image_base64:
            user_content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{image_base64}",
                    "detail": "high"
                }
            })

        # Metin promptu ekle
        user_content.append({
            "type": "text",
            "text": build_user_prompt_for_regions(problematic_regions)
        })

        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content}
        ]

    def _call_api(self, messages: List[Dict]) -> Tuple[Optional[str], Optional[str]]:
        """API'ye istek gönder"""
        try:
            response = requests.post(
                f"{self.server_url}/v1/chat/completions",
                json={
                    "model": "qwen3-vl",  # llama.cpp için model ismi önemli değil
                    "messages": messages,
                    "max_tokens": self.max_tokens,
                    "temperature": self.temperature
                },
                timeout=self.timeout
            )

            if response.status_code == 503:
                # Model yükleniyor - özel hata
                return None, "MODEL_LOADING"

            if response.status_code != 200:
                return None, f"API hatası: {response.status_code} - {response.text[:200]}"

            result = response.json()
            choices = result.get('choices', [])

            if not choices:
                return None, "API yanıtında choices bulunamadı"

            content = choices[0].get('message', {}).get('content', '')

            if not content:
                return None, "API yanıtında içerik bulunamadı"

            return content, None

        except requests.exceptions.Timeout:
            return None, f"API timeout ({self.timeout}s)"
        except requests.exceptions.ConnectionError:
            return None, "Server bağlantısı kesildi"
        except json.JSONDecodeError:
            return None, "API yanıtı JSON olarak parse edilemedi"
        except Exception as e:
            return None, f"API hatası: {str(e)}"

    def process_item(self, item: Dict, item_id: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Tek bir item'ı işle

        Returns:
            (fixed_response, error_message) tuple
        """
        gpt_response = self.dataset_handler.get_gpt_response(item)

        if not gpt_response:
            return None, "GPT yanıtı bulunamadı"

        # Problematik region'ları bul
        problematic_regions = get_problematic_underlines(gpt_response)

        if not problematic_regions:
            # Düzeltme gerekmiyor
            return gpt_response, None

        # Görseli base64'e encode et
        image_base64 = None
        image_path = self.dataset_handler.get_image_path(item)
        if image_path:
            image_base64 = self.dataset_handler.encode_image_base64(image_path)

        # API mesajlarını oluştur
        messages = self._build_messages(image_base64, problematic_regions)

        # API'ye istek gönder (retry ile)
        api_response = None
        last_error = None

        for attempt in range(self.max_retries):
            api_response, error = self._call_api(messages)

            if api_response:
                break

            last_error = error

            # Model yükleniyorsa daha uzun bekle
            if error == "MODEL_LOADING":
                wait_time = 30  # 30 saniye bekle
                time.sleep(wait_time)
                last_error = "Model yükleniyor, bekleniyor..."
            elif attempt < self.max_retries - 1:
                time.sleep(2 ** attempt)  # Exponential backoff

        if not api_response:
            return None, last_error or "Bilinmeyen hata"

        # Düzeltmeleri parse et ve uygula
        fixes = parse_fixed_response(api_response, problematic_regions)
        fixed_response = apply_fixes_to_response(gpt_response, fixes, problematic_regions)

        return fixed_response, None

    def request_stop(self):
        """Durma isteği gönder"""
        self._stop_requested = True

    def process_all_items(
        self,
        on_progress: Optional[Callable[[str, int, int, str], None]] = None,
        resume: bool = False
    ) -> Tuple[bool, str]:
        """
        Tüm item'ları işle

        Args:
            on_progress: İlerleme callback'i (status, processed, total, current_item_id)
            resume: True ise kaldığı yerden devam et

        Returns:
            (success, message) tuple
        """
        self._stop_requested = False

        # Server kontrolü - model hazır olana kadar bekle
        if on_progress:
            on_progress("Server kontrol ediliyor...", 0, 0, "")

        is_healthy, health_msg = self.check_server_health()
        if not is_healthy:
            if "yükleniyor" in health_msg.lower():
                if on_progress:
                    on_progress("Model yükleniyor, bekleniyor...", 0, 0, "")
                is_healthy, health_msg = self.wait_for_model_ready(max_wait=600)  # 10 dakika bekle
                if not is_healthy:
                    return False, health_msg
            else:
                return False, health_msg

        items = self.dataset_handler.items

        if not items:
            return False, "İşlenecek item yok"

        # Düzeltme gerektiren item'ları filtrele
        items_to_process = []
        for idx, item in enumerate(items):
            gpt_response = self.dataset_handler.get_gpt_response(item)
            if gpt_response and needs_fixing(gpt_response):
                item_id = self.dataset_handler.get_item_id(item, idx)
                items_to_process.append((idx, item_id, item))

        if not items_to_process:
            return True, "Düzeltme gerektiren item bulunamadı. Tüm item'lar zaten doğru formatta."

        total = len(items_to_process)

        # Resume kontrolü
        start_index = 0
        if resume and self.progress_tracker.can_resume():
            start_index = self.progress_tracker.get_resume_index()
            if on_progress:
                on_progress(f"Kaldığı yerden devam ediliyor (item {start_index + 1})...",
                           len(self.progress_tracker.get_fixed_items()), total, "")
        else:
            # Yeni işlem başlat
            item_ids = [item_id for _, item_id, _ in items_to_process]
            self.progress_tracker.start_processing(total, item_ids)

        if on_progress:
            on_progress(f"İşlem başlıyor ({total} item)...", 0, total, "")

        # Her item'ı işle
        for i in range(start_index, len(items_to_process)):
            if self._stop_requested:
                self.progress_tracker.set_paused()
                return False, "İşlem kullanıcı tarafından durduruldu"

            idx, item_id, item = items_to_process[i]

            # Progress güncelle
            self.progress_tracker.update_current_item(i, item_id)

            if on_progress:
                on_progress(f"İşleniyor: {item_id}", i, total, item_id)

            # Item'ı işle
            fixed_response, error = self.process_item(item, item_id)

            if error:
                self.progress_tracker.add_error(item_id, error)
                if on_progress:
                    on_progress(f"Hata: {item_id} - {error}", i, total, item_id)
            else:
                self.progress_tracker.add_fixed_item(item_id, fixed_response)
                if on_progress:
                    processed = len(self.progress_tracker.get_fixed_items())
                    on_progress(f"Tamamlandı: {item_id}", processed, total, item_id)

        # Tamamlandı
        self.progress_tracker.set_completed()

        fixed_count = len(self.progress_tracker.get_fixed_items())
        error_count = len(self.progress_tracker.get_state().errors)

        return True, f"Tamamlandı: {fixed_count}/{total} item düzeltildi, {error_count} hata"

    def get_fixed_dataset(self) -> List[Dict]:
        """Düzeltilmiş dataset'i oluştur"""
        fixed_items = self.progress_tracker.get_fixed_items()
        result = []

        for idx, item in enumerate(self.dataset_handler.items):
            item_id = self.dataset_handler.get_item_id(item, idx)

            if item_id in fixed_items:
                # Düzeltilmiş yanıtı uygula
                updated_item = self.dataset_handler.update_gpt_response(item, fixed_items[item_id])
                result.append(updated_item)
            else:
                # Orijinal item'ı koru
                result.append(item)

        return result
