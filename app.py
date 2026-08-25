"""
Ramsis Fabrication Estimator — Streamlit Dashboard (v2: single + batch upload)
Login -> [Single estimate | Batch upload] -> (admin) user management
SECURITY: demonstration login only, NOT production security.
Run:  streamlit run app.py     Requires: model.pkl, model_meta.json
"""
import streamlit as st
import json, os, hashlib, hmac, io
import numpy as np, pandas as pd, joblib

st.set_page_config(page_title="Ramsis Fabrication Estimator", page_icon="🔧", layout="wide")
USERS_FILE = "users.json"

# ---------------- auth (DEMO ONLY) ----------------
def _hash(pw, salt="ramsis_demo_salt"):
    return hashlib.sha256((salt + pw).encode()).hexdigest()
def load_users():
    if not os.path.exists(USERS_FILE):
        u = {"admin": {"pw": _hash("admin123"), "role": "admin"}}
        json.dump(u, open(USERS_FILE, "w")); return u
    return json.load(open(USERS_FILE))
def save_users(u): json.dump(u, open(USERS_FILE, "w"))
def check_login(username, password):
    u = load_users().get(username)
    return u["role"] if (u and hmac.compare_digest(u["pw"], _hash(password))) else None

if "auth" not in st.session_state: st.session_state.auth = None

@st.cache_resource
def load_model():
    if not (os.path.exists("model.pkl") and os.path.exists("model_meta.json")):
        return None, None
    return joblib.load("model.pkl"), json.load(open("model_meta.json"))

# ---------------- prediction helpers ----------------
def predict_df(df, model, meta):
    """Predict hours, range, cost for a dataframe of equipment rows."""
    cols = meta["num_features"] + meta["cat_features"]
    X = df[cols].copy()
    pred = np.clip(model.predict(X), 0, None)
    rate = meta["blended_rate"]
    lo = np.clip(pred * 0.70, 0, None)     # ±30% band (matches reported error)
    hi = pred * 1.30
    out = df.copy()
    out["Predicted_hours"] = pred.round(0)
    out["Range_low"] = lo.round(0)
    out["Range_high"] = hi.round(0)
    out["Predicted_cost"] = (pred * rate).round(0)
    return out

def required_columns(meta):
    return meta["num_features"] + meta["cat_features"]

# ---------------- login screen ----------------
def login_screen():
    st.title("🔧 Ramsis Fabrication Estimator")
    st.caption("Prototype access — demonstration login (not production security)")
    with st.form("login"):
        u = st.text_input("Username"); p = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")
    if ok:
        role = check_login(u, p)
        if role:
            st.session_state.auth = {"user": u, "role": role}; st.rerun()
        else: st.error("Invalid username or password.")
    st.info("Default admin — username: **admin**, password: **admin123** (change after first login).")

# ---------------- MODE 1: single estimate ----------------
def single_estimate(model, meta):
    st.subheader("Enter one equipment item")
    st.write("Provide the joint counts and characteristics from the drawing.")
    jt = meta["joint_types"]
    cols = st.columns(len(jt) if jt else 1)
    jc = {}
    for i, t in enumerate(jt):
        jc[f"njoints_{t}"] = cols[i].number_input(f"{t} joints", min_value=0, value=0, step=1)
    c1, c2, c3 = st.columns(3)
    ID = c1.number_input("Internal diameter (mm)", min_value=0, value=1600, step=50)
    TH = c2.number_input("Thickness (mm)", min_value=0, value=12, step=1)
    LN = c3.number_input("Length (mm)", min_value=0, value=3000, step=100)
    c4, c5 = st.columns(2)
    etype = c4.selectbox("Equipment type", meta.get("equip_types") or ["other"])
    material = c5.selectbox("Material", meta.get("materials") or ["NA"])
    if st.button("Estimate", type="primary"):
        row = dict(jc); row["n_distinct_joints"] = int(sum(jc.values()))
        if "ID_mm_max" in meta["num_features"]: row["ID_mm_max"] = ID
        if "Thickness_mm_max" in meta["num_features"]: row["Thickness_mm_max"] = TH
        if "Length_mm_max" in meta["num_features"]: row["Length_mm_max"] = LN
        if "equip_type" in meta["cat_features"]: row["equip_type"] = etype
        if "material" in meta["cat_features"]: row["material"] = material
        res = predict_df(pd.DataFrame([row]), model, meta).iloc[0]
        cur = meta.get("currency", "BHD")
        m1, m2, m3 = st.columns(3)
        m1.metric("Predicted man-hours", f"{res['Predicted_hours']:,.0f} h")
        m2.metric("Likely range (±30%)", f"{res['Range_low']:,.0f} – {res['Range_high']:,.0f} h")
        m3.metric("Estimated labour cost", f"{res['Predicted_cost']:,.0f} {cur}")
        st.caption(f"Cost = predicted hours × blended rate ({meta['blended_rate']:.2f} {cur}/hour).")
        st.warning("Typical error ~30% (median), larger on very small jobs. Decision support, not a fixed quote.")

# ---------------- MODE 2: batch upload ----------------
def batch_upload(model, meta):
    st.subheader("Upload an Excel/CSV of equipment items")
    req = required_columns(meta)

    # template download
    tmpl = pd.DataFrame(columns=["ContractNo"] + req)
    # add one example row to guide the user
    example = {c: 0 for c in req}
    for c in meta["cat_features"]:
        example[c] = (meta.get("equip_types") or ["drum"])[0] if c=="equip_type" else (meta.get("materials") or ["NA"])[0]
    example["ContractNo"] = "EXAMPLE-01"
    if "ID_mm_max" in example: example["ID_mm_max"]=1600
    if "Thickness_mm_max" in example: example["Thickness_mm_max"]=12
    if "Length_mm_max" in example: example["Length_mm_max"]=3000
    if "n_distinct_joints" in example: example["n_distinct_joints"]=10
    tmpl = pd.DataFrame([example])[["ContractNo"]+req]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        tmpl.to_excel(w, index=False, sheet_name="equipment")
    st.download_button("⬇️ Download blank template (Excel)", buf.getvalue(),
        "equipment_template.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption("Fill one row per equipment item. 'ContractNo' is optional — add it to group items and see a contract total.")

    up = st.file_uploader("Upload your file", type=["xlsx", "xls", "csv"])
    if up is None: return

    try:
        df = pd.read_csv(up) if up.name.lower().endswith(".csv") else pd.read_excel(up)
    except Exception as ex:
        st.error(f"Could not read the file: {ex}"); return
    df.columns = df.columns.str.strip()

    # check for missing required columns
    missing_cols = [c for c in req if c not in df.columns]
    if missing_cols:
        st.error(f"The file is missing required columns: {missing_cols}. "
                 "Download the template above and use those exact column names.")
        return

    # identify bad rows (missing values in required cols) — skip them, warn
    bad_mask = df[req].isna().any(axis=1)
    n_bad = int(bad_mask.sum())
    good = df[~bad_mask].copy()
    if n_bad:
        st.warning(f"{n_bad} row(s) had missing details and were skipped. {len(good)} valid row(s) estimated.")
    if good.empty:
        st.error("No valid rows to estimate after removing incomplete ones."); return

    # predict
    res = predict_df(good, model, meta)
    cur = meta.get("currency", "BHD")

    show_cols = (["ContractNo"] if "ContractNo" in res.columns else []) + \
                meta["cat_features"] + ["n_distinct_joints",
                "Predicted_hours", "Range_low", "Range_high", "Predicted_cost"]
    st.subheader("Results (per equipment item)")
    st.dataframe(res[show_cols], use_container_width=True, hide_index=True)

    # contract totals
    if "ContractNo" in res.columns:
        st.subheader("Contract totals")
        tot = res.groupby("ContractNo").agg(
            items=("Predicted_hours", "size"),
            total_hours=("Predicted_hours", "sum"),
            total_cost=("Predicted_cost", "sum")).reset_index()
        tot["total_hours"] = tot["total_hours"].round(0)
        tot["total_cost"] = tot["total_cost"].round(0)
        tot = tot.rename(columns={"total_cost": f"total_cost_{cur}"})
        st.dataframe(tot, use_container_width=True, hide_index=True)

    # download results
    obuf = io.BytesIO()
    with pd.ExcelWriter(obuf, engine="openpyxl") as w:
        res[show_cols].to_excel(w, index=False, sheet_name="estimates")
    st.download_button("⬇️ Download results (Excel)", obuf.getvalue(),
        "estimates.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.warning("Typical error ~30% (median), larger on very small jobs. Decision support, not a fixed quote.")

# ---------------- admin ----------------
def admin_panel():
    st.subheader("👤 User management (admin only)")
    users = load_users()
    st.write("Current users:", ", ".join(f"**{u}** ({d['role']})" for u, d in users.items()))
    with st.form("add_user"):
        nu = st.text_input("New username"); npw = st.text_input("New password", type="password")
        nrole = st.selectbox("Role", ["user", "admin"]); add = st.form_submit_button("Add user")
    if add:
        if not nu or not npw: st.error("Username and password required.")
        elif nu in users: st.error("That username already exists.")
        else:
            users[nu] = {"pw": _hash(npw), "role": nrole}; save_users(users)
            st.success(f"User '{nu}' added."); st.rerun()
    removable = [u for u in users if u != "admin"]
    if removable:
        with st.form("remove_user"):
            ru = st.selectbox("Remove a user", removable); rm = st.form_submit_button("Remove")
        if rm: users.pop(ru, None); save_users(users); st.success(f"Removed '{ru}'."); st.rerun()

# ---------------- main ----------------
if st.session_state.auth is None:
    login_screen()
else:
    model, meta = load_model()
    with st.sidebar:
        st.write(f"**{st.session_state.auth['user']}**"); st.caption(st.session_state.auth["role"])
        if st.button("Log out"): st.session_state.auth = None; st.rerun()
        st.divider(); st.caption("Prototype for MSc thesis.\nDemo login — not production security.")
    st.title("🔧 Fabrication Man-Hour & Cost Estimator")
    if model is None:
        st.error("Model not found. Run the training/save step to create model.pkl and model_meta.json.")
    else:
        tab1, tab2 = st.tabs(["Single estimate", "Batch upload (Excel)"])
        with tab1: single_estimate(model, meta)
        with tab2: batch_upload(model, meta)
        if st.session_state.auth["role"] == "admin":
            st.divider(); admin_panel()
