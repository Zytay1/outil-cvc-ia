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

CATALOGUE_ACCESSOIRES = {
    "IMI TA - TA-Therm DN15 (Kvs 1.10)": {"marque": "IMI TA", "dn": "DN15", "kvs": 1.10},
    "IMI TA - TA-Therm DN20 (Kvs 2.30)": {"marque": "IMI TA", "dn": "DN20", "kvs": 2.30},
    "IMI TA - STAD DN15 (Kvs 2.52)": {"marque": "IMI TA", "dn": "DN15", "kvs": 2.52},
    "IMI TA - STAD DN20 (Kvs 5.70)": {"marque": "IMI TA", "dn": "DN20", "kvs": 5.70},
    "IMI TA - STAD DN25 (Kvs 8.70)": {"marque": "IMI TA", "dn": "DN25", "kvs": 8.70},
    "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)": {"marque": "Oventrop", "dn": "DN15", "kvs": 0.95},
    "Oventrop - Aquastrom T plus DN20 (Kvs 1.80)": {"marque": "Oventrop", "dn": "DN20", "kvs": 1.80},
    "Oventrop - Aquastrom VT DN15 (Kvs 2.40)": {"marque": "Oventrop", "dn": "DN15", "kvs": 2.40},
    "Oventrop - Aquastrom VT DN20 (Kvs 5.20)": {"marque": "Oventrop", "dn": "DN20", "kvs": 5.20},
    "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)": {"marque": "Caleffi", "dn": "DN15", "kvs": 1.25},
    "Caleffi - ThermoSetter 116 DN20 (Kvs 2.10)": {"marque": "Caleffi", "dn": "DN20", "kvs": 2.10},
    "Caleffi - Clapet Anti-Retour 304 DN20 (Kvs 6.50)": {"marque": "Caleffi", "dn": "DN20", "kvs": 6.50},
    "Caleffi - Clapet Anti-Retour 304 DN25 (Kvs 11.00)": {"marque": "Caleffi", "dn": "DN25", "kvs": 11.00},
    "Oventrop - Vanne Isolement Optibal DN20 (Kvs 14.00)": {"marque": "Oventrop", "dn": "DN20", "kvs": 14.00},
    "IMI TA - Vanne Isolement DN25 (Kvs 22.00)": {"marque": "IMI TA", "dn": "DN25", "kvs": 22.00},
    "Compteur Eau Chaude DN20 (Kvs 5.00)": {"marque": "Standard", "dn": "DN20", "kvs": 5.00},
    "Compteur Eau Chaude DN25 (Kvs 7.00)": {"marque": "Standard", "dn": "DN25", "kvs": 7.00}
}

if "custom_acc" not in st.session_state:
    st.session_state.custom_acc = dict()

def clean_txt(t):
    return str(t).encode("latin-1", "replace").decode("latin-1")

def generer_pdf_bouclage(projet, client_nom, auteur, params, df_res, df_acc_res, boucle_defav, hmt_pompe, q_tot):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_fill_color(20, 60, 110)
    pdf.rect(0, 0, 210, 26, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 9, clean_txt("NOTE DE CALCUL - DIMENSIONNEMENT BOUCLAGE ECS"), ln=True)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, clean_txt("Conformite : NF DTU 60.11 P1-2 / NF DTU 45.2 / Arrete 23/06/1978"), ln=True)
    
    pdf.set_text_color(0, 0, 0)
    pdf.ln(8)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, clean_txt(f"Projet : {projet}  |  Client : {client_nom}  |  Redacteur : {auteur}"), ln=True)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, clean_txt(f"Parametres : T° Dep = {params['t_dep']}°C | T° Ret = {params['t_ret']}°C | T° Amb = {params['t_amb']}°C | Isolation : {params['isol']}"), ln=True)
    pdf.ln(3)

    pdf.set_fill_color(240, 245, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, clean_txt(f"BOUCLE LA PLUS DEFAVORISEE : {boucle_defav}"), border=1, fill=True, ln=True)
    pdf.cell(0, 7, clean_txt(f"POMPE DE BOUCLAGE ECS : Debit = {q_tot:.1f} L/h ({q_tot/1000:.2f} m3/h)  |  HMT = {hmt_pompe:.2f} mCE ({hmt_pompe*9.81:.1f} kPa)"), border=1, fill=True, ln=True)
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, clean_txt("1. Equilibrage des boucles / colonnes"), ln=True)
    cols = list(("Boucle", "Debit (L/h)", "V.Ret (m/s)", "PdC (mCE)", "Vanne Pied Colonne", "Kv Req.", "Ouv."))
    widths = list((36, 20, 20, 20, 58, 18, 18))
    pdf.set_fill_color(225, 230, 240)
    pdf.set_font("Helvetica", "B", 8)
    for col_name, w in zip(cols, widths):
        pdf.cell(w, 7, clean_txt(col_name), border=1, fill=True, align="C")
    pdf.ln()

    pdf.set_font("Helvetica", "", 8)
    for _, r in df_res.iterrows():
        vals = list((r["Boucle"], r["Débit (L/h)"], r["V. Retour (m/s)"], r["PdC Rés. (mCE)"], str(r["Vanne Pied Colonne"])[:32], r["Kv Requis"], r["Ouverture"]))
        for val, w in zip(vals, widths):
            pdf.cell(w, 6, clean_txt(val), border=1, align="C")
        pdf.ln()

    if not df_acc_res.empty:
        pdf.ln(5)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, clean_txt("2. Pertes de charge des accessoires du reseau (Collecteur / Chaufferie)"), ln=True)
        cols_a = list(("Accessoire Catalogue", "Qte", "Kvs unitaire", "Debit traverse (L/h)", "PdC Totale (mCE)"))
        widths_a = list((82, 16, 26, 34, 32))
        pdf.set_fill_color(225, 230, 240)
        pdf.set_font("Helvetica", "B", 8)
        for col_name, w in zip(cols_a, widths_a):
            pdf.cell(w, 7, clean_txt(col_name), border=1, fill=True, align="C")
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for _, ra in df_acc_res.iterrows():
            vals_a = list((str(ra["Accessoire"])[:46], ra["Quantité"], ra["Kvs unitaire"], ra["Débit traversé (L/h)"], ra["PdC Totale (mCE)"]))
            for val, w in zip(vals_a, widths_a):
                pdf.cell(w, 6, clean_txt(val), border=1, align="C")
            pdf.ln()

    pdf.ln(5)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4, clean_txt("Regles de l'art NF DTU 60.11 : T° >= 50°C en tout point du retour. Vitesse retour entre 0.20 et 0.50 m/s. Autorite de vanne recommandee >= 0.30."))
    return bytes(pdf.output())
menu = st.sidebar.radio("Modules CVC", list(("💧 Bouclage ECS & Catalogue", "🔊 Étude Acoustique", "📄 Analyse PDF CCTP & IA")))

if menu == "💧 Bouclage ECS & Catalogue":
    st.header("💧 Dimensionnement Bouclage ECS, Accessoires & Pompe")
    
    with st.expander("➕ Créer un nouvel accessoire catalogue (IMI, Oventrop, Caleffi...)"):
        ca1, ca2, ca3, ca4 = st.columns(4)
        new_marque = ca1.text_input("Marque", "IMI TA")
        new_modele = ca2.text_input("Référence / Type", "TA-Therm")
        new_dn = ca3.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40", "DN50")))
        new_kvs = ca4.number_input("Kvs Catalogue", 0.10, 100.0, 1.50, 0.05)
        if st.button("Ajouter au catalogue"):
            nom_complet = f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"
            st.session_state.custom_acc[nom_complet] = {"marque": new_marque, "dn": new_dn, "kvs": new_kvs}
            st.success(f"Ajouté : {nom_complet}")

    tous_acc = dict(CATALOGUE_ACCESSOIRES)
    tous_acc.update(st.session_state.custom_acc)
    liste_acc = list(tous_acc.keys())

    c1, c2, c3, c4 = st.columns(4)
    t_dep = c1.number_input("T° Départ (°C)", 55.0, 70.0, 60.0, 1.0)
    t_ret = c2.number_input("T° Min Retour (°C)", 50.0, 60.0, 52.0, 0.5)
    t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
    isol = c4.selectbox("Isolation (DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
    
    coeff_k = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
    dt_amb = ((t_dep + t_ret) / 2) - t_amb
    dt_boucle = max(t_dep - t_ret, 1.0)

    # --- TABLEAU 1 : LES BOUCLES ---
    st.subheader("1. Tableau des Boucles / Colonnes")
    df_boucles_init = pd.DataFrame({
        "Boucle": list(("Colonne A (R+2)", "Colonne B (R+4)", "Colonne C (R+5)")),
        "Long. Aller (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Aller (mm)": list((20.0, 26.0, 26.0)),
        "Long. Retour (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Retour (mm)": list((14.0, 16.0, 16.0)),
        "Vanne Pied Colonne": list((liste_acc[0], liste_acc[5], liste_acc[9]))
    })
    df_b_edit = st.data_editor(
        df_boucles_init,
        num_rows="dynamic",
        use_container_width=True,
        key="tab_boucles",
        column_config={"Vanne Pied Colonne": st.column_config.SelectboxColumn("Vanne d'équilibrage", options=liste_acc, required=True)}
    )

    # --- TABLEAU 2 : LES ACCESSOIRES DU RÉSEAU (À PART) ---
    st.subheader("2. Tableau des Accessoires Communs / Singuliers (Clapets, Compteurs, Vannes)")
    st.caption("Ces accessoires s'ajoutent à la perte de charge globale du circuit (peu importe leur emplacement sur la ligne principale).")
    df_acc_init = pd.DataFrame({
        "Accessoire": list((liste_acc[12], liste_acc[14], liste_acc[16])),
        "Quantité": list((1, 2, 1))
    })
    df_a_edit = st.data_editor(
        df_acc_init,
        num_rows="dynamic",
        use_container_width=True,
        key="tab_accessoires",
        column_config={"Accessoire": st.column_config.SelectboxColumn("Accessoire Catalogue", options=liste_acc, required=True)}
    )

    # --- CALCULS BOUCLES (Avec protection contre les lignes vides) ---
    lignes_b = list()
    for _, row in df_b_edit.iterrows():
        if pd.isna(row["Long. Aller (m)"]) or pd.isna(row["Diam. Int. Aller (mm)"]) or pd.isna(row["Long. Retour (m)"]) or pd.isna(row["Diam. Int. Retour (mm)"]):
            continue
        l_a, d_a = float(row["Long. Aller (m)"]), float(row["Diam. Int. Aller (mm)"])
        l_r, d_r = float(row["Long. Retour (m)"]), float(row["Diam. Int. Retour (mm)"])
        if d_a <= 0 or d_r <= 0:
            continue
        nom_b = str(row["Boucle"]) if not pd.isna(row["Boucle"]) else "Boucle"
        vanne_nom = row["Vanne Pied Colonne"] if (not pd.isna(row["Vanne Pied Colonne"]) and row["Vanne Pied Colonne"] in tous_acc) else liste_acc[0]
        kvs_v = tous_acc[vanne_nom]["kvs"]

        pertes = (l_a + l_r) * coeff_k * dt_amb
        q_lh = pertes / (1.163 * dt_boucle)
        q_m3h = q_lh / 1000.0
        q_m3s = q_m3h / 3600.0

        v_r = q_m3s / (math.pi * ((d_r / 1000) / 2)**2)
        j_a = (0.015 * ((q_m3s / (math.pi * ((d_a / 1000) / 2)**2))**2) / (2 * 9.81 * (d_a / 1000))) * 1000
        j_r = (0.015 * (v_r**2) / (2 * 9.81 * (d_r / 1000))) * 1000
        dp_res = ((j_a * l_a + j_r * l_r) / 1000) * 1.25
        dp_min_v = ((q_m3h / kvs_v)**2) / 0.0981
        dp_branche_tot = dp_res + max(dp_min_v, 0.30 * dp_res, 0.15)

        lignes_b.append({"boucle": nom_b, "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_r": v_r, "dp_res": dp_res, "dp_min_v": dp_min_v, "dp_branche_tot": dp_branche_tot, "vanne": vanne_nom, "kvs": kvs_v})

    if not lignes_b:
        st.warning("Veuillez remplir au moins une boucle valide dans le tableau 1.")
    else:
        q_tot_lh = sum(x["q_lh"] for x in lignes_b)
        q_tot_m3h = q_tot_lh / 1000.0

        # --- CALCULS ACCESSOIRES COMMUNS (Traversés par le débit total) ---
        lignes_a = list()
        dp_acc_total_mce = 0.0
        for _, ra in df_a_edit.iterrows():
            if pd.isna(ra["Accessoire"]) or pd.isna(ra["Quantité"]) or ra["Accessoire"] not in tous_acc:
                continue
            qte = int(ra["Quantité"])
            if qte <= 0:
                continue
            acc_nom = ra["Accessoire"]
            kvs_a = tous_acc[acc_nom]["kvs"]
            dp_unit_mce = ((q_tot_m3h / kvs_a)**2) / 0.0981
            dp_tot_ligne = dp_unit_mce * qte
            dp_acc_total_mce += dp_tot_ligne
            lignes_a.append({"Accessoire": acc_nom, "Quantité": qte, "Kvs unitaire": kvs_a, "Débit traversé (L/h)": round(q_tot_lh, 1), "PdC Totale (mCE)": round(dp_tot_ligne, 3)})

        df_acc_res = pd.DataFrame(lignes_a)

        # --- BOUCLE LA PLUS DÉFAVORISÉE & HMT POMPE ---
        boucle_defav_obj = max(lignes_b, key=lambda x: x["dp_branche_tot"])
        boucle_defav_nom = boucle_defav_obj["boucle"]
        hmt_branches_max = boucle_defav_obj["dp_branche_tot"]
        hmt_pompe_mce = hmt_branches_max + dp_acc_total_mce

        # --- RÉGLAGE DES VANNES DE PIED DE COLONNE ---
        res_table = list()
        for x in lignes_b:
            dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
            kv_req = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
            autorite = dp_cible_v / (dp_cible_v + x["dp_res"])
            ouv_pct = min(100.0, round((kv_req / x["kvs"]) * 100, 0))
            statut = "✅ OK" if (0.20 <= x["v_r"] <= 0.50 and kv_req <= x["kvs"]) else ("🚨 Kvs trop petit" if kv_req > x["kvs"] else "⚠️ Vitesse")
            res_table.append({
                "Boucle": x["boucle"],
                "Débit (L/h)": round(x["q_lh"], 1),
                "V. Retour (m/s)": round(x["v_r"], 2),
                "PdC Rés. (mCE)": round(x["dp_res"], 2),
                "Vanne Pied Colonne": x["vanne"],
                "Kv Requis": round(kv_req, 2),
                "Ouverture": f"{ouv_pct:.0f} %",
                "Autorité": round(autorite, 2),
                "Statut": statut
            })

        df_res = pd.DataFrame(res_table)

        st.divider()
        st.subheader("3. Résultats : Boucle Défavorisée & Dimensionnement Pompe ECS")
        st.info(f"🎯 **Boucle la plus défavorisée :** **{boucle_defav_nom}** (PdC réseau = {boucle_defav_obj['dp_res']:.2f} mCE + vanne = {boucle_defav_obj['dp_branche_tot']:.2f} mCE)")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Débit Pompe ECS", f"{q_tot_lh:.1f} L/h", delta=f"{q_tot_m3h:.2f} m³/h", delta_color="off")
        m2.metric("HMT Pompe Totale", f"{hmt_pompe_mce:.2f} mCE", delta=f"{hmt_pompe_mce * 9.81:.1f} kPa", delta_color="off")
        m3.metric("Dont PdC Accessoires", f"{dp_acc_total_mce:.2f} mCE")
        m4.metric("Pertes Thermiques", f"{sum(x['pertes'] for x in lignes_b):.0f} W")

        st.markdown("**Tableau d'équilibrage des boucles :**")
        st.dataframe(df_res, hide_index=True, use_container_width=True)

        if not df_acc_res.empty:
            st.markdown("**Détail des pertes de charge des accessoires communs :**")
            st.dataframe(df_acc_res, hide_index=True, use_container_width=True)

        st.subheader("4. Exportation de la Note de Calcul PDF")
        p1, p2, p3 = st.columns(3)
        nom_proj = p1.text_input("Nom du Projet", "Résidence Les Pins")
        nom_cli = p2.text_input("Client / Maître d'Ouvrage", "Promoteur XYZ")
        nom_aut = p3.text_input("Rédacteur CVC", "Bureau d'Études")

        pdf_bytes = generer_pdf_bouclage(nom_proj, nom_cli, nom_aut, {"t_dep": t_dep, "t_ret": t_ret, "t_amb": t_amb, "isol": isol}, df_res, df_acc_res, boucle_defav_nom, hmt_pompe_mce, q_tot_lh)
        st.download_button("📥 Télécharger le Rapport PDF", data=pdf_bytes, file_name=f"Note_Bouclage_{nom_proj.replace(' ', '_')}.pdf", mime="application/pdf", type="primary")
elif menu == "🔊 Étude Acoustique":
    st.header("🔊 Étude Acoustique Aéraulique (NRA / NF S 31-080)")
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
    st.header("📄 Analyse CCTP & Assistant IA (Multi-modèles)")
    @st.cache_data(show_spinner=False)
    def appel_ia_resilient(prompt_texte, cle_api):
        c = genai.Client(api_key=cle_api)
        for m in list(("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash")):
            try:
                return c.models.generate_content(model=m, contents=prompt_texte).text, m
            except Exception:
                continue
        raise RuntimeError("Quota journalier atteint sur tous les modèles.")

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
                    rep, mod = appel_ia_resilient(p, api_key)
                    st.caption(f"Modèle utilisé : `{mod}`")
                    st.markdown(rep)
                except Exception as err:
                    st.error(str(err))
