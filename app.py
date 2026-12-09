import streamlit as st
import math
import pandas as pd
import matplotlib.pyplot as plt
from google import genai

st.set_page_config(page_title="Assistant CVC & IA", page_icon="❄️", layout="wide")
st.title("❄️ Assistant Ingénierie CVC & IA")
st.markdown("Dimensionnement normatif (**Bouclage ECS** & **Acoustique**) + **Gemini IA**.")

api_key = st.secrets.get("GEMINI_API_KEY", "")
client = genai.Client(api_key=api_key) if api_key else None
if not client:
    st.warning("⚠️ Ajoutez `GEMINI_API_KEY` dans les Secrets de Streamlit pour activer l'IA.")

menu = st.sidebar.radio("Navigation", list(("💧 Bouclage ECS", "🔊 Étude Acoustique", "🤖 Assistant IA CVC")))

if menu == "💧 Bouclage ECS":
    st.header("💧 Dimensionnement de Bouclage ECS (NF DTU 60.11)")
    col1, col2 = st.columns(2)
    with col1:
        t_depart = st.number_input("Température départ (°C)", 55.0, 70.0, 60.0, 1.0)
        t_retour_min = st.number_input("Température min retour (°C - Norme ≥ 50°C)", 50.0, 60.0, 52.0, 0.5)
        t_amb = st.number_input("Température ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
        long_antenne = st.number_input("Longueur antenne non bouclée (m)", 0.0, 30.0, 6.0, 0.5)
        diam_int_antenne = st.number_input("Diamètre int. antenne (mm)", 8.0, 50.0, 14.0, 1.0)
    with col2:
        long_aller = st.number_input("Longueur Aller calorifugé (m)", 1.0, 500.0, 45.0, 1.0)
        diam_aller = st.number_input("Diamètre int. Aller (mm)", 10.0, 150.0, 26.0, 1.0)
        long_retour = st.number_input("Longueur Retour calorifugé (m)", 1.0, 500.0, 45.0, 1.0)
        diam_retour = st.number_input("Diamètre int. Retour (mm)", 10.0, 150.0, 16.0, 1.0)
        classe_isol = st.selectbox("Isolation (NF DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))

    vol_antenne = math.pi * ((diam_int_antenne / 1000) / 2)**2 * long_antenne * 1000
    coeff_k = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[classe_isol]
    pertes_w = (long_aller + long_retour) * coeff_k * (((t_depart + t_retour_min) / 2) - t_amb)
    debit_lh = pertes_w / (1.163 * max(t_depart - t_retour_min, 1.0))
    debit_m3s = (debit_lh / 1000) / 3600
    v_aller = debit_m3s / (math.pi * ((diam_aller / 1000) / 2)**2)
    v_retour = debit_m3s / (math.pi * ((diam_retour / 1000) / 2)**2)
    j_aller = (0.015 * (v_aller**2) / (2 * 9.81 * (diam_aller / 1000))) * 1000
    j_retour = (0.015 * (v_retour**2) / (2 * 9.81 * (diam_retour / 1000))) * 1000
    hmt_mce = ((j_aller * long_aller + j_retour * long_retour) / 1000) * 1.25

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Déperditions", f"{pertes_w:.0f} W")
    c2.metric("Débit bouclage", f"{debit_lh:.1f} L/h")
    c3.metric("Vitesse Retour", f"{v_retour:.2f} m/s")
    c4.metric("HMT estimée", f"{hmt_mce:.2f} mCE")

    if vol_antenne > 3.0 or long_antenne > 8.0:
        st.error(f"🚨 Antenne non conforme : {vol_antenne:.2f} L (Max 3 L) | {long_antenne} m (Max 8 m).")
    else:
        st.success(f"✅ Antenne conforme : {vol_antenne:.2f} L et {long_antenne} m.")

    if v_retour < 0.20 or v_retour > 0.50:
        st.warning("⚠️ Vitesse retour hors plage normative (0,20 à 0,50 m/s).")
    else:
        st.success("✅ Vitesse retour conforme (0,20 à 0,50 m/s).")
elif menu == "🔊 Étude Acoustique":
    st.header("🔊 Étude Acoustique Aéraulique (NRA / NF S 31-080)")
    octaves = list(("63 Hz", "125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"))
    pond_a = list((-26.2, -16.1, -8.6, -3.2, 0.0, 1.2, 1.0, -1.1))
    nr_curves = {
        25: list((55, 44, 35, 29, 25, 22, 20, 18)),
        30: list((59, 48, 40, 34, 30, 27, 25, 23)),
        35: list((63, 52, 45, 39, 35, 32, 30, 28))
    }

    col1, col2 = st.columns(list((1, 2)))
    with col1:
        type_local = st.selectbox("Local", list(("Logement (30 dB(A) / NR 25)", "Bureau Standard (38 dB(A) / NR 35)", "Bureau Performant (33 dB(A) / NR 30)")))
        nr_cible = 25 if "NR 25" in type_local else (30 if "NR 30" in type_local else 35)
        db_max = 30 if "30 dB" in type_local else (33 if "33 dB" in type_local else 38)
        vol_local = st.number_input("Volume local (m³)", 10.0, 2000.0, 60.0)
        tr_local = st.number_input("Temps réverbération Tr (s)", 0.2, 3.0, 0.6, 0.1)
        dist_bouche = st.number_input("Distance bouche (m)", 0.5, 15.0, 2.0, 0.5)
    with col2:
        df_init = pd.DataFrame({
            "Bande": octaves,
            "Lw Source (dB)": list((65, 68, 70, 68, 65, 60, 55, 50)),
            "Atténuation (dB)": list((5, 8, 12, 15, 18, 20, 20, 18)),
            "Grille (dB)": list((25, 28, 30, 28, 25, 20, 15, 10))
        })
        df_edit = st.data_editor(df_init, hide_index=True, use_container_width=True)

    aire_abs = (0.16 * vol_local) / tr_local
    conv_lw_lp = 10 * math.log10((2 / (4 * math.pi * (dist_bouche**2))) + (4 / aire_abs))
    lp_local, lp_dba, manque = list(), list(), list()
    nr_ref = nr_curves[nr_cible]

    for i in range(8):
        lw_res = df_edit.loc[i, "Lw Source (dB)"] - df_edit.loc[i, "Atténuation (dB)"]
        lw_tot = 10 * math.log10(10**(lw_res / 10) + 10**(df_edit.loc[i, "Grille (dB)"] / 10))
        lp = lw_tot + conv_lw_lp
        lp_local.append(round(lp, 1))
        lp_dba.append(lp + pond_a[i])
        manque.append(max(0.0, round(lp - nr_ref[i], 1)))

    lp_glob = 10 * math.log10(sum(10**(x / 10) for x in lp_dba))
    c1, c2 = st.columns(2)
    c1.metric("Niveau global", f"{lp_glob:.1f} dB(A)", delta=f"Max: {db_max} dB(A)", delta_color="inverse")
    c2.metric("Courbe visée", f"NR {nr_cible}")

    if lp_glob > db_max or max(manque) > 0:
        st.error("🚨 Dépassement : ajoutez un piège à son selon le tableau ci-dessous.")
    else:
        st.success("✅ Conforme sans silencieux supplémentaire.")

    st.dataframe(pd.DataFrame({"Octave": octaves, "Lp Local": lp_local, f"NR {nr_cible}": nr_ref, "Silencieux requis (dB)": manque}), hide_index=True, use_container_width=True)
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.plot(octaves, lp_local, marker='o', label="Lp Local", color="red")
    ax.plot(octaves, nr_ref, marker='s', linestyle='--', label=f"NR {nr_cible}", color="green")
    ax.legend()
    st.pyplot(fig)

elif menu == "🤖 Assistant IA CVC":
    st.header("🤖 Assistant IA CVC (CCTP & Note de Calcul)")
    tache = st.selectbox("Tâche", list(("Extraire les contraintes d'un CCTP", "Rédiger une note de calcul justificative", "Proposer des solutions acoustiques/hydrauliques")))
    txt = st.text_area("Collez votre texte ou résultats ici :", height=180)
    if st.button("🚀 Lancer l'IA", type="primary"):
        if not client:
            st.error("Ajoutez votre clé API dans les Secrets de Streamlit.")
        elif txt.strip():
            with st.spinner("Analyse en cours..."):
                prompt = f"Tu es ingénieur CVC en France (NF DTU 60.11, NRA, NF S 31-080). Tâche : {tache}. Données : {txt}"
                res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                st.markdown(res.text)
                st.download_button("📥 Télécharger (.txt)", data=res.text, file_name="note_cvc.txt")
