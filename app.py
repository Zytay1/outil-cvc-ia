import streamlit as st
import math
import pandas as pd

st.set_page_config(page_title="Bouclage ECS - Synoptique Interactif", page_icon="💧", layout="wide")
st.title("💧 Dimensionnement Bouclage ECS & Synoptique Interactif (NF DTU 60.11)")

MATERIAUX_TUBES = {
    "Cuivre": {"rug_mm": 0.0015, "facteur_isol": 1.00},
    "Multicouche": {"rug_mm": 0.007, "facteur_isol": 0.92},
    "PER / PE-Xa": {"rug_mm": 0.007, "facteur_isol": 0.90},
    "Acier Inox": {"rug_mm": 0.015, "facteur_isol": 1.02}
}

CATALOGUE_DEFAUT = {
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

if "catalogue_vannes" not in st.session_state:
    st.session_state.catalogue_vannes = dict(CATALOGUE_DEFAUT)

if "boucles_data" not in st.session_state:
    st.session_state.boucles_data = list((
        {"nom": "Colonne 1", "mat": "Cuivre", "l_a": 25.0, "d_a": 20.0, "l_r": 25.0, "d_r": 14.0, "vanne": "IMI TA - TA-Therm DN15 (Kvs 1.10)"},
        {"nom": "Colonne 2", "mat": "Multicouche", "l_a": 40.0, "d_a": 26.0, "l_r": 40.0, "d_r": 16.0, "vanne": "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)"},
        {"nom": "Colonne 3", "mat": "Cuivre", "l_a": 55.0, "d_a": 26.0, "l_r": 55.0, "d_r": 16.0, "vanne": "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)"}
    ))

def calcul_pdc_lineaire_mce(q_m3s, d_mm, longueur_m, rug_mm):
    if q_m3s <= 0 or d_mm <= 0 or longueur_m <= 0:
        return 0.0, 0.0
    d_m = d_mm / 1000.0
    sec = math.pi * ((d_m / 2.0)**2)
    v = q_m3s / sec
    nu = 0.475e-6
    re = (v * d_m) / nu
    if re < 2300:
        f = 64.0 / max(re, 1.0)
    else:
        f = 0.25 / (math.log10(((rug_mm / 1000.0) / (3.7 * d_m)) + (5.74 / (re**0.9)))**2)
    dp_mce = f * (longueur_m / d_m) * ((v**2) / (2 * 9.81))
    return dp_mce, v
def generer_svg_synoptique(lignes_calc, acc_places, idx_defav, q_tot_lh, hmt_pompe):
    nb = len(lignes_calc)
    w_total = max(880, 310 + nb * 240)
    h_total = 370
    x_first = 320
    step_x = 240
    x_last = x_first + (nb - 1) * step_x
    y_aller = 275
    y_retour = 322

    svg = list()
    svg.append(f'<svg viewBox="0 0 {w_total} {h_total}" style="width:100%; height:auto; background:#ffffff; border:1px solid #d0d7de; border-radius:10px; font-family:Arial,sans-serif;">')
    svg.append('<style>.hover-elem { cursor: pointer; transition: opacity 0.15s; } .hover-elem:hover { opacity: 0.72; }</style>')
    svg.append('<defs><linearGradient id="ballonGrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#b30000"/><stop offset="40%" stop-color="#ff2a2a"/><stop offset="100%" stop-color="#990000"/></linearGradient></defs>')

    svg.append(f'<g class="hover-elem"><title>Collecteur Aller ECS | Débit total : {q_tot_lh:.1f} L/h</title>')
    svg.append(f'<line x1="15" y1="{y_aller}" x2="{x_last}" y2="{y_aller}" stroke="#e61919" stroke-width="5"/></g>')

    svg.append(f'<g class="hover-elem"><title>Collecteur Retour Bouclage | Débit total : {q_tot_lh:.1f} L/h</title>')
    svg.append(f'<line x1="120" y1="{y_retour}" x2="{x_last + 48}" y2="{y_retour}" stroke="#f2b705" stroke-width="4.5" stroke-dasharray="9,5"/></g>')

    svg.append('<g class="hover-elem"><title>Production ECS (Ballon de stockage / échangeur)</title>')
    svg.append('<rect x="45" y="170" width="85" height="170" rx="35" fill="url(#ballonGrad)" stroke="#660000" stroke-width="2"/>')
    svg.append('<text x="87" y="232" fill="white" font-size="13" font-weight="bold" text-anchor="middle">Production</text>')
    svg.append('<text x="87" y="249" fill="white" font-size="13" font-weight="bold" text-anchor="middle">ECS</text>')
    svg.append('<circle cx="87" cy="278" r="11" fill="white" stroke="black" stroke-width="1.5"/>')
    svg.append('<line x1="87" y1="278" x2="94" y2="271" stroke="black" stroke-width="1.5"/></g>')

    svg.append(f'<g class="hover-elem"><title>Pompe Bouclage ECS | Débit : {q_tot_lh:.1f} L/h ({q_tot_lh/1000:.2f} m³/h) | HMT : {hmt_pompe:.2f} mCE</title>')
    svg.append(f'<circle cx="175" cy="{y_retour}" r="16" fill="white" stroke="black" stroke-width="2"/>')
    svg.append(f'<polygon points="165,{y_retour} 183,{y_retour-10} 183,{y_retour+10}" fill="white" stroke="black" stroke-width="1.5"/></g>')
    svg.append('<rect x="128" y="342" width="98" height="18" rx="3" fill="#fff8dc" stroke="#f2b705"/>')
    svg.append(f'<text x="177" y="354" fill="#333" font-size="9.5" font-weight="bold" text-anchor="middle">{q_tot_lh:.0f} L/h | {hmt_pompe:.2f} mCE</text>')

    x_acc_ret, x_acc_all = 222, 222
    for acc in acc_places:
        if acc["pos"] == "Collecteur Général Retour":
            svg.append(f'<g class="hover-elem"><title>{acc["nom"]} (Qté: {acc["qte"]}) | Kvs: {acc["kvs"]} | PdC: {acc["dp"]:.3f} mCE</title>')
            svg.append(f'<rect x="{x_acc_ret-8}" y="{y_retour-8}" width="16" height="16" rx="2" fill="#0066cc" stroke="white" stroke-width="1.5"/>')
            svg.append(f'<text x="{x_acc_ret}" y="{y_retour+3}" fill="white" font-size="8" font-weight="bold" text-anchor="middle">A</text></g>')
            x_acc_ret += 22
        elif acc["pos"] == "Collecteur Général Aller":
            svg.append(f'<g class="hover-elem"><title>{acc["nom"]} (Qté: {acc["qte"]}) | Kvs: {acc["kvs"]} | PdC: {acc["dp"]:.3f} mCE</title>')
            svg.append(f'<rect x="{x_acc_all-8}" y="{y_aller-8}" width="16" height="16" rx="2" fill="#0066cc" stroke="white" stroke-width="1.5"/>')
            svg.append(f'<text x="{x_acc_all}" y="{y_aller+3}" fill="white" font-size="8" font-weight="bold" text-anchor="middle">A</text></g>')
            x_acc_all += 22

    for i, b in enumerate(lignes_calc):
        xc = x_first + i * step_x
        xr = xc + 46
        is_def = (i == idx_defav)

        if is_def:
            svg.append(f'<rect x="{xc - 68}" y="8" width="144" height="338" rx="8" fill="#fff0f0" stroke="#cc0000" stroke-width="1.5" stroke-dasharray="4,3"/>')
            svg.append(f'<text x="{xc + 4}" y="22" fill="#cc0000" font-size="9.5" font-weight="bold" text-anchor="middle">★ PLUS DÉFAVORISÉE</text>')

        svg.append(f'<rect x="{xc - 62}" y="27" width="132" height="40" rx="5" fill="white" stroke="{"#cc0000" if is_def else "#bbbbbb"}" stroke-width="1.2"/>')
        svg.append(f'<text x="{xc + 4}" y="41" fill="#111" font-size="11" font-weight="bold" text-anchor="middle">{b["nom"][:18]} ({b["mat"][:4]}.)</text>')
        svg.append(f'<text x="{xc + 4}" y="57" fill="#444" font-size="9.5" text-anchor="middle">{b["q_lh"]:.0f} L/h | {b["v_r"]:.2f} m/s | Kv {b["kv_req"]:.2f}</text>')

        tip_aller = f'Aller {b["nom"]} | Matériau : {b["mat"]} | Ø int : {b["d_a"]} mm | Long : {b["l_a"]} m | Vitesse : {b["v_a"]:.2f} m/s | Débit : {b["q_lh"]:.1f} L/h'
        svg.append(f'<g class="hover-elem"><title>{tip_aller}</title>')
        svg.append(f'<line x1="{xc}" y1="74" x2="{xc}" y2="{y_aller}" stroke="#e61919" stroke-width="5"/></g>')

        for ya in (118, 170, 222):
            svg.append(f'<line x1="{xc - 42}" y1="{ya}" x2="{xc}" y2="{ya}" stroke="#e61919" stroke-width="3"/>')
            svg.append(f'<line x1="{xc - 52}" y1="{ya + 4}" x2="{xc - 32}" y2="{ya + 4}" stroke="black" stroke-width="3"/>')
            for dx in (xc - 47, xc - 42, xc - 37):
                svg.append(f'<line x1="{dx}" y1="{ya + 8}" x2="{dx}" y2="{ya + 22}" stroke="black" stroke-width="1" stroke-dasharray="2,2"/>')

        tip_retour = f'Retour {b["nom"]} | Matériau : {b["mat"]} | Ø int : {b["d_r"]} mm | Long : {b["l_r"]} m | Vitesse : {b["v_r"]:.2f} m/s | PdC boucle : {b["dp_res"]:.2f} mCE'
        svg.append(f'<g class="hover-elem"><title>{tip_retour}</title>')
        svg.append(f'<line x1="{xc}" y1="90" x2="{xr}" y2="90" stroke="#f2b705" stroke-width="4" stroke-dasharray="7,4"/>')
        svg.append(f'<line x1="{xr}" y1="90" x2="{xr}" y2="{y_retour}" stroke="#f2b705" stroke-width="4" stroke-dasharray="7,4"/></g>')

        yv = 298
        tip_vanne = f'Organe équil. : {b["vanne"]} | Kvs : {b["kvs"]} | Kv requis : {b["kv_req"]:.2f} ({b["ouv"]:.0f}%)'
        svg.append(f'<g class="hover-elem"><title>{tip_vanne}</title>')
        svg.append(f'<polygon points="{xr-7},{yv-8} {xr+7},{yv-8} {xr},{yv}" fill="white" stroke="black" stroke-width="1.5"/>')
        svg.append(f'<polygon points="{xr-7},{yv+8} {xr+7},{yv+8} {xr},{yv}" fill="white" stroke="black" stroke-width="1.5"/>')
        svg.append(f'<line x1="{xr}" y1="{yv}" x2="{xr+12}" y2="{yv}" stroke="black" stroke-width="1.5"/></g>')

        y_acc_col = 145
        for acc in acc_places:
            if acc["pos"] == b["nom"]:
                svg.append(f'<g class="hover-elem"><title>{acc["nom"]} (Qté: {acc["qte"]}) | Kvs: {acc["kvs"]} | PdC: {acc["dp"]:.3f} mCE</title>')
                svg.append(f'<rect x="{xr-8}" y="{y_acc_col-8}" width="16" height="16" rx="2" fill="#0066cc" stroke="white" stroke-width="1.5"/>')
                svg.append(f'<text x="{xr}" y="{y_acc_col+3}" fill="white" font-size="8" font-weight="bold" text-anchor="middle">A</text></g>')
                y_acc_col += 24

    svg.append('</svg>')
    return "".join(svg)
c1, c2, c3, c4, c5 = st.columns(list((1, 1, 1, 1.2, 1.3)))
t_dep = c1.number_input("T° Départ (°C)", 55.0, 70.0, 60.0, 1.0)
t_ret = c2.number_input("T° Retour (°C)", 50.0, 60.0, 52.0, 0.5)
t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
isol = c4.selectbox("Isolation (DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
with c5:
    st.write("")
    if st.button("➕ Ajouter une boucle sur le schéma", type="primary", use_container_width=True):
        num = len(st.session_state.boucles_data) + 1
        st.session_state.boucles_data.append({"nom": f"Colonne {num}", "mat": "Cuivre", "l_a": 35.0, "d_a": 20.0, "l_r": 35.0, "d_r": 14.0, "vanne": list(st.session_state.catalogue_vannes.keys())[0]})
        st.rerun()

tous_acc = st.session_state.catalogue_vannes
liste_acc = list(tous_acc.keys())
liste_mats = list(MATERIAUX_TUBES.keys())

coeff_k_base = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
dt_amb = ((t_dep + t_ret) / 2) - t_amb
dt_boucle = max(t_dep - t_ret, 1.0)

lignes_calc = list()
for b in st.session_state.boucles_data:
    v_nom = b["vanne"] if b["vanne"] in tous_acc else liste_acc[0]
    kvs_v = tous_acc[v_nom]["kvs"]
    mat_nom = b.get("mat", "Cuivre") if b.get("mat", "Cuivre") in MATERIAUX_TUBES else "Cuivre"
    rug = MATERIAUX_TUBES[mat_nom]["rug_mm"]
    f_isol = MATERIAUX_TUBES[mat_nom]["facteur_isol"]

    pertes = (b["l_a"] + b["l_r"]) * coeff_k_base * f_isol * dt_amb
    q_lh = pertes / (1.163 * dt_boucle)
    q_m3h = q_lh / 1000.0
    q_m3s = q_m3h / 3600.0

    dp_a, v_a = calcul_pdc_lineaire_mce(q_m3s, b["d_a"], b["l_a"], rug)
    dp_r, v_r = calcul_pdc_lineaire_mce(q_m3s, b["d_r"], b["l_r"], rug)
    dp_res_tube = (dp_a + dp_r) * 1.25
    dp_min_v = ((q_m3h / kvs_v)**2) / 0.0981

    lignes_calc.append({"nom": b["nom"], "mat": mat_nom, "l_a": b["l_a"], "d_a": b["d_a"], "l_r": b["l_r"], "d_r": b["d_r"], "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_a": v_a, "v_r": v_r, "dp_res_tube": dp_res_tube, "dp_acc_col": 0.0, "dp_min_v": dp_min_v, "vanne": v_nom, "kvs": kvs_v})

q_tot_lh = sum(x["q_lh"] for x in lignes_calc)
q_tot_m3h = q_tot_lh / 1000.0

st.subheader("Accessoires du Réseau (Déplaçables sur le synoptique)")
options_position = list(("Collecteur Général Retour", "Collecteur Général Aller")) + [x["nom"] for x in lignes_calc]

col_a1, col_a2 = st.columns(2)
with col_a1:
    st.markdown("**A. Depuis le Catalogue (IMI, Oventrop, Caleffi)**")
    df_acc_cat = st.data_editor(
        pd.DataFrame({"Accessoire": list((liste_acc[min(12, len(liste_acc)-1)], liste_acc[min(14, len(liste_acc)-1)])), "Position sur réseau": list(("Collecteur Général Retour", "Collecteur Général Aller")), "Qté": list((1, 2))}),
        num_rows="dynamic", use_container_width=True, key="cat_acc_ed",
        column_config={
            "Accessoire": st.column_config.SelectboxColumn("Accessoire", options=liste_acc, required=True),
            "Position sur réseau": st.column_config.SelectboxColumn("Emplacement", options=options_position, required=True)
        }
    )
with col_a2:
    st.markdown("**B. Saisie Manuelle (Kvs libre)**")
    df_acc_man = st.data_editor(
        pd.DataFrame({"Désignation": list(("Clapet thermique",)), "Kvs": list((4.50,)), "Position sur réseau": list(("Collecteur Général Retour",)), "Qté": list((1,))}),
        num_rows="dynamic", use_container_width=True, key="man_acc_ed",
        column_config={"Position sur réseau": st.column_config.SelectboxColumn("Emplacement", options=options_position, required=True)}
    )

acc_places = list()
dp_acc_collecteur = 0.0

def traiter_accessoire(nom_a, kvs_a, pos_a, qte_a):
    global dp_acc_collecteur
    if pos_a in ("Collecteur Général Retour", "Collecteur Général Aller"):
        dp = (((q_tot_m3h / kvs_a)**2) / 0.0981) * qte_a
        dp_acc_collecteur += dp
    else:
        col_cible = next((x for x in lignes_calc if x["nom"] == pos_a), None)
        q_col = col_cible["q_m3h"] if col_cible else q_tot_m3h
        dp = (((q_col / kvs_a)**2) / 0.0981) * qte_a
        if col_cible:
            col_cible["dp_acc_col"] += dp
    acc_places.append({"nom": nom_a, "kvs": kvs_a, "pos": pos_a, "qte": qte_a, "dp": dp})

for _, ra in df_acc_cat.iterrows():
    if not pd.isna(ra["Accessoire"]) and not pd.isna(ra["Qté"]) and ra["Accessoire"] in tous_acc and int(ra["Qté"]) > 0:
        pos = ra["Position sur réseau"] if not pd.isna(ra["Position sur réseau"]) else "Collecteur Général Retour"
        traiter_accessoire(ra["Accessoire"], tous_acc[ra["Accessoire"]]["kvs"], pos, int(ra["Qté"]))

for _, rm in df_acc_man.iterrows():
    if not pd.isna(rm["Kvs"]) and not pd.isna(rm["Qté"]) and float(rm["Kvs"]) > 0 and int(rm["Qté"]) > 0:
        nom_m = str(rm["Désignation"]) if not pd.isna(rm["Désignation"]) else "Accessoire manuel"
        pos = rm["Position sur réseau"] if not pd.isna(rm["Position sur réseau"]) else "Collecteur Général Retour"
        traiter_accessoire(nom_m, float(rm["Kvs"]), pos, int(rm["Qté"]))

for x in lignes_calc:
    x["dp_res"] = x["dp_res_tube"] + x["dp_acc_col"]
    x["dp_tot"] = x["dp_res"] + max(x["dp_min_v"], 0.30 * x["dp_res"], 0.15)

idx_defav = max(range(len(lignes_calc)), key=lambda i: lignes_calc[i]["dp_tot"])
hmt_branches_max = lignes_calc[idx_defav]["dp_tot"]
hmt_pompe_finale = hmt_branches_max + dp_acc_collecteur

for x in lignes_calc:
    dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
    x["kv_req"] = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
    x["ouv"] = min(100.0, round((x["kv_req"] / x["kvs"]) * 100, 0))

st.caption("💡 Survolez les tuyaux, ballons, vannes ou accessoires bleus (A) avec votre souris pour afficher leurs caractéristiques :")
svg_html = generer_svg_synoptique(lignes_calc, acc_places, idx_defav, q_tot_lh, hmt_pompe_finale)
st.markdown(svg_html, unsafe_allow_html=True)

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

            idx_m = liste_mats.index(st.session_state.boucles_data[i].get("mat", "Cuivre"))
            st.session_state.boucles_data[i]["mat"] = st.selectbox("Matériau tube", liste_mats, index=idx_m, key=f"mat_{i}")

            sc1, sc2 = st.columns(2)
            st.session_state.boucles_data[i]["l_a"] = sc1.number_input("L. Aller (m)", 1.0, 500.0, float(st.session_state.boucles_data[i]["l_a"]), 1.0, key=f"la_{i}")
            st.session_state.boucles_data[i]["d_a"] = sc2.number_input("Ø int Aller (mm)", 8.0, 150.0, float(st.session_state.boucles_data[i]["d_a"]), 1.0, key=f"da_{i}")
            st.session_state.boucles_data[i]["l_r"] = sc1.number_input("L. Retour (m)", 1.0, 500.0, float(st.session_state.boucles_data[i]["l_r"]), 1.0, key=f"lr_{i}")
            st.session_state.boucles_data[i]["d_r"] = sc2.number_input("Ø int Retour (mm)", 8.0, 150.0, float(st.session_state.boucles_data[i]["d_r"]), 1.0, key=f"dr_{i}")

            idx_v = liste_acc.index(st.session_state.boucles_data[i]["vanne"]) if st.session_state.boucles_data[i]["vanne"] in liste_acc else 0
            st.session_state.boucles_data[i]["vanne"] = st.selectbox("Organe d'équilibrage", liste_acc, index=idx_v, key=f"van_{i}")

            calc = lignes_calc[i]
            badge_v = "✅" if 0.20 <= calc["v_r"] <= 0.50 else "⚠️"
            st.markdown(f"**Réglage :** `Kv = {calc['kv_req']:.2f}` ({calc['ouv']:.0f}%) | {badge_v} `v = {calc['v_r']:.2f} m/s`")

if a_supprimer is not None:
    st.session_state.boucles_data.pop(a_supprimer)
    st.rerun()

st.error(f"🎯 **Boucle la plus défavorisée :** **{lignes_calc[idx_defav]['nom']}**  |  **Pompe de bouclage ECS :** Débit = **{q_tot_lh:.1f} L/h** ({q_tot_m3h:.2f} m³/h) — HMT totale = **{hmt_pompe_finale:.2f} mCE** (dont {dp_acc_collecteur:.2f} mCE sur collecteurs)")

with st.expander("⚙️ Gérer le Catalogue Accessoires (Ajouter ou Supprimer des références)"):
    cg1, cg2 = st.columns(2)
    with cg1:
        st.markdown("**➕ Ajouter un accessoire**")
        new_marque = st.text_input("Marque", "IMI TA", key="add_m")
        new_modele = st.text_input("Référence", "TA-Therm", key="add_ref")
        new_dn = st.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40")), key="add_dn")
        new_kvs = st.number_input("Kvs Catalogue", 0.10, 100.0, 1.50, 0.05, key="add_kvs")
        if st.button("Ajouter au catalogue"):
            nom_complet = f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"
            st.session_state.catalogue_vannes[nom_complet] = {"marque": new_marque, "dn": new_dn, "kvs": new_kvs}
            st.rerun()
    with cg2:
        st.markdown("**🗑️ Supprimer un accessoire du catalogue**")
        if len(liste_acc) > 1:
            acc_a_suppr = st.selectbox("Choisir l'accessoire à retirer", liste_acc, key="del_cat_sel")
            if st.button("Supprimer définitivement du catalogue"):
                del st.session_state.catalogue_vannes[acc_a_suppr]
                st.rerun()
