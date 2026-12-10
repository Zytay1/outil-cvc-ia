import streamlit as st
import math
import pandas as pd
import matplotlib.pyplot as plt
from pypdf import PdfReader
from google import genai

st.set_page_config(page_title="Suite CVC & IA Pro", page_icon="❄️", layout="wide")
st.title("❄️ Suite Ingénierie CVC & IA (Synoptique Interactif)")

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

if "boucles_data" not in st.session_state:
    st.session_state.boucles_data = list((
        {"nom": "Colonne 1", "l_a": 25.0, "d_a": 20.0, "l_r": 25.0, "d_r": 14.0, "vanne": "IMI TA - TA-Therm DN15 (Kvs 1.10)"},
        {"nom": "Colonne 2", "l_a": 40.0, "d_a": 26.0, "l_r": 40.0, "d_r": 16.0, "vanne": "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)"},
        {"nom": "Colonne 3", "l_a": 55.0, "d_a": 26.0, "l_r": 55.0, "d_r": 16.0, "vanne": "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)"}
    ))

def generer_svg_synoptique(lignes_calc, idx_defav, q_tot_lh, hmt_pompe):
    nb = len(lignes_calc)
    w_total = max(850, 290 + nb * 230)
    h_total = 350
    x_first = 310
    step_x = 230
    x_last = x_first + (nb - 1) * step_x
    y_aller = 265
    y_retour = 310

    svg = list()
    svg.append(f'<svg viewBox="0 0 {w_total} {h_total}" style="width:100%; height:auto; background:#ffffff; border:1px solid #e0e0e0; border-radius:10px; font-family:Arial,sans-serif;">')
    svg.append('<defs><linearGradient id="ballonGrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#b30000"/><stop offset="40%" stop-color="#ff2a2a"/><stop offset="100%" stop-color="#990000"/></linearGradient></defs>')

    # Collecteur Aller (Rouge) & Retour (Jaune pointillé)
    svg.append(f'<line x1="15" y1="{y_aller}" x2="{x_last}" y2="{y_aller}" stroke="#e61919" stroke-width="4.5"/>')
    svg.append(f'<line x1="120" y1="{y_retour}" x2="{x_last + 48}" y2="{y_retour}" stroke="#f2b705" stroke-width="4" stroke-dasharray="9,5"/>')

    # Ballon Production ECS
    svg.append('<rect x="45" y="165" width="85" height="165" rx="35" fill="url(#ballonGrad)" stroke="#660000" stroke-width="2"/>')
    svg.append('<text x="87" y="225" fill="white" font-size="13" font-weight="bold" text-anchor="middle">Production</text>')
    svg.append('<text x="87" y="242" fill="white" font-size="13" font-weight="bold" text-anchor="middle">ECS</text>')
    svg.append('<circle cx="87" cy="272" r="11" fill="white" stroke="black" stroke-width="1.5"/>')
    svg.append('<line x1="87" y1="272" x2="94" y2="265" stroke="black" stroke-width="1.5"/>')

    # Pompe de circulation + Vanne générale retour
    svg.append(f'<circle cx="175" cy="{y_retour}" r="16" fill="white" stroke="black" stroke-width="2"/>')
    svg.append(f'<polygon points="165,{y_retour} 183,{y_retour-10} 183,{y_retour+10}" fill="white" stroke="black" stroke-width="1.5"/>')
    svg.append(f'<rect x="130" y="330" width="95" height="17" rx="3" fill="#fff8dc" stroke="#f2b705"/>')
    svg.append(f'<text x="177" y="342" fill="#333" font-size="9.5" font-weight="bold" text-anchor="middle">{q_tot_lh:.0f} L/h | {hmt_pompe:.2f} mCE</text>')

    # Vanne papillon horizontale sur collecteur retour
    svg.append(f'<polygon points="215,{y_retour-7} 215,{y_retour+7} 225,{y_retour}" fill="white" stroke="black" stroke-width="1.5"/>')
    svg.append(f'<polygon points="235,{y_retour-7} 235,{y_retour+7} 225,{y_retour}" fill="white" stroke="black" stroke-width="1.5"/>')

    # Flèches globales
    svg.append(f'<polygon points="185,{y_aller-9} 175,{y_aller-13} 175,{y_aller-5}" fill="#e61919"/>')
    svg.append(f'<polygon points="195,{y_retour-9} 205,{y_retour-13} 205,{y_retour-5}" fill="#f2b705"/>')

    # Colonnes / Boucles
    for i, b in enumerate(lignes_calc):
        xc = x_first + i * step_x
        xr = xc + 45
        is_def = (i == idx_defav)

        if is_def:
            svg.append(f'<rect x="{xc - 68}" y="8" width="142" height="328" rx="8" fill="#fff0f0" stroke="#cc0000" stroke-width="1.5" stroke-dasharray="4,3"/>')
            svg.append(f'<text x="{xc + 3}" y="22" fill="#cc0000" font-size="9.5" font-weight="bold" text-anchor="middle">★ PLUS DÉFAVORISÉE</text>')

        # Bandeau titre & résultats en haut de chaque colonne
        svg.append(f'<rect x="{xc - 60}" y="27" width="126" height="38" rx="5" fill="white" stroke="{"#cc0000" if is_def else "#bbbbbb"}" stroke-width="1.2"/>')
        svg.append(f'<text x="{xc + 3}" y="41" fill="#111" font-size="11" font-weight="bold" text-anchor="middle">{b["nom"][:18]}</text>')
        svg.append(f'<text x="{xc + 3}" y="56" fill="#444" font-size="9.5" text-anchor="middle">{b["q_lh"]:.0f} L/h | {b["v_r"]:.2f} m/s | Kv {b["kv_req"]:.2f}</text>')

        # Colonne montante Aller (Rouge)
        svg.append(f'<line x1="{xc}" y1="72" x2="{xc}" y2="{y_aller}" stroke="#e61919" stroke-width="4"/>')

        # 3 Antennes + Douches à gauche
        for ya in (115, 165, 215):
            svg.append(f'<line x1="{xc - 42}" y1="{ya}" x2="{xc}" y2="{ya}" stroke="#e61919" stroke-width="3"/>')
            svg.append(f'<line x1="{xc - 52}" y1="{ya + 4}" x2="{xc - 32}" y2="{ya + 4}" stroke="black" stroke-width="3"/>')
            svg.append(f'<line x1="{xc - 47}" y1="{ya + 8}" x2="{xc - 47}" y2="{ya + 22}" stroke="black" stroke-width="1" stroke-dasharray="2,2"/>')
            svg.append(f'<line x1="{xc - 42}" y1="{ya + 8}" x2="{xc - 42}" y2="{ya + 22}" stroke="black" stroke-width="1" stroke-dasharray="2,2"/>')
            svg.append(f'<line x1="{xc - 37}" y1="{ya + 8}" x2="{xc - 37}" y2="{ya + 22}" stroke="black" stroke-width="1" stroke-dasharray="2,2"/>')

        # Retour en pointillés jaunes
        svg.append(f'<line x1="{xc}" y1="88" x2="{xr}" y2="88" stroke="#f2b705" stroke-width="3.5" stroke-dasharray="7,4"/>')
        svg.append(f'<line x1="{xr}" y1="88" x2="{xr}" y2="{y_retour}" stroke="#f2b705" stroke-width="3.5" stroke-dasharray="7,4"/>')

        # Organe d'équilibrage en pied de colonne
        yv = 288
        svg.append(f'<polygon points="{xr-7},{yv-8} {xr+7},{yv-8} {xr},{yv}" fill="white" stroke="black" stroke-width="1.5"/>')
        svg.append(f'<polygon points="{xr-7},{yv+8} {xr+7},{yv+8} {xr},{yv}" fill="white" stroke="black" stroke-width="1.5"/>')
        svg.append(f'<line x1="{xr}" y1="{yv}" x2="{xr+12}" y2="{yv}" stroke="black" stroke-width="1.5"/>')

    svg.append('</svg>')
    return "".join(svg)
    menu = st.sidebar.radio("Modules CVC", list(("💧 Synoptique Bouclage ECS", "🔊 Étude Acoustique", "📄 Analyse PDF CCTP & IA")))

if menu == "💧 Synoptique Bouclage ECS":
    st.header("💧 Synoptique Interactif de Bouclage ECS")
    
    # Paramètres globaux + Ajout accessoire catalogue sur une barre compacte
    c1, c2, c3, c4, c5 = st.columns(list((1, 1, 1, 1.2, 1.3)))
    t_dep = c1.number_input("T° Départ (°C)", 55.0, 70.0, 60.0, 1.0)
    t_ret = c2.number_input("T° Retour (°C)", 50.0, 60.0, 52.0, 0.5)
    t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
    isol = c4.selectbox("Isolation (DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
    with c5:
        st.write("")
        if st.button("➕ Ajouter une boucle sur le schéma", type="primary", use_container_width=True):
            num = len(st.session_state.boucles_data) + 1
            st.session_state.boucles_data.append({"nom": f"Colonne {num}", "l_a": 35.0, "d_a": 20.0, "l_r": 35.0, "d_r": 14.0, "vanne": "IMI TA - TA-Therm DN15 (Kvs 1.10)"})
            st.rerun()

    tous_acc = dict(CATALOGUE_ACCESSOIRES)
    tous_acc.update(st.session_state.custom_acc)
    liste_acc = list(tous_acc.keys())

    coeff_k = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
    dt_amb = ((t_dep + t_ret) / 2) - t_amb
    dt_boucle = max(t_dep - t_ret, 1.0)

    # --- CALCULS EN DIRECT POUR LE SYNOPTIQUE ---
    lignes_calc = list()
    for b in st.session_state.boucles_data:
        v_nom = b["vanne"] if b["vanne"] in tous_acc else liste_acc[0]
        kvs_v = tous_acc[v_nom]["kvs"]
        pertes = (b["l_a"] + b["l_r"]) * coeff_k * dt_amb
        q_lh = pertes / (1.163 * dt_boucle)
        q_m3h = q_lh / 1000.0
        q_m3s = q_m3h / 3600.0
        v_r = q_m3s / (math.pi * ((b["d_r"] / 1000) / 2)**2)
        j_a = (0.015 * ((q_m3s / (math.pi * ((b["d_a"] / 1000) / 2)**2))**2) / (2 * 9.81 * (b["d_a"] / 1000))) * 1000
        j_r = (0.015 * (v_r**2) / (2 * 9.81 * (b["d_r"] / 1000))) * 1000
        dp_res = ((j_a * b["l_a"] + j_r * b["l_r"]) / 1000) * 1.25
        dp_min_v = ((q_m3h / kvs_v)**2) / 0.0981
        dp_tot = dp_res + max(dp_min_v, 0.30 * dp_res, 0.15)
        lignes_calc.append({"nom": b["nom"], "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_r": v_r, "dp_res": dp_res, "dp_min_v": dp_min_v, "dp_tot": dp_tot, "vanne": v_nom, "kvs": kvs_v})

    idx_defav = max(range(len(lignes_calc)), key=lambda i: lignes_calc[i]["dp_tot"])
    hmt_branches_max = lignes_calc[idx_defav]["dp_tot"]
    q_tot_lh = sum(x["q_lh"] for x in lignes_calc)
    q_tot_m3h = q_tot_lh / 1000.0

    for x in lignes_calc:
        dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
        x["kv_req"] = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
        x["ouv"] = min(100.0, round((x["kv_req"] / x["kvs"]) * 100, 0))

    # --- 1. AFFICHAGE DU SYNOPTIQUE VECTORIEL ---
    svg_html = generer_svg_synoptique(lignes_calc, idx_defav, q_tot_lh, hmt_branches_max)
    st.markdown(svg_html, unsafe_allow_html=True)

    # --- 2. FICHES DE SAISIE DIRECTE SOUS CHAQUE COLONNE DU SYNOPTIQUE ---
    st.caption("Modifiez directement chaque colonne ci-dessous (le synoptique ci-dessus se met à jour instantanément) :")
    cols_ui = st.columns(len(st.session_state.boucles_data))
    a_supprimer = None
    for i, col_box in enumerate(cols_ui):
        with col_box:
            with st.container(border=True):
                h_col1, h_col2 = st.columns(list((4, 1)))
                st.session_state.boucles_data[i]["nom"] = h_col1.text_input("Nom", value=st.session_state.boucles_data[i]["nom"], key=f"nom_{i}", label_visibility="collapsed")
                if len(st.session_state.boucles_data) > 1:
                    if h_col2.button("🗑️", key=f"del_{i}", help="Supprimer cette boucle"):
                        a_supprimer = i

                sc1, sc2 = st.columns(2)
                st.session_state.boucles_data[i]["l_a"] = sc1.number_input("L. Aller (m)", 1.0, 500.0, float(st.session_state.boucles_data[i]["l_a"]), 1.0, key=f"la_{i}")
                st.session_state.boucles_data[i]["d_a"] = sc2.number_input("Ø Aller (mm)", 10.0, 150.0, float(st.session_state.boucles_data[i]["d_a"]), 1.0, key=f"da_{i}")
                st.session_state.boucles_data[i]["l_r"] = sc1.number_input("L. Retour (m)", 1.0, 500.0, float(st.session_state.boucles_data[i]["l_r"]), 1.0, key=f"lr_{i}")
                st.session_state.boucles_data[i]["d_r"] = sc2.number_input("Ø Retour (mm)", 10.0, 150.0, float(st.session_state.boucles_data[i]["d_r"]), 1.0, key=f"dr_{i}")

                idx_v = liste_acc.index(st.session_state.boucles_data[i]["vanne"]) if st.session_state.boucles_data[i]["vanne"] in liste_acc else 0
                st.session_state.boucles_data[i]["vanne"] = st.selectbox("Organe d'équilibrage", liste_acc, index=idx_v, key=f"van_{i}")

                calc = lignes_calc[i]
                badge_v = "✅" if 0.20 <= calc["v_r"] <= 0.50 else "⚠️"
                st.markdown(f"**Réglage :** `Kv = {calc['kv_req']:.2f}` ({calc['ouv']:.0f}%) | {badge_v} `v = {calc['v_r']:.2f} m/s`")

    if a_supprimer is not None:
        st.session_state.boucles_data.pop(a_supprimer)
        st.rerun()

    # --- 3. ACCESSOIRES DU CIRCUIT (CATALOGUE + MANUEL) & POMPE ---
    st.divider()
    with st.expander("➕ Créer un nouvel accessoire dans le catalogue (IMI, Oventrop, Caleffi...)"):
        ca1, ca2, ca3, ca4 = st.columns(4)
        new_marque = ca1.text_input("Marque", "IMI TA")
        new_modele = ca2.text_input("Référence", "TA-Therm")
        new_dn = ca3.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40")))
        new_kvs = ca4.number_input("Kvs Catalogue", 0.10, 100.0, 1.50, 0.05)
        if st.button("Enregistrer dans le catalogue"):
            nom_complet = f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"
            st.session_state.custom_acc[nom_complet] = {"marque": new_marque, "dn": new_dn, "kvs": new_kvs}
            st.rerun()

    st.subheader("Accessoires Communs du Réseau (Clapets, Compteurs, Vannes)")
    col_a1, col_a2 = st.columns(2)
    with col_a1:
        st.markdown("**Catalogue (IMI, Oventrop, Caleffi)**")
        df_acc_cat = st.data_editor(
            pd.DataFrame({"Accessoire": list((liste_acc[12], liste_acc[14])), "Qté": list((1, 2))}),
            num_rows="dynamic", use_container_width=True, key="cat_acc_ed",
            column_config={"Accessoire": st.column_config.SelectboxColumn("Accessoire", options=liste_acc, required=True)}
        )
    with col_a2:
        st.markdown("**Saisie Manuelle (Kvs libre)**")
        df_acc_man = st.data_editor(
            pd.DataFrame({"Désignation": list(("Clapet thermique",)), "Kvs": list((4.50,)), "Qté": list((1,))}),
            num_rows="dynamic", use_container_width=True, key="man_acc_ed"
        )

    dp_acc_tot = 0.0
    for _, ra in df_acc_cat.iterrows():
        if not pd.isna(ra["Accessoire"]) and not pd.isna(ra["Qté"]) and ra["Accessoire"] in tous_acc and int(ra["Qté"]) > 0:
            dp_acc_tot += (((q_tot_m3h / tous_acc[ra["Accessoire"]]["kvs"])**2) / 0.0981) * int(ra["Qté"])
    for _, rm in df_acc_man.iterrows():
        if not pd.isna(rm["Kvs"]) and not pd.isna(rm["Qté"]) and float(rm["Kvs"]) > 0 and int(rm["Qté"]) > 0:
            dp_acc_tot += (((q_tot_m3h / float(rm["Kvs"]))**2) / 0.0981) * int(rm["Qté"])

    hmt_pompe_finale = hmt_branches_max + dp_acc_tot
    st.error(f"🎯 **Boucle la plus défavorisée :** **{lignes_calc[idx_defav]['nom']}**  |  **Pompe de bouclage ECS :** Débit = **{q_tot_lh:.1f} L/h** ({q_tot_m3h:.2f} m³/h) — HMT totale = **{hmt_pompe_finale:.2f} mCE** (dont {dp_acc_tot:.2f} mCE d'accessoires)")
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
