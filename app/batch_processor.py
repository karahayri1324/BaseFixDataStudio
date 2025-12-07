"""
Batch Processor Module
Batch API ile işlemleri yönetir
"""

import json
import time
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Callable
from datetime import datetime

from dataset_handler import DatasetHandler
from prompt_builder import (
    build_batch_request,
    get_problematic_underlines,
    needs_fixing,
    parse_fixed_response,
    apply_fixes_to_response
)
from progress_tracker import ProgressTracker, BatchInfo


class BatchProcessor:
    """Batch API işlemcisi"""

    def __init__(
        self,
        dataset_handler: DatasetHandler,
        progress_tracker: ProgressTracker,
        model: str = "gpt-5-nano",
        chunk_size: int = 600
    ):
        self.dataset_handler = dataset_handler
        self.progress_tracker = progress_tracker
        self.model = model
        self.chunk_size = chunk_size
        self.temp_dir = Path("temp_batches")
        self.temp_dir.mkdir(exist_ok=True)
        self._pending_fixes: Dict[str, Dict] = {}  # item_id -> {original_response, problematic_regions}

    def prepare_batch_file(self, chunk: List[Dict], chunk_index: int) -> Tuple[Optional[str], Optional[str], int]:
        """
        Chunk için JSONL batch dosyası oluştur ve yükle
        Sadece düzeltme gerektiren item'ları ekle

        Args:
            chunk: İşlenecek item'lar
            chunk_index: Chunk indeksi

        Returns:
            (file_id, error_message, actual_count) tuple
        """
        jsonl_path = self.temp_dir / f"batch_{chunk_index}.jsonl"
        actual_count = 0

        try:
            # JSONL dosyası oluştur - sadece düzeltme gerektiren item'lar
            with open(jsonl_path, 'w', encoding='utf-8') as f:
                for idx, item in enumerate(chunk):
                    item_id = self.dataset_handler.get_item_id(item, chunk_index * self.chunk_size + idx)
                    gpt_response = self.dataset_handler.get_gpt_response(item)

                    if not gpt_response:
                        continue

                    # Sadece hatalı Underline region'ları bul
                    problematic_regions = get_problematic_underlines(gpt_response)

                    if not problematic_regions:
                        # Düzeltme gerekmiyor, atla
                        continue

                    # Görseli base64'e encode et
                    image_base64 = None
                    image_path = self.dataset_handler.get_image_path(item)
                    if image_path:
                        image_base64 = self.dataset_handler.encode_image_base64(image_path)

                    # Batch request oluştur (sadece hatalı region'lar için)
                    request = build_batch_request(
                        custom_id=item_id,
                        image_base64=image_base64,
                        problematic_regions=problematic_regions,
                        model=self.model
                    )

                    if request:  # None dönmezse ekle
                        f.write(json.dumps(request, ensure_ascii=False) + '\n')
                        # Item bilgisini kaydet (sonra düzeltmeleri uygulamak için)
                        self._pending_fixes[item_id] = {
                            'original_response': gpt_response,
                            'problematic_regions': problematic_regions
                        }
                        actual_count += 1

            if actual_count == 0:
                return None, None, 0  # Düzeltme gerektiren item yok

            # Dosya ID'si olarak dosya yolunu döndür (harici işlem için)
            return str(jsonl_path), None, actual_count

        except Exception as e:
            return None, str(e), 0

    def submit_batch(self, file_id: str, chunk_index: int, item_count: int) -> Tuple[Optional[str], Optional[str]]:
        """
        Batch job'ı submit et (harici işlem için hazırlık)

        Args:
            file_id: JSONL dosya yolu
            chunk_index: Chunk indeksi
            item_count: Item sayısı

        Returns:
            (batch_id, error_message) tuple
        """
        try:
            # Batch ID olarak dosya yolunu kullan
            batch_id = f"batch_{chunk_index}_{item_count}"

            # Progress tracker'a ekle
            batch_info = BatchInfo(
                batch_id=batch_id,
                chunk_index=chunk_index,
                item_count=item_count,
                status="pending",
                created_at=datetime.now().isoformat()
            )
            self.progress_tracker.add_batch(batch_info)

            return batch_id, None

        except Exception as e:
            return None, str(e)

    def check_batch_status(self, batch_id: str) -> Dict:
        """Batch durumunu kontrol et (harici işlem için placeholder)"""
        # Harici batch işlemi için durum kontrolü
        return {
            'id': batch_id,
            'status': 'pending',
            'output_file_id': None,
            'error_file_id': None,
            'request_counts': {
                'total': 0,
                'completed': 0,
                'failed': 0
            }
        }

    def download_batch_results(self, output_file_id: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
        """
        Batch sonuçlarını indir ve düzeltmeleri uygula (harici dosyadan)

        Args:
            output_file_id: Çıktı dosyası yolu

        Returns:
            (results_dict, error_message) tuple
            results_dict: {custom_id: fixed_full_response}
        """
        try:
            # Dosyadan oku
            with open(output_file_id, 'r', encoding='utf-8') as f:
                content = f.read()

            results = {}
            for line in content.strip().split('\n'):
                if not line:
                    continue
                result = json.loads(line)
                custom_id = result.get('custom_id')
                response = result.get('response', {})

                if response.get('status_code') == 200:
                    body = response.get('body', {})
                    choices = body.get('choices', [])
                    if choices:
                        message = choices[0].get('message', {})
                        api_response = message.get('content', '')

                        # Düzeltmeleri orijinal yanıta uygula
                        if custom_id in self._pending_fixes:
                            pending = self._pending_fixes[custom_id]
                            original_response = pending['original_response']
                            problematic_regions = pending['problematic_regions']

                            # API yanıtından düzeltilmiş blokları parse et
                            fixes = parse_fixed_response(api_response, problematic_regions)

                            # Düzeltmeleri uygula (regions bilgisini de geç)
                            fixed_response = apply_fixes_to_response(original_response, fixes, problematic_regions)
                            results[custom_id] = fixed_response
                        else:
                            results[custom_id] = api_response

            return results, None

        except Exception as e:
            return None, str(e)

    def process_all_batches(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        poll_interval: int = 30
    ) -> Tuple[bool, str]:
        """
        Tüm batch'leri işle

        Args:
            on_progress: İlerleme callback'i (status, completed, total)
            poll_interval: Durum kontrol aralığı (saniye)

        Returns:
            (success, message) tuple
        """
        items = self.dataset_handler.items
        chunks = self.dataset_handler.chunk_items(self.chunk_size)

        if not chunks:
            return False, "İşlenecek item yok"

        # Önce düzeltme gerektiren item sayısını hesapla
        total_needing_fix = 0
        for item in items:
            gpt_response = self.dataset_handler.get_gpt_response(item)
            if gpt_response and needs_fixing(gpt_response):
                total_needing_fix += 1

        if total_needing_fix == 0:
            return True, "Düzeltme gerektiren item bulunamadı. Tüm item'lar zaten doğru formatta."

        if on_progress:
            on_progress(f"Düzeltme gerektiren {total_needing_fix} item bulundu...", 0, len(chunks))

        # İşlemi başlat
        self.progress_tracker.start_processing(
            total_items=total_needing_fix,
            total_batches=len(chunks)
        )

        if on_progress:
            on_progress("Batch dosyaları hazırlanıyor...", 0, len(chunks))

        # Her chunk için batch oluştur ve submit et
        submitted_batches = 0
        for idx, chunk in enumerate(chunks):
            # Batch dosyası oluştur (sadece düzeltme gerektiren item'lar)
            file_id, error, actual_count = self.prepare_batch_file(chunk, idx)

            if error:
                self.progress_tracker.set_error(f"Batch dosyası oluşturma hatası (chunk {idx}): {error}")
                return False, f"Batch dosyası oluşturma hatası: {error}"

            if file_id is None or actual_count == 0:
                # Bu chunk'ta düzeltme gerektiren item yok, atla
                if on_progress:
                    on_progress(f"Chunk {idx + 1}/{len(chunks)} - düzeltme gerektiren item yok", idx + 1, len(chunks))
                continue

            # Batch submit et
            batch_id, error = self.submit_batch(file_id, idx, actual_count)
            if error:
                self.progress_tracker.set_error(f"Batch submit hatası (chunk {idx}): {error}")
                return False, f"Batch submit hatası: {error}"

            submitted_batches += 1
            if on_progress:
                on_progress(f"Batch {submitted_batches} submit edildi ({actual_count} item)", idx + 1, len(chunks))

        if submitted_batches == 0:
            return True, "Düzeltme gerektiren item bulunamadı."

        # Tüm batch'lerin tamamlanmasını bekle
        if on_progress:
            on_progress("Batch'ler işleniyor...", 0, len(chunks))

        while True:
            pending_batches = self.progress_tracker.get_pending_batch_ids()

            if not pending_batches:
                break

            for batch_id in pending_batches:
                status_info = self.check_batch_status(batch_id)

                if 'error' in status_info:
                    continue

                status = status_info['status']
                output_file_id = status_info.get('output_file_id')

                # Durumu güncelle
                self.progress_tracker.update_batch_status(
                    batch_id=batch_id,
                    status=status,
                    output_file_id=output_file_id
                )

                # Tamamlandıysa sonuçları indir
                if status == 'completed' and output_file_id:
                    results, error = self.download_batch_results(output_file_id)
                    if results:
                        self.progress_tracker.add_fixed_items_bulk(results)
                    elif error:
                        self.progress_tracker.set_error(f"Sonuç indirme hatası: {error}")
                        return False, f"Sonuç indirme hatası: {error}"

                # Hata durumu
                elif status in ['failed', 'expired', 'cancelled']:
                    error_msg = f"Batch {batch_id} başarısız: {status}"
                    self.progress_tracker.set_error(error_msg)
                    return False, error_msg

            # İlerleme bildirimi
            if on_progress:
                progress = self.progress_tracker.get_batch_progress()
                on_progress(
                    f"İşleniyor: {progress['completed']}/{progress['total']} batch tamamlandı",
                    progress['completed'],
                    progress['total']
                )

            # Eğer hala bekleyen batch varsa bekle
            if self.progress_tracker.get_pending_batch_ids():
                time.sleep(poll_interval)

        # Tamamlandı
        if self.progress_tracker.has_error():
            return False, self.progress_tracker.get_state().error_message

        return True, f"Tamamlandı: {self.progress_tracker.get_state().processed_items} item işlendi"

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

    def cleanup_temp_files(self):
        """Geçici dosyaları temizle"""
        for f in self.temp_dir.glob("*.jsonl"):
            try:
                f.unlink()
            except Exception:
                pass

    def parse_external_batch_output(self, jsonl_content: str) -> Tuple[Dict[str, str], Optional[str]]:
        """
        Dışarıdan yüklenen JSONL batch output dosyasını parse et

        Args:
            jsonl_content: JSONL dosyasının içeriği (string)

        Returns:
            (results_dict, error_message) tuple
            results_dict: {custom_id: api_response_content}
        """
        results = {}
        errors = []

        # Satır satır parse et
        lines = jsonl_content.strip().split('\n')

        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            if not line:
                continue

            try:
                result = json.loads(line)
                custom_id = result.get('custom_id')
                response = result.get('response', {})

                if response.get('status_code') == 200:
                    body = response.get('body', {})
                    choices = body.get('choices', [])
                    if choices:
                        message = choices[0].get('message', {})
                        content = message.get('content', '')
                        if custom_id and content:
                            results[custom_id] = content
                elif custom_id:
                    # Hatalı response'ları logla
                    errors.append(f"Satır {line_num}: {custom_id} - status_code: {response.get('status_code')}")

            except json.JSONDecodeError as e:
                errors.append(f"Satır {line_num}: JSON parse hatası - {str(e)}")
                continue

        if not results and errors:
            return {}, f"Hiç sonuç bulunamadı. Hatalar: {'; '.join(errors[:3])}"

        return results, None

    def apply_fixes_from_external_batch(self, batch_results: Dict[str, str]) -> Tuple[List[Dict], int, int]:
        """
        Dışarıdan yüklenen batch sonuçlarını dataset'e uygula

        Args:
            batch_results: {custom_id: api_response} dict

        Returns:
            (fixed_dataset, fixed_count, total_count) tuple
        """
        fixed_dataset = []
        fixed_count = 0

        for idx, item in enumerate(self.dataset_handler.items):
            item_id = self.dataset_handler.get_item_id(item, idx)
            gpt_response = self.dataset_handler.get_gpt_response(item)

            if item_id in batch_results and gpt_response:
                # Bu item için fix var
                api_response = batch_results[item_id]
                problematic_regions = get_problematic_underlines(gpt_response)

                if problematic_regions:
                    # Düzeltmeleri parse et ve uygula (regions bilgisini de geç)
                    fixes = parse_fixed_response(api_response, problematic_regions)
                    fixed_response = apply_fixes_to_response(gpt_response, fixes, problematic_regions)
                    updated_item = self.dataset_handler.update_gpt_response(item, fixed_response)
                    fixed_dataset.append(updated_item)
                    fixed_count += 1
                else:
                    fixed_dataset.append(item)
            else:
                # Fix yok, orijinal item'ı koru
                fixed_dataset.append(item)

        return fixed_dataset, fixed_count, len(self.dataset_handler.items)
