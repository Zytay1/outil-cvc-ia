import streamlit as st
import math
import pandas as pd
import matplotlib.pyplot as plt
from pypdf import PdfReader
from fpdf import FPDF
from google import genai

st.set_page_config(page_title="Suite CVC & IA Pro", page_icon="❄️", layout="wide")
st.title("❄️ Suite Ingénierie CVC & IA (Bouclage ECS & Acoustique)")

api_key = st.secrets.get("GEMINI_API_KEY", "")
client = genai.Client(api_key=api_key) if api_key else None

# --- CATALOGUE ACCESSOIRES BOUCLAGE ECS (IMI, OVENTROP, CALEFFI) ---
CATALOGUE_VANNES = {
    "IMI TA - TA-Therm (Thermostatique ECS) DN15 (Kvs 1.10)": {"marque": "IMI TA", "dn": "DN15", "kvs": 1.10, "type": "Thermostatique"},
    "IMI TA - TA-Therm (Thermostatique ECS) DN20 (Kvs 2.30)": {"marque": "IMI TA", "dn": "DN20", "kvs": 2.30, "type": "Thermostatique"},
    "IMI TA - STAD (Équilibrage manuel) DN15 (Kvs 2.52)": {"marque": "IMI TA", "dn": "DN15", "kvs": 2.52, "type": "Manuel"},
    "IMI TA - STAD (Équilibrage manuel) DN20 (Kvs 5.70)": {"marque": "IMI TA", "dn": "DN20", "kvs": 5.70, "type": "Manuel"},
    "IMI TA - STAD (Équilibrage manuel) DN25 (Kvs 8.70)": {"marque": "IMI TA", "dn": "DN25", "kvs": 8.70, "type": "Manuel"},
    "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)": {"marque": "Oventrop", "dn": "DN15", "kvs": 0.95, "type": "Thermostatique"},
    "Oventrop - Aquastrom T plus DN20 (Kvs 1.80)": {"marque": "Oventrop", "dn": "DN20", "kvs": 1.80, "type": "Thermostatique"},
    "Oventrop - Aquastrom VT (Manuel) DN15 (Kvs 2.40)": {"marque": "Oventrop", "dn": "DN15", "kvs": 2.40, "type": "Manuel"},
    "Oventrop - Aquastrom VT (Manuel) DN20 (Kvs 5.20)": {"marque": "Oventrop", "dn": "DN20", "kvs": 5.20, "type": "Manuel"},
    "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)": {"marque": "Caleffi", "dn": "DN15", "kvs": 1.25, "type": "Thermostatique"},
    "Caleffi - ThermoSetter 116 DN20 (Kvs 2.10)": {"marque": "Caleffi", "dn": "DN20", "kvs": 2.10, "type": "Thermostatique"},
    "Caleffi - AutoFlow 127 (Débit fixe) DN15 (Kvs 1.50)": {"marque": "Caleffi", "dn": "DN15", "kvs": 1.50, "type": "Auto-équilibrage"},
    "Caleffi - AutoFlow 127 (Débit fixe) DN20 (Kvs 3.20)": {"marque": "Caleffi", "dn": "DN20", "kvs": 3.20, "type": "Auto-équilibrage"}
}

if "custom_vannes" not in st.session_state:
    st.session_state.custom_vannes = dict()

def clean_txt(t):
    return str(t).encode("latin-1", "replace").decode("latin-1")

def generer_pdf_bouclage(projet, client_nom, auteur, params, df_res, hmt_pompe, q_tot):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_fill_color(20, 60, 110)
    pdf.rect(0, 0, 210, 28, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 10, clean_txt("NOTE DE CALCUL - EQUILIBRAGE BOUCLAGE ECS"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, clean_txt("Conformite : NF DTU 60.11 P1-2 / NF DTU 45.2 / Arrete 23/06/1978"), ln=True)
    
    pdf.set_text_color(0, 0, 0)
    pdf.ln(10)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, clean_txt(f"Projet : {projet}  |  Client : {client_nom}  |  Redacteur : {auteur}"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, clean_txt(f"Parametres : T° Depart = {params['t_dep']}°C | T° Retour = {params['t_ret']}°C | T° Amb = {params['t_amb']}°C | Isolation : {params['isol']}"), ln=True)
    pdf.cell(0, 6, clean_txt(f"Pompe de bouclage : Debit total = {q_tot:.1f} L/h  |  HMT requise = {hmt_pompe:.2f} mCE"), ln=True)
    pdf.ln(5)

    cols = list(("Boucle", "Debit (L/h)", "V.Ret (m/s)", "PdC (mCE)", "Accessoire / Vanne", "Kv Req.", "Reglage"))
    widths = list((36, 20, 20, 20, 56, 18, 20))
    pdf.set_fill_color(230, 235, 245)
    pdf.set_font("Helvetica", "B", 8)
    for col_name, w in zip(cols, widths):
        pdf.cell(w, 8, clean_txt(col_name), border=1, fill=True, align="C")
    pdf.ln()

    pdf.set_font("Helvetica", "", 8)
    for _, r in df_res.iterrows():
        vals = list((r["Boucle"], r["Débit (L/h)"], r["V. Retour (m/s)"], r["PdC Rés. (mCE)"], r["Vanne Choisie"][:32], r["Kv Requis"], r["Ouverture (%)"]))
        for val, w in zip(vals, widths):
            pdf.cell(w, 7, clean_txt(val), border=1, align="C")
        pdf.ln()

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 5, clean_txt("Rappels regles de l'art (NF DTU 60.11) : Temperature >= 50°C en tout point du retour. Vitesse retour comprise entre 0.20 et 0.50 m/s. Autorite de vanne recommandee >= 0.30. Antennes non bouclees limitees a 3 L et 8 m."))
    return bytes(pdf.output())

menu = st.sidebar.radio("Modules CVC", list(("💧 Bouclage ECS & Catalogue Vannes", "🔊 Étude Acoustique (Prochainement)", "📄 Analyse PDF CCTP & IA")))

if menu == "💧 Bouclage ECS & Catalogue Vannes":
    st.header("💧 Dimensionnement Bouclage ECS, Catalogue & Rapport PDF")
    
    with st.expander("➕ Ajouter un accessoire personnalisé au catalogue (IMI, Oventrop, Caleffi, etc.)"):
        ca1, ca2, ca3, ca4 = st.columns(4)
        new_marque = ca1.text_input("Marque", "IMI TA")
        new_modele = ca2.text_input("Modèle / Référence", "TA-Therm")
        new_dn = ca3.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40")))
        new_kvs = ca4.number_input("Valeur Kvs catalogue", 0.10, 50.0, 1.50, 0.05)
        if st.button("Enregistrer l'accessoire dans la liste"):
            nom_complet = f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"
            st.session_state.custom_vannes[nom_complet] = {"marque": new_marque, "dn": new_dn, "kvs": new_kvs, "type": "Personnalisé"}
            st.success(f"Accessoire ajouté : {nom_complet}")

    toutes_vannes = dict(CATALOGUE_VANNES)
    toutes_vannes.update(st.session_state.custom_vannes)
    liste_noms_vannes = list(toutes_vannes.keys())

    c1, c2, c3, c4 = st.columns(4)
    t_dep = c1.number_input("T° Départ (°C - Norme ≥ 55°C)", 55.0, 70.0, 60.0, 1.0)
    t_ret = c2.number_input("T° Min Retour (°C - Norme ≥ 50°C)", 50.0, 60.0, 52.0, 0.5)
    t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
    isol = c4.selectbox("Isolation (NF DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
    
    coeff_k = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
    dt_amb = ((t_dep + t_ret) / 2) - t_amb
    dt_boucle = max(t_dep - t_ret, 1.0)

    st.subheader("1. Réseau de bouclage & Choix des vannes par colonne")
    df_init = pd.DataFrame({
        "Boucle": list(("Colonne A (R+2)", "Colonne B (R+4)", "Colonne C (R+5)")),
        "Long. Aller (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Aller (mm)": list((20.0, 26.0, 26.0)),
        "Long. Retour (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Retour (mm)": list((14.0, 16.0, 16.0)),
        "Vanne Catalogue": list((liste_noms_vannes[0], liste_noms_vannes[5], liste_noms_vannes[9]))
    })
    df_edit = st.data_editor(
        df_init,
        num_rows="dynamic",
        use_container_width=True,
        column_config={"Vanne Catalogue": st.column_config.SelectboxColumn("Accessoire / Vanne", options=liste_noms_vannes, required=True)}
    )

    # Calculs hydrauliques + Autorité de vanne + Réglage Kv
    lignes = list()
    for _, row in df_edit.iterrows():
        l_a, d_a = float(row["Long. Aller (m)"]), float(row["Diam. Int. Aller (mm)"])
        l_r, d_r = float(row["Long. Retour (m)"]), float(row["Diam. Int. Retour (mm)"])
        vanne_nom = row["Vanne Catalogue"]
        kvs_vanne = toutes_vannes[vanne_nom]["kvs"]
        
        pertes = (l_a + l_r) * coeff_k * dt_amb
        q_lh = pertes / (1.163 * dt_boucle)
        q_m3h = q_lh / 1000.0
        q_m3s = q_m3h / 3600.0
        
        v_r = q_m3s / (math.pi * ((d_r / 1000) / 2)**2)
        j_a = (0.015 * ((q_m3s / (math.pi * ((d_a / 1000) / 2)**2))**2) / (2 * 9.81 * (d_a / 1000))) * 1000
        j_r = (0.015 * (v_r**2) / (2 * 9.81 * (d_r / 1000))) * 1000
        dp_res_mce = ((j_a * l_a + j_r * l_r) / 1000) * 1.25
        
        # Perte de charge minimale vanne grande ouverte (dP_min = (Q / Kvs)^2 en bar -> mCE)
        dp_min_vanne_mce = ((q_m3h / kvs_vanne)**2) / 0.0981
        lignes.append({"boucle": row["Boucle"], "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_r": v_r, "dp_res": dp_res_mce, "dp_min_v": dp_min_vanne_mce, "vanne": vanne_nom, "kvs": kvs_vanne})

    # HMT pompe calée sur la branche la plus défavorisée (avec autorité vanne >= 0.30 si possible)
    hmt_pompe = max((x["dp_res"] + max(x["dp_min_v"], 0.30 * x["dp_res"], 0.15)) for x in lignes)
    q_tot = sum(x["q_lh"] for x in lignes)

    res_table = list()
    for x in lignes:
        dp_cible_v = max(hmt_pompe - x["dp_res"], x["dp_min_v"])
        kv_req = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
        autorite = dp_cible_v / (dp_cible_v + x["dp_res"])
        ouv_pct = min(100.0, round((kv_req / x["kvs"]) * 100, 0))
        
        alerte = "✅ OK"
        if x["v_r"] < 0.20 or x["v_r"] > 0.50:
            alerte = "⚠️ Vitesse"
        elif kv_req > x["kvs"]:
            alerte = "🚨 Kvs trop faible"
        elif autorite < 0.25:
            alerte = "⚠️ Autorité < 0.25"

        res_table.append({
            "Boucle": x["boucle"],
            "Débit (L/h)": round(x["q_lh"], 1),
            "V. Retour (m/s)": round(x["v_r"], 2),
            "PdC Rés. (mCE)": round(x["dp_res"], 2),
            "Vanne Choisie": x["vanne"],
            "Kv Requis": round(kv_req, 2),
            "Ouverture (%)": f"{ouv_pct:.0f} %",
            "Autorité": round(autorite, 2),
            "Statut": alerte
        })

    df_res = pd.DataFrame(res_table)
    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("Débit Total Pompe", f"{q_tot:.1f} L/h")
    m2.metric("HMT Pompe Calculée", f"{hmt_pompe:.2f} mCE")
    m3.metric("Déperditions Totales", f"{sum(x['pertes'] for x in lignes):.0f} W")
    st.dataframe(df_res, hide_index=True, use_container_width=True)

    st.subheader("2. Générer la Note de Calcul PDF (Illimité, sans quota IA)")
    p1, p2, p3 = st.columns(3)
    nom_proj = p1.text_input("Nom du Projet", "Résidence Les Pins")
    nom_cli = p2.text_input("Maître d'Ouvrage / Client", "Promoteur XYZ")
    nom_aut = p3.text_input("Chargé d'affaires CVC", "Bureau d'Études")
    
    pdf_bytes = generer_pdf_bouclage(nom_proj, nom_cli, nom_aut, {"t_dep": t_dep, "t_ret": t_ret, "t_amb": t_amb, "isol": isol}, df_res, hmt_pompe, q_tot)
    st.download_button("📥 Télécharger le Rapport PDF", data=pdf_bytes, file_name=f"Note_Bouclage_{nom_proj.replace(' ', '_')}.pdf", mime="application/pdf", type="primary")

elif menu == "🔊 Étude Acoustique (Prochainement)":
    st.header("🔊 Étude Acoustique Aéraulique (NRA / NF S 31-080)")
    st.info("Module prêt pour les prochaines améliorations détaillées (silencieux, plénums, régénération).")
    octaves = list(("63 Hz", "125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"))
    pond_a = list((-26.2, -16.1, -8.6, -3.2, 0.0, 1.2, 1.0, -1.1))
    nr_curves = {25: list((55, 44, 35, 29, 25, 22, 20, 18)), 30: list((59, 48, 40, 34, 30, 27, 25, 23)), 35: list((63, 52, 45, 39, 35, 32, 30, 28))}
    
    col1, col2 = st.columns(list((1, 2)))
    with col1:
        type_local = st.selectbox("Local", list(("Logement (30 dB(A) / NR 25)", "Bureau Standard (38 dB(A) / NR 35)", "Bureau Performant (33 dB(A) / NR 30)")))
        nr_cible = 25 if "NR 25" in type_local else (30 if "NR 30" in type_local else 35)
        vol_local = st.number_input("Volume local (m³)", 10.0, 2000.0, 60.0)
        tr_local = st.number_input("Temps réverbération Tr (s)", 0.2, 3.0, 0.6, 0.1)
        dist_bouche = st.number_input("Distance bouche (m)", 0.5, 15.0, 2.0, 0.5)
    with col2:
        df_init = pd.DataFrame({"Bande": octaves, "Lw Source (dB)": list((65, 68, 70, 68, 65, 60, 55, 50)), "Atténuation (dB)": list((5, 8, 12, 15, 18, 20, 20, 18)), "Grille (dB)": list((25, 28, 30, 28, 25, 20, 15, 10))})
        df_edit = st.data_editor(df_init, hide_index=True, use_container_width=True)

    aire_abs = (0.16 * vol_local) / tr_local
    conv = 10 * math.log10((2 / (4 * math.pi * (dist_bouche**2))) + (4 / aire_abs))
    lp_loc, lp_dba, manque = list(), list(), list()
    for i in range(8):
        lw_res = df_edit.loc[i, "Lw Source (dB)"] - df_edit.loc[i, "Atténuation (dB)"]
        lp = 10 * math.log10(10**(lw_res / 10) + 10**(df_edit.loc[i, "Grille (dB)"] / 10)) + conv
        lp_loc.append(round(lp, 1))
        lp_dba.append(lp + pond_a[i])
        manque.append(max(0.0, round(lp - nr_curves[nr_cible][i], 1)))
    st.metric("Niveau global calculé", f"{10 * math.log10(sum(10**(x / 10) for x in lp_dba)):.1f} dB(A)")
    st.dataframe(pd.DataFrame({"Octave": octaves, "Lp Local": lp_loc, f"NR {nr_cible}": nr_curves[nr_cible], "Silencieux requis (dB)": manque}), hide_index=True, use_container_width=True)

elif menu == "📄 Analyse PDF CCTP & IA":
    st.header("📄 Analyse CCTP & Assistant IA (Anti-épuisement multi-modèles)")
    
    @st.cache_data(show_spinner=False)
    def appel_ia_resilient(prompt_texte, cle_api):
        c = genai.Client(api_key=cle_api)
        modeles = list(("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"))
        derniere_err = ""
        for m in modeles:
            try:
                rep = c.models.generate_content(model=m, contents=prompt_texte)
                return rep.text, m
            except Exception as e:
                derniere_err = str(e)
                continue
        raise RuntimeError(f"Tous les modèles ont atteint leur quota : {derniere_err}")

    fichier_pdf = st.file_uploader("📂 Charger un CCTP (PDF)", type="pdf")
    texte_pdf = ""
    if fichier_pdf:
        reader = PdfReader(fichier_pdf)
        for page in reader.pages[:15]:
            texte_pdf += page.extract_text() or ""
        st.success(f"PDF lu ({len(reader.pages)} pages).")

    tache = st.selectbox("Action", list(("Extraire les exigences CVC, Bouclage et Acoustique", "Rédiger une synthèse technique", "Détecter les non-conformités normatives")))
    txt = st.text_area("Contenu à analyser :", value=texte_pdf[:12000], height=180)
    if st.button("🚀 Analyser avec l'IA", type="primary"):
        if not api_key:
            st.error("Configurez GEMINI_API_KEY dans les Secrets Streamlit.")
        elif txt.strip():
            with st.spinner("Analyse en cours..."):
                try:
                    p = f"Tu es ingénieur CVC en France (NF DTU 60.11, NRA, NF S 31-080). Tâche : {tache}. Texte : {txt}"
                    reponse_ia, modele_utilise = appel_ia_resilient(p, api_key)
                    st.caption(f"Modèle utilisé : `{modele_utilise}` (mise en cache active)")
                    st.markdown(reponse_ia)
                except Exception as err:
                    st.error(str(err))

