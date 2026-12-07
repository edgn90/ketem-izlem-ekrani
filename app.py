import io
import json
import re
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

st.set_page_config(
    page_title="İlçe Bazlı KETEM Temas Noktası İzlem Sistemi",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Kurumsal minimalist arayüz ve tarama türü bazlı KPI üst şerit renkleri
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.4rem;
            padding-bottom: 2rem;
        }
        div[data-testid="stMetric"] {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            padding: 12px 16px;
        }
        /* 2. Kart: 🎗️ Serviks Taraması (Sarı / Kehribar) */
        div[data-testid="stHorizontalBlock"] > div:nth-child(2) div[data-testid="stMetric"] {
            border-top: 4px solid #eab308;
            background-color: #fefce8;
        }
        /* 3. Kart: 🎀 Mamografi Taraması (Pembe) */
        div[data-testid="stHorizontalBlock"] > div:nth-child(3) div[data-testid="stMetric"] {
            border-top: 4px solid #ec4899;
            background-color: #fdf2f8;
        }
        /* 4. Kart: 🧬 Kolorektal Taraması (Turkuaz / Mavi) */
        div[data-testid="stHorizontalBlock"] > div:nth-child(4) div[data-testid="stMetric"] {
            border-top: 4px solid #0284c7;
            background-color: #f0f9ff;
        }
        /* 5. Kart: 🟢 Tam Aktif (Yeşil) */
        div[data-testid="stHorizontalBlock"] > div:nth-child(5) div[data-testid="stMetric"] {
            border-top: 4px solid #059669;
            background-color: #ecfdf5;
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


def tr_upper(text: str) -> str:
    return str(text).replace("i", "İ").replace("ı", "I").upper().strip()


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


def build_excel_bytes(summary_df: pd.DataFrame, detail_df: pd.DataFrame) -> bytes | None:
    try:
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            summary_df.to_excel(writer, sheet_name="ILCE_OZETI", index=False)
            detail_df.to_excel(writer, sheet_name="TEMAS_NOKTALARI", index=False)
        return output.getvalue()
    except ImportError:
        return None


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

# --- ANA BAŞLIK ---
st.title("İlçe Bazlı KETEM ve Hastane Temas Noktası Durum Özeti")
st.caption("🎀 Mamografi Taraması (MMG)  •  🎗️ Serviks Taraması (HPV)  •  🧬 Kolorektal Taraması (GGK) İzlem Ekranı")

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

active_khhb_map = get_dynamic_khhb_map(df)

# --- ÜST KPI KARTLARI (GENEL + HASTANE ALT GÖSTERGESİ) ---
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

# 1. Satır: Genel Toplam Göstergeler (KETEM + Hastane)
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Toplam Birim", f"{total_units} Nokta", f"{ketem_units} KETEM / {hosp_units} Hastane")
k2.metric("🎗️ Serviks Taraması (HPV)", f"{hpv_count} / {total_units}", f"%{calc_pct(hpv_count, total_units)} Genel Aktif")
k3.metric("🎀 Mamografi Taraması (MMG)", f"{mmg_count} / {total_units}", f"%{calc_pct(mmg_count, total_units)} Genel Aktif")
k4.metric("🧬 Kolorektal Taraması (GGK)", f"{ggk_count} / {total_units}", f"%{calc_pct(ggk_count, total_units)} Genel Aktif")
k5.metric("🟢 Tam Aktif Birim (3/3)", f"{full_active_count} / {total_units}", f"%{calc_pct(full_active_count, total_units)} Genel Aktif")

# 2. Satır: Hastane Temas Noktası Aktiflik Oranı Alt Göstergesi
hk1, hk2, hk3, hk4, hk5 = st.columns(5)
hk1.metric("🏥 Hastane Temas Noktası", f"{hosp_units} Hastane", "Hastane Bazlı Alt Gösterge")
hk2.metric("🎗️ Hastane Serviks (HPV)", f"{hosp_hpv_count} / {hosp_units}", f"%{calc_pct(hosp_hpv_count, hosp_units)} Hastane Aktif")
hk3.metric("🎀 Hastane Mamografi (MMG)", f"{hosp_mmg_count} / {hosp_units}", f"%{calc_pct(hosp_mmg_count, hosp_units)} Hastane Aktif")
hk4.metric("🧬 Hastane Kolorektal (GGK)", f"{hosp_ggk_count} / {hosp_units}", f"%{calc_pct(hosp_ggk_count, hosp_units)} Hastane Aktif")
hk5.metric("🟢 Tam Aktif Hastane (3/3)", f"{hosp_full_count} / {hosp_units}", f"%{calc_pct(hosp_full_count, hosp_units)} Hastane Aktif")

st.divider()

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

# --- SEKMELİ ANA GÖRÜNÜM ---
tab_summary, tab_detail, tab_edit, tab_add = st.tabs(
    [
        "İlçe Bazlı Durum Özeti",
        "Hastane / Temas Noktası Detayları",
        "Durum ve Not Güncelle",
        "Yeni Temas Noktası Ekle",
    ]
)

with tab_summary:
    st.subheader(f"İlçe Bazlı Tarama Aktiflik Özeti ({len(ilce_summary)} İlçe)")
    st.dataframe(
        style_summary_table(ilce_summary),
        use_container_width=True,
        hide_index=True,
    )

with tab_detail:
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

    d1, _ = st.columns([1, 4])
    excel_data = build_excel_bytes(ilce_summary, export_detail_df)
    if excel_data:
        d1.download_button(
            label="Excel (.xlsx) İndir",
            data=excel_data,
            file_name="KETEM_Ilce_Durum_Ozeti.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    else:
        d1.download_button(
            label="CSV İndir",
            data=export_detail_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="KETEM_Ilce_Durum_Ozeti.csv",
            mime="text/csv",
            use_container_width=True,
        )

with tab_edit:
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

with tab_add:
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
