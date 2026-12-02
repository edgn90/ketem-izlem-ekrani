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

# Kurumsal minimalist stil düzenlemeleri
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2rem;
        }
        div[data-testid="stMetric"] {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            padding: 12px 16px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# İsteğe bağlı ekip şifresi koruması (Secrets içinde APP_PASSWORD tanımlıysa devreye girer)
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
STATUS_OPTIONS = ["VAR", "VAR*", "SÜREÇTE", "YOK"]


def extract_sheet_id(url_or_id: str) -> str:
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url_or_id)
    return match.group(1) if match else url_or_id.strip()


def is_active(val: str) -> bool:
    return str(val).strip().upper().startswith("VAR")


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
st.caption("HPV, Mamografi (MMG) ve Kolorektal (GGK) Tarama Aktiflik ve Saha Koordinasyon Ekranı")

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

# --- ÜST KPI KARTLARI ---
total_units = len(df)
total_districts = df["İLÇE"].nunique()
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

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Toplam Temas Noktası", f"{total_units} Birim", f"{total_districts} İlçe")
k2.metric("HPV Aktif", f"{hpv_count} / {total_units}", f"%{round(hpv_count / total_units * 100)}")
k3.metric("Mamografi (MMG) Aktif", f"{mmg_count} / {total_units}", f"%{round(mmg_count / total_units * 100)}")
k4.metric("Kolorektal (GGK) Aktif", f"{ggk_count} / {total_units}", f"%{round(ggk_count / total_units * 100)}")
k5.metric("Tam Aktif Birim (3/3)", f"{full_active_count} / {total_units}", f"%{round(full_active_count / total_units * 100)}")

st.divider()

# --- FİLTRE ÇUBUĞU ---
f1, f2, f3, f4 = st.columns([1.1, 1.2, 1.5, 1.4])

khhb_options = ["Tümü"] + sorted(df["KHHB"].unique().tolist())
selected_khhb = f1.selectbox("KHHB Bölgesi", khhb_options)

df_khhb = df if selected_khhb == "Tümü" else df[df["KHHB"] == selected_khhb]

ilce_options = ["Tümü"] + sorted(df_khhb["İLÇE"].unique().tolist())
selected_ilce = f2.selectbox("İlçe", ilce_options)

status_filter = f3.selectbox(
    "Tarama Durumu",
    [
        "Tümü",
        "Tam Aktif (HPV + MMG + GGK)",
        "Eksik / Süreçte Taraması Olanlar",
        "HPV Pasif / Süreçte",
        "MMG Pasif / Süreçte",
        "GGK Pasif / Süreçte",
    ],
)

search_query = f4.text_input("Kurum veya Not Ara", placeholder="Hastane adı veya not...")

view_df = df_khhb.copy()
if selected_ilce != "Tümü":
    view_df = view_df[view_df["İLÇE"] == selected_ilce]

if status_filter == "Tam Aktif (HPV + MMG + GGK)":
    view_df = view_df[
        view_df["HPV"].apply(is_active)
        & view_df["MMG"].apply(is_active)
        & view_df["GGK"].apply(is_active)
    ]
elif status_filter == "Eksik / Süreçte Taraması Olanlar":
    view_df = view_df[
        ~(
            view_df["HPV"].apply(is_active)
            & view_df["MMG"].apply(is_active)
            & view_df["GGK"].apply(is_active)
        )
    ]
elif status_filter == "HPV Pasif / Süreçte":
    view_df = view_df[~view_df["HPV"].apply(is_active)]
elif status_filter == "MMG Pasif / Süreçte":
    view_df = view_df[~view_df["MMG"].apply(is_active)]
elif status_filter == "GGK Pasif / Süreçte":
    view_df = view_df[~view_df["GGK"].apply(is_active)]

if search_query.strip():
    q = search_query.strip().lower()
    mask = (
        view_df["KETEM TEMAS"].str.lower().str.contains(q, na=False)
        | view_df["İLÇE"].str.lower().str.contains(q, na=False)
        | view_df["HPV_NOT"].str.lower().str.contains(q, na=False)
        | view_df["MMG_NOT"].str.lower().str.contains(q, na=False)
        | view_df["GGK_NOT"].str.lower().str.contains(q, na=False)
        | view_df["EK_NOT"].str.lower().str.contains(q, na=False)
    )
    view_df = view_df[mask]

# --- İLÇE BAZLI ÖZET TABLO ---
ilce_summary = (
    view_df.groupby(["KHHB", "İLÇE"], as_index=False)
    .agg(
        Toplam_Birim=("KETEM TEMAS", "count"),
        HPV_Aktif=("HPV", lambda s: sum(is_active(x) for x in s)),
        MMG_Aktif=("MMG", lambda s: sum(is_active(x) for x in s)),
        GGK_Aktif=("GGK", lambda s: sum(is_active(x) for x in s)),
    )
    .sort_values(["KHHB", "İLÇE"])
)

if not ilce_summary.empty:
    full_by_ilce = (
        view_df.assign(
            _full=view_df["HPV"].apply(is_active)
            & view_df["MMG"].apply(is_active)
            & view_df["GGK"].apply(is_active)
        )
        .groupby(["KHHB", "İLÇE"], as_index=False)["_full"]
        .sum()
        .rename(columns={"_full": "Tam_Aktif_3_3"})
    )
    ilce_summary = ilce_summary.merge(full_by_ilce, on=["KHHB", "İLÇE"], how="left")
else:
    ilce_summary["Tam_Aktif_3_3"] = []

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
    st.subheader("İlçe Bazlı Tarama Aktiflik Özeti")
    st.dataframe(
        ilce_summary.rename(
            columns={
                "Toplam_Birim": "Toplam Birim",
                "HPV_Aktif": "HPV Aktif",
                "MMG_Aktif": "MMG Aktif",
                "GGK_Aktif": "GGK (Kolorektal) Aktif",
                "Tam_Aktif_3_3": "Tam Aktif (3/3)",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

with tab_detail:
    st.subheader(f"Hastane ve KETEM Temas Noktaları ({len(view_df)} Kayıt)")
    export_detail_df = view_df[
        [
            "KHHB",
            "İLÇE",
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
            "KETEM TEMAS": "KETEM Temas Noktası",
            "HPV": "HPV Durum",
            "HPV_NOT": "HPV Notu",
            "MMG": "MMG Durum",
            "MMG_NOT": "MMG Notu",
            "GGK": "GGK Durum",
            "GGK_NOT": "GGK (Kolorektal) Notu",
            "EK_NOT": "Ek Koordinasyon Notu",
        }
    )
    st.dataframe(export_detail_df, use_container_width=True, hide_index=True)

    # Dışa Aktarma Butonları
    d1, d2 = st.columns([1, 4])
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

        def build_status_choices(current_val: str):
            val = str(current_val).strip()
            opts = list(STATUS_OPTIONS)
            if val and val not in opts:
                opts.insert(0, val)
            elif not val:
                opts.append("")
            return opts, opts.index(val)

        hpv_opts, hpv_idx = build_status_choices(target_row["HPV"])
        mmg_opts, mmg_idx = build_status_choices(target_row["MMG"])
        ggk_opts, ggk_idx = build_status_choices(target_row["GGK"])

        with st.form("edit_contact_point_form"):
            c1, c2, c3 = st.columns(3)
            new_hpv = c1.selectbox("HPV Taraması", hpv_opts, index=hpv_idx)
            new_mmg = c2.selectbox("Mamografi (MMG) Taraması", mmg_opts, index=mmg_idx)
            new_ggk = c3.selectbox("Kolorektal (GGK) Taraması", ggk_opts, index=ggk_idx)

            n1, n2, n3 = st.columns(3)
            new_hpv_not = n1.text_area("HPV Notu", value=target_row["HPV_NOT"], height=110)
            new_mmg_not = n2.text_area("MMG Notu", value=target_row["MMG_NOT"], height=110)
            new_ggk_not = n3.text_area("GGK (Kolorektal) Notu", value=target_row["GGK_NOT"], height=110)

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
                    st.success(f"{target_row['KETEM TEMAS']} bilgileri güncellendi.")
                    st.rerun()
                except Exception as save_err:
                    st.error(f"Kaydetme hatası: {save_err}")

with tab_add:
    st.subheader("Yeni İlçe KETEM / Hastane Temas Noktası Ekle")
    if not creds_dict:
        st.warning("Yeni kayıt ekleyebilmek için sol menüden Tam Entegrasyon modunu aktif edin.")
    else:
        with st.form("add_contact_point_form", clear_on_submit=True):
            a1, a2, a3 = st.columns([1, 1.2, 2])
            add_khhb = a1.selectbox("KHHB Bölgesi", ["KHHB 1", "KHHB 2", "KHHB 3", "KHHB 4", "KHHB 5", "İLÇE KETEM"])
            add_ilce = a2.text_input("İlçe Adı", placeholder="Örn: BAKIRKÖY")
            add_kurum = a3.text_input("Kurum / Hastane / KETEM Adı", placeholder="Örn: BAKIRKÖY İLÇE KETEM")

            s1, s2, s3 = st.columns(3)
            add_hpv = s1.selectbox("HPV Durumu", STATUS_OPTIONS, index=0)
            add_mmg = s2.selectbox("MMG Durumu", STATUS_OPTIONS, index=0)
            add_ggk = s3.selectbox("GGK Durumu", STATUS_OPTIONS, index=0)

            nt1, nt2, nt3 = st.columns(3)
            add_hpv_not = nt1.text_area("HPV Notu", height=90)
            add_mmg_not = nt2.text_area("MMG Notu", height=90)
            add_ggk_not = nt3.text_area("GGK Notu", height=90)

            add_ek_not = st.text_area("Ek Koordinasyon Notu", height=70)

            if st.form_submit_button("Yeni Birimi Google Sheet'e Ekle", type="primary"):
                if not add_ilce.strip() or not add_kurum.strip():
                    st.error("İlçe adı ve Kurum adı zorunludur.")
                else:
                    try:
                        client = get_gspread_client(creds_dict)
                        ws = client.open_by_key(sheet_id).worksheet(SHEET_TAB_NAME)
                        ws.append_row(
                            [
                                add_khhb,
                                add_ilce.strip().upper(),
                                add_kurum.strip().upper(),
                                add_ggk,
                                add_ggk_not.strip(),
                                add_hpv,
                                add_hpv_not.strip(),
                                add_mmg,
                                add_mmg_not.strip(),
                                add_ek_not.strip(),
                            ],
                            value_input_option="USER_ENTERED",
                        )
                        st.cache_data.clear()
                        st.success(f"{add_kurum.strip().upper()} başarıyla eklendi.")
                        st.rerun()
                    except Exception as add_err:
                        st.error(f"Ekleme sırasında hata oluştu: {add_err}")
