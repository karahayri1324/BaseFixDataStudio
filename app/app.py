"""
FixDataStudio - Dataset Düzeltme Uygulaması
Streamlit arayüzü
"""

import streamlit as st
import time
import json
from pathlib import Path
from datetime import datetime

st.set_page_config(
    page_title="FixDataStudio",
    page_icon="🔧",
    layout="wide"
)

# CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        color: #1f77b4;
        margin-bottom: 1rem;
    }
    .status-box {
        background: #1e1e1e;
        border: 1px solid #444;
        border-radius: 8px;
        padding: 16px;
        margin: 8px 0;
    }
    .metric-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        border-radius: 12px;
        padding: 20px;
        color: white;
        text-align: center;
    }
    .batch-pending { color: #ffc107; }
    .batch-processing { color: #17a2b8; }
    .batch-completed { color: #28a745; }
    .batch-failed { color: #dc3545; }
    .error-box {
        background: #ff4444;
        color: white;
        padding: 16px;
        border-radius: 8px;
        margin: 16px 0;
    }
    .success-box {
        background: #28a745;
        color: white;
        padding: 16px;
        border-radius: 8px;
        margin: 16px 0;
    }
</style>
""", unsafe_allow_html=True)


def init_session_state():
    """Session state başlat"""
    defaults = {
        'dataset_loaded': False,
        'dataset_handler': None,
        'progress_tracker': None,
        'batch_processor': None,
        'processing': False,
        'completed': False,
        'error': None,
        'dataset_path': None,
        'test_mode': False,
        'max_items': None,
        # Manuel mod için yeni state'ler
        'manual_fixed_dataset': None,
        'manual_fix_applied': False,
        'manual_batch_parsed': False,
        'manual_batch_results': None,
        'manual_fixed_count': 0,
        # Yerel model için state'ler
        'local_dataset_handler': None,
        'local_progress_tracker': None,
        'local_processor': None,
        'local_dataset_loaded': False,
        'local_processing': False,
        'local_completed': False,
        'local_paused': False,
        'local_error': None,
        'local_dataset_path': None
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def load_modules():
    """Modülleri import et"""
    from dataset_handler import DatasetHandler
    from progress_tracker import ProgressTracker
    from batch_processor import BatchProcessor
    from prompt_builder import get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions
    return DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions


def load_local_modules():
    """Yerel model modüllerini import et"""
    from dataset_handler import DatasetHandler
    from local_batch_processor import LocalBatchProcessor, LocalProgressTracker
    from prompt_builder import get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions
    return DatasetHandler, LocalBatchProcessor, LocalProgressTracker, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions


def main():
    init_session_state()

    st.markdown('<div class="main-header">🔧 FixDataStudio</div>', unsafe_allow_html=True)
    st.markdown("Dataset `<region>` etiketlerini düzeltme aracı")
    st.divider()

    # Mod seçimi - Tab olarak
    tab_manual, tab_auto, tab_local = st.tabs([
        "📤 Manuel Mod (Batch Output Yükle)",
        "🤖 Otomatik Mod (Batch API)",
        "🖥️ Yerel Model (Qwen3-VL)"
    ])

    # ========== MANUEL MOD ==========
    with tab_manual:
        st.header("📤 Manuel Mod")
        st.markdown("Batch output dosyasını yükleyerek fix uygulayın.")
        st.divider()

        # 1. Dataset Yükleme
        st.subheader("1️⃣ Dataset Yükle")
        dataset_file = st.file_uploader(
            "Dataset.json Dosyası",
            type=['json'],
            help="Dataset.json dosyasını seçin",
            key="manual_dataset_file"
        )

        # Dataset klasörü için yol (images/ klasörü burada olmalı)
        dataset_dir = st.text_input(
            "Dataset Klasörü (images/ klasörünün bulunduğu yer)",
            value=st.session_state.dataset_path or "",
            placeholder="/path/to/dataset/folder",
            help="images/ klasörünün bulunduğu ana klasör yolu",
            key="manual_dataset_dir"
        )

        if dataset_file:
            if st.button("📥 Dataset'i Yükle", type="primary", key="manual_load_btn"):
                DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                handler = DatasetHandler()
                content = dataset_file.read()
                success, message = handler.load_dataset(content, dataset_dir if dataset_dir else None)

                if success:
                    st.session_state.dataset_handler = handler
                    st.session_state.dataset_path = dataset_dir
                    st.session_state.dataset_loaded = True
                    # Manuel mod state'lerini sıfırla
                    st.session_state.manual_fixed_dataset = None
                    st.session_state.manual_fix_applied = False
                    st.session_state.manual_batch_parsed = False
                    st.session_state.manual_batch_results = None
                    st.success(f"✅ {message}")
                else:
                    st.error(f"❌ {message}")

        # Dataset yüklendiyse bilgi göster
        if st.session_state.dataset_loaded and st.session_state.dataset_handler:
            handler = st.session_state.dataset_handler
            DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

            col_m1, col_m2 = st.columns(2)
            with col_m1:
                st.metric("Toplam Item", len(handler.items))
            with col_m2:
                # Underline region'ı olan item'ları say
                underline_count = sum(1 for item in handler.items
                                     if handler.get_gpt_response(item) and
                                     get_problematic_underlines(handler.get_gpt_response(item)))
                st.metric("Underline Region'lı", underline_count)

            st.divider()

            # 2. Batch Output Yükleme
            st.subheader("2️⃣ Batch Output Yükle")
            batch_file = st.file_uploader(
                "ChatGPT Batch Output Dosyası",
                type=None,  # Tüm dosya türlerini kabul et
                help="Batch output dosyası (JSONL formatında)",
                key="manual_batch_file"
            )

            if batch_file:
                # Parse butonu
                if st.button("📋 Batch Output'u Parse Et", key="parse_batch_btn"):
                    DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                    # BatchProcessor oluştur (sadece parse için)
                    tracker = ProgressTracker()
                    processor = BatchProcessor(
                        dataset_handler=handler,
                        progress_tracker=tracker
                    )

                    # Dosyayı oku - önce bytes olarak, sonra decode
                    try:
                        raw_content = batch_file.read()
                        # BOM varsa temizle
                        if raw_content.startswith(b'\xef\xbb\xbf'):
                            raw_content = raw_content[3:]
                        content = raw_content.decode('utf-8')
                    except Exception as e:
                        st.error(f"❌ Dosya okuma hatası: {e}")
                        content = None

                    if content:
                        results, error = processor.parse_external_batch_output(content)

                        if error:
                            st.error(f"❌ Parse hatası: {error}")
                            # Debug bilgisi göster
                            with st.expander("🔍 Debug Bilgisi"):
                                st.write(f"İlk 500 karakter: {content[:500]}")
                                st.write(f"Satır sayısı: {len(content.splitlines())}")
                        else:
                            st.session_state.manual_batch_results = results
                            st.session_state.manual_batch_parsed = True
                            st.success(f"✅ {len(results)} adet fix bulundu!")

            # Parse edildiyse bilgi göster
            if st.session_state.manual_batch_parsed and st.session_state.manual_batch_results:
                results = st.session_state.manual_batch_results

                st.info(f"📊 **Batch Output Özeti:** {len(results)} adet item için fix mevcut")

                with st.expander("Bulunan Fix'ler (İlk 5)"):
                    for i, (custom_id, content) in enumerate(list(results.items())[:5]):
                        st.write(f"**ID:** {custom_id}")
                        st.code(content[:500] + "..." if len(content) > 500 else content)
                        st.divider()

                st.divider()

                # 3. Fix Uygula
                st.subheader("3️⃣ Fix Uygula")
                if st.button("🔧 Fix'leri Uygula", type="primary", key="apply_fix_btn"):
                    DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                    tracker = ProgressTracker()
                    processor = BatchProcessor(
                        dataset_handler=handler,
                        progress_tracker=tracker
                    )

                    fixed_dataset, fixed_count, total_count = processor.apply_fixes_from_external_batch(results)

                    st.session_state.manual_fixed_dataset = fixed_dataset
                    st.session_state.manual_fixed_count = fixed_count
                    st.session_state.manual_fix_applied = True

                    st.success(f"✅ {fixed_count}/{total_count} item fixlendi!")

            # Fix uygulandıysa indirme butonu göster
            if st.session_state.manual_fix_applied and st.session_state.manual_fixed_dataset:
                st.divider()
                st.subheader("4️⃣ Fixlenmiş Dataset'i İndir")

                col_info1, col_info2 = st.columns(2)
                with col_info1:
                    st.metric("Toplam Item", len(st.session_state.manual_fixed_dataset))
                with col_info2:
                    st.metric("Fixlenen Item", st.session_state.manual_fixed_count)

                # İndirme seçenekleri
                download_option = st.radio(
                    "İndirme Seçeneği",
                    ["📦 Tüm Dataset (Fixlenmiş)", "✅ Sadece Fixlenen Item'lar"],
                    horizontal=True,
                    key="manual_download_option"
                )

                if download_option == "📦 Tüm Dataset (Fixlenmiş)":
                    # Tüm dataset
                    data_to_download = st.session_state.manual_fixed_dataset
                    file_prefix = "DatasetFixed"
                    st.info(f"📦 Tüm dataset indirilecek ({len(data_to_download)} item)")
                else:
                    # Sadece fixlenen item'lar - batch results'taki ID'lere göre filtrele
                    DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()
                    batch_results = st.session_state.manual_batch_results or {}
                    data_to_download = []
                    for i, item in enumerate(st.session_state.manual_fixed_dataset):
                        item_id = handler.get_item_id(item, i)
                        if item_id in batch_results:
                            data_to_download.append(item)
                    file_prefix = "DatasetFixed_OnlyFixed"
                    st.info(f"✅ Sadece fixlenen item'lar indirilecek ({len(data_to_download)} item)")

                # JSON formatı
                json_str = json.dumps(data_to_download, ensure_ascii=False, indent=2)

                # JSONL formatı (her satırda bir item)
                jsonl_str = '\n'.join(
                    json.dumps(item, ensure_ascii=False)
                    for item in data_to_download
                )

                col_dl1, col_dl2 = st.columns(2)
                with col_dl1:
                    st.download_button(
                        label="⬇️ JSON İndir",
                        data=json_str,
                        file_name=f"{file_prefix}.json",
                        mime="application/json",
                        type="primary",
                        use_container_width=True,
                        key="manual_download_json_btn"
                    )
                with col_dl2:
                    st.download_button(
                        label="⬇️ JSONL İndir",
                        data=jsonl_str,
                        file_name=f"{file_prefix}.jsonl",
                        mime="application/jsonl",
                        type="secondary",
                        use_container_width=True,
                        key="manual_download_jsonl_btn"
                    )

                # Önizleme
                with st.expander("Fixlenmiş İlk 3 Item Önizleme"):
                    for i, item in enumerate(st.session_state.manual_fixed_dataset[:3]):
                        item_id = handler.get_item_id(item, i)
                        gpt_resp = handler.get_gpt_response(item)
                        st.write(f"**ID:** {item_id}")
                        if gpt_resp:
                            st.code(gpt_resp[:1000] + "..." if len(gpt_resp) > 1000 else gpt_resp)
                        st.divider()

    # ========== OTOMATİK MOD ==========
    with tab_auto:
        # Sidebar - Ayarlar (Otomatik mod için)
        with st.sidebar:
            st.header("⚙️ Otomatik Mod Ayarları")

            chunk_size = st.number_input(
                "Chunk Boyutu",
                min_value=100,
                max_value=1000,
                value=600,
                step=100,
                help="Her batch'te işlenecek item sayısı"
            )

            poll_interval = st.number_input(
                "Durum Kontrol Aralığı (sn)",
                min_value=10,
                max_value=120,
                value=30,
                step=10,
                help="Batch durumu kontrol aralığı"
            )

            st.divider()

            # Test modu - ilk N item
            st.subheader("🧪 Test Modu")
            test_mode = st.checkbox("Sadece ilk N item'ı işle", value=False)
            max_items = st.number_input(
                "Maksimum Item Sayısı",
                min_value=1,
                max_value=1000,
                value=10,
                step=1,
                disabled=not test_mode,
                help="Test için işlenecek maksimum item sayısı"
            )

            st.divider()

            # Mevcut durumu göster
            if st.session_state.progress_tracker:
                tracker = st.session_state.progress_tracker
                state = tracker.get_state()

                st.subheader("📊 Mevcut Durum")
                st.write(f"**Status:** {state.current_status}")
                st.write(f"**Toplam Item:** {state.total_items}")
                st.write(f"**İşlenen:** {state.processed_items}")

                if state.started_at:
                    st.write(f"**Başlangıç:** {state.started_at[:19]}")
                if state.last_updated:
                    st.write(f"**Son Güncelleme:** {state.last_updated[:19]}")

            st.divider()

            # Reset butonu
            if st.button("🔄 Durumu Sıfırla", type="secondary"):
                if st.session_state.progress_tracker:
                    st.session_state.progress_tracker.reset()
                st.session_state.dataset_loaded = False
                st.session_state.processing = False
                st.session_state.completed = False
                st.session_state.error = None
                # Manuel mod state'lerini de sıfırla
                st.session_state.manual_fixed_dataset = None
                st.session_state.manual_fix_applied = False
                st.session_state.manual_batch_parsed = False
                st.session_state.manual_batch_results = None
                st.rerun()

        # Otomatik mod ana içeriği
        st.header("🤖 Otomatik Mod")
        st.markdown("Dataset'i Batch API'ye gönderin ve sonuçları otomatik alın.")
        st.divider()

        col1, col2 = st.columns([2, 1])

        with col1:
            st.subheader("📁 Dataset Yükleme")

            # Yükleme yöntemi seçimi
            upload_method = st.radio(
                "Yükleme Yöntemi",
                ["📂 Dosya Seç (Browse)", "📝 Dosya Yolu Gir"],
                horizontal=True,
                key="auto_upload_method"
            )

            if upload_method == "📂 Dosya Seç (Browse)":
                # Browse files ile yükleme
                auto_dataset_file = st.file_uploader(
                    "Dataset.json Dosyası",
                    type=['json'],
                    help="Dataset.json dosyasını seçin",
                    key="auto_dataset_file"
                )

                # Dataset klasörü (images/ için)
                auto_dataset_dir = st.text_input(
                    "Dataset Klasörü (images/ klasörünün bulunduğu yer)",
                    value=st.session_state.dataset_path or "",
                    placeholder="/path/to/dataset/folder",
                    help="images/ klasörünün bulunduğu ana klasör yolu",
                    key="auto_dataset_dir"
                )

                if auto_dataset_file:
                    if st.button("📥 Dataset'i Yükle", type="primary", key="auto_load_file_btn"):
                        DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                        handler = DatasetHandler()
                        content = auto_dataset_file.read()
                        success, message = handler.load_dataset(content, auto_dataset_dir if auto_dataset_dir else None)

                        if success:
                            st.session_state.dataset_handler = handler
                            st.session_state.progress_tracker = ProgressTracker()
                            st.session_state.dataset_path = auto_dataset_dir
                            st.session_state.dataset_loaded = True
                            st.success(f"✅ {message}")
                        else:
                            st.error(f"❌ {message}")

            else:
                # Dosya yolu ile yükleme (eski yöntem)
                auto_dataset_path = st.text_input(
                    "Dataset.json Dosya Yolu",
                    value=st.session_state.dataset_path or "",
                    placeholder="/path/to/dataset.json",
                    help="Dataset.json dosyasının tam yolu (images/ klasörü aynı dizinde olmalı)",
                    key="auto_dataset_path"
                )

                if auto_dataset_path:
                    if st.button("📥 Dataset'i Yükle", type="primary", key="auto_load_btn"):
                        DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                        # Dataset handler oluştur
                        handler = DatasetHandler()
                        success, message = handler.load_dataset_from_path(auto_dataset_path)

                        if success:
                            st.session_state.dataset_handler = handler
                            st.session_state.progress_tracker = ProgressTracker()
                            st.session_state.dataset_path = auto_dataset_path
                            st.session_state.dataset_loaded = True
                            st.success(f"✅ {message} | Klasör: {handler.dataset_dir}")
                        else:
                            st.error(f"❌ {message}")

        with col2:
            if st.session_state.dataset_loaded:
                st.subheader("📊 Dataset Bilgisi")
                handler = st.session_state.dataset_handler
                DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                # Underline region'ı olan item'ları say
                items_with_underline = []
                for i, item in enumerate(handler.items):
                    gpt_resp = handler.get_gpt_response(item)
                    if gpt_resp:
                        regions = get_problematic_underlines(gpt_resp)
                        if regions:
                            items_with_underline.append((i, item, regions))

                col_m1, col_m2 = st.columns(2)
                with col_m1:
                    st.metric("Toplam Item", len(handler.items))
                with col_m2:
                    st.metric("Underline Region'lı", len(items_with_underline))

                # Sadece Underline region'ları olan item'ları önizle
                with st.expander(f"İlk 3 Underline Region'lı Item Önizleme"):
                    shown = 0
                    for i, item, regions in items_with_underline[:3]:
                        item_id = handler.get_item_id(item, i)
                        st.write(f"**ID:** {item_id} | **{len(regions)} Underline region**")
                        for r in regions:
                            st.code(r['full_block'])
                        st.divider()
                        shown += 1
                    if shown == 0:
                        st.info("Underline region'lı item bulunamadı")

        st.divider()

        # ChatGPT'ye Gönderilecek Tüm Inputları Önizleme
        if st.session_state.dataset_loaded:
            st.subheader("👁️ GPT'ye Gönderilecek Inputları Önizle")
            DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

            handler = st.session_state.dataset_handler

            # Tüm underline region'lı item'ları topla
            items_to_send = []
            for i, item in enumerate(handler.items):
                gpt_resp = handler.get_gpt_response(item)
                if gpt_resp:
                    regions = get_problematic_underlines(gpt_resp)
                    if regions:
                        item_id = handler.get_item_id(item, i)
                        image_path = handler.get_image_path(item)
                        items_to_send.append({
                            'index': i,
                            'item_id': item_id,
                            'regions': regions,
                            'image_path': image_path,
                            'item': item
                        })

            if items_to_send:
                st.success(f"📊 Toplam **{len(items_to_send)}** item GPT'ye gönderilecek")

                # System Prompt
                with st.expander("📋 System Prompt (Her istekte gönderilen)", expanded=False):
                    st.code(SYSTEM_PROMPT, language="text")

                # Tüm inputları göster
                with st.expander(f"📝 Tüm GPT Inputları ({len(items_to_send)} item)", expanded=True):
                    # Sayfalama için
                    items_per_page = 5
                    total_pages = (len(items_to_send) + items_per_page - 1) // items_per_page

                    if 'preview_page' not in st.session_state:
                        st.session_state.preview_page = 0

                    # Sayfa kontrolleri
                    col_prev, col_page_info, col_next = st.columns([1, 2, 1])
                    with col_prev:
                        if st.button("◀️ Önceki", disabled=st.session_state.preview_page == 0, key="prev_page"):
                            st.session_state.preview_page -= 1
                            st.rerun()
                    with col_page_info:
                        st.write(f"**Sayfa {st.session_state.preview_page + 1} / {total_pages}**")
                    with col_next:
                        if st.button("Sonraki ▶️", disabled=st.session_state.preview_page >= total_pages - 1, key="next_page"):
                            st.session_state.preview_page += 1
                            st.rerun()

                    st.divider()

                    # Mevcut sayfadaki item'ları göster
                    start_idx = st.session_state.preview_page * items_per_page
                    end_idx = min(start_idx + items_per_page, len(items_to_send))

                    for item_info in items_to_send[start_idx:end_idx]:
                        with st.expander(f"📌 Item: `{item_info['item_id']}` - {len(item_info['regions'])} hatalı blok", expanded=True):
                            col_img, col_prompt = st.columns([1, 2])

                            with col_img:
                                st.write("**🖼️ Görsel:**")
                                if item_info['image_path']:
                                    try:
                                        st.image(item_info['image_path'], width=300)
                                    except:
                                        st.warning(f"Görsel yüklenemedi: {item_info['image_path']}")
                                else:
                                    st.info("Görsel bulunamadı")

                            with col_prompt:
                                st.write(f"**📝 GPT'ye Gönderilecek Tam Prompt:**")
                                user_prompt = build_user_prompt_for_regions(item_info['regions'])
                                # Tam prompt'u göster (text_area ile scroll ve kopyalama yapılabilir)
                                st.text_area(
                                    "User Prompt (Tam İçerik)",
                                    value=user_prompt,
                                    height=400,
                                    disabled=False,  # Kopyalama için seçilebilir
                                    key=f"prompt_{item_info['item_id']}"
                                )

                # Özet tablo
                with st.expander("📊 Özet Tablo"):
                    import pandas as pd
                    summary_data = []
                    for item_info in items_to_send:
                        summary_data.append({
                            'Item ID': item_info['item_id'],
                            'Hatalı Blok Sayısı': len(item_info['regions']),
                            'Görsel': '✅' if item_info['image_path'] else '❌'
                        })
                    df = pd.DataFrame(summary_data)
                    st.dataframe(df, use_container_width=True)

            else:
                st.info("Underline region'lı item bulunamadı - gönderilecek input yok")

        st.divider()

        # İşleme bölümü
        if st.session_state.dataset_loaded:
            st.subheader("🚀 İşleme")

            # Test modu bilgisi
            if test_mode:
                st.warning(f"🧪 Test modu aktif: Sadece ilk {max_items} item işlenecek")

            col_start, col_status = st.columns([1, 2])

            with col_start:
                if not st.session_state.processing and not st.session_state.completed:
                    button_label = f"▶️ İşlemi Başlat ({max_items} item)" if test_mode else "▶️ İşlemi Başlat"
                    if st.button(button_label, type="primary", use_container_width=True, key="auto_start_btn"):
                        st.session_state.processing = True
                        st.session_state.error = None
                        st.session_state.test_mode = test_mode
                        st.session_state.max_items = max_items if test_mode else None
                        st.rerun()

            with col_status:
                if st.session_state.processing:
                    st.info("⏳ İşlem devam ediyor...")

            # İşleme döngüsü
            if st.session_state.processing:
                DatasetHandler, ProgressTracker, BatchProcessor, get_problematic_underlines, SYSTEM_PROMPT, build_user_prompt_for_regions = load_modules()

                handler = st.session_state.dataset_handler
                tracker = st.session_state.progress_tracker

                # Test modu: item'ları sınırla
                test_max = st.session_state.get('max_items')
                if test_max:
                    handler.items = handler.items[:test_max]

                # Batch processor oluştur
                processor = BatchProcessor(
                    dataset_handler=handler,
                    progress_tracker=tracker,
                    chunk_size=chunk_size
                )
                st.session_state.batch_processor = processor

                # İlerleme göstergeleri
                progress_bar = st.progress(0)
                status_text = st.empty()
                batch_status = st.empty()

                def on_progress(status: str, completed: int, total: int):
                    if total > 0:
                        progress_bar.progress(completed / total)
                    status_text.text(status)

                # Batch işlemini çalıştır
                try:
                    success, message = processor.process_all_batches(
                        on_progress=on_progress,
                        poll_interval=poll_interval
                    )

                    if success:
                        st.session_state.completed = True
                        st.session_state.processing = False
                        progress_bar.progress(1.0)
                        status_text.text("✅ Tamamlandı!")
                    else:
                        st.session_state.error = message
                        st.session_state.processing = False

                except Exception as e:
                    st.session_state.error = str(e)
                    st.session_state.processing = False

                st.rerun()

            # Hata durumu
            if st.session_state.error:
                st.markdown(f'<div class="error-box">❌ Hata: {st.session_state.error}</div>',
                           unsafe_allow_html=True)

            # Tamamlandı durumu
            if st.session_state.completed:
                st.markdown('<div class="success-box">✅ İşlem başarıyla tamamlandı!</div>',
                           unsafe_allow_html=True)

                # İlerleme bilgisi
                if st.session_state.progress_tracker:
                    tracker = st.session_state.progress_tracker
                    state = tracker.get_state()

                    col_m1, col_m2, col_m3 = st.columns(3)
                    with col_m1:
                        st.metric("İşlenen Item", state.processed_items)
                    with col_m2:
                        st.metric("Tamamlanan Batch", state.completed_batches)
                    with col_m3:
                        st.metric("Başarısız Batch", state.failed_batches)

                st.divider()

                # İndirme butonu
                st.subheader("📥 Sonuçları İndir")

                if st.session_state.batch_processor:
                    processor = st.session_state.batch_processor
                    fixed_dataset = processor.get_fixed_dataset()
                    tracker = st.session_state.progress_tracker
                    fixed_items_dict = tracker.get_fixed_items() if tracker else {}

                    # İndirme seçenekleri
                    auto_download_option = st.radio(
                        "İndirme Seçeneği",
                        ["📦 Tüm Dataset (Fixlenmiş)", "✅ Sadece Fixlenen Item'lar"],
                        horizontal=True,
                        key="auto_download_option"
                    )

                    if auto_download_option == "📦 Tüm Dataset (Fixlenmiş)":
                        data_to_download = fixed_dataset
                        file_prefix = "DatasetFixed"
                        st.info(f"📦 Tüm dataset indirilecek ({len(data_to_download)} item)")
                    else:
                        # Sadece fixlenen item'lar
                        handler = st.session_state.dataset_handler
                        data_to_download = []
                        for i, item in enumerate(fixed_dataset):
                            item_id = handler.get_item_id(item, i)
                            if item_id in fixed_items_dict:
                                data_to_download.append(item)
                        file_prefix = "DatasetFixed_OnlyFixed"
                        st.info(f"✅ Sadece fixlenen item'lar indirilecek ({len(data_to_download)} item)")

                    # JSON formatı
                    json_str = json.dumps(data_to_download, ensure_ascii=False, indent=2)

                    # JSONL formatı (her satırda bir item)
                    jsonl_str = '\n'.join(
                        json.dumps(item, ensure_ascii=False)
                        for item in data_to_download
                    )

                    col_dl1, col_dl2 = st.columns(2)
                    with col_dl1:
                        st.download_button(
                            label="⬇️ JSON İndir",
                            data=json_str,
                            file_name=f"{file_prefix}.json",
                            mime="application/json",
                            type="primary",
                            use_container_width=True,
                            key="auto_download_json_btn"
                        )
                    with col_dl2:
                        st.download_button(
                            label="⬇️ JSONL İndir",
                            data=jsonl_str,
                            file_name=f"{file_prefix}.jsonl",
                            mime="application/jsonl",
                            type="secondary",
                            use_container_width=True,
                            key="auto_download_jsonl_btn"
                        )

                    # Önizleme
                    with st.expander("Düzeltilmiş İlk 3 Item Önizleme"):
                        for i, item in enumerate(fixed_dataset[:3]):
                            handler = st.session_state.dataset_handler
                            item_id = handler.get_item_id(item, i)
                            gpt_resp = handler.get_gpt_response(item)
                            st.write(f"**ID:** {item_id}")
                            if gpt_resp:
                                st.code(gpt_resp[:1000] + "..." if len(gpt_resp) > 1000 else gpt_resp)
                            st.divider()

        # Batch durumu gösterimi
        if st.session_state.progress_tracker:
            tracker = st.session_state.progress_tracker
            state = tracker.get_state()

            if state.batches:
                st.divider()
                st.subheader("📋 Batch Durumları")

                batch_cols = st.columns(4)
                progress = tracker.get_batch_progress()

                with batch_cols[0]:
                    st.metric("⏳ Bekleyen", progress['pending'])
                with batch_cols[1]:
                    st.metric("🔄 İşleniyor", progress['in_progress'])
                with batch_cols[2]:
                    st.metric("✅ Tamamlanan", progress['completed'])
                with batch_cols[3]:
                    st.metric("❌ Başarısız", progress['failed'])

                # Batch detayları
                with st.expander("Batch Detayları"):
                    for batch in state.batches:
                        status_class = {
                            'pending': 'batch-pending',
                            'validating': 'batch-pending',
                            'in_progress': 'batch-processing',
                            'finalizing': 'batch-processing',
                            'completed': 'batch-completed',
                            'failed': 'batch-failed',
                            'expired': 'batch-failed',
                            'cancelled': 'batch-failed'
                        }.get(batch['status'], '')

                        st.markdown(f"""
                        <div class="status-box">
                            <strong>Batch ID:</strong> {batch['batch_id'][:20]}...<br>
                            <strong>Chunk:</strong> {batch['chunk_index']} | <strong>Items:</strong> {batch['item_count']}<br>
                            <strong>Status:</strong> <span class="{status_class}">{batch['status']}</span><br>
                            <strong>Oluşturulma:</strong> {batch['created_at'][:19]}
                        </div>
                        """, unsafe_allow_html=True)

    # ========== YEREL MODEL MODU ==========
    with tab_local:
        st.header("🖥️ Yerel Model - Qwen3-VL")
        st.markdown("Bilgisayarınızda çalışan Qwen3-VL modeli ile dataset düzeltme")
        st.divider()

        # Sidebar - Yerel Model Ayarları
        with st.sidebar:
            st.header("⚙️ Yerel Model Ayarları")

            local_server_url = st.text_input(
                "Server URL",
                value="http://localhost:8080",
                help="llama.cpp server adresi"
            )

            local_max_tokens = st.number_input(
                "Max Tokens",
                min_value=1000,
                max_value=16000,
                value=8000,
                step=1000,
                help="Maksimum token sayısı"
            )

            local_temperature = st.slider(
                "Temperature",
                min_value=0.0,
                max_value=1.0,
                value=0.7,
                step=0.1,
                help="Model yaratıcılık seviyesi"
            )

            local_timeout = st.number_input(
                "Timeout (saniye)",
                min_value=60,
                max_value=600,
                value=300,
                step=30,
                help="Her istek için maksimum bekleme süresi"
            )

            local_auto_save = st.number_input(
                "Otomatik Kayıt Aralığı",
                min_value=1,
                max_value=100,
                value=10,
                step=5,
                help="Her N item'da bir otomatik kayıt yapılır"
            )

            st.divider()

            # Test modu
            st.subheader("🧪 Test Modu")
            local_test_mode = st.checkbox("Sadece ilk N item'ı işle", value=False, key="local_test_mode")
            local_max_items = st.number_input(
                "Maksimum Item Sayısı",
                min_value=1,
                max_value=100,
                value=5,
                step=1,
                disabled=not local_test_mode,
                help="Test için işlenecek maksimum item sayısı",
                key="local_max_items"
            )

            st.divider()

            # Reset butonu
            if st.button("🔄 Yerel İşlemi Sıfırla", type="secondary", key="local_reset_btn"):
                st.session_state.local_dataset_loaded = False
                st.session_state.local_processing = False
                st.session_state.local_completed = False
                st.session_state.local_paused = False
                st.session_state.local_error = None
                st.session_state.local_dataset_handler = None
                st.session_state.local_progress_tracker = None
                st.session_state.local_processor = None
                # Progress dosyasını sıfırla
                try:
                    DatasetHandler, LocalBatchProcessor, LocalProgressTracker, _, _, _ = load_local_modules()
                    tracker = LocalProgressTracker()
                    tracker.reset()
                except:
                    pass
                st.rerun()

        # Ana içerik
        col_main, col_status = st.columns([2, 1])

        with col_main:
            # 1. Server Durumu Kontrolü
            st.subheader("1️⃣ Server Durumu")

            if st.button("🔍 Server Bağlantısını Kontrol Et", key="check_server_btn"):
                try:
                    DatasetHandler, LocalBatchProcessor, LocalProgressTracker, _, _, _ = load_local_modules()
                    temp_tracker = LocalProgressTracker()
                    temp_handler = DatasetHandler()
                    processor = LocalBatchProcessor(
                        dataset_handler=temp_handler,
                        progress_tracker=temp_tracker,
                        server_url=local_server_url
                    )
                    is_healthy, msg = processor.check_server_health()
                    if is_healthy:
                        st.success(f"✅ {msg}")
                    else:
                        st.error(f"❌ {msg}")
                except Exception as e:
                    st.error(f"❌ Hata: {str(e)}")

            st.divider()

            # 2. Dataset Yükleme
            st.subheader("2️⃣ Dataset Yükle")

            # Dosya yolu ile yükleme (önerilen - images/ otomatik bulunur)
            local_dataset_path = st.text_input(
                "Dataset.json Dosya Yolu",
                value=st.session_state.local_dataset_path or "",
                placeholder="/path/to/dataset.json",
                help="Dataset.json dosyasının tam yolu. images/ klasörü aynı dizinde olmalı.",
                key="local_dataset_path_input"
            )

            if local_dataset_path:
                if st.button("📥 Dataset'i Yükle", type="primary", key="local_load_btn"):
                    DatasetHandler, LocalBatchProcessor, LocalProgressTracker, get_problematic_underlines, _, _ = load_local_modules()

                    handler = DatasetHandler()
                    success, message = handler.load_dataset_from_path(local_dataset_path)

                    if success:
                        st.session_state.local_dataset_handler = handler
                        st.session_state.local_progress_tracker = LocalProgressTracker(auto_save_interval=local_auto_save)
                        st.session_state.local_dataset_path = local_dataset_path
                        st.session_state.local_dataset_loaded = True
                        st.session_state.local_completed = False
                        st.session_state.local_paused = False
                        st.session_state.local_error = None

                        # images/ klasörü kontrolü
                        images_dir = handler.dataset_dir / "images"
                        if images_dir.exists():
                            image_count = len(list(images_dir.glob("*")))
                            st.success(f"✅ {message}")
                            st.info(f"📁 images/ klasörü bulundu: {image_count} dosya")
                        else:
                            st.success(f"✅ {message}")
                            st.warning(f"⚠️ images/ klasörü bulunamadı: {handler.dataset_dir}/images")
                    else:
                        st.error(f"❌ {message}")

        with col_status:
            # Dataset bilgisi
            if st.session_state.local_dataset_loaded and st.session_state.local_dataset_handler:
                st.subheader("📊 Dataset Bilgisi")
                handler = st.session_state.local_dataset_handler
                DatasetHandler, LocalBatchProcessor, LocalProgressTracker, get_problematic_underlines, _, _ = load_local_modules()

                # Underline region'ı olan item'ları say
                underline_count = sum(1 for item in handler.items
                                     if handler.get_gpt_response(item) and
                                     get_problematic_underlines(handler.get_gpt_response(item)))

                st.metric("Toplam Item", len(handler.items))
                st.metric("Düzeltme Gerekli", underline_count)

                # Progress tracker durumu
                if st.session_state.local_progress_tracker:
                    state = st.session_state.local_progress_tracker.get_state()
                    if state.status != "idle":
                        st.divider()
                        st.write(f"**Durum:** {state.status}")
                        st.write(f"**İşlenen:** {state.processed_items}/{state.total_items}")
                        if state.errors:
                            st.write(f"**Hatalar:** {len(state.errors)}")

        # İşleme Bölümü
        if st.session_state.local_dataset_loaded:
            st.divider()
            st.subheader("3️⃣ İşleme")

            DatasetHandler, LocalBatchProcessor, LocalProgressTracker, get_problematic_underlines, _, _ = load_local_modules()
            handler = st.session_state.local_dataset_handler
            tracker = st.session_state.local_progress_tracker

            # Test modu bilgisi
            if local_test_mode:
                st.warning(f"🧪 Test modu aktif: Sadece ilk {local_max_items} düzeltme gerektiren item işlenecek")

            # Kontrol butonları
            col_btn1, col_btn2, col_btn3 = st.columns(3)

            with col_btn1:
                # Başlat/Devam Et butonu
                can_resume = tracker.can_resume() if tracker else False

                if not st.session_state.local_processing and not st.session_state.local_completed:
                    if can_resume:
                        btn_label = "▶️ Devam Et"
                    else:
                        btn_label = "▶️ Başlat"

                    if st.button(btn_label, type="primary", use_container_width=True, key="local_start_btn"):
                        st.session_state.local_processing = True
                        st.session_state.local_paused = False
                        st.session_state.local_error = None
                        st.rerun()

            with col_btn2:
                if st.session_state.local_processing:
                    if st.button("⏸️ Duraklat", type="secondary", use_container_width=True, key="local_pause_btn"):
                        if st.session_state.local_processor:
                            st.session_state.local_processor.request_stop()
                        st.session_state.local_paused = True

            with col_btn3:
                if st.session_state.local_completed or st.session_state.local_paused:
                    if st.button("🔄 Yeniden Başlat", type="secondary", use_container_width=True, key="local_restart_btn"):
                        tracker.reset()
                        st.session_state.local_completed = False
                        st.session_state.local_paused = False
                        st.session_state.local_processing = False
                        st.rerun()

            # İşleme döngüsü
            if st.session_state.local_processing:
                # Test modu: item'ları sınırla
                if local_test_mode:
                    # Sadece düzeltme gerektiren ilk N item'ı al
                    filtered_items = []
                    for item in handler.items:
                        gpt_resp = handler.get_gpt_response(item)
                        if gpt_resp and get_problematic_underlines(gpt_resp):
                            filtered_items.append(item)
                            if len(filtered_items) >= local_max_items:
                                break
                    handler.items = filtered_items

                # Processor oluştur
                processor = LocalBatchProcessor(
                    dataset_handler=handler,
                    progress_tracker=tracker,
                    server_url=local_server_url,
                    max_tokens=local_max_tokens,
                    temperature=local_temperature,
                    timeout=local_timeout
                )
                st.session_state.local_processor = processor

                # İlerleme göstergeleri
                progress_container = st.container()
                with progress_container:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    current_item_text = st.empty()

                def on_progress(status: str, processed: int, total: int, current_item_id: str):
                    if total > 0:
                        progress_bar.progress(processed / total)
                    status_text.text(f"📊 {status}")
                    if current_item_id:
                        current_item_text.text(f"🔄 Şu anki: {current_item_id}")

                # İşlemi çalıştır
                try:
                    can_resume = tracker.can_resume()
                    success, message = processor.process_all_items(
                        on_progress=on_progress,
                        resume=can_resume
                    )

                    if success:
                        st.session_state.local_completed = True
                        st.session_state.local_processing = False
                        progress_bar.progress(1.0)
                        status_text.text("✅ Tamamlandı!")
                    else:
                        if "durduruldu" in message.lower():
                            st.session_state.local_paused = True
                        else:
                            st.session_state.local_error = message
                        st.session_state.local_processing = False

                except Exception as e:
                    st.session_state.local_error = str(e)
                    st.session_state.local_processing = False

                st.rerun()

            # Hata durumu
            if st.session_state.local_error:
                st.error(f"❌ Hata: {st.session_state.local_error}")

            # Duraklatıldı durumu
            if st.session_state.local_paused:
                st.warning("⏸️ İşlem duraklatıldı. 'Devam Et' butonu ile kaldığınız yerden devam edebilirsiniz.")

            # Tamamlandı veya işlem var ise sonuçları göster
            if st.session_state.local_completed or (tracker and tracker.get_state().processed_items > 0):
                st.divider()
                st.subheader("4️⃣ Sonuçlar")

                state = tracker.get_state()

                col_r1, col_r2, col_r3 = st.columns(3)
                with col_r1:
                    st.metric("İşlenen", state.processed_items)
                with col_r2:
                    st.metric("Toplam", state.total_items)
                with col_r3:
                    st.metric("Hata", len(state.errors))

                # Otomatik kayıt bilgisi
                output_dir = tracker.get_output_dir()
                if output_dir.exists():
                    output_files = list(output_dir.glob("*.json"))
                    if output_files:
                        st.success(f"📁 Otomatik kayıtlar: `{output_dir}` ({len(output_files)} dosya)")

                # Hata detayları
                if state.errors:
                    with st.expander(f"❌ Hatalar ({len(state.errors)} adet)"):
                        for err in state.errors[:10]:  # İlk 10 hata
                            st.write(f"**{err['item_id']}:** {err['error']}")
                        if len(state.errors) > 10:
                            st.write(f"... ve {len(state.errors) - 10} hata daha")

                # İndirme butonu
                if state.processed_items > 0:
                    st.divider()
                    st.subheader("📥 İndir")

                    # Processor ile fixed dataset oluştur
                    processor = LocalBatchProcessor(
                        dataset_handler=handler,
                        progress_tracker=tracker,
                        server_url=local_server_url
                    )
                    fixed_dataset = processor.get_fixed_dataset()

                    # İndirme seçenekleri
                    local_download_option = st.radio(
                        "İndirme Seçeneği",
                        ["📦 Tüm Dataset (Fixlenmiş)", "✅ Sadece Fixlenen Item'lar"],
                        horizontal=True,
                        key="local_download_option"
                    )

                    if local_download_option == "📦 Tüm Dataset (Fixlenmiş)":
                        data_to_download = fixed_dataset
                        file_prefix = "DatasetFixed_Local"
                        st.info(f"📦 Tüm dataset indirilecek ({len(data_to_download)} item)")
                    else:
                        # Sadece fixlenen item'lar
                        fixed_ids = set(tracker.get_fixed_items().keys())
                        data_to_download = []
                        for i, item in enumerate(fixed_dataset):
                            item_id = handler.get_item_id(item, i)
                            if item_id in fixed_ids:
                                data_to_download.append(item)
                        file_prefix = "DatasetFixed_Local_OnlyFixed"
                        st.info(f"✅ Sadece fixlenen item'lar indirilecek ({len(data_to_download)} item)")

                    # JSON formatı
                    json_str = json.dumps(data_to_download, ensure_ascii=False, indent=2)

                    # JSONL formatı
                    jsonl_str = '\n'.join(
                        json.dumps(item, ensure_ascii=False)
                        for item in data_to_download
                    )

                    col_dl1, col_dl2 = st.columns(2)
                    with col_dl1:
                        st.download_button(
                            label="⬇️ JSON İndir",
                            data=json_str,
                            file_name=f"{file_prefix}.json",
                            mime="application/json",
                            type="primary",
                            use_container_width=True,
                            key="local_download_json_btn"
                        )
                    with col_dl2:
                        st.download_button(
                            label="⬇️ JSONL İndir",
                            data=jsonl_str,
                            file_name=f"{file_prefix}.jsonl",
                            mime="application/jsonl",
                            type="secondary",
                            use_container_width=True,
                            key="local_download_jsonl_btn"
                        )

                    # Önizleme
                    with st.expander("Fixlenmiş İlk 3 Item Önizleme"):
                        fixed_ids = set(tracker.get_fixed_items().keys())
                        shown = 0
                        for i, item in enumerate(fixed_dataset):
                            if shown >= 3:
                                break
                            item_id = handler.get_item_id(item, i)
                            if item_id in fixed_ids:
                                gpt_resp = handler.get_gpt_response(item)
                                st.write(f"**ID:** {item_id}")
                                if gpt_resp:
                                    st.code(gpt_resp[:1000] + "..." if len(gpt_resp) > 1000 else gpt_resp)
                                st.divider()
                                shown += 1


if __name__ == "__main__":
    main()
