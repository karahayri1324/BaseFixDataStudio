"""
Prompt Builder Module
GPT için system ve user promptlarını oluşturur
Sadece hatalı Underline region'larını tespit eder ve düzeltme için gönderir
"""

import re
from typing import Dict, Optional, List, Tuple

SYSTEM_PROMPT = """Sen bir dataset düzeltme asistanısın. Görsele bakarak altı çizili metinleri satır satır ayır.

## GÖREV:
Sana bir görsel ve hatalı <region>+<action>Underline</action> blokları verilecek.
Görseldeki altı çizili metne bak ve her SATIR için ayrı bir region oluştur.

## SORUN:
Dataset'te altı çizilecek metin TEK bir <region> içinde yazılmış.
Ama görselde bu metin BİRDEN FAZLA SATIRA yayılıyor.
Her satır ayrı region olmalı.

## ÇÖZÜM:
1. Görsele bak
2. Altı çizili metni bul
3. Hangi satırlara yayıldığını gör
4. HER SATIR için ayrı <region>"..."</region> ve <action>Underline</action> yaz

## ÖRNEK:

**GİRDİ (YANLIŞ - tek region):**
<region>"Doğrusal bir yolda sırasıyla V, 2V süratleriyle karşılıklı hareket eden K, L araçları aynı anda ve aynı büyüklükteki ivmelerle yavaşlayıp O hizasında duruyorlar."</region>
<action>Underline</action>

**ÇIKTI (DOĞRU - her satır ayrı):**
<region>"Doğrusal bir yolda sırasıyla V, 2V süratleriyle karşılıklı ha-"</region>
<action>Underline</action>
<region>"reket eden K, L araçları aynı anda ve aynı büyüklükteki"</region>
<action>Underline</action>
<region>"ivmelerle yavaşlayıp O hizasında duruyorlar."</region>
<action>Underline</action>

## KURALLAR:
1. GÖRSELDEKİ satır kırılmalarını TAKİP ET
2. Tire ile bölünen kelimelerde TİREYİ KORU (örn: "ha-" ve "reket")
3. Her satır için: <region>"metin"</region> sonra <action>Underline</action>
4. Tırnak işaretlerini UNUTMA: <region>"..."</region>
5. SADECE düzeltilmiş blokları döndür, açıklama EKLEME
6. Zaten tek satırda olanları AYNEN yaz (değiştirme)


## ÇIKTI FORMATI:
Her hatalı blok için şu formatta yaz:

### Düzeltilmiş Blok 1:
<region>"satır 1 metni"</region>
<action>Underline</action>
<region>"satır 2 metni"</region>
<action>Underline</action>
...

### Düzeltilmiş Blok 2:
...
"""



def extract_underline_regions(gpt_response: str) -> List[Dict]:
    """
    GPT yanıtından Underline action'lı region'ları bul.

    SADECE çift tırnak ("") içindeki region'ları yakala:
    - <region>"metin"</region>...<action>Underline</action>
    - <region>"metin</region> (tırnak açılmış ama kapanmamış - syntax hatası)

    Args:
        gpt_response: GPT yanıtı

    Returns:
        List of dicts: [{'region_text': '...', 'full_block': '...', 'original_full_block': '...',
                        'start': int, 'end': int, 'original_start': int, 'original_end': int}]
    """
    regions = []
    seen_texts = set()  # Tekrarları önlemek için

    # Orijinal response'u sakla
    original_response = gpt_response

    # Unicode tırnakları ASCII'ye normalize et
    # " = U+201C (açılış), " = U+201D (kapanış), ' = U+2018, ' = U+2019
    normalized = gpt_response
    normalized = normalized.replace('\u201c', '"')  # Left double quote
    normalized = normalized.replace('\u201d', '"')  # Right double quote
    normalized = normalized.replace('\u2018', "'")  # Left single quote
    normalized = normalized.replace('\u2019', "'")  # Right single quote

    # ========== KAPANIŞ TAG TYPO DÜZELTMELERİ ==========
    # <tag>içerik<tag> → <tag>içerik</tag>
    normalized = re.sub(r'<action>([^<]+)<action>', r'<action>\1</action>', normalized)
    normalized = re.sub(r'<WhereInRegion>([^<]+)<WhereInRegion>', r'<WhereInRegion>\1</WhereInRegion>', normalized)
    normalized = re.sub(r'<step>([^<]+)<step>', r'<step>\1</step>', normalized)
    normalized = re.sub(r'<DetailLevel>([^<]+)<DetailLevel>', r'<DetailLevel>\1</DetailLevel>', normalized)
    normalized = re.sub(r'<region>([^<]+)<region>', r'<region>\1</region>', normalized)

    # ========== REGION KAPANIŞ TYPO'LARI ==========
    # "<region> sonra hemen <WhereInRegion> veya <action> geliyorsa, bu aslında </region> olmalı
    # Örn: "metin"<region>\n<WhereInRegion> -> "metin"</region>\n<WhereInRegion>
    normalized = re.sub(r'"<region>\s*<(WhereInRegion|action)', r'"</region>\n<\1', normalized)
    normalized = re.sub(r'([^<>"])<region>\s*<(WhereInRegion|action)', r'\1</region>\n<\2', normalized)
    normalized = re.sub(r'"<region>\s*\n', r'"</region>\n', normalized)

    # Escaped tırnakları normalize et: \" → "
    normalized = normalized.replace('\\"', '"')

    # ========== SADECE TIRNAK İÇİNDEKİ REGION'LAR + <action>Underline</action> ==========
    # NOT: Tırnak dışındaki metinler yoksayılır
    # Örn: <region>"metin" soru metni</region> → sadece "metin" alınır

    # Pattern 1: Tırnak ile düzgün kapatılmış (DOĞRU FORMAT)
    # <region>"metin"</region>...<action>Underline</action>
    # <region>"metin" ekstra metin</region>...<action>Underline</action> → sadece "metin"
    pattern1 = r'<region>\s*"(.+?)"[^<]*</region>\s*(?:<WhereInRegion>[^<]*</WhereInRegion>\s*)?<action>\s*Underline\s*</action>'

    # Pattern 2: Tırnak açılmış ama kapanmamış (SYNTAX HATASI)
    # <region>"metin</region>...<action>Underline</action>
    pattern2 = r'<region>\s*"([^"<]+)</region>\s*(?:<WhereInRegion>[^<]*</WhereInRegion>\s*)?<action>\s*Underline\s*</action>'

    # Pattern 3: Bozuk tag - </region> yerine <region> ile kapanmış (typo) - TIRNAK İÇİNDE
    # <region>"metin"<region>...<action>Underline</action>
    # <region>"metin" ekstra<region>...<action>Underline</action>
    pattern3 = r'<region>\s*"([^"]+)"[^<]*<region>.*?<action>\s*Underline\s*</action>'

    # Pattern 4: </region> olmadan direkt <WhereInRegion> ile devam eden - TIRNAK İÇİNDE
    # <region>"metin"<WhereInRegion>...<action>Underline</action>
    pattern4 = r'<region>\s*"([^"]+)"[^<]*<WhereInRegion>[^<]*<WhereInRegion>\s*<action>\s*Underline\s*</action>'

    # Pattern 5: </region> yerine direkt <WhereInRegion> (tırnaklı)
    # <region>"metin"<WhereInRegion>...<action>Underline</action>
    pattern5 = r'<region>\s*"([^"]+)"[^<]*<WhereInRegion>[^<]*</WhereInRegion>\s*<action>\s*Underline\s*</action>'

    # Sadece tırnaklı pattern'ler + Underline action'ı olanlar
    quoted_patterns = [pattern1, pattern2, pattern3, pattern4, pattern5]

    for pattern in quoted_patterns:
        for match in re.finditer(pattern, normalized, re.IGNORECASE | re.DOTALL):
            full_block = match.group(0)
            region_text = match.group(1).strip().strip('"').strip()

            # Boş veya çok kısa metinleri atla
            if len(region_text) < 2:
                continue

            # Tekrarları atla
            if region_text in seen_texts:
                continue
            seen_texts.add(region_text)

            # "Beyaz" region'larını atla
            if region_text.lower() == 'beyaz':
                continue

            # Orijinal response'ta karşılık gelen bloğu bul
            # Pattern'i Unicode tırnaklarla da eşleşecek şekilde genişlet
            unicode_pattern = pattern.replace('"', '["\u201c\u201d]')
            original_match = None
            for orig_match in re.finditer(unicode_pattern, original_response, re.IGNORECASE | re.DOTALL):
                # Normalize edilmiş region_text ile karşılaştır
                orig_region_text = orig_match.group(1).strip().strip('""\u201c\u201d').strip()
                if orig_region_text == region_text:
                    original_match = orig_match
                    break

            # Eğer Unicode pattern ile bulamadıysak, orijinal pattern'i dene
            if original_match is None:
                for orig_match in re.finditer(pattern, original_response, re.IGNORECASE | re.DOTALL):
                    orig_region_text = orig_match.group(1).strip().strip('"').strip()
                    if orig_region_text == region_text:
                        original_match = orig_match
                        break

            # Orijinal pozisyonları belirle
            if original_match:
                original_start = original_match.start()
                original_end = original_match.end()
                original_full_block = original_match.group(0)
            else:
                # Fallback: normalized pozisyonları kullan
                original_start = match.start()
                original_end = match.end()
                original_full_block = full_block

            regions.append({
                'region_text': region_text,
                'full_block': full_block,
                'original_full_block': original_full_block,
                'start': match.start(),
                'end': match.end(),
                'original_start': original_start,
                'original_end': original_end
            })

    return regions


def get_problematic_underlines(gpt_response: str) -> List[Dict]:
    """
    Düzeltme gerektiren Underline region'larını bul

    Returns:
        Tüm Underline region'ları (uzunluk filtresi yok)
    """
    # Tüm Underline region'larını döndür, filtre yok
    return extract_underline_regions(gpt_response)


def needs_fixing(gpt_response: str) -> bool:
    """Bu GPT yanıtı düzeltme gerektiriyor mu?"""
    return len(get_problematic_underlines(gpt_response)) > 0


def build_user_prompt_for_regions(problematic_regions: List[Dict]) -> str:
    """
    Sadece hatalı region'lar için user prompt oluştur

    Args:
        problematic_regions: Düzeltme gerektiren region listesi

    Returns:
        User prompt string
    """
    regions_text = "\n\n".join([
        f"### Hatalı Blok {i+1}:\n{r['full_block']}"
        for i, r in enumerate(problematic_regions)
    ])

    return f"""Aşağıdaki Underline bloklarını düzelt. Görsele bakarak her satır için ayrı region oluştur.

{regions_text}

## GÖREV:
Her blok için düzeltilmiş versiyonu yaz. Sadece düzeltilmiş blokları döndür.
Format:
### Düzeltilmiş Blok 1:
<region>...</region>
<action>Underline</action>
...

### Düzeltilmiş Blok 2:
..."""


def build_batch_request(
    custom_id: str,
    image_base64: Optional[str],
    problematic_regions: List[Dict],
    model: str = "gpt-5-nano"
) -> Optional[Dict]:
    """
    Batch API için request objesi oluştur
    Sadece düzeltme gerektiren region'lar varsa request oluştur

    Args:
        custom_id: Benzersiz request ID
        image_base64: Base64 encoded görsel
        problematic_regions: Hatalı region listesi
        model: Kullanılacak model

    Returns:
        Batch request dictionary veya None (düzeltme gerekmiyorsa)
    """
    if not problematic_regions:
        return None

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

    return {
        "custom_id": custom_id,
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": user_content
                }
            ],
            "max_completion_tokens": 8000
        }
    }


def parse_fixed_response(api_response: str, original_regions: List[Dict]) -> List[Tuple[str, str]]:
    """
    API yanıtından düzeltilmiş blokları parse et

    GPT, bir orijinal region için birden fazla düzeltilmiş blok döndürebilir
    (çünkü tek satırlık metni birden fazla satıra böler).
    Bu durumda tüm bloklar birleştirilmelidir.

    Args:
        api_response: GPT'den gelen yanıt
        original_regions: Orijinal hatalı region'lar

    Returns:
        List of (original_block, fixed_block) tuples
    """
    fixes = []

    # "### Düzeltilmiş Blok N:" pattern'i ile blokları ayır
    blocks = re.split(r'###\s*Düzeltilmiş Blok\s*\d+\s*:', api_response, flags=re.IGNORECASE)

    # İlk eleman boş olabilir, atla
    fixed_blocks = [b.strip() for b in blocks[1:] if b.strip()]

    # Eğer düzeltilmiş blok sayısı orijinal region sayısından fazlaysa,
    # tüm blokları birleştir (tek bir region birden fazla satıra bölünmüş demektir)
    if len(fixed_blocks) > len(original_regions) and len(original_regions) == 1:
        # Tek bir orijinal region var, tüm düzeltilmiş blokları birleştir
        combined_fix = "\n".join(fixed_blocks)
        fixes.append((original_regions[0]['full_block'], combined_fix))
    elif len(fixed_blocks) >= len(original_regions):
        # Her orijinal region için kaç düzeltilmiş blok var hesapla
        # Basit yaklaşım: eşit dağıt veya fazlalıkları sonuncuya ekle
        blocks_per_region = len(fixed_blocks) // len(original_regions)
        remainder = len(fixed_blocks) % len(original_regions)

        block_idx = 0
        for i, original in enumerate(original_regions):
            # Bu region için kaç blok alacağız
            num_blocks = blocks_per_region + (1 if i < remainder else 0)

            if num_blocks == 1:
                fixes.append((original['full_block'], fixed_blocks[block_idx]))
            else:
                # Birden fazla bloğu birleştir
                combined = "\n".join(fixed_blocks[block_idx:block_idx + num_blocks])
                fixes.append((original['full_block'], combined))

            block_idx += num_blocks
    else:
        # Düzeltilmiş blok sayısı az, mevcut olanları eşleştir
        for i, original in enumerate(original_regions):
            if i < len(fixed_blocks):
                fixes.append((original['full_block'], fixed_blocks[i]))

    return fixes


def apply_fixes_to_response(gpt_response: str, fixes: List[Tuple[str, str]], regions: List[Dict] = None) -> str:
    """
    Düzeltmeleri orijinal GPT yanıtına uygula

    Args:
        gpt_response: Orijinal GPT yanıtı
        fixes: (original, fixed) tuple listesi
        regions: Orijinal region bilgileri (pozisyon bilgisi için)

    Returns:
        Düzeltilmiş GPT yanıtı
    """
    result = gpt_response

    # Eğer regions bilgisi varsa, position-based replacement kullan
    if regions and len(regions) == len(fixes):
        # Sondan başa doğru değiştir ki pozisyonlar kaymasın
        for i in reversed(range(len(fixes))):
            original, fixed = fixes[i]
            region = regions[i]

            # Pozisyon bazlı değiştirme
            start = region.get('original_start', region.get('start'))
            end = region.get('original_end', region.get('end'))

            # Güvenlik kontrolü: pozisyonlar geçerli mi?
            if start is not None and end is not None and 0 <= start < end <= len(result):
                result = result[:start] + fixed + result[end:]
            else:
                # Fallback: orijinal blok ile replace dene
                original_block = region.get('original_full_block', original)
                if original_block in result:
                    result = result.replace(original_block, fixed, 1)
                elif original in result:
                    result = result.replace(original, fixed, 1)
    else:
        # Eski yöntem: string replace ile dene
        for original, fixed in fixes:
            if original in result:
                result = result.replace(original, fixed)
            else:
                # Unicode varyasyonlarını dene
                unicode_variants = [
                    original.replace('"', '\u201c').replace('"', '\u201d'),  # Açılış/kapanış
                    original.replace('"', '\u201d').replace('"', '\u201c'),  # Ters
                    original.replace('"', '\u201c'),  # Sadece açılış
                    original.replace('"', '\u201d'),  # Sadece kapanış
                ]
                for variant in unicode_variants:
                    if variant in result:
                        result = result.replace(variant, fixed, 1)
                        break

    return result


# Geriye dönük uyumluluk için eski fonksiyonlar
def build_user_prompt(current_response: str) -> str:
    """Eski API - tüm yanıt için prompt (kullanılmıyor artık)"""
    regions = get_problematic_underlines(current_response)
    if regions:
        return build_user_prompt_for_regions(regions)
    return ""


def build_single_request_messages(
    image_base64: Optional[str],
    current_response: str
) -> list:
    """Tek API çağrısı için messages listesi oluştur"""
    regions = get_problematic_underlines(current_response)

    if not regions:
        return []

    user_content = []

    if image_base64:
        user_content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/jpeg;base64,{image_base64}",
                "detail": "high"
            }
        })

    user_content.append({
        "type": "text",
        "text": build_user_prompt_for_regions(regions)
    })

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content}
    ]
