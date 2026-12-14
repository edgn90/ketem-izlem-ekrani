import io
import json
import os
import re
from datetime import datetime
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

st.set_page_config(
    page_title="İlçe Bazlı KETEM Temas Noktası İzlem Sistemi",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Minimalist arayüz, kompakt üst KPI şeridi, sekme görünümü ve sol menü hızlı erişim butonu
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.0rem;
            padding-bottom: 1.5rem;
        }
        .app-header {
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 0.55rem;
        }
        .app-header h1 {
            font-size: 1.35rem;
            font-weight: 700;
            color: #0f172a;
            margin: 0;
            padding: 0;
            line-height: 1.25;
        }
        .app-header span {
            font-size: 0.8rem;
            color: #64748b;
        }
        .kpi-strip {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 8px;
            margin-bottom: 0.65rem;
        }
        @media (max-width: 900px) {
            .kpi-strip {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }
        .kpi-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 7px;
            padding: 7px 11px;
            line-height: 1.25;
        }
        .kpi-total { border-top: 3px solid #475569; background: #f8fafc; }
        .kpi-hpv { border-top: 3px solid #eab308; background: #fefce8; }
        .kpi-mmg { border-top: 3px solid #ec4899; background: #fdf2f8; }
        .kpi-ggk { border-top: 3px solid #0284c7; background: #f0f9ff; }
        .kpi-full { border-top: 3px solid #059669; background: #ecfdf5; }
        .kpi-title {
            font-size: 0.74rem;
            font-weight: 600;
            color: #334155;
            margin-bottom: 2px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .kpi-main {
            font-size: 1.05rem;
            font-weight: 700;
            color: #0f172a;
        }
        .kpi-main small {
            font-size: 0.76rem;
            font-weight: 600;
            color: #475569;
        }
        .kpi-sub {
            font-size: 0.72rem;
            color: #475569;
            margin-top: 2px;
        }
        /* Sol panodaki en üst 'Durum ve Not Güncelle' butonunu büyüt */
        section[data-testid="stSidebar"] button[kind="primary"],
        section[data-testid="stSidebar"] div[data-testid="stBaseButton-primary"] > button {
            min-height: 3.3rem;
            font-size: 1.08rem;
            font-weight: 700;
            border-radius: 10px;
            letter-spacing: 0.2px;
        }
        /* Ana ekrandaki navigasyon çubuğunu sekme (tab) görünümüne getir */
        section:not([data-testid="stSidebar"]) div[data-testid="stRadio"] > div[role="radiogroup"] {
            border-bottom: 2px solid #e2e8f0;
            padding-bottom: 5px;
            gap: 10px;
            margin-top: 0.2rem;
            margin-bottom: 0.6rem;
        }
        section:not([data-testid="stSidebar"]) div[data-testid="stRadio"] > div[role="radiogroup"] label {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 7px;
            padding: 5px 13px;
            font-weight: 600;
            cursor: pointer;
        }
        section:not([data-testid="stSidebar"]) div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) {
            background-color: #0f766e;
            border-color: #0f766e;
            color: #ffffff;
        }
        section:not([data-testid="stSidebar"]) div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) p {
            color: #ffffff !important;
        }
        .screening-badge {
            padding: 6px 10px;
            border-radius: 6px;
            font-weight: 600;
            font-size: 0.9rem;
            margin-bottom: 8px;
            display: block;
        }
        .badge-serviks {
            background-color: #fef9c3;
            color: #854d0e;
            border-left: 4px solid #eab308;
        }
        .badge-mamografi {
            background-color: #fce7f3;
            color: #9d174d;
            border-left: 4px solid #ec4899;
        }
        .badge-kolorektal {
            background-color: #e0f2fe;
            color: #075985;
            border-left: 4px solid #0284c7;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# İsteğe bağlı ekip şifresi koruması (Secrets içinde APP_PASSWORD tanımlıysa aktif olur)
if hasattr(st, "secrets") and st.secrets.get("APP_PASSWORD"):
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False
    if not st.session_state.authenticated:
        st.subheader("KETEM Temas Noktası İzlem Sistemi")
        pwd = st.text_input("Ekip Erişim Şifresi", type="password")
        if st.button("Giriş Yap", type="primary"):
            if pwd == st.secrets["APP_PASSWORD"]:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Hatalı şifre girdiniz.")
        st.stop()

SHEET_TAB_NAME = "TEMAS NOKTALARI"
COLUMNS = [
    "KHHB",
    "İLÇE",
    "KETEM TEMAS",
    "GGK",
    "GGK_NOT",
    "HPV",
    "HPV_NOT",
    "MMG",
    "MMG_NOT",
    "EK_NOT",
]
STATUS_OPTIONS = ["VAR", "SÜREÇTE", "YOK"]
TAB_OPTIONS = [
    "İlçe Bazlı Durum Özeti",
    "Hastane / Temas Noktası Detayları",
    "Durum ve Not Güncelle",
    "Yeni Temas Noktası Ekle",
]
TR_DAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]

if "active_tab" not in st.session_state:
    st.session_state["active_tab"] = TAB_OPTIONS[0]


def go_to_edit_tab():
    st.session_state["active_tab"] = "Durum ve Not Güncelle"


# İstanbul 39 İlçe - Güncel KHHB (1-6) Eşleştirmesi
ILCE_KHHB_MAP = {
    "ADALAR": "KHHB 1",
    "KARTAL": "KHHB 1",
    "MALTEPE": "KHHB 1",
    "PENDİK": "KHHB 1",
    "SULTANBEYLİ": "KHHB 1",
    "TUZLA": "KHHB 1",
    "ATAŞEHİR": "KHHB 2",
    "BEYKOZ": "KHHB 2",
    "ÇEKMEKÖY": "KHHB 2",
    "KADIKÖY": "KHHB 2",
    "SANCAKTEPE": "KHHB 2",
    "ŞİLE": "KHHB 2",
    "ÜMRANİYE": "KHHB 2",
    "ÜSKÜDAR": "KHHB 2",
    "BAĞCILAR": "KHHB 3",
    "BAHÇELİEVLER": "KHHB 3",
    "BAKIRKÖY": "KHHB 3",
    "ESENLER": "KHHB 3",
    "GÜNGÖREN": "KHHB 3",
    "BEŞİKTAŞ": "KHHB 4",
    "BEYOĞLU": "KHHB 4",
    "EYÜPSULTAN": "KHHB 4",
    "KAĞITHANE": "KHHB 4",
    "SARIYER": "KHHB 4",
    "ŞİŞLİ": "KHHB 4",
    "ARNAVUTKÖY": "KHHB 5",
    "BAYRAMPAŞA": "KHHB 5",
    "FATİH": "KHHB 5",
    "GAZİOSMANPAŞA": "KHHB 5",
    "SULTANGAZİ": "KHHB 5",
    "ZEYTİNBURNU": "KHHB 5",
    "AVCILAR": "KHHB 6",
    "BAŞAKŞEHİR": "KHHB 6",
    "BEYLİKDÜZÜ": "KHHB 6",
    "BÜYÜKÇEKMECE": "KHHB 6",
    "ÇATALCA": "KHHB 6",
    "ESENYURT": "KHHB 6",
    "KÜÇÜKÇEKMECE": "KHHB 6",
    "SİLİVRİ": "KHHB 6",
}

# AccessionList Excel 'Kurum' -> TEMAS_NOKTALARI 'KETEM TEMAS' Eşleştirme Tablosu
EXPLICIT_KURUM_MAP = {
    "İSTANBUL PENDİK İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "PENDİK KETEM",
    "İSTANBUL ÜMRANİYE İLÇE SAĞLIK MÜDÜRLÜĞÜ DUDULLU SAĞLIKLI HAYAT MERKEZİ": "ÜMRANİYE KETEM",
    "İSTANBUL AVCILAR İLÇE SAĞLIK MÜDÜRLÜĞÜ AVCILAR KANSER ERKEN TEŞHİS TARAMA VE EĞİTİM MERKEZİ BİRİMİ": "AVCILAR KETEM",
    "İSTANBUL ESENYURT İLÇE SAĞLIK MÜDÜRLÜĞÜ": "ESENYURT KETEM",
    "İSTANBUL MALTEPE İLÇE SAĞLIK MÜDÜRLÜĞÜ AYDINEVLER SAĞLIKLI HAYAT MERKEZİ": "MALTEPE KETEM",
    "İSTANBUL SULTANGAZİ İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "SULTANGAZİ KETEM",
    "İSTANBUL BAĞCILAR İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "BAĞCILAR MERKEZ KETEM",
    "İSTANBUL KÜÇÜKÇEKMECE İLÇE SAĞLIK MÜDÜRLÜĞÜ KEMALPAŞA SAĞLIKLI HAYAT MERKEZİ": "KÜÇÜKÇEKMECE KEMALPAŞA KETEM",
    "İSTANBUL GAZİOSMANPAŞA İLÇE SAĞLIK MÜDÜRLÜĞÜ KANSER ERKEN TEŞHİS VE TARAMA BİRİMİ": "GAZİOSMANPAŞA KETEM",
    "İSTANBUL BAHÇELİEVLER İLÇE SAĞLIK MÜDÜRLÜĞÜ KANSER ERKEN TEŞHİS, TARAMA VE EĞİTİM BİRİMİ": "BAHÇELİEVLER KETEM",
    "İSTANBUL KÜÇÜKÇEKMECE İLÇE SAĞLIK MÜDÜRLÜĞÜİ ATAKENT 3.ETAP SAĞLIKLI HAYAT MERKEZİ": "KÜÇÜKÇEKMECE ATAKENT KETEM",
    "İSTANBUL BAĞCILAR İLÇE SAĞLIK MÜDÜRLÜĞÜ KİRAZLI SAĞLIKLI HAYAT MERKEZİ": "BAĞCILAR KİRAZLI KETEM",
    "İSTANBUL SULTANBEYLİ İLÇE SAĞLIK MÜDÜRLÜĞÜ FARABİ SAĞLIKLI HAYAT MERKEZİ": "SULTANBEYLİ FARABİ KETEM",
    "İSTANBUL BAŞAKŞEHİR İLÇE SAĞLIK MÜDÜRLÜĞÜ 14 NOLU SAĞLIKLI HAYAT MERKEZİ": "BAŞAKŞEHİR KETEM",
    "İSTANBUL BAKIRKÖY İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "BAKIRKÖY KETEM",
    "İSTANBUL ÜSKÜDAR İLÇE SAĞLIK MÜDÜRLÜĞÜ SAĞLIKLI HAYAT MERKEZİ": "ÜSKÜDAR KETEM",
    "İSTANBUL BEŞİKTAŞ İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "BEŞİKTAŞ KETEM",
    "İSTANBUL ÇEKMEKÖY İLÇE SAĞLIK MÜDÜRLÜĞÜ ÇAMLIK SAĞLIKLI HAYAT MERKEZİ": "ÇEKMEKÖY KETEM",
    "İSTANBUL FATİH İLÇE SAĞLIK MÜDÜRLÜĞÜ HIRKA-İ ŞERİF SAĞLIKLI HAYAT MERKEZİ": "FATİH HIRKA-İ ŞERİF KETEM",
    "İSTANBUL BAŞAKŞEHİR İLÇE SAĞLIK MÜDÜRLÜĞÜ BAHÇEŞEHİR KANSER ERKEN TEŞHİS TARAMA VE EĞİTİM BİRİMİ": "BAŞAKŞEHİR BAHÇEŞEHİR KETEM",
    "İSTANBUL KARTAL İLÇE SAĞLIK MÜDÜRLÜĞÜ YAKACIK SAĞLIKLI HAYAT MERKEZİ": "KARTAL KETEM",
    "İSTANBUL BÜYÜKÇEKMECE İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "BÜYÜKÇEKMECE KETEM",
    "İSTANBUL KAĞITHANE İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT BİRİMİ": "KAĞITHANE KETEM",
    "İSTANBUL EĞİTİM VE ARAŞTIRMA HASTANESİ SÜLEYMANİYE KADIN DOĞUM VE ÇOCUK HASTALIKLARI EK HİZMET B.": "SÜLEYMANİYE KADIN VE ÇOCUK HASTALIKLARI HASTANESİ",
    "İSTANBUL BEYLİKDÜZÜ İLÇE SAĞLIK MÜDÜRLÜĞÜ BEYLİKDÜZÜ SAĞLIKLI HAYAT MERKEZİ": "BEYLİKDÜZÜ KETEM",
    "İSTANBUL SİLİVRİ İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "SİLİVRİ KETEM",
    "İSTANBUL SULTANBEYLİ İLÇE SAĞLIK MÜDÜRLÜĞÜ DERVİŞ ALİ-HESNA CEYLAN SAĞLIKLI HAYAT MERKEZİ": "SULTANBEYLİ DERVİŞ ALİ HESNA CEYLAN KETEM",
    "T.C. SAĞLIK BAKANLIĞI İSTANBUL İSTİNYE DEVLET HASTANESİ": "İSTİNYE DEVLET HASTANESİ",
    "T.C. SAĞLIK BAKANLIĞI İSTANBUL PROF. DR. CEMİL TAŞCIOĞLU ŞEHİR HASTANESİ": "PROF. DR. CEMİL TAŞÇIOĞLU ŞEHİR HASTANESİ (OKMEYDANI)",
    "T.C. SAĞLIK BAKANLIĞI MARMARA ÜNİVERSİTESİ PENDİK EĞİTİM VE ARAŞTIRMA HASTANESİ": "MARMARA ÜNİVERSİTESİ İSTANBUL PENDİK EĞİTİM VE ARAŞTIRMA HASTANESİ",
    "İSTANBUL ARNAVUTKÖY İLÇE SAĞLIK MÜDÜRLÜĞÜ MERKEZ SAĞLIKLI HAYAT MERKEZİ": "ARNAVUTKÖY MERKEZ SAĞLIKLI HAYAT MERKEZİ",
    "İSTANBUL BAYRAMPAŞA İLÇE SAĞLIK MÜDÜRLÜĞÜ SAĞLIKLI HAYAT MERKEZİ": "BAYRAMPAŞA SAĞLIKLI HAYAT MERKEZİ",
    "İSTANBUL EYÜPSULTAN İLÇE SAĞLIK MÜDÜRLÜĞÜ SAĞLIKLI HAYAT MERKEZİ": "EYÜPSULTAN SAĞLIKLI HAYAT MERKEZİ",
}


def tr_upper(text: str) -> str:
    return str(text).replace("i", "İ").replace("ı", "I").upper().strip()


def clean_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", tr_upper(text)).strip()


def slugify_filename(text: str) -> str:
    tr_map = str.maketrans("İıĞğÜüŞşÖöÇç ", "IiGgUuSsOoCc_")
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", str(text).translate(tr_map))
    return cleaned or "Tum_Liste"


def extract_sheet_id(url_or_id: str) -> str:
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url_or_id)
    return match.group(1) if match else url_or_id.strip()


def is_active(val: str) -> bool:
    return tr_upper(val) == "VAR"


def calc_pct(part: int, whole: int) -> int:
    return round(part / whole * 100) if whole > 0 else 0


def detect_unit_type(row: pd.Series) -> str:
    kurum = tr_upper(row.get("KETEM TEMAS", ""))
    ek_not = tr_upper(row.get("EK_NOT", ""))
    if kurum.endswith("KETEM") or "İLÇE KETEM MERKEZİ" in ek_not:
        return "İlçe KETEM"
    return "Hastane Temas Noktası"


def normalize_rows(rows: list) -> pd.DataFrame:
    if len(rows) < 2:
        return pd.DataFrame(columns=["_sheet_row"] + COLUMNS + ["BIRIM_TURU"])

    records = []
    for idx, row in enumerate(rows[1:], start=2):
        padded = (row + [""] * 10)[:10]
        if not any(cell.strip() for cell in padded):
            continue
        records.append([idx] + [c.strip() for c in padded])

    df = pd.DataFrame(records, columns=["_sheet_row"] + COLUMNS)
    df["KHHB"] = df["KHHB"].replace("", pd.NA).ffill().fillna("BELİRTİLMEMİŞ").apply(tr_upper)
    df["İLÇE"] = df["İLÇE"].replace("", pd.NA).ffill().fillna("BELİRTİLMEMİŞ").apply(tr_upper)

    for col in ["GGK", "HPV", "MMG"]:
        df[col] = df[col].apply(
            lambda x: "VAR"
            if tr_upper(x).startswith("VAR")
            else (tr_upper(x) if tr_upper(x) in STATUS_OPTIONS else "YOK")
        )

    df["BIRIM_TURU"] = df.apply(detect_unit_type, axis=1)
    return df


def parse_accession_excel(file_bytes: bytes, temas_names: list[str]) -> dict | None:
    """Yüklenen AccessionList Excel dosyasından kişisel verileri ayıklayarak birim bazlı günlük çekim sayılarını hesaplar."""
    xls = pd.ExcelFile(io.BytesIO(file_bytes))
    raw_df = pd.read_excel(xls, sheet_name=xls.sheet_names[0])

    required_cols = {"Kurum", "Kayıt Tarihi"}
    if not required_cols.issubset(set(raw_df.columns)):
        return None

    # Kişisel tanımlayıcıları (Hasta Adı Soyadı, Hasta Yaşı, Doktor vb.) okuma anında dışarıda bırak
    keep_cols = ["Kurum", "Kayıt Tarihi"] + (["İptal Tarihi"] if "İptal Tarihi" in raw_df.columns else [])
    df_clean = raw_df[keep_cols].copy()
    del raw_df

    if "İptal Tarihi" in df_clean.columns:
        cancelled_count = int(df_clean["İptal Tarihi"].notna().sum())
        df_clean = df_clean[df_clean["İptal Tarihi"].isna()].copy()
    else:
        cancelled_count = 0

    df_clean["Kayıt Tarihi"] = pd.to_datetime(df_clean["Kayıt Tarihi"], errors="coerce")
    df_clean = df_clean.dropna(subset=["Kurum", "Kayıt Tarihi"])
    if df_clean.empty:
        return None

    df_clean["Tarih"] = df_clean["Kayıt Tarihi"].dt.date
    unique_dates = sorted(df_clean["Tarih"].unique())
    date_labels = {
        d: f"{d.strftime('%d.%m')} {TR_DAYS[d.weekday()]}"
        for d in unique_dates
    }

    temas_norm_set = {clean_spaces(t) for t in temas_names}

    def resolve_target(kurum_val: str) -> str:
        k_clean = clean_spaces(kurum_val)
        if k_clean in EXPLICIT_KURUM_MAP:
            return clean_spaces(EXPLICIT_KURUM_MAP[k_clean])
        k_no_tc = re.sub(r"^T\.C\.\s*SAĞLIK\s*BAKANLIĞI\s*", "", k_clean).strip()
        if k_no_tc in temas_norm_set:
            return k_no_tc
        k_no_ist = re.sub(r"^İSTANBUL\s+", "", k_no_tc).strip()
        if k_no_ist in temas_norm_set:
            return k_no_ist
        m_ilce = re.match(r"^İSTANBUL\s+([A-ZÇĞİÖŞÜ]+)\s+İLÇE\s+SAĞLIK\s+MÜDÜRLÜĞÜ", k_clean)
        if m_ilce:
            cand = f"{m_ilce.group(1)} KETEM"
            if cand in temas_norm_set:
                return cand
        return k_no_tc

    df_clean["TARGET_KEY"] = df_clean["Kurum"].apply(resolve_target)

    pivot = (
        df_clean.groupby(["TARGET_KEY", "Tarih"])
        .size()
        .unstack(fill_value=0)
        .reindex(columns=unique_dates, fill_value=0)
    )
    pivot["Haftalık Toplam"] = pivot.sum(axis=1)
    pivot = pivot.rename(columns=date_labels)

    ordered_cols = [date_labels[d] for d in unique_dates] + ["Haftalık Toplam"]
    counts_by_key = pivot[ordered_cols].to_dict(orient="index")

    return {
        "date_cols": [date_labels[d] for d in unique_dates],
        "all_cols": ordered_cols,
        "counts_by_key": counts_by_key,
        "valid_count": len(df_clean),
        "cancelled_count": cancelled_count,
        "date_range": f"{unique_dates[0].strftime('%d.%m.%Y')} - {unique_dates[-1].strftime('%d.%m.%Y')}",
    }


def get_dynamic_khhb_map(df: pd.DataFrame) -> dict:
    dynamic_map = dict(ILCE_KHHB_MAP)
    if not df.empty:
        for _, row in df[["İLÇE", "KHHB"]].drop_duplicates().iterrows():
            if row["İLÇE"] and row["KHHB"] and row["KHHB"] != "BELİRTİLMEMİŞ":
                dynamic_map[row["İLÇE"]] = row["KHHB"]
    return dynamic_map


def get_gspread_client(creds_dict: dict):
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)


@st.cache_data(ttl=20)
def load_via_gspread(sheet_id: str, tab_name: str, creds_json_str: str) -> pd.DataFrame:
    creds_dict = json.loads(creds_json_str)
    client = get_gspread_client(creds_dict)
    ws = client.open_by_key(sheet_id).worksheet(tab_name)
    rows = ws.get_all_values()
    return normalize_rows(rows)


@st.cache_data(ttl=20)
def load_via_public_csv(sheet_id: str, tab_name: str) -> pd.DataFrame:
    csv_url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?"
        f"tqx=out:csv&sheet={tab_name.replace(' ', '%20')}"
    )
    raw = pd.read_csv(csv_url, header=None, dtype=str).fillna("")
    return normalize_rows(raw.values.tolist())


def build_district_summary(
    filtered_df: pd.DataFrame,
    khhb_map: dict,
    selected_khhb: str,
    selected_ilce: str,
    include_empty_districts: bool,
) -> pd.DataFrame:
    base_rows = [
        {"KHHB": khhb, "İLÇE": ilce}
        for ilce, khhb in sorted(khhb_map.items(), key=lambda x: (x[1], x[0]))
    ]
    base_df = pd.DataFrame(base_rows)

    if selected_khhb != "Tümü":
        base_df = base_df[base_df["KHHB"] == selected_khhb]
    if selected_ilce != "Tümü":
        base_df = base_df[base_df["İLÇE"] == selected_ilce]

    summary_cols = [
        "KHHB",
        "İLÇE",
        "Toplam Birim",
        "İlçe KETEM",
        "Hastane",
        "🎗️ Serviks (HPV) Aktif",
        "🎀 Mamografi (MMG) Aktif",
        "🧬 Kolorektal (GGK) Aktif",
        "🟢 Tam Aktif (3/3)",
    ]

    if filtered_df.empty:
        if include_empty_districts:
            for col in summary_cols[2:]:
                base_df[col] = 0
            return base_df[summary_cols]
        return pd.DataFrame(columns=summary_cols)

    agg_df = (
        filtered_df.assign(
            _is_ketem=filtered_df["BIRIM_TURU"] == "İlçe KETEM",
            _is_hosp=filtered_df["BIRIM_TURU"] == "Hastane Temas Noktası",
            _hpv=filtered_df["HPV"].apply(is_active),
            _mmg=filtered_df["MMG"].apply(is_active),
            _ggk=filtered_df["GGK"].apply(is_active),
            _full=filtered_df["HPV"].apply(is_active)
            & filtered_df["MMG"].apply(is_active)
            & filtered_df["GGK"].apply(is_active),
        )
        .groupby(["KHHB", "İLÇE"], as_index=False)
        .agg(
            **{
                "Toplam Birim": ("KETEM TEMAS", "count"),
                "İlçe KETEM": ("_is_ketem", "sum"),
                "Hastane": ("_is_hosp", "sum"),
                "🎗️ Serviks (HPV) Aktif": ("_hpv", "sum"),
                "🎀 Mamografi (MMG) Aktif": ("_mmg", "sum"),
                "🧬 Kolorektal (GGK) Aktif": ("_ggk", "sum"),
                "🟢 Tam Aktif (3/3)": ("_full", "sum"),
            }
        )
    )

    if include_empty_districts:
        merged = base_df.merge(agg_df, on=["KHHB", "İLÇE"], how="left").fillna(0)
        int_cols = summary_cols[2:]
        merged[int_cols] = merged[int_cols].astype(int)
        return merged.sort_values(["KHHB", "İLÇE"])

    return agg_df.sort_values(["KHHB", "İLÇE"])


def style_summary_table(df_sum: pd.DataFrame):
    if df_sum.empty:
        return df_sum
    return (
        df_sum.style
        .set_properties(subset=["🎗️ Serviks (HPV) Aktif"], **{"background-color": "#fef9c3", "color": "#713f12", "font-weight": "600"})
        .set_properties(subset=["🎀 Mamografi (MMG) Aktif"], **{"background-color": "#fce7f3", "color": "#831843", "font-weight": "600"})
        .set_properties(subset=["🧬 Kolorektal (GGK) Aktif"], **{"background-color": "#e0f2fe", "color": "#0c4a6e", "font-weight": "600"})
        .set_properties(subset=["🟢 Tam Aktif (3/3)"], **{"background-color": "#d1fae5", "color": "#064e3b", "font-weight": "600"})
    )


def style_detail_table(df_det: pd.DataFrame):
    if df_det.empty:
        return df_det
    return (
        df_det.style
        .set_properties(subset=["🎗️ Serviks (HPV) Durum", "🎗️ Serviks (HPV) Notu"], **{"background-color": "#fefce8", "color": "#713f12"})
        .set_properties(subset=["🎀 Mamografi (MMG) Durum", "🎀 Mamografi (MMG) Notu"], **{"background-color": "#fdf2f8", "color": "#831843"})
        .set_properties(subset=["🧬 Kolorektal (GGK) Durum", "🧬 Kolorektal (GGK) Notu"], **{"background-color": "#f0f9ff", "color": "#0c4a6e"})
    )


def find_unicode_fonts() -> tuple[str | None, str | None]:
    regular_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    try:
        import matplotlib

        mpl_ttf = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
        regular_candidates.insert(0, os.path.join(mpl_ttf, "DejaVuSans.ttf"))
        bold_candidates.insert(0, os.path.join(mpl_ttf, "DejaVuSans-Bold.ttf"))
    except Exception:
        pass

    reg_path = next((p for p in regular_candidates if os.path.exists(p)), None)
    bold_path = next((p for p in bold_candidates if os.path.exists(p)), reg_path)
    return reg_path, bold_path


def build_excel_bytes(
    filtered_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    filter_desc: str,
    weekly_scans: dict | None = None,
) -> bytes | None:
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return None

    wb = openpyxl.Workbook()

    # --- Sayfa 1: Filtrelenmiş Hastane / Temas Noktası Detayları ---
    ws = wb.active
    ws.title = "TEMAS_NOKTALARI"

    extra_cols = weekly_scans["all_cols"] if weekly_scans else []
    total_cols_count = 12 + len(extra_cols)
    last_col_letter = get_column_letter(total_cols_count)

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    meta_font = Font(name="Calibri", size=10, italic=True, color="475569")
    header_fill = PatternFill("solid", fgColor="0F766E")
    day_header_fill = PatternFill("solid", fgColor="1E3A8A")
    tot_header_fill = PatternFill("solid", fgColor="0F172A")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    tot_col_fill = PatternFill("solid", fgColor="EEF2FF")
    summary_row_fill = PatternFill("solid", fgColor="E2E8F0")

    status_styles = {
        "VAR": (
            PatternFill("solid", fgColor="DCFCE7"),
            Font(name="Calibri", size=10, bold=True, color="166534"),
        ),
        "SÜREÇTE": (
            PatternFill("solid", fgColor="FEF3C7"),
            Font(name="Calibri", size=10, bold=True, color="92400E"),
        ),
        "YOK": (
            PatternFill("solid", fgColor="FEE2E2"),
            Font(name="Calibri", size=10, bold=True, color="991B1B"),
        ),
    }

    thin_side = Side(style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws["A1"] = "İSTANBUL İLÇE BAZLI KETEM VE HASTANE TEMAS NOKTALARI DURUM RAPORU"
    ws["A1"].font = title_font
    ws.merge_cells(f"A1:{last_col_letter}1")

    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    mmg_var = int((filtered_df["MMG"] == "VAR").sum())
    mmg_sur = int((filtered_df["MMG"] == "SÜREÇTE").sum())
    mmg_yok = int((filtered_df["MMG"] == "YOK").sum())
    hpv_var = int((filtered_df["HPV"] == "VAR").sum())
    hpv_sur = int((filtered_df["HPV"] == "SÜREÇTE").sum())
    hpv_yok = int((filtered_df["HPV"] == "YOK").sum())
    ggk_var = int((filtered_df["GGK"] == "VAR").sum())
    ggk_sur = int((filtered_df["GGK"] == "SÜREÇTE").sum())
    ggk_yok = int((filtered_df["GGK"] == "YOK").sum())

    meta_text = (
        f"Rapor Tarihi: {now_str}  |  Filtre: {filter_desc}  |  Listelenen Birim: {len(filtered_df)}  |  "
        f"Mamografi (VAR:{mmg_var} / SÜREÇTE:{mmg_sur} / YOK:{mmg_yok})  |  "
        f"Serviks-HPV (VAR:{hpv_var} / SÜREÇTE:{hpv_sur} / YOK:{hpv_yok})  |  "
        f"Kolorektal-GGK (VAR:{ggk_var} / SÜREÇTE:{ggk_sur} / YOK:{ggk_yok})"
    )
    if weekly_scans:
        meta_text += f"  |  Haftalık Çekim Dönemi: {weekly_scans['date_range']}"

    ws["A2"] = meta_text
    ws["A2"].font = meta_font
    ws.merge_cells(f"A2:{last_col_letter}2")

    base_headers = [
        "Sıra",
        "KHHB",
        "İLÇE",
        "Birim Türü",
        "Kurum / Temas Noktası",
        "Mamografi (MMG) Durum",
        "Mamografi (MMG) Notu",
        "Serviks (HPV) Durum",
        "Serviks (HPV) Notu",
        "Kolorektal (GGK) Durum",
        "Kolorektal (GGK) Notu",
        "Ek Koordinasyon Notu",
    ]
    headers = base_headers + extra_cols

    header_row = 4
    ws.row_dimensions[header_row].height = 28
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=h_text)
        if col_idx > 12:
            cell.fill = tot_header_fill if col_idx == total_cols_count else day_header_fill
        else:
            cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border

    extra_totals = [0] * len(extra_cols)

    for idx, (_, r) in enumerate(filtered_df.iterrows(), start=1):
        row_num = header_row + idx
        unit_extra_vals = []
        if weekly_scans:
            unit_counts = weekly_scans["counts_by_key"].get(clean_spaces(r["KETEM TEMAS"]), {})
            for e_i, col_name in enumerate(extra_cols):
                v = int(unit_counts.get(col_name, 0))
                unit_extra_vals.append(v)
                extra_totals[e_i] += v

        row_vals = [
            idx,
            r["KHHB"],
            r["İLÇE"],
            r["BIRIM_TURU"],
            r["KETEM TEMAS"],
            r["MMG"],
            r["MMG_NOT"],
            r["HPV"],
            r["HPV_NOT"],
            r["GGK"],
            r["GGK_NOT"],
            r["EK_NOT"],
        ] + unit_extra_vals

        base_fill = zebra_fill if idx % 2 == 0 else white_fill
        max_lines = 1
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=row_num, column=col_idx, value=val)
            cell.border = cell_border
            if col_idx in (6, 8, 10):
                st_key = tr_upper(val)
                fill_obj, font_obj = status_styles.get(st_key, (base_fill, Font(name="Calibri", size=10)))
                cell.fill = fill_obj
                cell.font = font_obj
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (1, 2):
                cell.fill = base_fill
                cell.font = Font(name="Calibri", size=10)
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx > 12:
                is_tot_col = (col_idx == total_cols_count)
                cell.fill = tot_col_fill if is_tot_col else base_fill
                cell.font = Font(
                    name="Calibri",
                    size=10,
                    bold=is_tot_col or (isinstance(val, int) and val > 0),
                    color="1E3A8A" if (is_tot_col and val > 0) else ("0F172A" if val > 0 else "94A3B8"),
                )
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.number_format = "#,##0"
            else:
                cell.fill = base_fill
                cell.font = Font(name="Calibri", size=10, bold=(col_idx == 5))
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                if val:
                    approx_lines = max(1, (len(str(val)) // 38) + 1)
                    max_lines = max(max_lines, approx_lines)
        ws.row_dimensions[row_num].height = max(22, min(90, max_lines * 15))

    # Haftalık çekim verisi yüklüyse en alta TOPLAM satırı ekle
    if weekly_scans and not filtered_df.empty:
        tot_row_num = header_row + len(filtered_df) + 1
        ws.row_dimensions[tot_row_num].height = 24
        for col_idx in range(1, total_cols_count + 1):
            c = ws.cell(row=tot_row_num, column=col_idx)
            c.fill = summary_row_fill
            c.border = cell_border
            c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            if col_idx == 5:
                c.value = f"LİSTELENEN BİRİMLER TOPLAMI ({len(filtered_df)} Birim)"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx > 12:
                c.value = extra_totals[col_idx - 13]
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.number_format = "#,##0"

    base_widths = [6, 10, 16, 22, 42, 16, 36, 16, 36, 16, 36, 34]
    extra_widths = [12] * max(0, len(extra_cols) - 1) + ([15] if extra_cols else [])
    for i, w in enumerate(base_widths + extra_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:{last_col_letter}{header_row + len(filtered_df)}"

    # --- Sayfa 2: İlçe Özeti ---
    ws2 = wb.create_sheet(title="ILCE_OZETI")
    clean_sum_cols = [
        c.replace("🎗️ ", "").replace("🎀 ", "").replace("🧬 ", "").replace("🟢 ", "")
        for c in summary_df.columns
    ]
    ws2.row_dimensions[1].height = 26
    for col_idx, h_text in enumerate(clean_sum_cols, start=1):
        c = ws2.cell(row=1, column=col_idx, value=h_text)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = cell_border

    for r_idx, (_, r) in enumerate(summary_df.iterrows(), start=2):
        for c_idx, val in enumerate(r.tolist(), start=1):
            c = ws2.cell(row=r_idx, column=c_idx, value=val)
            c.border = cell_border
            c.font = Font(name="Calibri", size=10)
            c.alignment = Alignment(horizontal="center" if c_idx != 2 else "left", vertical="center")

    sum_widths = [10, 18, 14, 14, 14, 22, 24, 24, 18]
    for i, w in enumerate(sum_widths, start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A2"

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def build_pdf_bytes(
    filtered_df: pd.DataFrame,
    filter_desc: str,
    weekly_scans: dict | None = None,
) -> bytes | None:
    try:
        from fpdf import FPDF
    except ImportError:
        return None

    reg_font, bold_font = find_unicode_fonts()
    extra_cols = weekly_scans["all_cols"] if weekly_scans else []

    class KetemPDF(FPDF):
        def __init__(self, f_desc: str, stats_line: str, day_cols: list[str]):
            super().__init__(orientation="L", unit="mm", format="A4")
            self.f_desc = f_desc
            self.stats_line = stats_line
            self.day_cols = day_cols
            self.has_unicode = bool(reg_font)
            if self.has_unicode:
                self.add_font("DejaVu", "", reg_font, uni=True)
                self.add_font("DejaVu", "B", bold_font or reg_font, uni=True)
                self.base_font = "DejaVu"
            else:
                self.base_font = "Arial"

            # A4 Yatay toplam kullanılabilir genişlik: 297 - 16 = 281 mm
            if self.day_cols:
                n_days = max(0, len(self.day_cols) - 1)
                day_w = 10.5 if n_days <= 6 else 9.0
                tot_w = 12.5
                fixed_left = 7.0 + 13.0 + 21.0 + 17.0 + 14.5 + 14.5 + 14.5
                rem_w = 281.0 - fixed_left - (n_days * day_w + tot_w)
                kurum_w = round(rem_w * 0.46, 1)
                note_w = round(281.0 - fixed_left - kurum_w - (n_days * day_w + tot_w), 1)
                self.col_widths = [7.0, 13.0, 21.0, 17.0, kurum_w, 14.5, 14.5, 14.5, note_w] + [day_w] * n_days + [tot_w]
            else:
                self.col_widths = [8.0, 14.0, 24.0, 22.0, 62.0, 17.0, 17.0, 17.0, 100.0]

        def safe_txt(self, text: str) -> str:
            s = str(text or "").strip()
            if self.has_unicode:
                return s
            tr_map = str.maketrans("İıĞğÜüŞşÖöÇç", "IiGgUuSsOoCc")
            return s.translate(tr_map)

        def header(self):
            self.set_font(self.base_font, "B", 11)
            self.set_text_color(15, 23, 42)
            self.cell(
                0,
                6,
                self.safe_txt("İSTANBUL İLÇE BAZLI KETEM VE HASTANE TEMAS NOKTALARI DURUM RAPORU"),
                ln=1,
                align="L",
            )

            self.set_font(self.base_font, "", 7.5)
            self.set_text_color(71, 85, 105)
            now_s = datetime.now().strftime("%d.%m.%Y %H:%M")
            self.cell(0, 4.5, self.safe_txt(f"Rapor Tarihi: {now_s}  |  Filtre: {self.f_desc}"), ln=1, align="L")
            self.cell(0, 4.5, self.safe_txt(self.stats_line), ln=1, align="L")
            self.ln(1.5)

            base_headers = [
                "No",
                "KHHB",
                "İlçe",
                "Tür",
                "Kurum / Temas Noktası",
                "MMG",
                "HPV",
                "GGK",
                "Tarama ve Saha Notları",
            ]
            hdr_h = 8.5 if self.day_cols else 6.5
            y0 = self.get_y()
            x0 = self.get_x()
            cur_x = x0

            for idx, h_title in enumerate(base_headers):
                w = self.col_widths[idx]
                self.set_fill_color(15, 118, 110)
                self.set_draw_color(203, 213, 225)
                self.rect(cur_x, y0, w, hdr_h, style="DF")
                self.set_text_color(255, 255, 255)
                self.set_font(self.base_font, "B", 7.2)
                self.set_xy(cur_x, y0 + (hdr_h - 4.0) / 2.0)
                self.cell(w, 4.0, self.safe_txt(h_title), border=0, align="C")
                cur_x += w

            if self.day_cols:
                for e_i, col_label in enumerate(self.day_cols):
                    w = self.col_widths[len(base_headers) + e_i]
                    is_tot = (e_i == len(self.day_cols) - 1)
                    self.set_fill_color(*((15, 23, 42) if is_tot else (30, 58, 138)))
                    self.set_draw_color(203, 213, 225)
                    self.rect(cur_x, y0, w, hdr_h, style="DF")
                    self.set_text_color(255, 255, 255)
                    self.set_font(self.base_font, "B", 6.4)
                    parts = ["Haftalık", "Toplam"] if is_tot else col_label.split(" ")
                    self.set_xy(cur_x, y0 + 0.8)
                    self.cell(w, 3.3, self.safe_txt(parts[0]), border=0, align="C")
                    if len(parts) > 1:
                        self.set_xy(cur_x, y0 + 4.3)
                        self.cell(w, 3.3, self.safe_txt(parts[1]), border=0, align="C")
                    cur_x += w

            self.set_xy(x0, y0 + hdr_h)

        def footer(self):
            self.set_y(-10)
            self.set_font(self.base_font, "", 7)
            self.set_text_color(100, 116, 139)
            self.cell(0, 5, self.safe_txt(f"Sayfa {self.page_no()}"), align="R")

    mmg_var = int((filtered_df["MMG"] == "VAR").sum())
    mmg_sur = int((filtered_df["MMG"] == "SÜREÇTE").sum())
    mmg_yok = int((filtered_df["MMG"] == "YOK").sum())
    hpv_var = int((filtered_df["HPV"] == "VAR").sum())
    hpv_sur = int((filtered_df["HPV"] == "SÜREÇTE").sum())
    hpv_yok = int((filtered_df["HPV"] == "YOK").sum())
    ggk_var = int((filtered_df["GGK"] == "VAR").sum())
    ggk_sur = int((filtered_df["GGK"] == "SÜREÇTE").sum())
    ggk_yok = int((filtered_df["GGK"] == "YOK").sum())

    stats_summary = (
        f"Listelenen Birim: {len(filtered_df)}   |   "
        f"Mamografi (MMG): VAR {mmg_var} / SÜREÇTE {mmg_sur} / YOK {mmg_yok}   |   "
        f"Serviks (HPV): VAR {hpv_var} / SÜREÇTE {hpv_sur} / YOK {hpv_yok}   |   "
        f"Kolorektal (GGK): VAR {ggk_var} / SÜREÇTE {ggk_sur} / YOK {ggk_yok}"
    )
    if weekly_scans:
        stats_summary += f"   |   Haftalık Çekim: {weekly_scans['date_range']}"

    pdf = KetemPDF(filter_desc, stats_summary, extra_cols)
    pdf.set_margins(8, 8, 8)
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    line_h = 3.8
    font_sz = 6.7 if extra_cols else 7.0

    def estimate_lines(text: str, width_mm: float) -> int:
        if not text:
            return 1
        usable_w = max(4.0, width_mm - 2.0)
        lines = 0
        for para in text.split("\n"):
            w = pdf.get_string_width(para)
            lines += max(1, int(w / usable_w) + 1)
        return lines

    status_rgb = {
        "VAR": ((220, 252, 231), (22, 101, 52)),
        "SÜREÇTE": ((254, 243, 199), (146, 64, 14)),
        "YOK": ((254, 226, 226), (153, 27, 27)),
    }

    extra_totals = [0] * len(extra_cols)

    for idx, (_, r) in enumerate(filtered_df.iterrows(), start=1):
        tur_short = "İlçe KETEM" if r["BIRIM_TURU"] == "İlçe KETEM" else "Hastane"
        note_parts = []
        if str(r["MMG_NOT"]).strip():
            note_parts.append(f"[MMG] {str(r['MMG_NOT']).strip()}")
        if str(r["HPV_NOT"]).strip():
            note_parts.append(f"[HPV] {str(r['HPV_NOT']).strip()}")
        if str(r["GGK_NOT"]).strip():
            note_parts.append(f"[GGK] {str(r['GGK_NOT']).strip()}")
        if str(r["EK_NOT"]).strip():
            note_parts.append(f"[Ek] {str(r['EK_NOT']).strip()}")
        combined_note = pdf.safe_txt(" | ".join(note_parts) if note_parts else "-")

        kurum_txt = pdf.safe_txt(r["KETEM TEMAS"])
        ilce_txt = pdf.safe_txt(r["İLÇE"])

        pdf.set_font(pdf.base_font, "", font_sz)
        l_kurum = estimate_lines(kurum_txt, pdf.col_widths[4])
        l_ilce = estimate_lines(ilce_txt, pdf.col_widths[2])
        l_note = estimate_lines(combined_note, pdf.col_widths[8])
        max_l = max(1, l_kurum, l_ilce, l_note)
        row_h = max(5.8, max_l * line_h + 1.2)

        if pdf.get_y() + row_h > pdf.h - 12:
            pdf.add_page()

        x_start = pdf.get_x()
        y_start = pdf.get_y()

        bg = (248, 250, 252) if idx % 2 == 0 else (255, 255, 255)
        cells = [
            (str(idx), "C", False, bg, (15, 23, 42)),
            (pdf.safe_txt(r["KHHB"]), "C", False, bg, (15, 23, 42)),
            (ilce_txt, "L", False, bg, (15, 23, 42)),
            (pdf.safe_txt(tur_short), "C", False, bg, (51, 65, 85)),
            (kurum_txt, "L", True, bg, (15, 23, 42)),
            (pdf.safe_txt(r["MMG"]), "C", True, *status_rgb.get(tr_upper(r["MMG"]), (bg, (15, 23, 42)))),
            (pdf.safe_txt(r["HPV"]), "C", True, *status_rgb.get(tr_upper(r["HPV"]), (bg, (15, 23, 42)))),
            (pdf.safe_txt(r["GGK"]), "C", True, *status_rgb.get(tr_upper(r["GGK"]), (bg, (15, 23, 42)))),
            (combined_note, "L", False, bg, (51, 65, 85)),
        ]

        if weekly_scans:
            unit_counts = weekly_scans["counts_by_key"].get(clean_spaces(r["KETEM TEMAS"]), {})
            for e_i, col_name in enumerate(extra_cols):
                v = int(unit_counts.get(col_name, 0))
                extra_totals[e_i] += v
                is_tot = (e_i == len(extra_cols) - 1)
                c_bg = (238, 242, 255) if is_tot else bg
                c_fg = (30, 58, 138) if (is_tot and v > 0) else ((15, 23, 42) if v > 0 else (148, 163, 184))
                cells.append((str(v), "C", is_tot or v > 0, c_bg, c_fg))

        cur_x = x_start
        for c_i, (txt, align, is_bold, fill_c, txt_c) in enumerate(cells):
            w = pdf.col_widths[c_i]
            pdf.set_fill_color(*fill_c)
            pdf.set_draw_color(203, 213, 225)
            pdf.rect(cur_x, y_start, w, row_h, style="DF")

            pdf.set_font(pdf.base_font, "B" if is_bold else "", font_sz)
            pdf.set_text_color(*txt_c)

            if c_i in (2, 4, 8):
                pdf.set_xy(cur_x + 1.0, y_start + 0.6)
                pdf.multi_cell(w - 2.0, line_h, txt, border=0, align=align)
            else:
                pdf.set_xy(cur_x, y_start + (row_h - line_h) / 2.0)
                pdf.cell(w, line_h, txt, border=0, align=align)

            cur_x += w

        pdf.set_xy(x_start, y_start + row_h)

    # Haftalık çekim verisi yüklüyse PDF tablosunun en altına TOPLAM satırı ekle
    if weekly_scans and not filtered_df.empty:
        tot_h = 6.5
        if pdf.get_y() + tot_h > pdf.h - 12:
            pdf.add_page()
        x_start = pdf.get_x()
        y_start = pdf.get_y()
        left_span_w = sum(pdf.col_widths[:9])

        pdf.set_fill_color(226, 232, 240)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x_start, y_start, left_span_w, tot_h, style="DF")
        pdf.set_font(pdf.base_font, "B", 7.0)
        pdf.set_text_color(15, 23, 42)
        pdf.set_xy(x_start, y_start + (tot_h - line_h) / 2.0)
        pdf.cell(
            left_span_w - 2.0,
            line_h,
            pdf.safe_txt(f"LİSTELENEN BİRİMLER TOPLAMI ({len(filtered_df)} Birim)"),
            border=0,
            align="R",
        )

        cur_x = x_start + left_span_w
        for e_i, tot_val in enumerate(extra_totals):
            w = pdf.col_widths[9 + e_i]
            is_tot = (e_i == len(extra_totals) - 1)
            pdf.set_fill_color(*((219, 234, 254) if is_tot else (226, 232, 240)))
            pdf.rect(cur_x, y_start, w, tot_h, style="DF")
            pdf.set_font(pdf.base_font, "B", 6.8)
            pdf.set_text_color(*((30, 58, 138) if is_tot else (15, 23, 42)))
            pdf.set_xy(cur_x, y_start + (tot_h - line_h) / 2.0)
            pdf.cell(w, line_h, str(tot_val), border=0, align="C")
            cur_x += w

        pdf.set_xy(x_start, y_start + tot_h)

    raw_out = pdf.output(dest="S")
    return raw_out.encode("latin1") if isinstance(raw_out, str) else bytes(raw_out)


# --- YAN MENÜ EN ÜST: HIZLI DURUM VE NOT GÜNCELLE BUTONU ---
st.sidebar.button(
    "✏️ Durum ve Not Güncelle",
    type="primary",
    use_container_width=True,
    key="sidebar_edit_btn",
    on_click=go_to_edit_tab,
)

st.sidebar.divider()

# --- YAN MENÜ: HAFTALIK ÇEKİM LİSTESİ (EXCEL) YÜKLEME ---
st.sidebar.header("Haftalık Çekim Listesi (Excel)")
uploaded_accession = st.sidebar.file_uploader(
    "AccessionList Excel Yükle (.xlsx)",
    type=["xlsx", "xls"],
    key="weekly_accession_uploader",
    help="İndirilecek Excel ve PDF raporlarının en sağına o haftaki günlük çekim sayıları eklenir.",
)

st.sidebar.divider()

# --- YAN MENÜ: GOOGLE SHEETS BAĞLANTI YÖNETİMİ ---
st.sidebar.header("Google Sheets Bağlantısı")

has_secrets_url = hasattr(st, "secrets") and bool(st.secrets.get("SHEET_URL"))
has_secrets_gcp = hasattr(st, "secrets") and ("gcp_service_account" in st.secrets)

default_url = st.secrets.get("SHEET_URL", "") if has_secrets_url else ""
sheet_input = st.sidebar.text_input(
    "Google E-Tablo Linki veya ID",
    value=default_url,
    placeholder="https://docs.google.com/spreadsheets/d/...",
)

auth_mode = st.sidebar.radio(
    "Bağlantı Modu",
    ["Tam Entegrasyon (Okuma + Not Kaydetme)", "Hızlı İzleme (Salt Okunur Link)"],
    index=0 if has_secrets_gcp else 1,
)

creds_dict = None
if auth_mode == "Tam Entegrasyon (Okuma + Not Kaydetme)":
    if has_secrets_gcp:
        creds_dict = dict(st.secrets["gcp_service_account"])
        st.sidebar.success("Servis hesabı Secrets üzerinden aktif.")
    else:
        uploaded_json = st.sidebar.file_uploader(
            "Service Account JSON Dosyası", type=["json"]
        )
        if uploaded_json is not None:
            creds_dict = json.load(uploaded_json)

if st.sidebar.button("Verileri Yenile", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

if sheet_input:
    st.sidebar.link_button(
        "Google Sheet Tablosunu Aç",
        url=sheet_input if sheet_input.startswith("http") else f"https://docs.google.com/spreadsheets/d/{sheet_input}/edit",
        use_container_width=True,
    )

# --- KOMPAKT ANA BAŞLIK ---
st.markdown(
    '<div class="app-header">'
    "<h1>İlçe Bazlı KETEM ve Hastane Temas Noktası İzlem Sistemi</h1>"
    "<span>🎀 Mamografi (MMG) &nbsp;•&nbsp; 🎗️ Serviks (HPV) &nbsp;•&nbsp; 🧬 Kolorektal (GGK)</span>"
    "</div>",
    unsafe_allow_html=True,
)

if not sheet_input:
    st.info("Sol menüdeki alana Google E-Tablo bağlantısını girin.")
    st.stop()

sheet_id = extract_sheet_id(sheet_input)

try:
    if creds_dict:
        df = load_via_gspread(sheet_id, SHEET_TAB_NAME, json.dumps(creds_dict))
    else:
        df = load_via_public_csv(sheet_id, SHEET_TAB_NAME)
except Exception as err:
    st.error(f"Google Sheets verisi okunamadı: {err}")
    st.stop()

if df.empty:
    st.warning("TEMAS NOKTALARI sekmesinde görüntülenecek kayıt bulunamadı.")
    st.stop()

# Yüklenen haftalık çekim Excel'ini işle (varsa)
weekly_scans_data = None
if uploaded_accession is not None:
    try:
        weekly_scans_data = parse_accession_excel(
            uploaded_accession.getvalue(),
            df["KETEM TEMAS"].tolist(),
        )
        if weekly_scans_data:
            st.sidebar.success(
                f"Haftalık çekimler hazır ({weekly_scans_data['date_range']}): "
                f"{weekly_scans_data['valid_count']} geçerli çekim "
                f"({weekly_scans_data['cancelled_count']} iptal hariç)."
            )
        else:
            st.sidebar.error("Excel dosyasında 'Kurum' ve 'Kayıt Tarihi' sütunları bulunamadı.")
    except Exception as acc_err:
        st.sidebar.error(f"Çekim Excel'i okunamadı: {acc_err}")

active_khhb_map = get_dynamic_khhb_map(df)

# --- MİNİMALİST TEK SATIR ÜST ÖZET ŞERİDİ (GENEL + HASTANE) ---
total_units = len(df)
ketem_units = int((df["BIRIM_TURU"] == "İlçe KETEM").sum())
hosp_df = df[df["BIRIM_TURU"] == "Hastane Temas Noktası"]
hosp_units = len(hosp_df)

hpv_count = int(df["HPV"].apply(is_active).sum())
mmg_count = int(df["MMG"].apply(is_active).sum())
ggk_count = int(df["GGK"].apply(is_active).sum())
full_active_count = int(
    (
        df["HPV"].apply(is_active)
        & df["MMG"].apply(is_active)
        & df["GGK"].apply(is_active)
    ).sum()
)

hosp_hpv_count = int(hosp_df["HPV"].apply(is_active).sum())
hosp_mmg_count = int(hosp_df["MMG"].apply(is_active).sum())
hosp_ggk_count = int(hosp_df["GGK"].apply(is_active).sum())
hosp_full_count = int(
    (
        hosp_df["HPV"].apply(is_active)
        & hosp_df["MMG"].apply(is_active)
        & hosp_df["GGK"].apply(is_active)
    ).sum()
)

kpi_html = (
    '<div class="kpi-strip">'
    '<div class="kpi-card kpi-total">'
    '<div class="kpi-title">Toplam Temas Noktası</div>'
    f'<div class="kpi-main">{total_units} Birim</div>'
    f'<div class="kpi-sub">{ketem_units} KETEM • {hosp_units} Hastane</div>'
    "</div>"
    '<div class="kpi-card kpi-hpv">'
    '<div class="kpi-title">🎗️ Serviks Taraması (HPV)</div>'
    f'<div class="kpi-main">{hpv_count}/{total_units} <small>(%{calc_pct(hpv_count, total_units)})</small></div>'
    f'<div class="kpi-sub">🏥 Hastane: {hosp_hpv_count}/{hosp_units} (%{calc_pct(hosp_hpv_count, hosp_units)})</div>'
    "</div>"
    '<div class="kpi-card kpi-mmg">'
    '<div class="kpi-title">🎀 Mamografi Taraması (MMG)</div>'
    f'<div class="kpi-main">{mmg_count}/{total_units} <small>(%{calc_pct(mmg_count, total_units)})</small></div>'
    f'<div class="kpi-sub">🏥 Hastane: {hosp_mmg_count}/{hosp_units} (%{calc_pct(hosp_mmg_count, hosp_units)})</div>'
    "</div>"
    '<div class="kpi-card kpi-ggk">'
    '<div class="kpi-title">🧬 Kolorektal Taraması (GGK)</div>'
    f'<div class="kpi-main">{ggk_count}/{total_units} <small>(%{calc_pct(ggk_count, total_units)})</small></div>'
    f'<div class="kpi-sub">🏥 Hastane: {hosp_ggk_count}/{hosp_units} (%{calc_pct(hosp_ggk_count, hosp_units)})</div>'
    "</div>"
    '<div class="kpi-card kpi-full">'
    '<div class="kpi-title">🟢 Tam Aktif Birim (3/3)</div>'
    f'<div class="kpi-main">{full_active_count}/{total_units} <small>(%{calc_pct(full_active_count, total_units)})</small></div>'
    f'<div class="kpi-sub">🏥 Hastane: {hosp_full_count}/{hosp_units} (%{calc_pct(hosp_full_count, hosp_units)})</div>'
    "</div>"
    "</div>"
)
st.markdown(kpi_html, unsafe_allow_html=True)

# --- FİLTRE ÇUBUĞU ---
f1, f2, f3, f4, f5 = st.columns([1.0, 1.1, 1.2, 1.6, 1.1])

khhb_options = ["Tümü"] + sorted(list(set(active_khhb_map.values())))
selected_khhb = f1.selectbox("KHHB Bölgesi", khhb_options)

if selected_khhb == "Tümü":
    ilce_options = ["Tümü"] + sorted(list(active_khhb_map.keys()))
else:
    ilce_options = ["Tümü"] + sorted([k for k, v in active_khhb_map.items() if v == selected_khhb])
selected_ilce = f2.selectbox("İlçe", ilce_options)

unit_type_filter = f3.selectbox(
    "Birim Türü",
    ["Tümü", "İlçe KETEM", "Hastane Temas Noktası"],
)

status_filter = f4.selectbox(
    "Tarama Durumu",
    [
        "Tümü",
        "🟢 Tam Aktif (🎀 Mamografi + 🎗️ Serviks + 🧬 Kolorektal)",
        "⚠️ Eksik / Süreçte Taraması Olanlar",
        "🟡 Süreçte Olan Taramalar",
        "🎗️ Serviks Taraması (HPV) Aktif Değil (Süreçte/YOK)",
        "🎀 Mamografi Taraması (MMG) Aktif Değil (Süreçte/YOK)",
        "🧬 Kolorektal Taraması (GGK) Aktif Değil (Süreçte/YOK)",
    ],
)

search_query = f5.text_input("Kurum veya Not Ara", placeholder="Hastane adı veya not...")

view_df = df.copy()
if selected_khhb != "Tümü":
    view_df = view_df[view_df["KHHB"] == selected_khhb]
if selected_ilce != "Tümü":
    view_df = view_df[view_df["İLÇE"] == selected_ilce]
if unit_type_filter != "Tümü":
    view_df = view_df[view_df["BIRIM_TURU"] == unit_type_filter]

if status_filter == "🟢 Tam Aktif (🎀 Mamografi + 🎗️ Serviks + 🧬 Kolorektal)":
    view_df = view_df[
        view_df["HPV"].apply(is_active)
        & view_df["MMG"].apply(is_active)
        & view_df["GGK"].apply(is_active)
    ]
elif status_filter == "⚠️ Eksik / Süreçte Taraması Olanlar":
    view_df = view_df[
        ~(
            view_df["HPV"].apply(is_active)
            & view_df["MMG"].apply(is_active)
            & view_df["GGK"].apply(is_active)
        )
    ]
elif status_filter == "🟡 Süreçte Olan Taramalar":
    view_df = view_df[
        (view_df["HPV"] == "SÜREÇTE")
        | (view_df["MMG"] == "SÜREÇTE")
        | (view_df["GGK"] == "SÜREÇTE")
    ]
elif status_filter == "🎗️ Serviks Taraması (HPV) Aktif Değil (Süreçte/YOK)":
    view_df = view_df[~view_df["HPV"].apply(is_active)]
elif status_filter == "🎀 Mamografi Taraması (MMG) Aktif Değil (Süreçte/YOK)":
    view_df = view_df[~view_df["MMG"].apply(is_active)]
elif status_filter == "🧬 Kolorektal Taraması (GGK) Aktif Değil (Süreçte/YOK)":
    view_df = view_df[~view_df["GGK"].apply(is_active)]

if search_query.strip():
    q = tr_upper(search_query)
    mask = (
        view_df["KETEM TEMAS"].apply(tr_upper).str.contains(q, na=False)
        | view_df["İLÇE"].apply(tr_upper).str.contains(q, na=False)
        | view_df["HPV_NOT"].apply(tr_upper).str.contains(q, na=False)
        | view_df["MMG_NOT"].apply(tr_upper).str.contains(q, na=False)
        | view_df["GGK_NOT"].apply(tr_upper).str.contains(q, na=False)
        | view_df["EK_NOT"].apply(tr_upper).str.contains(q, na=False)
    )
    view_df = view_df[mask]

include_empty = (
    unit_type_filter == "Tümü"
    and status_filter == "Tümü"
    and not search_query.strip()
)
ilce_summary = build_district_summary(
    view_df,
    active_khhb_map,
    selected_khhb,
    selected_ilce,
    include_empty,
)

# Aktif filtre açıklaması ve dinamik dosya adı ön eki
active_filters = []
if selected_khhb != "Tümü":
    active_filters.append(f"Bölge: {selected_khhb}")
if selected_ilce != "Tümü":
    active_filters.append(f"İlçe: {selected_ilce}")
if unit_type_filter != "Tümü":
    active_filters.append(f"Tür: {unit_type_filter}")
if status_filter != "Tümü":
    clean_status_label = re.sub(r"[🟢⚠️🟡🎗️🎀🧬]\s*", "", status_filter)
    active_filters.append(f"Durum: {clean_status_label}")
if search_query.strip():
    active_filters.append(f"Arama: '{search_query.strip()}'")

active_filter_desc = " | ".join(active_filters) if active_filters else "Tüm Kayıtlar (Filtresiz)"

file_tag_parts = []
if selected_khhb != "Tümü":
    file_tag_parts.append(slugify_filename(selected_khhb))
if selected_ilce != "Tümü":
    file_tag_parts.append(slugify_filename(selected_ilce))
if unit_type_filter != "Tümü":
    file_tag_parts.append(slugify_filename(unit_type_filter))
file_suffix = "_".join(file_tag_parts) if file_tag_parts else "Tum_Liste"

# --- SEKMELİ ANA GÖRÜNÜM (PYTHON STATE KONTROLLÜ) ---
active_tab = st.radio(
    "Bölüm Seçimi",
    TAB_OPTIONS,
    horizontal=True,
    key="active_tab",
    label_visibility="collapsed",
)

if active_tab == "İlçe Bazlı Durum Özeti":
    st.subheader(f"İlçe Bazlı Tarama Aktiflik Özeti ({len(ilce_summary)} İlçe)")
    st.dataframe(
        style_summary_table(ilce_summary),
        use_container_width=True,
        hide_index=True,
    )

elif active_tab == "Hastane / Temas Noktası Detayları":
    st.subheader(f"Birim Bazlı Tarama Durumları ve Notlar ({len(view_df)} Kayıt)")
    export_detail_df = view_df[
        [
            "KHHB",
            "İLÇE",
            "BIRIM_TURU",
            "KETEM TEMAS",
            "HPV",
            "HPV_NOT",
            "MMG",
            "MMG_NOT",
            "GGK",
            "GGK_NOT",
            "EK_NOT",
        ]
    ].rename(
        columns={
            "BIRIM_TURU": "Birim Türü",
            "KETEM TEMAS": "Kurum / Temas Noktası",
            "HPV": "🎗️ Serviks (HPV) Durum",
            "HPV_NOT": "🎗️ Serviks (HPV) Notu",
            "MMG": "🎀 Mamografi (MMG) Durum",
            "MMG_NOT": "🎀 Mamografi (MMG) Notu",
            "GGK": "🧬 Kolorektal (GGK) Durum",
            "GGK_NOT": "🧬 Kolorektal (GGK) Notu",
            "EK_NOT": "Ek Koordinasyon Notu",
        }
    )
    st.dataframe(
        style_detail_table(export_detail_df),
        use_container_width=True,
        hide_index=True,
    )

    if not view_df.empty:
        if weekly_scans_data:
            st.caption(
                f"📅 Yüklü haftalık çekim listesi ({weekly_scans_data['date_range']}) "
                "Excel ve PDF çıktılarının en sağına günlük çekim sayıları olarak eklenecektir."
            )

        d1, d2, _ = st.columns([1.2, 1.2, 3.6])

        pdf_data = build_pdf_bytes(view_df, active_filter_desc, weekly_scans=weekly_scans_data)
        if pdf_data:
            d1.download_button(
                label="📄 PDF (.pdf) İndir",
                data=pdf_data,
                file_name=f"KETEM_Temas_Noktalari_{file_suffix}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            d1.info("PDF için requirements.txt dosyasına fpdf2 ekleyin.")

        excel_data = build_excel_bytes(
            view_df,
            ilce_summary,
            active_filter_desc,
            weekly_scans=weekly_scans_data,
        )
        if excel_data:
            d2.download_button(
                label="📊 Excel (.xlsx) İndir",
                data=excel_data,
                file_name=f"KETEM_Temas_Noktalari_{file_suffix}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        else:
            d2.download_button(
                label="📊 CSV (.csv) İndir",
                data=export_detail_df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"KETEM_Temas_Noktalari_{file_suffix}.csv",
                mime="text/csv",
                use_container_width=True,
            )

elif active_tab == "Durum ve Not Güncelle":
    st.subheader("Temas Noktası Durum ve Saha Notu Güncelle")
    if not creds_dict:
        st.warning("Güncelleme yapabilmek için sol menüden Tam Entegrasyon modunu aktif edin.")
    elif view_df.empty:
        st.info("Mevcut filtrelere uygun kayıt bulunamadı.")
    else:
        unit_labels = [
            f"{row['İLÇE']} — {row['KETEM TEMAS']} (Satır {row['_sheet_row']})"
            for _, row in view_df.iterrows()
        ]
        chosen_label = st.selectbox("Güncellenecek Kurumu Seçin", unit_labels)
        target_row = view_df.iloc[unit_labels.index(chosen_label)]

        def get_status_index(val: str) -> int:
            v = tr_upper(val)
            return STATUS_OPTIONS.index(v) if v in STATUS_OPTIONS else 2

        with st.form("edit_contact_point_form"):
            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown('<span class="screening-badge badge-mamografi">🎀 Mamografi Taraması (MMG)</span>', unsafe_allow_html=True)
                new_mmg = st.selectbox("🎀 Mamografi Taraması Durumu", STATUS_OPTIONS, index=get_status_index(target_row["MMG"]))
                new_mmg_not = st.text_area("🎀 Mamografi Taraması Notu", value=target_row["MMG_NOT"], height=110)

            with c2:
                st.markdown('<span class="screening-badge badge-serviks">🎗️ Serviks Taraması (HPV)</span>', unsafe_allow_html=True)
                new_hpv = st.selectbox("🎗️ Serviks Taraması Durumu", STATUS_OPTIONS, index=get_status_index(target_row["HPV"]))
                new_hpv_not = st.text_area("🎗️ Serviks Taraması Notu", value=target_row["HPV_NOT"], height=110)

            with c3:
                st.markdown('<span class="screening-badge badge-kolorektal">🧬 Kolorektal Taraması (GGK)</span>', unsafe_allow_html=True)
                new_ggk = st.selectbox("🧬 Kolorektal Taraması Durumu", STATUS_OPTIONS, index=get_status_index(target_row["GGK"]))
                new_ggk_not = st.text_area("🧬 Kolorektal Taraması Notu", value=target_row["GGK_NOT"], height=110)

            new_ek_not = st.text_area("Genel / Ek Koordinasyon Notu", value=target_row["EK_NOT"], height=80)

            if st.form_submit_button("Değişiklikleri Google Sheet'e Kaydet", type="primary"):
                try:
                    client = get_gspread_client(creds_dict)
                    ws = client.open_by_key(sheet_id).worksheet(SHEET_TAB_NAME)
                    r = int(target_row["_sheet_row"])
                    ws.update(
                        range_name=f"D{r}:J{r}",
                        values=[[
                            new_ggk,
                            new_ggk_not.strip(),
                            new_hpv,
                            new_hpv_not.strip(),
                            new_mmg,
                            new_mmg_not.strip(),
                            new_ek_not.strip(),
                        ]],
                    )
                    st.cache_data.clear()
                    st.success(f"{target_row['KETEM TEMAS']} bilgileri Google Sheet üzerinde güncellendi.")
                    st.rerun()
                except Exception as save_err:
                    st.error(f"Kaydetme hatası: {save_err}")

elif active_tab == "Yeni Temas Noktası Ekle":
    st.subheader("Yeni İlçe KETEM / Hastane Temas Noktası Ekle")
    if not creds_dict:
        st.warning("Yeni kayıt ekleyebilmek için sol menüden Tam Entegrasyon modunu aktif edin.")
    else:
        with st.form("add_contact_point_form", clear_on_submit=True):
            a1, a2, a3 = st.columns([1.2, 1.2, 2.2])
            add_ilce = a1.selectbox("İlçe", sorted(list(active_khhb_map.keys())))
            add_tur = a2.selectbox("Birim Türü", ["Hastane Temas Noktası", "İlçe KETEM"])
            add_kurum = a3.text_input("Kurum / Hastane / KETEM Adı", placeholder="Örn: ADALAR DEVLET HASTANESİ")

            s1, s2, s3 = st.columns(3)
            with s1:
                st.markdown('<span class="screening-badge badge-mamografi">🎀 Mamografi Taraması (MMG)</span>', unsafe_allow_html=True)
                add_mmg = st.selectbox("🎀 Mamografi Taraması Durumu", STATUS_OPTIONS, index=2)
                add_mmg_not = st.text_area("🎀 Mamografi Taraması Notu", height=90)

            with s2:
                st.markdown('<span class="screening-badge badge-serviks">🎗️ Serviks Taraması (HPV)</span>', unsafe_allow_html=True)
                add_hpv = st.selectbox("🎗️ Serviks Taraması Durumu", STATUS_OPTIONS, index=2)
                add_hpv_not = st.text_area("🎗️ Serviks Taraması Notu", height=90)

            with s3:
                st.markdown('<span class="screening-badge badge-kolorektal">🧬 Kolorektal Taraması (GGK)</span>', unsafe_allow_html=True)
                add_ggk = st.selectbox("🧬 Kolorektal Taraması Durumu", STATUS_OPTIONS, index=2)
                add_ggk_not = st.text_area("🧬 Kolorektal Taraması Notu", height=90)

            add_ek_not = st.text_area("Ek Koordinasyon Notu", height=70)

            if st.form_submit_button("Yeni Birimi Google Sheet'e Ekle", type="primary"):
                if not add_kurum.strip():
                    st.error("Kurum adı zorunludur.")
                else:
                    try:
                        client = get_gspread_client(creds_dict)
                        ws = client.open_by_key(sheet_id).worksheet(SHEET_TAB_NAME)
                        auto_khhb = active_khhb_map[add_ilce]
                        kurum_formatted = tr_upper(add_kurum)
                        ek_not_final = add_ek_not.strip()
                        if add_tur == "İlçe KETEM" and "İLÇE KETEM MERKEZİ" not in tr_upper(ek_not_final):
                            ek_not_final = f"İlçe KETEM Merkezi | {ek_not_final}" if ek_not_final else "İlçe KETEM Merkezi"

                        ws.append_row(
                            [
                                auto_khhb,
                                add_ilce,
                                kurum_formatted,
                                add_ggk,
                                add_ggk_not.strip(),
                                add_hpv,
                                add_hpv_not.strip(),
                                add_mmg,
                                add_mmg_not.strip(),
                                ek_not_final,
                            ],
                            value_input_option="USER_ENTERED",
                        )
                        st.cache_data.clear()
                        st.success(f"{kurum_formatted} ({auto_khhb}) başarıyla eklendi.")
                        st.rerun()
                    except Exception as add_err:
                        st.error(f"Ekleme sırasında hata oluştu: {add_err}")
