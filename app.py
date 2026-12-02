import re
import json
import pandas as pd
import streamlit as st
import gspread
from google.oauth2.service_account import Credentials

st.set_page_config(
    page_title="İlçe Bazlı KETEM Temas Noktası İzlem Ekranı",
    page_icon="🏥",
    layout="wide",
)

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


def extract_sheet_id(url_or_id: str) -> str:
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url_or_id)
    return match.group(1) if match else url_or_id.strip()


def status_badge(val: str) -> str:
    v = str(val).strip().upper()
    if v.startswith("VAR"):
        return f"🟢 {val}"
    if v == "YOK" or v == "":
        return f"🔴 {val if val else 'YOK'}"
    return f"🟡 {val}"


@st.cache_data(ttl=30)
def load_via_public_csv(sheet_id: str, tab_name: str) -> pd.DataFrame:
    csv_url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?"
        f"tqx=out:csv&sheet={tab_name.replace(' ', '%20')}"
    )
    raw = pd.read_csv(csv_url, header=None, dtype=str).fillna("")
    return normalize_rows(raw.values.tolist())


def get_gspread_client(creds_dict: dict):
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)


def load_via_gspread(sheet_id: str, tab_name: str, creds_dict: dict) -> pd.DataFrame:
    client = get_gspread_client(creds_dict)
    ws = client.open_by_key(sheet_id).worksheet(tab_name)
    rows = ws.get_all_values()
    return normalize_rows(rows)


def normalize_rows(rows: list) -> pd.DataFrame:
    if len(rows) < 2:
        return pd.DataFrame(columns=["_sheet_row"] + COLUMNS)

    records = []
    for idx, row in enumerate(rows[1:], start=2):
        padded = (row + [""] * 10)[:10]
        if not any(cell.strip() for cell in padded):
            continue
        records.append([idx] + [c.strip() for c in padded])

    df = pd.DataFrame(records, columns=["_sheet_row"] + COLUMNS)
    df["KHHB"] = df["KHHB"].replace("", pd.NA).ffill().fillna("BELİRTİLMEMİŞ")
    df["İLÇE"] = df["İLÇE"].replace("", pd.NA).ffill().fillna("BELİRTİLMEMİŞ")
    return df


# --- YAN MENÜ: GOOGLE SHEETS BAĞLANTI AYARLARI ---
st.sidebar.header("🔗 Google Sheets Bağlantısı")

default_url = st.secrets.get("SHEET_URL", "") if hasattr(st, "secrets") else ""
sheet_input = st.sidebar.text_input(
    "Google E-Tablo Linki veya ID",
    value=default_url,
    placeholder="https://docs.google.com/spreadsheets/d/...",
)

auth_mode = st.sidebar.radio(
    "Bağlantı Modu",
    ["Hızlı İzleme (Link ile Okuma)", "Tam Entegrasyon (Okuma + Not Kaydetme)"],
)

creds_dict = None
if auth_mode == "Tam Entegrasyon (Okuma + Not Kaydetme)":
    if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
        creds_dict = dict(st.secrets["gcp_service_account"])
        st.sidebar.success("Servis hesabı secrets üzerinden yüklendi.")
    else:
        uploaded_json = st.sidebar.file_uploader(
            "Service Account JSON Anahtarı", type=["json"]
        )
        if uploaded_json is not None:
            creds_dict = json.load(uploaded_json)

if st.sidebar.button("🔄 Verileri Yenile", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

st.title("🏥 İlçe Bazlı KETEM & Hastane Temas Noktası Durum Özeti")

if not sheet_input:
    st.info(
        "Başlamak için sol menüdeki **Google E-Tablo Linki veya ID** alanına "
        "`KETEM TEMAS NOKTALARI` dosyanızın bağlantısını yapıştırın."
    )
    st.stop()

sheet_id = extract_sheet_id(sheet_input)

try:
    if creds_dict:
        df = load_via_gspread(sheet_id, SHEET_TAB_NAME, creds_dict)
    else:
        df = load_via_public_csv(sheet_id, SHEET_TAB_NAME)
except Exception as err:
    st.error(f"Google Sheets verisi okunamadı: {err}")
    st.caption(
        "İpucu: Hızlı İzleme modunda E-Tablo paylaşım ayarının 'Bağlantıya sahip olan herkes görüntüleyebilir' "
        "olduğundan; Tam Entegrasyon modunda ise E-Tablonun servis hesabı e-postasıyla paylaşıldığından emin olun."
    )
    st.stop()

# --- ÜST ÖZET KARTLARI (KPI) ---
total_points = len(df)
active_hpv = df["HPV"].str.upper().str.startswith("VAR").sum()
active_mmg = df["MMG"].str.upper().str.startswith("VAR").sum()
active_ggk = df["GGK"].str.upper().str.startswith("VAR").sum()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Toplam Temas Noktası", f"{total_points} Birim", f"{df['İLÇE'].nunique()} İlçe")
c2.metric("HPV Taraması Aktif", f"{active_hpv} / {total_points}")
c3.metric("Mamografi (MMG) Aktif", f"{active_mmg} / {total_points}")
c4.metric("Kolorektal (GGK) Aktif", f"{active_ggk} / {total_points}")

st.divider()

# --- FİLTRELER ---
f1, f2, f3 = st.columns([1, 1, 2])
khhb_list = ["Tümü"] + sorted(df["KHHB"].unique().tolist())
selected_khhb = f1.selectbox("KHHB Bölgesi", khhb_list)

filtered_for_district = df if selected_khhb == "Tümü" else df[df["KHHB"] == selected_khhb]
ilce_list = ["Tümü"] + sorted(filtered_for_district["İLÇE"].unique().tolist())
selected_ilce = f2.selectbox("İlçe Seçin", ilce_list)

status_filter = f3.selectbox(
    "Tarama Durum Filtresi",
    [
        "Tümü",
        "En Az Bir Taraması Eksik / Süreçte Olanlar",
        "Üç Taraması da Aktif (VAR) Olanlar",
    ],
)

view_df = filtered_for_district.copy()
if selected_ilce != "Tümü":
    view_df = view_df[view_df["İLÇE"] == selected_ilce]

if status_filter == "En Az Bir Taraması Eksik / Süreçte Olanlar":
    cond = ~(
        view_df["HPV"].str.upper().str.startswith("VAR")
        & view_df["MMG"].str.upper().str.startswith("VAR")
        & view_df["GGK"].str.upper().str.startswith("VAR")
    )
    view_df = view_df[cond]
elif status_filter == "Üç Taraması da Aktif (VAR) Olanlar":
    cond = (
        view_df["HPV"].str.upper().str.startswith("VAR")
        & view_df["MMG"].str.upper().str.startswith("VAR")
        & view_df["GGK"].str.upper().str.startswith("VAR")
    )
    view_df = view_df[cond]

# --- İLÇE BAZLI ÖZET TABLO ---
st.subheader("📊 İlçe Bazlı Özet Görünüm")
ilce_summary = (
    view_df.groupby(["KHHB", "İLÇE"], as_index=False)
    .agg(
        Temas_Noktasi_Sayisi=("KETEM TEMAS", "count"),
        HPV_Aktif=("HPV", lambda s: sum(x.upper().startswith("VAR") for x in s)),
        MMG_Aktif=("MMG", lambda s: sum(x.upper().startswith("VAR") for x in s)),
        GGK_Aktif=("GGK", lambda s: sum(x.upper().startswith("VAR") for x in s)),
    )
    .sort_values(["KHHB", "İLÇE"])
)
st.dataframe(ilce_summary, use_container_width=True, hide_index=True)

# --- HASTANE / TEMAS NOKTASI DETAY LİSTESİ ---
st.subheader("🏥 Hastane / KETEM Temas Noktası Detayları ve Notlar")
display_df = view_df.copy()
display_df["HPV Durum"] = display_df["HPV"].apply(status_badge)
display_df["MMG Durum"] = display_df["MMG"].apply(status_badge)
display_df["GGK Durum"] = display_df["GGK"].apply(status_badge)

st.dataframe(
    display_df[
        [
            "KHHB",
            "İLÇE",
            "KETEM TEMAS",
            "HPV Durum",
            "HPV_NOT",
            "MMG Durum",
            "MMG_NOT",
            "GGK Durum",
            "GGK_NOT",
            "EK_NOT",
        ]
    ],
    use_container_width=True,
    hide_index=True,
)

# --- DURUM & NOT GÜNCELLEME PANELİ ---
st.divider()
st.subheader("✏️ Temas Noktası Durum ve Saha Notu Güncelle")

if not creds_dict:
    st.warning(
        "Şu an **Hızlı İzleme (Salt Okunur)** modundasınız. Yaptığınız değişikliklerin doğrudan "
        "Google Sheet'e kaydedilmesi için sol menüden **Tam Entegrasyon** modunu seçip JSON anahtarınızı yükleyin."
    )
else:
    options = [
        f"{row['İLÇE']} — {row['KETEM TEMAS']} (Satır {row['_sheet_row']})"
        for _, row in view_df.iterrows()
    ]
    if options:
        selected_label = st.selectbox("Güncellenecek Kurumu Seçin", options)
        selected_idx = options.index(selected_label)
        target_row = view_df.iloc[selected_idx]

        with st.form("update_ketem_form"):
            col_a, col_b, col_c = st.columns(3)
            new_hpv = col_a.text_input("HPV Durumu (VAR / YOK / Süreç)", value=target_row["HPV"])
            new_mmg = col_b.text_input("MMG Durumu (VAR / YOK / Süreç)", value=target_row["MMG"])
            new_ggk = col_c.text_input("GGK Durumu (VAR / YOK / Süreç)", value=target_row["GGK"])

            n1, n2, n3 = st.columns(3)
            new_hpv_not = n1.text_area("HPV Notu", value=target_row["HPV_NOT"], height=100)
            new_mmg_not = n2.text_area("MMG Notu", value=target_row["MMG_NOT"], height=100)
            new_ggk_not = n3.text_area("GGK (Kolorektal) Notu", value=target_row["GGK_NOT"], height=100)

            new_ek_not = st.text_area("Genel / Ek Koordinasyon Notu", value=target_row["EK_NOT"], height=80)

            submitted = st.form_submit_button("💾 Değişiklikleri Google Sheet'e Kaydet", type="primary")
            if submitted:
                try:
                    client = get_gspread_client(creds_dict)
                    ws = client.open_by_key(sheet_id).worksheet(SHEET_TAB_NAME)
                    r = int(target_row["_sheet_row"])
                    # D:J aralığı -> GGK, GGK_NOT, HPV, HPV_NOT, MMG, MMG_NOT, EK_NOT
                    ws.update(
                        range_name=f"D{r}:J{r}",
                        values=[[
                            new_ggk,
                            new_ggk_not,
                            new_hpv,
                            new_hpv_not,
                            new_mmg,
                            new_mmg_not,
                            new_ek_not,
                        ]],
                    )
                    st.cache_data.clear()
                    st.success(f"{target_row['KETEM TEMAS']} kaydı Google Sheet üzerinde güncellendi!")
                    st.rerun()
                except Exception as save_err:
                    st.error(f"Kaydetme sırasında hata oluştu: {save_err}")
