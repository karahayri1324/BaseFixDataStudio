"""
Dataset Handler Module
Dataset okuma, yazma ve chunk işlemleri
"""

import json
import base64
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple


def auto_fix_response(text: str) -> str:
    """
    GPT yanıtındaki format hatalarını otomatik düzelt:
    - Unicode tırnakları ASCII'ye çevir
    - Kapanış tag'ı yerine yazılmış açılış tag'larını düzelt
    """
    if not text:
        return text

    # Unicode tırnakları ASCII'ye normalize et
    result = text
    result = result.replace('\u201c', '"')  # Left double quote " → "
    result = result.replace('\u201d', '"')  # Right double quote " → "
    result = result.replace('\u2018', "'")  # Left single quote ' → '
    result = result.replace('\u2019', "'")  # Right single quote ' → '

    # Escaped tırnakları normalize et: \" → "
    result = result.replace('\\"', '"')

    # ========== KAPANIŞ TAG TYPO DÜZELTMELERİ ==========
    # Pattern: <tag>içerik<tag> → <tag>içerik</tag>
    # Yani açılış tag'ı ile aynı tag tekrar gelirse, ikincisi kapanış olmalı

    # <action>...<action> → <action>...</action>
    result = re.sub(r'<action>([^<]+)<action>', r'<action>\1</action>', result)

    # <WhereInRegion>...<WhereInRegion> → <WhereInRegion>...</WhereInRegion>
    result = re.sub(r'<WhereInRegion>([^<]+)<WhereInRegion>', r'<WhereInRegion>\1</WhereInRegion>', result)

    # <step>...<step> → <step>...</step>
    result = re.sub(r'<step>([^<]+)<step>', r'<step>\1</step>', result)

    # <DetailLevel>...<DetailLevel> → <DetailLevel>...</DetailLevel>
    result = re.sub(r'<DetailLevel>([^<]+)<DetailLevel>', r'<DetailLevel>\1</DetailLevel>', result)

    # <region>...<region> → <region>...</region> (içerikte < olmayan durumlar)
    # Dikkat: Bu pattern sadece kısa içerikler için, uzun region'lar için aşağıdaki pattern
    result = re.sub(r'<region>([^<]+)<region>', r'<region>\1</region>', result)

    # ========== REGION KAPANIŞ TYPO'LARI ==========
    # "metin"<region> sonra hemen <WhereInRegion> veya <action> geliyorsa
    # Bu aslında </region> olmalı
    result = re.sub(r'"<region>\s*<(WhereInRegion|action)', r'"</region>\n<\1', result)

    # Tırnaksız metin<region> sonra <WhereInRegion|action>
    result = re.sub(r'([^<>"])<region>\s*<(WhereInRegion|action)', r'\1</region>\n<\2', result)

    # "metin"<region>\n (satır sonu) sonra başka tag
    result = re.sub(r'"<region>\s*\n', r'"</region>\n', result)

    return result


class DatasetHandler:
    """Dataset.json dosyasını yöneten sınıf"""

    def __init__(self):
        self.items: List[Dict] = []
        self.dataset_dir: Optional[Path] = None  # dataset.json'ın bulunduğu klasör

    def load_dataset_from_path(self, file_path: str) -> Tuple[bool, str]:
        """
        Dataset JSON dosyasını yoldan yükle

        Args:
            file_path: JSON dosyasının yolu

        Returns:
            (success, message) tuple
        """
        try:
            path = Path(file_path)
            if not path.exists():
                return False, f"Dosya bulunamadı: {file_path}"

            # Dataset klasörünü kaydet (images/ aynı klasörde)
            self.dataset_dir = path.parent

            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            return self._parse_data(data)

        except json.JSONDecodeError as e:
            return False, f"JSON parse hatası: {e}"
        except Exception as e:
            return False, f"Yükleme hatası: {e}"

    def load_dataset(self, file_content: bytes, dataset_dir: Optional[str] = None) -> Tuple[bool, str]:
        """
        Dataset JSON içeriğini yükle

        Args:
            file_content: JSON dosyasının byte içeriği
            dataset_dir: Dataset klasörü (opsiyonel)

        Returns:
            (success, message) tuple
        """
        try:
            if dataset_dir:
                self.dataset_dir = Path(dataset_dir)

            data = json.loads(file_content.decode('utf-8'))
            return self._parse_data(data)

        except json.JSONDecodeError as e:
            return False, f"JSON parse hatası: {e}"
        except Exception as e:
            return False, f"Yükleme hatası: {e}"

    def _parse_data(self, data: Any) -> Tuple[bool, str]:
        """JSON verisini parse et ve otomatik düzeltmeleri uygula"""
        if isinstance(data, list):
            self.items = data
        elif isinstance(data, dict):
            if 'items' in data:
                self.items = data['items']
            elif 'data' in data:
                self.items = data['data']
            else:
                self.items = list(data.values())
        else:
            return False, "Desteklenmeyen dataset formatı"

        # Otomatik düzeltmeleri uygula
        fixed_count = self._apply_auto_fixes()

        if fixed_count > 0:
            return True, f"{len(self.items)} item yüklendi, {fixed_count} item otomatik düzeltildi"
        return True, f"{len(self.items)} item yüklendi"

    def _apply_auto_fixes(self) -> int:
        """
        Tüm item'lara otomatik format düzeltmelerini uygula.
        Returns: Düzeltilen item sayısı
        """
        fixed_count = 0

        for item in self.items:
            original_response = self.get_gpt_response(item)
            if not original_response:
                continue

            fixed_response = auto_fix_response(original_response)

            # Değişiklik olduysa güncelle
            if fixed_response != original_response:
                self._update_gpt_response_inplace(item, fixed_response)
                fixed_count += 1

        return fixed_count

    def _update_gpt_response_inplace(self, item: Dict, new_response: str):
        """Item'daki GPT yanıtını yerinde güncelle (kopyalamadan)"""
        # conversations formatı
        if 'conversations' in item:
            for conv in item['conversations']:
                if conv.get('from') == 'gpt' or conv.get('role') == 'assistant':
                    if 'value' in conv:
                        conv['value'] = new_response
                    elif 'content' in conv:
                        conv['content'] = new_response
                    break

        # messages formatı
        elif 'messages' in item:
            for msg in item['messages']:
                if msg.get('role') == 'assistant':
                    msg['content'] = new_response
                    break

        # Direkt alan
        else:
            for key in ['gpt_response', 'response', 'output', 'answer', 'content']:
                if key in item:
                    item[key] = new_response
                    break

    def set_dataset_directory(self, path: str) -> Tuple[bool, str]:
        """Dataset klasörünü ayarla (images/ bu klasörün içinde olmalı)"""
        dataset_path = Path(path)
        if not dataset_path.exists():
            return False, f"Klasör bulunamadı: {path}"
        if not dataset_path.is_dir():
            return False, f"Bu bir klasör değil: {path}"
        self.dataset_dir = dataset_path
        return True, f"Dataset klasörü: {path}"

    def get_image_path(self, item: Dict) -> Optional[Path]:
        """Item için görsel yolunu bul (dataset.json ile aynı klasörde)"""
        if not self.dataset_dir:
            return None

        # Olası alan isimleri
        image_field = item.get('image', item.get('image_name', item.get('filename', '')))
        if not image_field:
            return None

        # dataset_dir + image_field (örn: "images/001.jpg")
        image_path = self.dataset_dir / image_field

        if image_path.exists():
            return image_path

        # Alternatif: sadece dosya adı ile dene (images/ prefix'i olmadan)
        image_name = image_field.replace('images/', '').replace('\\', '/')
        alt_path = self.dataset_dir / "images" / image_name
        if alt_path.exists():
            return alt_path

        return None

    def encode_image_base64(self, image_path: Path) -> Optional[str]:
        """Görseli base64'e encode et"""
        try:
            with open(image_path, 'rb') as f:
                return base64.standard_b64encode(f.read()).decode('utf-8')
        except Exception:
            return None

    def get_gpt_response(self, item: Dict) -> Optional[str]:
        """Item'dan GPT yanıtını çıkar"""
        # conversations formatı
        if 'conversations' in item:
            for conv in item['conversations']:
                if conv.get('from') == 'gpt' or conv.get('role') == 'assistant':
                    return conv.get('value', conv.get('content', ''))

        # messages formatı
        if 'messages' in item:
            for msg in item['messages']:
                if msg.get('role') == 'assistant':
                    return msg.get('content', '')

        # Direkt alan isimleri
        for key in ['gpt_response', 'response', 'output', 'answer', 'content']:
            if key in item and item[key]:
                return str(item[key])

        return None

    def update_gpt_response(self, item: Dict, new_response: str) -> Dict:
        """Item'daki GPT yanıtını güncelle"""
        updated_item = item.copy()

        # conversations formatı
        if 'conversations' in updated_item:
            for conv in updated_item['conversations']:
                if conv.get('from') == 'gpt' or conv.get('role') == 'assistant':
                    if 'value' in conv:
                        conv['value'] = new_response
                    elif 'content' in conv:
                        conv['content'] = new_response
                    break

        # messages formatı
        elif 'messages' in updated_item:
            for msg in updated_item['messages']:
                if msg.get('role') == 'assistant':
                    msg['content'] = new_response
                    break

        # Direkt alan
        else:
            for key in ['gpt_response', 'response', 'output', 'answer', 'content']:
                if key in updated_item:
                    updated_item[key] = new_response
                    break

        return updated_item

    def chunk_items(self, chunk_size: int = 600) -> List[List[Dict]]:
        """Item'ları chunk'lara böl"""
        chunks = []
        for i in range(0, len(self.items), chunk_size):
            chunks.append(self.items[i:i + chunk_size])
        return chunks

    def get_item_id(self, item: Dict, index: int) -> str:
        """Item için benzersiz ID oluştur"""
        return item.get('id', str(index))

    def save_fixed_dataset(self, fixed_items: List[Dict], output_path: str) -> Tuple[bool, str]:
        """Düzeltilmiş dataset'i kaydet"""
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(fixed_items, f, ensure_ascii=False, indent=2)
            return True, f"Kaydedildi: {output_path}"
        except Exception as e:
            return False, f"Kaydetme hatası: {e}"

    def get_fixed_dataset_json(self, fixed_items: List[Dict]) -> str:
        """Düzeltilmiş dataset'i JSON string olarak döndür"""
        return json.dumps(fixed_items, ensure_ascii=False, indent=2)
