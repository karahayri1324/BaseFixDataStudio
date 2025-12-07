"""
Progress Tracker Module
İşlem durumunu takip eder ve kaydeder
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict, field


@dataclass
class BatchInfo:
    """Batch bilgisi"""
    batch_id: str
    chunk_index: int
    item_count: int
    status: str  # pending, validating, in_progress, finalizing, completed, failed, expired, cancelling, cancelled
    created_at: str
    completed_at: Optional[str] = None
    error: Optional[str] = None
    output_file_id: Optional[str] = None


@dataclass
class ProgressState:
    """İlerleme durumu"""
    total_items: int = 0
    processed_items: int = 0
    total_batches: int = 0
    completed_batches: int = 0
    failed_batches: int = 0
    current_status: str = "idle"  # idle, preparing, submitting, processing, completed, error
    started_at: Optional[str] = None
    last_updated: Optional[str] = None
    error_message: Optional[str] = None
    batches: List[Dict] = field(default_factory=list)
    fixed_items: Dict[str, Any] = field(default_factory=dict)  # item_id -> fixed_response


class ProgressTracker:
    """İlerleme takip sınıfı"""

    def __init__(self, state_dir: str = "state"):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(exist_ok=True)
        self.progress_file = self.state_dir / "progress.json"
        self.state = ProgressState()
        self._load_state()

    def _load_state(self):
        """Mevcut durumu dosyadan yükle"""
        if self.progress_file.exists():
            try:
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.state = ProgressState(
                        total_items=data.get('total_items', 0),
                        processed_items=data.get('processed_items', 0),
                        total_batches=data.get('total_batches', 0),
                        completed_batches=data.get('completed_batches', 0),
                        failed_batches=data.get('failed_batches', 0),
                        current_status=data.get('current_status', 'idle'),
                        started_at=data.get('started_at'),
                        last_updated=data.get('last_updated'),
                        error_message=data.get('error_message'),
                        batches=data.get('batches', []),
                        fixed_items=data.get('fixed_items', {})
                    )
            except Exception:
                self.state = ProgressState()

    def _save_state(self):
        """Durumu dosyaya kaydet"""
        self.state.last_updated = datetime.now().isoformat()
        with open(self.progress_file, 'w', encoding='utf-8') as f:
            json.dump(asdict(self.state), f, ensure_ascii=False, indent=2)

    def reset(self):
        """Durumu sıfırla"""
        self.state = ProgressState()
        self._save_state()

    def start_processing(self, total_items: int, total_batches: int):
        """İşlemi başlat"""
        self.state.total_items = total_items
        self.state.total_batches = total_batches
        self.state.processed_items = 0
        self.state.completed_batches = 0
        self.state.failed_batches = 0
        self.state.current_status = "preparing"
        self.state.started_at = datetime.now().isoformat()
        self.state.error_message = None
        self.state.batches = []
        self.state.fixed_items = {}
        self._save_state()

    def add_batch(self, batch_info: BatchInfo):
        """Batch ekle"""
        self.state.batches.append(asdict(batch_info))
        self.state.current_status = "submitting"
        self._save_state()

    def update_batch_status(self, batch_id: str, status: str,
                           output_file_id: Optional[str] = None,
                           error: Optional[str] = None):
        """Batch durumunu güncelle"""
        for batch in self.state.batches:
            if batch['batch_id'] == batch_id:
                batch['status'] = status
                if output_file_id:
                    batch['output_file_id'] = output_file_id
                if error:
                    batch['error'] = error
                if status == 'completed':
                    batch['completed_at'] = datetime.now().isoformat()
                    self.state.completed_batches += 1
                elif status in ['failed', 'expired', 'cancelled']:
                    self.state.failed_batches += 1
                break

        # Genel durumu güncelle
        if self.state.completed_batches + self.state.failed_batches == self.state.total_batches:
            if self.state.failed_batches > 0:
                self.state.current_status = "error"
            else:
                self.state.current_status = "completed"
        else:
            self.state.current_status = "processing"

        self._save_state()

    def add_fixed_item(self, item_id: str, fixed_response: str):
        """Düzeltilmiş item ekle"""
        self.state.fixed_items[item_id] = fixed_response
        self.state.processed_items = len(self.state.fixed_items)
        self._save_state()

    def add_fixed_items_bulk(self, items: Dict[str, str]):
        """Toplu düzeltilmiş item ekle"""
        self.state.fixed_items.update(items)
        self.state.processed_items = len(self.state.fixed_items)
        self._save_state()

    def set_error(self, error_message: str):
        """Hata durumunu ayarla"""
        self.state.current_status = "error"
        self.state.error_message = error_message
        self._save_state()

    def get_progress_percentage(self) -> float:
        """İlerleme yüzdesini hesapla"""
        if self.state.total_items == 0:
            return 0.0
        return (self.state.processed_items / self.state.total_items) * 100

    def get_batch_progress(self) -> Dict:
        """Batch ilerleme bilgisi"""
        pending = sum(1 for b in self.state.batches if b['status'] in ['pending', 'validating'])
        in_progress = sum(1 for b in self.state.batches if b['status'] in ['in_progress', 'finalizing'])
        completed = self.state.completed_batches
        failed = self.state.failed_batches

        return {
            'pending': pending,
            'in_progress': in_progress,
            'completed': completed,
            'failed': failed,
            'total': self.state.total_batches
        }

    def get_pending_batch_ids(self) -> List[str]:
        """Bekleyen batch ID'lerini döndür"""
        return [
            b['batch_id'] for b in self.state.batches
            if b['status'] not in ['completed', 'failed', 'expired', 'cancelled']
        ]

    def is_complete(self) -> bool:
        """İşlem tamamlandı mı?"""
        return self.state.current_status == "completed"

    def has_error(self) -> bool:
        """Hata var mı?"""
        return self.state.current_status == "error"

    def get_state(self) -> ProgressState:
        """Mevcut durumu döndür"""
        return self.state

    def get_fixed_items(self) -> Dict[str, str]:
        """Düzeltilmiş item'ları döndür"""
        return self.state.fixed_items
