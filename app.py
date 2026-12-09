import streamlit as st
import math
import pandas as pd
import matplotlib.pyplot as plt
from pypdf import PdfReader
from google import genai

st.set_page_config(page_title="Suite Ingénierie CVC & IA", page_icon="❄️", layout="wide")
st.title("❄️ Suite Ingénierie CVC & IA (Version Pro)")

api_key = st.secrets.get("GEMINI_API_KEY", "")
client = genai.Client(api_key=api_key) if api_key else None

menu = st.sidebar.radio("Modules CVC", list(("💧 Bouclage Multi-Tronçons & Vannes", "🔊 Étude Acoustique Complète", "📄 Analyse PDF CCTP & IA")))

if menu == "💧 Bouclage Multi-Tronçons & Vannes":
    st.header("💧 Bouclage ECS Multi-Colonnes & Équilibrage (NF DTU 60.11)")
    
    c1, c2, c3, c4 = st.columns(4)
    t_dep = c1.number_input("T° Départ (°C)", 55.0, 70.0, 60.0, 1.0)
    t_ret = c2.number_input("T° Min Retour (°C)", 50.0, 60.0, 52.0, 0.5)
    t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
    isol = c4.selectbox("Isolation (DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
    
    coeff_k = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
    dt_amb = ((t_dep + t_ret) / 2) - t_amb
    dt_boucle = max(t_dep - t_ret, 1.0)

    st.subheader("1. Saisie des boucles / colonnes (Modifiable)")
    df_boucles = pd.DataFrame({
        "Nom Boucle": list(("Colonne A (RDC-R+2)", "Colonne B (RDC-R+4)", "Colonne C (RDC-R+5)")),
        "Long. Aller (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Aller (mm)": list((20.0, 26.0, 26.0)),
        "Long. Retour (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Retour (mm)": list((14.0, 16.0, 16.0))
    })
    df_edit = st.data_editor(df_boucles, num_rows="dynamic", use_container_width=True)

    resultats = list()
    for _, row in df_edit.iterrows():
        l_a, d_a = float(row["Long. Aller (m)"]), float(row["Diam. Int. Aller (mm)"])
        l_r, d_r = float(row["Long. Retour (m)"]), float(row["Diam. Int. Retour (mm)"])
        pertes = (l_a + l_r) * coeff_k * dt_amb
        q_lh = pertes / (1.163 * dt_boucle)
        q_m3s = (q_lh / 1000) / 3600
        v_r = q_m3s / (math.pi * ((d_r / 1000) / 2)**2)
        j_a = (0.015 * ((q_m3s / (math.pi * ((d_a / 1000) / 2)**2))**2) / (2 * 9.81 * (d_a / 1000))) * 1000
        j_r = (0.015 * (v_r**2) / (2 * 9.81 * (d_r / 1000))) * 1000
        dp_mce = ((j_a * l_a + j_r * l_r) / 1000) * 1.25
        statut = "✅ OK" if 0.20 <= v_r <= 0.50 else ("⚠️ Vitesse < 0.20" if v_r < 0.20 else "⚠️ Vitesse > 0.50")
        resultats.append({"Boucle": row["Nom Boucle"], "Pertes (W)": round(pertes, 0), "Débit (L/h)": round(q_lh, 1), "Vitesse Retour (m/s)": round(v_r, 2), "PdC Réseau (mCE)": round(dp_mce, 2), "Conformité": statut})

    res_df = pd.DataFrame(resultats)
    hmt_max = res_df["PdC Réseau (mCE)"].max()
    debit_total = res_df["Débit (L/h)"].sum()
    hmt_pompe = hmt_max + 0.15
    kvs, dp_vannes = list(), list()
    for _, r in res_df.iterrows():
        dp_v_mce = max(hmt_pompe - r["PdC Réseau (mCE)"], 0.15)
        kv = (r["Débit (L/h)"] / 1000) / math.sqrt(dp_v_mce * 0.0981)
        dp_vannes.append(round(dp_v_mce, 2))
        kvs.append(round(kv, 2))
    res_df["PdC à créer Vanne (mCE)"] = dp_vannes
    res_df["Kv Réglage Vanne"] = kvs

    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("Débit Total Pompe", f"{debit_total:.1f} L/h")
    m2.metric("HMT Pompe (avec vanne)", f"{hmt_pompe:.2f} mCE")
    m3.metric("Pertes Thermiques Totales", f"{res_df['Pertes (W)'].sum():.0f} W")
    st.dataframe(res_df, hide_index=True, use_container_width=True)
elif menu == "🔊 Étude Acoustique Complète":
    st.header("🔊 Étude Acoustique Aéraulique (NRA / NF S 31-080)")
    octaves = list(("63 Hz", "125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"))
    pond_a = list((-26.2, -16.1, -8.6, -3.2, 0.0, 1.2, 1.0, -1.1))
    nr_curves = {25: list((55, 44, 35, 29, 25, 22, 20, 18)), 30: list((59, 48, 40, 34, 30, 27, 25, 23)), 35: list((63, 52, 45, 39, 35, 32, 30, 28))}

    col1, col2 = st.columns(list((1, 2)))
    with col1:
        type_local = st.selectbox("Local", list(("Logement (30 dB(A) / NR 25)", "Bureau Standard (38 dB(A) / NR 35)", "Bureau Performant (33 dB(A) / NR 30)")))
        nr_cible = 25 if "NR 25" in type_local else (30 if "NR 30" in type_local else 35)
        db_max = 30 if "30 dB" in type_local else (33 if "33 dB" in type_local else 38)
        vol_local = st.number_input("Volume local (m³)", 10.0, 2000.0, 60.0)
        tr_local = st.number_input("Temps réverbération Tr (s)", 0.2, 3.0, 0.6, 0.1)
        dist_bouche = st.number_input("Distance bouche (m)", 0.5, 15.0, 2.0, 0.5)
        long_gaine = st.number_input("Longueur gaine droite (m)", 0.0, 100.0, 8.0, 1.0)
        nb_coudes = st.number_input("Nombre de coudes 90°", 0, 15, 2, 1)
    with col2:
        df_init = pd.DataFrame({
            "Bande": octaves,
            "Lw Source (dB)": list((65, 68, 70, 68, 65, 60, 55, 50)),
            "Atténuation Autre (dB)": list((2, 3, 4, 5, 5, 5, 5, 5)),
            "Grille (dB)": list((25, 28, 30, 28, 25, 20, 15, 10))
        })
        df_edit = st.data_editor(df_init, hide_index=True, use_container_width=True)

    att_gaine = list((round(0.1*long_gaine,1), round(0.15*long_gaine,1), round(0.2*long_gaine,1), round(0.3*long_gaine,1), round(0.35*long_gaine,1), round(0.4*long_gaine,1), round(0.4*long_gaine,1), round(0.4*long_gaine,1)))
    att_coudes = list((0.5*nb_coudes, 1.0*nb_coudes, 1.5*nb_coudes, 2.0*nb_coudes, 2.5*nb_coudes, 2.5*nb_coudes, 2.0*nb_coudes, 1.5*nb_coudes))
    att_tot_gc = list((round(att_gaine[i]+att_coudes[i],1) for i in range(8)))

    aire_abs = (0.16 * vol_local) / tr_local
    conv_lw_lp = 10 * math.log10((2 / (4 * math.pi * (dist_bouche**2))) + (4 / aire_abs))
    lp_local, lp_dba, manque = list(), list(), list()
    nr_ref = nr_curves[nr_cible]

    for i in range(8):
        att_tot = df_edit.loc[i, "Atténuation Autre (dB)"] + att_gaine[i] + att_coudes[i]
        lw_res = df_edit.loc[i, "Lw Source (dB)"] - att_tot
        lw_tot = 10 * math.log10(10**(lw_res / 10) + 10**(df_edit.loc[i, "Grille (dB)"] / 10))
        lp = lw_tot + conv_lw_lp
        lp_local.append(round(lp, 1))
        lp_dba.append(lp + pond_a[i])
        manque.append(max(0.0, round(lp - nr_ref[i], 1)))

    lp_glob = 10 * math.log10(sum(10**(x / 10) for x in lp_dba))
    c1, c2 = st.columns(2)
    c1.metric("Niveau global", f"{lp_glob:.1f} dB(A)", delta=f"Max: {db_max} dB(A)", delta_color="inverse")
    c2.metric("Courbe visée", f"NR {nr_cible}")

    st.dataframe(pd.DataFrame({"Octave": octaves, "Att. Gaine+Coudes": att_tot_gc, "Lp Local": lp_local, f"NR {nr_cible}": nr_ref, "Silencieux requis (dB)": manque}), hide_index=True, use_container_width=True)
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.plot(octaves, lp_local, marker='o', label="Lp Local", color="red")
    ax.plot(octaves, nr_ref, marker='s', linestyle='--', label=f"NR {nr_cible}", color="green")
    ax.legend()
    st.pyplot(fig)
elif menu == "📄 Analyse PDF CCTP & IA":
    st.header("📄 Analyse de CCTP (PDF ou Texte) & Note de Calcul IA")
    fichier_pdf = st.file_uploader("📂 Charger un CCTP ou une fiche technique (PDF)", type="pdf")
    texte_pdf = ""
    if fichier_pdf:
        reader = PdfReader(fichier_pdf)
        for page in reader.pages[:15]:
            texte_pdf += page.extract_text() or ""
        st.success(f"✅ PDF lu avec succès ({len(reader.pages)} pages, {len(texte_pdf)} caractères extraits).")

    tache = st.selectbox("Action IA", list(("Extraire toutes les exigences CVC, Bouclage et Acoustique", "Rédiger une note de calcul complète prête à rendre", "Vérifier les risques et non-conformités normatives")))
    txt = st.text_area("Texte complémentaire ou résultats de calcul :", value=texte_pdf[:12000], height=200)
    
    if st.button("🚀 Lancer l'analyse IA", type="primary"):
        if not client:
            st.error("Clé API Gemini manquante dans les Secrets.")
        elif txt.strip():
            with st.spinner("Analyse approfondie par Gemini..."):
                prompt = f"Tu es ingénieur bureau d'études CVC en France (NF DTU 60.11, NF DTU 45.2, NRA, NF S 31-080). Tâche : {tache}. Contenu : {txt}"
                res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                st.markdown(res.text)
                st.download_button("📥 Télécharger la note (.txt)", data=res.text, file_name="note_etude_cvc.txt")
