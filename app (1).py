"""
Ramsis Engineering — Man-Hour Estimation Interface (V4)
Run:  streamlit run app.py

Design: the estimator lists the PLANNED JOINTS of the new equipment (from the drawing).
The model predicts hours for EACH physical joint, sums them (= direct hours), then adds
the indirect/support allowance. Every input is knowable before fabrication begins.
"""
import json, os
import numpy as np, pandas as pd, streamlit as st
try: import joblib
except Exception: joblib=None

st.set_page_config(page_title="Ramsis Man-Hour Estimator", page_icon="🔧", layout="wide")
OUT="v4_outputs"
JOINT_LABEL={"LS":"LS — Longitudinal seam","CS":"CS — Circumferential seam",
 "C":"C — Nozzle flange / circ weld","D":"D — Nozzle set-on / detail weld",
 "J":"J — Structural joint (base ring, head)","T":"T — T joint","MP":"MP — MP joint","OTHER":"Other"}
PART_FOR_JOINT={"LS":"shell","CS":"shell","C":"nozzle","D":"nozzle","J":"base_ring","T":"other","MP":"other"}

@st.cache_resource
def load():
    m=json.load(open(f"{OUT}/model_meta.json")) if os.path.exists(f"{OUT}/model_meta.json") else None
    mod=joblib.load(f"{OUT}/joint_model.pkl") if (joblib and os.path.exists(f"{OUT}/joint_model.pkl")) else None
    return mod,m
model,meta=load()

st.title("🔧 Man-Hour Estimation System")
st.caption("Ramsis Engineering — predicts hours **per physical joint**, then sums to a job estimate.")
if meta is None:
    st.error("Run 01 and 02 (V4) first to create v4_outputs/model_meta.json and joint_model.pkl."); st.stop()

NUM=meta["numeric_features"]; CAT=meta["categorical_features"]
tm=meta.get("final_test_metrics",{})
with st.expander("ℹ️ Model performance on unseen contracts — read before quoting"):
    c=st.columns(4)
    c[0].metric("Median error",f"{tm.get('MedAPE',0):.0f}%")
    c[1].metric("WAPE",f"{tm.get('WAPE',0):.0f}%")
    c[2].metric("Within ±30%",f"{tm.get('within_30pct',0):.0f}%")
    c[3].metric("Under-estimates",f"{tm.get('under_estimation_rate',0):.0f}%")
    st.caption("Validated on contracts the model never saw. Estimates are a guide for a human "
               "estimator, not a replacement. Under-estimation is the commercially risky side.")

st.subheader("1. Job details")
a,b,cc=st.columns(3)
with a: product_type=st.selectbox("Job / equipment type",meta["product_types"])
with b: material=st.selectbox("Main material",["(unknown)"]+meta.get("materials",[]))
with cc: cladding=st.checkbox("Cladded",value=False)

st.subheader("2. Planned joints (from the drawing)")
st.caption("Enter how many of each joint the new equipment needs, and its typical size.")
rows=[]
for jt in [j for j in meta["joint_types"] if j!="OTHER"]:
    with st.container():
        c1,c2,c3,c4=st.columns([2.2,1,1,1])
        c1.markdown(f"**{JOINT_LABEL.get(jt,jt)}**")
        qty=c2.number_input("Qty",min_value=0,value=0,step=1,key=f"q{jt}")
        if PART_FOR_JOINT.get(jt)=="nozzle":
            nb=c3.number_input("NB (inch)",min_value=0.0,value=0.0,step=0.5,key=f"nb{jt}")
            thick=0.0; idmm=0.0; ln=0.0; od=0.0
        else:
            thick=c3.number_input("Thick (mm)",min_value=0.0,value=0.0,step=1.0,key=f"t{jt}")
            idmm=c4.number_input("ID (mm)",min_value=0.0,value=0.0,step=50.0,key=f"i{jt}")
            nb=0.0; ln=0.0; od=0.0
        if qty>0: rows.append(dict(jt=jt,qty=qty,nb=nb,thick=thick,idmm=idmm))

st.divider()
if st.button("Estimate man-hours",type="primary",use_container_width=True):
    if not rows:
        st.warning("Enter at least one planned joint.")
    else:
        recs=[]
        for r in rows:
            base={c:np.nan for c in NUM}
            if "dim_nb_inch" in base and r["nb"]>0: base["dim_nb_inch"]=r["nb"]
            if "dim_thickness_mm" in base and r["thick"]>0: base["dim_thickness_mm"]=r["thick"]
            if "dim_id_mm" in base and r["idmm"]>0: base["dim_id_mm"]=r["idmm"]
            if "has_cladding" in base: base["has_cladding"]=int(cladding)
            base.update({"joint_type":r["jt"],"part_type":PART_FOR_JOINT.get(r["jt"],"other"),
                         "product_type":product_type,
                         "item_material":(material if material!="(unknown)" else np.nan),
                         "flange_material":np.nan})
            recs.append((r,base))
        Xn=pd.DataFrame([b for _,b in recs])[NUM+CAT]
        try: per=np.clip(model.predict(Xn),0,None)
        except Exception as e:
            st.info(f"Model unavailable ({e}); using median rates.")
            med=meta.get("median_hours_by_joint_type",{})
            per=np.array([med.get(r["jt"],4.0) for r,_ in recs])
        qty=np.array([r["qty"] for r,_ in recs])
        subtotal=per*qty; direct=float(subtotal.sum())
        ratio=float(meta.get("indirect_ratio_median",0.0))
        total=direct/(1-ratio) if 0<ratio<0.95 else direct
        indirect=total-direct
        band=float(meta.get("band80",0))*np.sqrt(max(qty.sum(),1))   # errors partly cancel

        st.subheader("Estimate")
        m1,m2,m3=st.columns(3)
        m1.metric("Direct joint hours",f"{direct:,.0f} h")
        m2.metric("Indirect / support",f"{indirect:,.0f} h")
        m3.metric("TOTAL",f"{total:,.0f} h")
        st.info(f"**Likely range: {max(0,total-band):,.0f} – {total+band:,.0f} h** "
                f"(80% band). Indirect allowance = {ratio*100:.0f}% of total, from history.")
        st.markdown("**Breakdown per joint**")
        st.dataframe(pd.DataFrame({
            "Joint type":[JOINT_LABEL.get(r["jt"],r["jt"]) for r,_ in recs],
            "Qty":qty,"Hours each":np.round(per,2),"Subtotal (h)":np.round(subtotal,1)}),
            use_container_width=True,hide_index=True)
        st.caption("Direct hours are predicted per physical joint from drawing inputs only. "
                   "Indirect covers supervision, handling and prep, whose hours are "
                   "hand-estimated in the historical records.")
st.divider()
st.caption("Prototype • man-hours only • physical-joint model • Ramsis Engineering thesis")
