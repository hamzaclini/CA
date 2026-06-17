import streamlit as st
import pandas as pd
from datetime import datetime, date
from pymongo import MongoClient
import os
import hmac


###
client = MongoClient(st.secrets["MONGO_URI"])
db = client[st.secrets["DB_NAME"]]

###
def check_password():
    """Returns `True` if the user had the correct password."""

    def password_entered():
        """Checks whether a password entered by the user is correct."""
        if hmac.compare_digest(st.session_state["password"], st.secrets["password"]):
            st.session_state["password_correct"] = True
            del st.session_state["password"]  # Don't store the password.
        else:
            st.session_state["password_correct"] = False

    # Return True if the password is validated.
    if st.session_state.get("password_correct", False):
        return True

    # Show input for password.
    st.text_input(
        "Password", type="password", on_change=password_entered, key="password"
    )
    if "password_correct" in st.session_state:
        st.error("😕 Password incorrect")
    return False

if not check_password():
    st.stop()  # Do not continue if check_password is not True.

###
CONSULT_PRICES = {
    "Bilans neuropsy": 30,
    "Suivis": 80,
    "Stimulation cognitive": 20,
    "RC": 120,
    "Resti": 25
}

def load_collection(collection, cols):
    try:
        data = list(collection.find({}, {"_id": 0}))
        df = pd.DataFrame(data)

        if df.empty:
            return pd.DataFrame(columns=cols)

        for c in cols:
            if c not in df.columns:
                df[c] = None

        return df[cols]

    except Exception as e:
        st.error(f"Mongo load error: {e}")
        return pd.DataFrame(columns=cols)
    
def insert_schedule_row(collection, row):
    collection.insert_one(row)

def replace_collection(collection, df):
    collection.delete_many({})

    if not df.empty:
        clean_df = df.where(pd.notnull(df), None)
        collection.insert_many(clean_df.to_dict("records"))


schedule_col = db["schedule"]
activity_col = db["activity"]



schedule_cols = ["date", "clinician", "planned_hours", "worked_hours", "status"]
activity_cols = [
    "date",
    "clinician",
    "consult_type",   # ✅ ADDED
    "planned_consults",
    "done_consults",
    "cancelled",
    "no_shows",
    "paid_consults"
]


schedule = load_collection(schedule_col, schedule_cols)
activity = load_collection(activity_col, activity_cols)


#activity["date"] = pd.to_datetime(activity["date"], errors="coerce").dt.date
#schedule["date"] = pd.to_datetime(schedule["date"], errors="coerce").dt.date

page = st.sidebar.selectbox(
    "Navigation",
    ["Entrée du planning quotidien", "Journal activité", "Tableau de bord", "Impact des congés"]
)

if page == "Entrée du planning quotidien":
    st.title("📅 Entrée de l’emploi du temps quotidien")

    with st.form("schedule_form"):
        d = st.date_input("Date", value=date.today())
        clinician = st.selectbox("Clinicienne", ["Coralie", "Natacha"])
        status = st.selectbox("Statut", ["au travail", "en vacances", "absent"])
        planned_hours = st.number_input("Heures planifiées", 0.0, 12.0, 7.0)
        worked_hours = st.number_input("Heures effectuées", 0.0, 12.0, 7.0)

        submitted = st.form_submit_button("Enregistrer")

        if submitted:
            new_row = {
                #"date": datetime.combine(d, datetime.min.time()),
                "date": d.isoformat(),
                "clinician": clinician,
                "planned_hours": planned_hours,
                "worked_hours": worked_hours,
                "status": status
            }
            #schedule = pd.concat([schedule, pd.DataFrame([new_row])])
            insert_schedule_row(schedule_col, new_row)
            #save_collection(schedule_col, schedule)
            st.success("Enregistré!")

elif page == "Journal activité":
    st.title("🩺 Journal d’activité")

    # ensure structure exists
    if activity.empty:
        activity = pd.DataFrame(columns=[
            "date",
            "clinician",
            "consult_type",
            "planned_consults",
            "done_consults",
            "cancelled",
            "no_shows",
            "paid_consults"
        ])



    display_df = activity.copy()

    display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.date
    edited_df = st.data_editor(
    display_df,
    num_rows="dynamic",
    use_container_width=True,
    column_config={
        "date": st.column_config.DateColumn("Date"),
        "clinician": st.column_config.SelectboxColumn(
            "Clinicienne",
            options=["Coralie", "Natacha"]
        ),
        "consult_type": st.column_config.SelectboxColumn(
            "Type de consultation",
            options=list(CONSULT_PRICES.keys())
        ),
        "planned_consults": st.column_config.NumberColumn("Consultations planifiées", min_value=0),
        "done_consults": st.column_config.NumberColumn("Consultations effectuées", min_value=0),
        "no_shows": st.column_config.NumberColumn("PVPPs", min_value=0),
        "cancelled": st.column_config.NumberColumn("Annulées", min_value=0),
        "paid_consults": st.column_config.NumberColumn("Consultations payées", min_value=0),
        }
    )

    # fill empty dates ONLY for new rows

    if st.button("Enregistrer le tableau"):

        save_df = edited_df.copy()

        save_df["date"] = pd.to_datetime(
            save_df["date"],
            errors="coerce"
        ).dt.strftime("%Y-%m-%d")

        save_df["date"] = save_df["date"].where(
            pd.notnull(save_df["date"]),
            None
        )

        replace_collection(activity_col, save_df)
        st.success("Enregistré!")

elif page == "Tableau de bord":
    st.title("📊 Tableau de bord")

    if not activity.empty:

        clinicians = activity["clinician"].dropna().unique()
        selected = st.selectbox("Clinician", ["Tous"] + list(clinicians))

        df = activity.copy()
        dfSchedule = schedule.copy() 

        if selected != "Tous":
            df = df[df["clinician"] == selected]
            dfSchedule = dfSchedule[dfSchedule["clinician"] == selected]

        # ----------------------------
        # CLEAN NUMERIC DATA
        # ----------------------------
        for col in ["done_consults", "planned_consults", "paid_consults"]:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

        for col in ["planned_hours", "worked_hours"]:
            dfSchedule[col] = pd.to_numeric(dfSchedule[col], errors="coerce").fillna(0)

        df["price"] = df["consult_type"].map(CONSULT_PRICES).fillna(0)

        # ----------------------------
        # FINANCIALS (CONSISTENT)
        # ----------------------------
        df["real_money"] = df["paid_consults"] * df["price"]
        df["theoretical_money"] = df["done_consults"] * df["price"]
        df["money_lost"] = df["theoretical_money"] - df["real_money"]

        # ----------------------------
        # DAILY AGGREGATION (IMPORTANT FIX)
        # ----------------------------
        daily_finance = df.groupby("date")[["real_money", "theoretical_money"]].sum()
        daily_ops = df.groupby("date")[["done_consults", "planned_consults"]].sum()

        daily_hours = dfSchedule.groupby("date")[["planned_hours", "worked_hours"]].sum()

        daily_hours["occupancy"] = (
            daily_hours["planned_hours"] /
            daily_hours["worked_hours"].replace(0, pd.NA)
        )

        # ----------------------------
        # DISPLAY
        # ----------------------------
        st.subheader("💰 Chiffre d'affaires")

        c1, c2, c3 = st.columns(3)
        c1.metric("Théorique", df["theoretical_money"].sum())
        c2.metric("Réel", df["real_money"].sum())
        c3.metric("Perte", df["money_lost"].sum())

        st.line_chart(daily_finance)

        st.subheader("📈 Taux d’occupation")
        st.line_chart(daily_hours["occupancy"])

        st.subheader("💳 Revenu par heure")
        total_hours = float(daily_hours["planned_hours"].sum() or 0)
        revenue = df["real_money"].sum()
        payment_rate = revenue / total_hours if total_hours else 0
        #payment_rate = df["paid_consults"].sum() / max(df["done_consults"].sum(), 1)
        st.metric("Revenu par heure", round(payment_rate, 2))

    else:
        st.info("No data yet")

# ----------------------------
# PAGE 5 - Holiday Impact
# ----------------------------

elif page == "Impact des congés":
    st.title("🧠 Impact des congés")

    clinician = st.selectbox("Clinicienne", ["Coralie", "Natacha"])

    col1, col2 = st.columns(2)

    with col1:
        start = st.date_input("Date de début")

    with col2:
        end = st.date_input("Date de fin")

    holiday_hours = st.number_input(
        "Heures de congé",
        min_value=0.0,
        value=7.0,
        step=0.5
    )

    if st.button("Calculer"):

        # ----------------------------
        # CLEAN DATA
        # ----------------------------
        sched = schedule.copy()
        act = activity.copy()

        sched["planned_hours"] = pd.to_numeric(
            sched["planned_hours"],
            errors="coerce"
        ).fillna(0)

        act["paid_consults"] = pd.to_numeric(
            act["paid_consults"],
            errors="coerce"
        ).fillna(0)

        act["price"] = act["consult_type"].map(
            CONSULT_PRICES
        ).fillna(0)

        # ----------------------------
        # REVENUE
        # ----------------------------
        act["real_money"] = (
            act["paid_consults"] * act["price"]
        )

        # ----------------------------
        # REVENUE PER PLANNED HOUR
        # ----------------------------
        revenue_by_clinician = (
            act.groupby("clinician")["real_money"]
            .sum()
        )

        planned_hours_by_clinician = (
            sched.groupby("clinician")["planned_hours"]
            .sum()
        )

        revenue_per_hour = (
            revenue_by_clinician /
            planned_hours_by_clinician.replace(0, pd.NA)
        )

        rate = revenue_per_hour.get(clinician, 0)

        # ----------------------------
        # HOLIDAY IMPACT
        # ----------------------------
        lost_hours = holiday_hours
        lost_euros = lost_hours * rate

        # ----------------------------
        # DISPLAY
        # ----------------------------
        c1, c2, c3 = st.columns(3)

        c1.metric(
            "Heures de congé",
            f"{lost_hours:.1f}"
        )

        c2.metric(
            "Revenu / heure planifiée (€)",
            f"{rate:.2f}"
        )

        c3.metric(
            "Impact estimé sur le chiffre d’affaires (€)",
            f"{lost_euros:.2f}"
        )

        st.caption(
            "Basé sur le chiffre d’affaires historique par heure planifiée."
        )