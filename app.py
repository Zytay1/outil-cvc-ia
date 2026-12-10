import streamlit as st
import math
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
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

def dessiner_schema_bouclage(lignes_b, boucle_defav_nom, q_tot_lh, hmt_pompe_mce):
    nb = len(lignes_b)
    fig_w = max(10, 3.2 + nb * 2.6)
    fig, ax = plt.subplots(figsize=(fig_w, 5.2))
    ax.set_xlim(0, 3.2 + nb * 2.6)
    ax.set_ylim(0, 6.5)
    ax.axis("off")

    # 1. Production ECS (Ballon rouge à gauche)
    ballon = patches.FancyBboxPatch((0.6, 0.8), 1.1, 2.3, boxstyle="round,pad=0.1,rounding_size=0.45", facecolor="#e61919", edgecolor="#800000", linewidth=2, zorder=3)
    ax.add_patch(ballon)
    ax.text(1.15, 2.05, "Production\nECS", color="white", fontweight="bold", ha="center", va="center", fontsize=10, zorder=4)
    # Manomètre stylisé sur le ballon
    ax.add_patch(plt.Circle((1.15, 1.3), 0.16, facecolor="white", edgecolor="black", linewidth=1, zorder=4))
    ax.plot([1.15, 1.24], [1.3, 1.38], color="black", linewidth=1.2, zorder=5)
    # Arrivée eau froide à gauche
    ax.plot([0.05, 0.6], [1.4, 1.4], color="#e61919", linewidth=3)

    # 2. Collecteur Aller (Rouge) & Collecteur Retour (Jaune pointillé)
    x_first_col = 3.0
    x_last_col = 3.0 + (nb - 1) * 2.5
    y_col_aller = 1.4
    y_col_retour = 0.85

    ax.plot([1.7, x_last_col], [y_col_aller, y_col_aller], color="#e61919", linewidth=3.5, zorder=2)
    ax.plot([1.7, x_last_col + 0.55], [y_col_retour, y_col_retour], color="#f2b705", linestyle="--", linewidth=3, zorder=2)

    # 3. Pompe de circulation + Vanne sur le collecteur retour
    ax.add_patch(plt.Circle((2.15, y_col_retour), 0.22, facecolor="white", edgecolor="black", linewidth=1.8, zorder=4))
    tri_pompe = patches.Polygon([[2.03, y_col_retour], [2.25, y_col_retour + 0.14], [2.25, y_col_retour - 0.14]], closed=True, facecolor="white", edgecolor="black", linewidth=1.3, zorder=5)
    ax.add_patch(tri_pompe)
    ax.text(2.15, 0.35, f"Pompe ECS\n{q_tot_lh:.0f} L/h | {hmt_pompe_mce:.2f} mCE", fontsize=7.5, fontweight="bold", ha="center", va="top", bbox=dict(boxstyle="round,pad=0.2", facecolor="#fff8dc", edgecolor="#f2b705"))

    # Symbole vanne générale retour
    ax.add_patch(patches.Polygon([[2.55, y_col_retour - 0.1], [2.55, y_col_retour + 0.1], [2.67, y_col_retour]], closed=True, facecolor="white", edgecolor="black", linewidth=1.2, zorder=4))
    ax.add_patch(patches.Polygon([[2.79, y_col_retour - 0.1], [2.79, y_col_retour + 0.1], [2.67, y_col_retour]], closed=True, facecolor="white", edgecolor="black", linewidth=1.2, zorder=4))

    # Flèches de sens de circulation globales
    ax.annotate("", xy=(2.45, y_col_aller + 0.18), xytext=(1.9, y_col_aller + 0.18), arrowprops=dict(arrowstyle="->", color="#e61919", lw=1.8))
    ax.annotate("", xy=(1.85, y_col_retour + 0.24), xytext=(2.4, y_col_retour + 0.24), arrowprops=dict(arrowstyle="->", color="#f2b705", lw=1.8))

    # 4. Boucles / Colonnes montantes & Retours
    for idx, b in enumerate(lignes_b):
        xc = x_first_col + idx * 2.5
        xr = xc + 0.55
        is_defav = (b["boucle"] == boucle_defav_nom)

        # Encadré discret si boucle la plus défavorisée
        if is_defav:
            cadre = patches.FancyBboxPatch((xc - 0.85, 1.65), 1.85, 4.55, boxstyle="round,pad=0.05", facecolor="#ffe6e6", edgecolor="#cc0000", linestyle=":", linewidth=1.5, zorder=1)
            ax.add_patch(cadre)
            ax.text(xc + 0.07, 6.02, "★ PLUS DÉFAVORISÉE", color="#cc0000", fontsize=7.5, fontweight="bold", ha="center")

        # Colonne montante Aller (Rouge)
        ax.plot([xc, xc], [y_col_aller, 5.75], color="#e61919", linewidth=3, zorder=2)
        # 3 Antennes + Douches/Puisages à gauche
        for y_ant in [2.6, 3.8, 5.0]:
            ax.plot([xc - 0.55, xc], [y_ant, y_ant], color="#e61919", linewidth=2.2)
            ax.plot([xc - 0.68, xc - 0.42], [y_ant - 0.08, y_ant - 0.08], color="black", linewidth=2.5)
            for dx in [-0.62, -0.55, -0.48]:
                ax.plot([dx, dx], [y_ant - 0.14, y_ant - 0.42], color="black", linestyle=":", linewidth=0.9)

        # Piquage haut retour + Descente Retour (Jaune pointillé)
        ax.plot([xc, xr], [5.45, 5.45], color="#f2b705", linestyle="--", linewidth=2.5)
        ax.plot([xr, xr], [y_col_retour, 5.45], color="#f2b705", linestyle="--", linewidth=2.5, zorder=2)

        # Flèches Aller (montant) et Retour (descendant)
        ax.annotate("", xy=(xc + 0.16, 4.2), xytext=(xc + 0.16, 3.5), arrowprops=dict(arrowstyle="->", color="#e61919", lw=1.5))
        ax.annotate("", xy=(xr + 0.16, 3.5), xytext=(xr + 0.16, 4.2), arrowprops=dict(arrowstyle="->", color="#f2b705", lw=1.5))

        # Organe d'équilibrage (Vanne papillon verticale sur le retour)
        yv = 1.15
        ax.add_patch(patches.Polygon([[xr - 0.1, yv - 0.11], [xr + 0.1, yv - 0.11], [xr, yv]], closed=True, facecolor="white", edgecolor="black", linewidth=1.2, zorder=4))
        ax.add_patch(patches.Polygon([[xr - 0.1, yv + 0.11], [xr + 0.1, yv + 0.11], [xr, yv]], closed=True, facecolor="white", edgecolor="black", linewidth=1.2, zorder=4))
        ax.plot([xr, xr + 0.16], [yv, yv], color="black", linewidth=1.1)

        # Étiquette d'informations techniques en haut de chaque colonne
        nom_vanne_court = b["vanne"].split("(")[0].strip()[:22]
        info_txt = f"{b['boucle']}\nQ = {b['q_lh']:.1f} L/h | v = {b['v_r']:.2f} m/s\nPdC = {b['dp_res']:.2f} mCE | Kv = {b['kv_req']:.2f}\n[{nom_vanne_court}]"
        ax.text(xc + 0.05, 5.82 if not is_defav else 5.65, info_txt, fontsize=7, ha="center", va="bottom",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#cc0000" if is_defav else "#cccccc", lw=1.2))

    plt.tight_layout()
    return fig
def clean_txt(t):
    return str(t).encode("latin-1", "replace").decode("latin-1")

menu = st.sidebar.radio("Modules CVC", list(("💧 Bouclage ECS & Schéma", "🔊 Étude Acoustique", "📄 Analyse PDF CCTP & IA")))

if menu == "💧 Bouclage ECS & Schéma":
    st.header("💧 Dimensionnement Bouclage ECS & Schéma de Principe")
    
    with st.expander("➕ Ajouter un accessoire personnalisé au catalogue (IMI, Oventrop, Caleffi...)"):
        ca1, ca2, ca3, ca4 = st.columns(4)
        new_marque = ca1.text_input("Marque", "IMI TA")
        new_modele = ca2.text_input("Référence / Type", "TA-Therm")
        new_dn = ca3.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40", "DN50")))
        new_kvs = ca4.number_input("Kvs Catalogue", 0.10, 100.0, 1.50, 0.05)
        if st.button("Enregistrer l'accessoire dans le catalogue"):
            nom_complet = f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"
            st.session_state.custom_acc[nom_complet] = {"marque": new_marque, "dn": new_dn, "kvs": new_kvs}
            st.success(f"Accessoire ajouté : {nom_complet}")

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
    st.subheader("1. Renseignement des Boucles / Colonnes")
    df_boucles_init = pd.DataFrame({
        "Boucle": list(("Colonne 1", "Colonne 2", "Colonne 3")),
        "Long. Aller (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Aller (mm)": list((20.0, 26.0, 26.0)),
        "Long. Retour (m)": list((25.0, 40.0, 55.0)),
        "Diam. Int. Retour (mm)": list((14.0, 16.0, 16.0)),
        "Organe Équilibrage": list((liste_acc[0], liste_acc[5], liste_acc[9]))
    })
    df_b_edit = st.data_editor(
        df_boucles_init,
        num_rows="dynamic",
        use_container_width=True,
        key="tab_boucles",
        column_config={"Organe Équilibrage": st.column_config.SelectboxColumn("Organe d'équilibrage (Pied de colonne)", options=liste_acc, required=True)}
    )

    # --- TABLEAU 2 : LES ACCESSOIRES DU RÉSEAU (À PART) ---
    st.subheader("2. Accessoires du Circuit (Catalogue ou Manuel)")
    col_acc1, col_acc2 = st.columns(2)
    with col_acc1:
        st.markdown("**A. Accessoires issus du catalogue (IMI, Oventrop, Caleffi...)**")
        df_acc_cat_init = pd.DataFrame({
            "Accessoire Catalogue": list((liste_acc[12], liste_acc[14])),
            "Quantité": list((1, 2))
        })
        df_a_cat_edit = st.data_editor(
            df_acc_cat_init,
            num_rows="dynamic",
            use_container_width=True,
            key="tab_acc_cat",
            column_config={"Accessoire Catalogue": st.column_config.SelectboxColumn("Accessoire", options=liste_acc, required=True)}
        )
    with col_acc2:
        st.markdown("**B. Accessoires saisis manuellement (Kvs libre)**")
        df_acc_man_init = pd.DataFrame({
            "Désignation": list(("Clapet thermique chaufferie",)),
            "Kvs": list((4.50,)),
            "Quantité": list((1,))
        })
        df_a_man_edit = st.data_editor(
            df_acc_man_init,
            num_rows="dynamic",
            use_container_width=True,
            key="tab_acc_man"
        )

    # --- CALCULS BOUCLES ---
    lignes_b = list()
    for _, row in df_b_edit.iterrows():
        if pd.isna(row["Long. Aller (m)"]) or pd.isna(row["Diam. Int. Aller (mm)"]) or pd.isna(row["Long. Retour (m)"]) or pd.isna(row["Diam. Int. Retour (mm)"]):
            continue
        l_a, d_a = float(row["Long. Aller (m)"]), float(row["Diam. Int. Aller (mm)"])
        l_r, d_r = float(row["Long. Retour (m)"]), float(row["Diam. Int. Retour (mm)"])
        if d_a <= 0 or d_r <= 0:
            continue
        nom_b = str(row["Boucle"]) if not pd.isna(row["Boucle"]) else "Colonne"
        vanne_nom = row["Organe Équilibrage"] if (not pd.isna(row["Organe Équilibrage"]) and row["Organe Équilibrage"] in tous_acc) else liste_acc[0]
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
        st.warning("Renseignez au moins une colonne valide dans le tableau 1 pour afficher le schéma.")
    else:
        q_tot_lh = sum(x["q_lh"] for x in lignes_b)
        q_tot_m3h = q_tot_lh / 1000.0

        # --- CALCULS ACCESSOIRES (Catalogue + Manuel) ---
        lignes_a = list()
        dp_acc_total_mce = 0.0
        for _, ra in df_a_cat_edit.iterrows():
            if pd.isna(ra["Accessoire Catalogue"]) or pd.isna(ra["Quantité"]) or ra["Accessoire Catalogue"] not in tous_acc:
                continue
            qte = int(ra["Quantité"])
            if qte <= 0:
                continue
            acc_nom = ra["Accessoire Catalogue"]
            kvs_a = tous_acc[acc_nom]["kvs"]
            dp_tot_ligne = (((q_tot_m3h / kvs_a)**2) / 0.0981) * qte
            dp_acc_total_mce += dp_tot_ligne
            lignes_a.append({"Source": "Catalogue", "Accessoire": acc_nom, "Quantité": qte, "Kvs": kvs_a, "PdC (mCE)": round(dp_tot_ligne, 3)})

        for _, rm in df_a_man_edit.iterrows():
            if pd.isna(rm["Kvs"]) or pd.isna(rm["Quantité"]) or float(rm["Kvs"]) <= 0 or int(rm["Quantité"]) <= 0:
                continue
            qte = int(rm["Quantité"])
            kvs_m = float(rm["Kvs"])
            nom_m = str(rm["Désignation"]) if not pd.isna(rm["Désignation"]) else "Accessoire manuel"
            dp_tot_ligne = (((q_tot_m3h / kvs_m)**2) / 0.0981) * qte
            dp_acc_total_mce += dp_tot_ligne
            lignes_a.append({"Source": "Manuel", "Accessoire": nom_m, "Quantité": qte, "Kvs": kvs_m, "PdC (mCE)": round(dp_tot_ligne, 3)})

        boucle_defav_obj = max(lignes_b, key=lambda x: x["dp_branche_tot"])
        boucle_defav_nom = boucle_defav_obj["boucle"]
        hmt_branches_max = boucle_defav_obj["dp_branche_tot"]
        hmt_pompe_mce = hmt_branches_max + dp_acc_total_mce

        res_table = list()
        for x in lignes_b:
            dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
            kv_req = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
            x["kv_req"] = kv_req
            autorite = dp_cible_v / (dp_cible_v + x["dp_res"])
            ouv_pct = min(100.0, round((kv_req / x["kvs"]) * 100, 0))
            statut = "✅ OK" if (0.20 <= x["v_r"] <= 0.50 and kv_req <= x["kvs"]) else ("🚨 Kvs trop petit" if kv_req > x["kvs"] else "⚠️ Vitesse")
            res_table.append({
                "Boucle": x["boucle"],
                "Débit (L/h)": round(x["q_lh"], 1),
                "V. Retour (m/s)": round(x["v_r"], 2),
                "PdC Rés. (mCE)": round(x["dp_res"], 2),
                "Organe Équilibrage": x["vanne"],
                "Kv Requis": round(kv_req, 2),
                "Ouverture": f"{ouv_pct:.0f} %",
                "Autorité": round(autorite, 2),
                "Statut": statut
            })

        # --- AFFICHAGE DU SCHÉMA DE PRINCIPE EN TEMPS RÉEL ---
        st.divider()
        st.subheader("3. Schéma de Principe Dynamique du Réseau de Bouclage")
        fig_schema = dessiner_schema_bouclage(lignes_b, boucle_defav_nom, q_tot_lh, hmt_pompe_mce)
        st.pyplot(fig_schema, use_container_width=True)

        # --- SYNTHÈSE & TABLEAUX ---
        st.subheader("4. Dimensionnement Pompe & Réglages")
        st.error(f"🎯 **Boucle la plus défavorisée :** **{boucle_defav_nom}** (PdC réseau = {boucle_defav_obj['dp_res']:.2f} mCE | PdC avec vanne = {hmt_branches_max:.2f} mCE)")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Débit Pompe ECS", f"{q_tot_lh:.1f} L/h", delta=f"{q_tot_m3h:.2f} m³/h", delta_color="off")
        m2.metric("HMT Pompe Totale", f"{hmt_pompe_mce:.2f} mCE", delta=f"{hmt_pompe_mce * 9.81:.1f} kPa", delta_color="off")
        m3.metric("Dont PdC Accessoires", f"{dp_acc_total_mce:.2f} mCE")
        m4.metric("Pertes Thermiques", f"{sum(x['pertes'] for x in lignes_b):.0f} W")

        st.dataframe(pd.DataFrame(res_table), hide_index=True, use_container_width=True)
        if lignes_a:
            st.markdown("**Récapitulatif des accessoires du réseau :**")
            st.dataframe(pd.DataFrame(lignes_a), hide_index=True, use_container_width=True)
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
