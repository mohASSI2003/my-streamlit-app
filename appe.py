import streamlit as st
import sqlite3
import pandas as pd
import tempfile
import os
import re
from collections import Counter
import plotly.express as px
import plotly.graph_objects as go


st.set_page_config(
    page_title="Management Reports Dashboard",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 🔥 إزالة الفراغ العلوي الافتراضي
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1rem;
        }
    </style>
    """,
    unsafe_allow_html=True
)

# =================== CONFIG ===================
DASH_PASSWORD = "1234"      # <-- change it
TABLE_NAME = "patients"     # SQLite table name

st.set_page_config(page_title="Khan Younis Clinic — Reports", layout="wide")
st.sidebar.image("logo.png", width=420)
st.sidebar.divider()


# =================== GLOBAL STYLES ===================
st.markdown("""
<style>
.kpi-wrap {display:flex; gap:12px; flex-wrap:wrap; margin: 10px 0 14px 0;}
.kpi-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  padding: 14px 16px;
  min-width: 260px;
  box-shadow: 0 1px 2px rgba(0,0,0,0.05);
}
.kpi-label {font-size: 13px; color: #6b7280; margin-bottom: 6px;}
.kpi-value {font-size: 22px; font-weight: 700; color: #111827;}
.kpi-sub {font-size: 12px; color: #9ca3af; margin-top: 4px;}
.section-title {margin-top: 0.2rem;}
</style>
""", unsafe_allow_html=True)

st.title("🏥 Khan Younis Clinic — Reports")

# =================== AUTH (MAIN PAGE) ===================
if "auth_ok" not in st.session_state:
    st.session_state.auth_ok = False

if not st.session_state.auth_ok:
    st.subheader("🔐 Sign In")

    with st.form("login_form"):
        pw = st.text_input("Password", type="password")
        submit = st.form_submit_button("Sign In")

    if submit:
        if pw == DASH_PASSWORD:
            st.session_state.auth_ok = True
            st.success("Access granted.")
            st.rerun()
        else:
            st.error("Invalid password.")

    st.stop()

# =================== SIDEBAR: LOGOUT ===================


# =================== DATA UPLOAD (SIDEBAR) ===================
st.sidebar.markdown("### 📂 Load Database")

uploaded = st.sidebar.file_uploader(
    "",
    type=["db", "sqlite"],
    label_visibility="collapsed"
)

@st.cache_data(show_spinner=False)
def load_patients(db_bytes: bytes) -> pd.DataFrame:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp.write(db_bytes)
        tmp_path = tmp.name

    try:
        conn = sqlite3.connect(tmp_path)
        try:
            df = pd.read_sql_query(f"SELECT * FROM {TABLE_NAME}", conn)
        finally:
            conn.close()
        return df
    finally:
        os.remove(tmp_path)

if uploaded is None:
    st.info("Upload a SQL file from the sidebar to view reports.")
    st.stop()

df_all = load_patients(uploaded.getvalue())
if df_all.empty:
    st.warning("The database contains no records in the patients table.")
    st.stop()

# =================== DATE HANDLING + LAST UPDATE ===================
if "visit_date" not in df_all.columns:
    st.error("Column 'visit_date' is missing. Date filtering and last update cannot be computed.")
    st.stop()

df_all["visit_date"] = pd.to_datetime(df_all["visit_date"], errors="coerce")
df_all = df_all[df_all["visit_date"].notna()].copy()
last_update = df_all["visit_date"].max()

# =================== DATE FILTER (SIDEBAR ONLY) ===================
st.sidebar.header("Date Filter")
dmin = df_all["visit_date"].min().date()
dmax = df_all["visit_date"].max().date()

mode = st.sidebar.radio("Mode", ["Single day", "Date range"], index=1)

if mode == "Single day":
    day = st.sidebar.date_input("Day", value=dmax)
    df = df_all[df_all["visit_date"].dt.date == day].copy()
else:
    start = st.sidebar.date_input("From", value=dmin)
    end = st.sidebar.date_input("To", value=dmax)

    if start > end:
        st.sidebar.error("'From' must be earlier than 'To'.")
        df = df_all.iloc[0:0].copy()
    else:
        df = df_all[(df_all["visit_date"].dt.date >= start) & (df_all["visit_date"].dt.date <= end)].copy()

# =================== KPI CARDS (OFFICIAL LOOK) ===================
st.markdown(f"""
<div class="kpi-wrap">
  <div class="kpi-card">
    <div class="kpi-label">🕒 Last Update (from database)</div>
    <div class="kpi-value">{last_update.strftime("%Y-%m-%d %H:%M")}</div>
    <div class="kpi-sub">Computed using max(visit_date)</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">✅ Total Visits (filtered)</div>
    <div class="kpi-value">{len(df):,}</div>
    <div class="kpi-sub">Based on selected date/day</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">📦 Total Visits (overall)</div>
    <div class="kpi-value">{len(df_all):,}</div>
    <div class="kpi-sub">All records in uploaded database</div>
  </div>
</div>
""", unsafe_allow_html=True)

st.divider()

# =================== HELPERS: MEDS & QTY ===================
def clean_med(x) -> str:
    if x is None:
        return ""
    s = str(x).strip()
    if s.lower() in ["", "none", "nan", "null", "0", "-"]:
        return ""
    return s

def qty_to_number(x):
    """
    - "1*3" => 3
    - "1*3*5" => 15
    - "2 x 3" => 6
    - "2×3" => 6
    - "10ml" => 10
    """
    if x is None:
        return None

    s = str(x).strip().lower()
    if s in ["", "none", "nan", "null", "-"]:
        return None

    s = s.replace("×", "*").replace("x", "*")

    nums = re.findall(r"\d+(?:\.\d+)?", s)
    if not nums:
        return None

    if "*" in s or len(nums) > 1:
        product = 1.0
        for n in nums:
            try:
                product *= float(n)
            except:
                pass
        return product

    try:
        return float(nums[0])
    except:
        return None

def explode_meds(df_in: pd.DataFrame) -> pd.DataFrame:
    pairs = [("med1", "qty1"), ("med2", "qty2"), ("med3", "qty3")]
    rows = []
    for med_col, qty_col in pairs:
        if med_col in df_in.columns:
            meds = df_in[med_col].apply(clean_med)
            qtys = df_in[qty_col].apply(qty_to_number) if qty_col in df_in.columns else None
            for i in range(len(df_in)):
                med = meds.iat[i]
                if not med:
                    continue
                qty = qtys.iat[i] if qtys is not None else None
                rows.append({
                    "visit_date": df_in["visit_date"].iat[i] if "visit_date" in df_in.columns else None,
                    "medicine": med,
                    "qty": qty
                })
    return pd.DataFrame(rows)
import io

def make_excel_bytes(df_to_export: pd.DataFrame, sheet_name: str = "Data") -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # حتى لو df فاضي، نضمن وجود ورقة
        if df_to_export is None or df_to_export.empty:
            pd.DataFrame({"Message": ["No data for selected period"]}).to_excel(
                writer, index=False, sheet_name=sheet_name
            )
        else:
            df_to_export.to_excel(writer, index=False, sheet_name=sheet_name)

    return output.getvalue()

st.sidebar.divider()
st.sidebar.markdown("### 📥 Export")

excel_bytes = make_excel_bytes(df, sheet_name="Filtered_Data")

st.sidebar.download_button(
    "⬇️ Download Excel",
    data=excel_bytes,
    file_name="clinic_data_export.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)

# =================== TABS ===================
tab1, tab2, tab3, tab4 = st.tabs([
    "🏥 Clinics",
    "📊 Disaggregation",
    "💊 Medicines",
    "🩺 Diagnoses"
])

# =================== TABLE 1 ===================
with tab1:
    st.subheader("Table 1: Total Cases According to Clinics")

    if "clinic" not in df.columns:
        st.error("Column 'clinic' is missing.")
    else:
        # aggregate
        t1 = df["clinic"].astype(str).value_counts().reset_index()
        t1.columns = ["Clinic", "Cases"]
        total_visits = int(t1["Cases"].sum())

        left, right = st.columns([1, 2])

        with left:
            st.markdown("**Clinic Summary (Counts)**")
            st.dataframe(t1, use_container_width=True, height=420)
            st.caption(f"Grand Total: {total_visits:,}")

        with right:
            st.markdown("**No. of Cases According to Clinics (Bar)**")
            st.bar_chart(t1.set_index("Clinic")["Cases"])

        st.divider()

        st.markdown("### Clinic Distribution (Donut)")
        st.caption("Values shown are counts (not percentages). Center shows total visits.")
        # Keep Top 10 clinics, group the rest as "Other"
        top_n = 10
        t1_sorted = t1.sort_values("Cases", ascending=False).reset_index(drop=True)

        top = t1_sorted.head(top_n).copy()
        rest_sum = int(t1_sorted.iloc[top_n:]["Cases"].sum())

        if rest_sum > 0:
            top = pd.concat(
                [top, pd.DataFrame([{"Clinic": "Other", "Cases": rest_sum}])],
                ignore_index=True
            )

        t1_plot = top
        total_visits = int(t1_plot["Cases"].sum())

        labels = t1_plot["Clinic"].tolist()
        values = t1_plot["Cases"].tolist()

        fig = go.Figure()

        # الطبقة 1: أسماء العيادات خارج مع خطوط (بدون أرقام داخل)
        fig.add_trace(go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            sort=False,
            textposition="outside",
            texttemplate="%{label}",       # ✅ خارج: الاسم فقط
            hovertemplate="<b>%{label}</b><br>Cases: %{value}<extra></extra>",
            showlegend=False
        ))

        # الطبقة 2: الأرقام داخل اللون (بدون أسماء)
        fig.add_trace(go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            sort=False,
            textposition="inside",
            texttemplate="%{value}",       # ✅ داخل: العدد فقط
            hovertemplate="<b>%{label}</b><br>Cases: %{value}<extra></extra>",
            showlegend=False,
            marker=dict(line=dict(color="white", width=1))
        ))

        # وسط الدونات: الإجمالي
        fig.update_layout(
            margin=dict(l=10, r=10, t=10, b=10),
            annotations=[
                dict(
                    text=f"Total<br><b>{total_visits:,}</b>",
                    x=0.5, y=0.5,
                    font_size=18,
                    showarrow=False
                )
            ]
        )

        st.plotly_chart(fig, use_container_width=True)



# =================== TABLE 2 ===================
with tab2:
    st.subheader("Table 2: Disaggregation (Date × Age Group × Sex)")

    required = {"visit_date", "age", "gender"}
    missing = [c for c in required if c not in df.columns]
    if missing:
        st.error(f"Missing required columns: {missing}")
    else:
        tmp = df.copy()
        tmp["Date"] = tmp["visit_date"].dt.date

        tmp["age_num"] = pd.to_numeric(tmp["age"], errors="coerce")
        tmp = tmp[tmp["age_num"].notna()].copy()

        def age_bucket(a: float) -> str:
            if a < 18:
                return "<18"
            if a <= 65:
                return "18-65"
            return ">=65"

        tmp["AgeGroup"] = tmp["age_num"].apply(age_bucket)

        g = tmp["gender"].astype(str).str.strip().str.upper()
        tmp["Sex"] = g.replace({
            "MALE": "M", "M": "M", "ذكر": "M",
            "FEMALE": "F", "F": "F", "أنثى": "F", "انثى": "F",
        })
        tmp = tmp[tmp["Sex"].isin(["M", "F"])].copy()

        value_col = "id" if "id" in tmp.columns else "patient_name"

        pivot = (
            tmp.pivot_table(
                index="Date",
                columns=["AgeGroup", "Sex"],
                values=value_col,
                aggfunc="count",
                fill_value=0
            )
            .sort_index()
        )

        # ترتيب الأعمدة
        order = [("<18","M"), ("<18","F"), ("18-65","M"), ("18-65","F"), (">=65","M"), (">=65","F")]
        cols = [c for c in order if c in pivot.columns]
        if cols:
            pivot = pivot[cols]

        # ================== NEW PART: add missing dates ==================
        # نحدد الفترة المعروضة
        if mode == "Single day":
            all_days = pd.date_range(day, day)
        else:
            all_days = pd.date_range(start, end)

        # نعيد فهرسة الجدول ليشمل كل الأيام
        pivot = pivot.reindex(all_days.date, fill_value=0)
        pivot.index.name = "Date"

        # ================== Styling: color empty days ==================
        def highlight_zero_rows(row):
            if row.sum() == 0:
                return ["background-color: #f3f4f6"] * len(row)  # رمادي فاتح
            else:
                return [""] * len(row)

        styled = pivot.style.apply(highlight_zero_rows, axis=1)

        st.dataframe(styled, use_container_width=True, height=500)

        st.download_button(
            "Download Table 2 (CSV)",
            data=pivot.reset_index().to_csv(index=False).encode("utf-8-sig"),
            file_name="table2_disaggregation_full_dates.csv",
            mime="text/csv",
        )


# =================== MEDICINES ===================
with tab3:
    st.subheader("Medicines & Quantities (within selected date filter)")
    st.caption("This report uses med1/qty1, med2/qty2, med3/qty3 when available.")

    meds_df = explode_meds(df)

    if meds_df.empty:
        st.warning("No medicine records found in the selected period (or medicine columns are missing).")
    else:
        total_lines = len(meds_df)
        unique_meds = meds_df["medicine"].nunique()
        total_qty = meds_df["qty"].dropna().sum()

        c1, c2, c3 = st.columns(3)

        with c1:
            st.metric("Total Prescribed Items (lines)", f"{total_lines:,}")
            st.caption("Each medicine entry (med1/med2/med3) counts as 1 line.")

        with c2:
            st.metric("Unique Medicine Names", f"{unique_meds:,}")
            st.caption("Number of distinct medicine names in the selected period.")

        with c3:
            st.metric("Total Calculated Quantity", f"{int(total_qty):,}")
            st.caption("Parsed from qty fields (e.g., 1*3*5 → 15).")

        with st.expander("ℹ️ What do these indicators mean?"):
            st.markdown("""
        **Total Prescribed Items (lines)**  
        Counts how many medicine entries exist (each filled med1/med2/med3 counts as 1).

        **Unique Medicine Names**  
        Counts distinct medicine names after cleaning (case/spacing may affect this).

        **Total Calculated Quantity**  
        Sums numeric quantities after parsing:
        - `1*3` = 3  
        - `1*3*5` = 15  
        - `10ml` = 10  
        If a value cannot be parsed, it is excluded from the total.
        """)

        st.divider()

        top_count = meds_df["medicine"].value_counts().head(15).reset_index()
        top_count.columns = ["Medicine", "Count"]

        left, right = st.columns([1, 2])
        with left:
            st.markdown("**Top 15 Medicines (by frequency)**")
            st.dataframe(top_count, use_container_width=True, height=420)
        with right:
            st.bar_chart(top_count.set_index("Medicine")["Count"])

        meds_qty = meds_df.dropna(subset=["qty"]).copy()
        if meds_qty.empty:
            st.info("No numeric quantities found. Showing frequency only.")
        else:
            top_qty = meds_qty.groupby("medicine")["qty"].sum().sort_values(ascending=False).head(15).reset_index()
            top_qty.columns = ["Medicine", "Total Qty"]

            st.divider()
            left2, right2 = st.columns([1, 2])
            with left2:
                st.markdown("**Top 15 Medicines (by total quantity)**")
                st.dataframe(top_qty, use_container_width=True, height=420)
            with right2:
                st.bar_chart(top_qty.set_index("Medicine")["Total Qty"])


with tab4:
    st.subheader("🩺 Diagnoses Analysis")
    st.caption("Analysis of diagnoses within the selected date range.")

    # اسم عمود التشخيص (غيّره إذا كان مختلف عندك)
    DIAG_COL = "diagnosis"

    if DIAG_COL not in df.columns:
        st.warning(f"Column '{DIAG_COL}' was not found in the data.")
    else:
        diag = df[["visit_date", DIAG_COL]].copy()

        # تنظيف البيانات
        diag[DIAG_COL] = diag[DIAG_COL].astype(str).str.strip()
        diag = diag[
            diag[DIAG_COL].notna()
            & (diag[DIAG_COL] != "")
            & (diag[DIAG_COL].str.lower() != "nan")
        ]

        if diag.empty:
            st.warning("No diagnosis records found in the selected period.")
        else:
            # =================== KPIs ===================
            total_diag_lines = len(diag)
            unique_diags = diag[DIAG_COL].nunique()

            daily_counts = diag.groupby(diag["visit_date"].dt.date).size()
            avg_per_day = daily_counts.mean() if len(daily_counts) > 0 else 0

            d1, d2, d3 = st.columns(3)
            with d1:
                st.metric("Diagnosis Records", f"{total_diag_lines:,}")
                st.caption("Each filled diagnosis entry counts as one record.")
            with d2:
                st.metric("Unique Diagnoses", f"{unique_diags:,}")
                st.caption("Number of distinct diagnosis names.")
            with d3:
                st.metric("Average per Day", f"{avg_per_day:.2f}")
                st.caption("Average number of diagnoses per day in selected period.")

            st.divider()

            # =================== Top Diagnoses ===================
            st.markdown("### Top 15 Diagnoses (by frequency)")

            top_diag = diag[DIAG_COL].value_counts().head(15).reset_index()
            top_diag.columns = ["Diagnosis", "Count"]

            left, right = st.columns([1, 2])
            with left:
                st.dataframe(top_diag, use_container_width=True, height=420)
            with right:
                st.bar_chart(top_diag.set_index("Diagnosis")["Count"])

            st.divider()

            # =================== Daily Trend (with all dates) ===================


            # =================== Optional: Diagnoses by Clinic ===================
            if "clinic" in df.columns:
                st.divider()
                st.markdown("### Diagnoses by Clinic (Top 10)")

                diag_clinic = df[["clinic", DIAG_COL]].copy()
                diag_clinic["clinic"] = diag_clinic["clinic"].astype(str).str.strip()
                diag_clinic[DIAG_COL] = diag_clinic[DIAG_COL].astype(str).str.strip()

                diag_clinic = diag_clinic[
                    (diag_clinic["clinic"] != "")
                    & (diag_clinic[DIAG_COL] != "")
                    & (diag_clinic[DIAG_COL].str.lower() != "nan")
                ]

                if not diag_clinic.empty:
                    top_dc = (
                        diag_clinic.groupby(["clinic", DIAG_COL])
                        .size()
                        .reset_index(name="Count")
                        .sort_values("Count", ascending=False)
                        .head(10)
                    )

                    st.dataframe(top_dc, use_container_width=True)
                else:
                    st.info("No data available for Diagnoses by Clinic.")
