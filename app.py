import streamlit as st
import math
import pandas as pd

st.set_page_config(page_title="Bouclage ECS & DTU 60.11 Pro", page_icon="💧", layout="wide")
st.title("💧 Dimensionnement Réseau ECS, Collecteurs & Synoptique (NF DTU 60.11)")

DEBITS_APPAREILS_DTU = {
    "Douche": 0.20, "Lavabo": 0.20, "Évier": 0.20, "Baignoire (≤ 150 L)": 0.33,
    "Bidet": 0.20, "Lave-mains": 0.10, "Bac à laver": 0.33, "Poste d'eau": 0.33
}

GAMMES_TUBES = {
    "Cuivre": {
        "rug_mm": 0.0015, "facteur_isol": 1.00,
        "diametres": {"10x12 (Ø int 10 mm)": 10.0, "12x14 (Ø int 12 mm)": 12.0, "14x16 (Ø int 14 mm)": 14.0, "16x18 (Ø int 16 mm)": 16.0, "20x22 (Ø int 20 mm)": 20.0, "26x28 (Ø int 26 mm)": 26.0, "32x35 (Ø int 32 mm)": 32.0, "40x42 (Ø int 40 mm)": 40.0, "50x54 (Ø int 50 mm)": 50.0, "60x64 (Ø int 60 mm)": 60.0}
    },
    "Multicouche": {
        "rug_mm": 0.007, "facteur_isol": 0.92,
        "diametres": {"16x2.0 (Ø int 12 mm)": 12.0, "20x2.0 (Ø int 16 mm)": 16.0, "26x3.0 (Ø int 20 mm)": 20.0, "32x3.0 (Ø int 26 mm)": 26.0, "40x3.5 (Ø int 33 mm)": 33.0, "50x4.0 (Ø int 42 mm)": 42.0, "63x4.5 (Ø int 54 mm)": 54.0, "75x5.0 (Ø int 65 mm)": 65.0}
    },
    "PER / PE-Xa": {
        "rug_mm": 0.007, "facteur_isol": 0.90,
        "diametres": {"12x1.1 (Ø int 9.8 mm)": 9.8, "16x1.5 (Ø int 13 mm)": 13.0, "20x1.9 (Ø int 16.2 mm)": 16.2, "25x2.3 (Ø int 20.4 mm)": 20.4, "32x2.9 (Ø int 26.2 mm)": 26.2, "40x3.7 (Ø int 32.6 mm)": 32.6, "50x4.6 (Ø int 40.8 mm)": 40.8}
    }
}

CATALOGUE_DEFAUT = {
    "IMI TA - TA-Therm DN15 (Kvs 1.10)": {"kvs": 1.10, "symbole": "Vanne équil."},
    "IMI TA - TA-Therm DN20 (Kvs 2.30)": {"kvs": 2.30, "symbole": "Vanne équil."},
    "IMI TA - STAD DN15 (Kvs 2.52)": {"kvs": 2.52, "symbole": "Vanne équil."},
    "IMI TA - STAD DN20 (Kvs 5.70)": {"kvs": 5.70, "symbole": "Vanne équil."},
    "IMI TA - STAD DN25 (Kvs 8.70)": {"kvs": 8.70, "symbole": "Vanne équil."},
    "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)": {"kvs": 0.95, "symbole": "Vanne équil."},
    "Oventrop - Aquastrom T plus DN20 (Kvs 1.80)": {"kvs": 1.80, "symbole": "Vanne équil."},
    "Oventrop - Aquastrom VT DN15 (Kvs 2.40)": {"kvs": 2.40, "symbole": "Vanne équil."},
    "Oventrop - Aquastrom VT DN20 (Kvs 5.20)": {"kvs": 5.20, "symbole": "Vanne équil."},
    "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)": {"kvs": 1.25, "symbole": "Vanne équil."},
    "Caleffi - ThermoSetter 116 DN20 (Kvs 2.10)": {"kvs": 2.10, "symbole": "Vanne équil."},
    "Caleffi - Clapet Anti-Retour 304 DN20 (Kvs 6.50)": {"kvs": 6.50, "symbole": "Clapet A.R."},
    "Caleffi - Clapet Anti-Retour 304 DN25 (Kvs 11.00)": {"kvs": 11.00, "symbole": "Clapet A.R."},
    "Oventrop - Vanne Isolement Optibal DN20 (Kvs 14.00)": {"kvs": 14.00, "symbole": "Vanne isol."},
    "IMI TA - Vanne Isolement DN25 (Kvs 22.00)": {"kvs": 22.00, "symbole": "Vanne isol."},
    "Compteur Eau Chaude DN20 (Kvs 5.00)": {"kvs": 5.00, "symbole": "Compteur"},
    "Compteur Eau Chaude DN25 (Kvs 7.00)": {"kvs": 7.00, "symbole": "Compteur"}
}
if "cat_acc" not in st.session_state:
    st.session_state.cat_acc = dict(CATALOGUE_DEFAUT)

if "collecteurs" not in st.session_state:
    st.session_state.collecteurs = {"mat": "Cuivre", "l_all": 18.0, "mode_da": "Auto (DTU)", "da_man": "32x35 (Ø int 32 mm)", "l_ret": 18.0, "dr_man": "20x22 (Ø int 20 mm)"}

if "boucles" not in st.session_state:
    st.session_state.boucles = list((
        {"nom": "Colonne 1", "mat": "Cuivre", "l_a": 25.0, "mode_da": "Auto (DTU)", "da_manuel": "20x22 (Ø int 20 mm)", "dr": "14x16 (Ø int 14 mm)", "l_r": 25.0, "vanne": "IMI TA - TA-Therm DN15 (Kvs 1.10)", "appareils": {"Douche": 3, "Lavabo": 3, "Évier": 3}},
        {"nom": "Colonne 2", "mat": "Multicouche", "l_a": 40.0, "mode_da": "Auto (DTU)", "da_manuel": "26x3.0 (Ø int 20 mm)", "dr": "20x2.0 (Ø int 16 mm)", "l_r": 40.0, "vanne": "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)", "appareils": {"Douche": 4, "Lavabo": 4, "Baignoire (≤ 150 L)": 2}},
        {"nom": "Colonne 3", "mat": "Cuivre", "l_a": 55.0, "mode_da": "Auto (DTU)", "da_manuel": "26x28 (Ø int 26 mm)", "dr": "16x18 (Ø int 16 mm)", "l_r": 55.0, "vanne": "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)", "appareils": {"Douche": 5, "Lavabo": 5, "Évier": 5}}
    ))

if "accessoires_reseau" not in st.session_state:
    st.session_state.accessoires_reseau = list((
        {"nom": "Caleffi - Clapet Anti-Retour 304 DN20 (Kvs 6.50)", "kvs": 6.50, "symbole": "Clapet A.R.", "pos": "Collecteur Général Retour", "pct": 35, "qte": 1},
        {"nom": "Compteur Eau Chaude DN20 (Kvs 5.00)", "kvs": 5.00, "symbole": "Compteur", "pos": "Collecteur Général Aller", "pct": 25, "qte": 1}
    ))

def calcul_dtu_aller(appareils_dict, mat_nom, v_max_dtu=1.5):
    nb_app = sum(appareils_dict.values())
    q_brut_ls = sum(DEBITS_APPAREILS_DTU.get(app, 0.20) * qte for app, qte in appareils_dict.items())
    coeff_y = 1.0 if nb_app <= 1 else min(1.0, 0.8 / math.sqrt(nb_app - 1))
    q_prob_ls = q_brut_ls * coeff_y
    q_prob_m3s = q_prob_ls / 1000.0
    diams = GAMMES_TUBES[mat_nom]["diametres"]
    choix_label = list(diams.keys()).pop()
    choix_mm = diams[choix_label]
    for lbl, d_mm in diams.items():
        sec = math.pi * ((d_mm / 1000.0) / 2.0)**2
        if (q_prob_m3s / sec) <= v_max_dtu:
            choix_label, choix_mm = lbl, d_mm
            break
    sec_f = math.pi * ((choix_mm / 1000.0) / 2.0)**2
    return nb_app, q_brut_ls, coeff_y, q_prob_ls, choix_label, choix_mm, (q_prob_m3s / sec_f)

def calcul_pdc_mce(q_m3s, d_mm, longueur_m, rug_mm):
    if q_m3s <= 0 or d_mm <= 0 or longueur_m <= 0:
        return 0.0, 0.0
    d_m = d_mm / 1000.0
    v = q_m3s / (math.pi * ((d_m / 2.0)**2))
    re = (v * d_m) / 0.475e-6
    f = (64.0 / max(re, 1.0)) if re < 2300 else (0.25 / (math.log10(((rug_mm / 1000.0) / (3.7 * d_m)) + (5.74 / (re**0.9)))**2))
    return f * (longueur_m / d_m) * ((v**2) / (2 * 9.81)), v
def dessiner_symbole_svg(x, y, symbole, horizontal=True, tip_text=""):
    g = list()
    g.append(f'<g class="hover-elem"><title>{tip_text}</title>')
    if symbole == "Compteur":
        g.append(f'<rect x="{x-13}" y="{y-10}" width="26" height="20" rx="2" fill="white" stroke="#004488" stroke-width="1.8"/>')
        g.append(f'<circle cx="{x}" cy="{y}" r="7" fill="#e6f2ff" stroke="#004488" stroke-width="1.2"/>')
        g.append(f'<text x="{x}" y="{y+3}" fill="#004488" font-size="7.5" font-weight="bold" text-anchor="middle">m³</text>')
    elif symbole == "Clapet A.R.":
        if horizontal:
            g.append(f'<rect x="{x-11}" y="{y-9}" width="22" height="18" fill="white" stroke="#222" stroke-width="1.2"/>')
            g.append(f'<polygon points="{x-6},{y-6} {x-6},{y+6} {x+5},{y}" fill="#222"/>')
            g.append(f'<line x1="{x+6}" y1="{y-6}" x2="{x+6}" y2="{y+6}" stroke="#222" stroke-width="2"/>')
        else:
            g.append(f'<rect x="{x-9}" y="{y-11}" width="18" height="22" fill="white" stroke="#222" stroke-width="1.2"/>')
            g.append(f'<polygon points="{x-6},{y-6} {x+6},{y-6} {x},{y+5}" fill="#222"/>')
            g.append(f'<line x1="{x-6}" y1="{y+6}" x2="{x+6}" y2="{y+6}" stroke="#222" stroke-width="2"/>')
    elif symbole == "Vanne équil.":
        if horizontal:
            g.append(f'<polygon points="{x-10},{y-7} {x-10},{y+7} {x},{y}" fill="#fff3cd" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x+10},{y-7} {x+10},{y+7} {x},{y}" fill="#fff3cd" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y-13}" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<circle cx="{x}" cy="{y-14}" r="3.5" fill="#d97706" stroke="#111" stroke-width="1"/>')
        else:
            g.append(f'<polygon points="{x-7},{y-10} {x+7},{y-10} {x},{y}" fill="#fff3cd" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x-7},{y+10} {x+7},{y+10} {x},{y}" fill="#fff3cd" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x+13}" y2="{y}" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<circle cx="{x+14}" cy="{y}" r="3.5" fill="#d97706" stroke="#111" stroke-width="1"/>')
    else:
        if horizontal:
            g.append(f'<polygon points="{x-9},{y-7} {x-9},{y+7} {x},{y}" fill="white" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x+9},{y-7} {x+9},{y+7} {x},{y}" fill="white" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y-11}" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x-5}" y1="{y-11}" x2="{x+5}" y2="{y-11}" stroke="#111" stroke-width="2"/>')
        else:
            g.append(f'<polygon points="{x-7},{y-9} {x+7},{y-9} {x},{y}" fill="white" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x-7},{y+9} {x+7},{y+9} {x},{y}" fill="white" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x+11}" y2="{y}" stroke="#111" stroke-width="1.5"/>')
            g.append(f'<line x1="{x+11}" y1="{y-5}" x2="{x+11}" y2="{y+5}" stroke="#111" stroke-width="2"/>')
    g.append('</g>')
    return "".join(g)
def generer_svg_synoptique(lignes_calc, acc_places, col_info, idx_defav, q_tot_lh, hmt_pompe):
    nb = len(lignes_calc)
    w_total, h_total = max(920, 330 + nb * 255), 400
    x_first, step_x = 340, 255
    x_last = x_first + (nb - 1) * step_x
    y_aller, y_retour = 285, 338

    svg = list()
    svg.append(f'<svg viewBox="0 0 {w_total} {h_total}" style="width:100%; height:auto; background:#ffffff; border:1px solid #d0d7de; border-radius:10px; font-family:Arial,sans-serif;">')
    svg.append('<style>.hover-elem { cursor: pointer; transition: opacity 0.15s; } .hover-elem:hover { opacity: 0.72; }</style>')
    svg.append('<defs><linearGradient id="ballonGrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#b30000"/><stop offset="40%" stop-color="#ff2a2a"/><stop offset="100%" stop-color="#990000"/></linearGradient></defs>')

    tip_ca = f'Collecteur Aller ({col_info["mat"]}) | Tube: {col_info["da_lbl"]} | Long: {col_info["l_all"]} m | Débit DTU: {col_info["q_prob_ls"]:.2f} L/s (v={col_info["v_all_puis"]:.2f} m/s) | PdC: {col_info["dp_all"]:.2f} mCE'
    svg.append(f'<g class="hover-elem"><title>{tip_ca}</title><line x1="130" y1="{y_aller}" x2="{x_last}" y2="{y_aller}" stroke="#e61919" stroke-width="5.5"/></g>')
    svg.append(f'<text x="235" y="{y_aller - 9}" fill="#b30000" font-size="8.5" font-weight="bold" text-anchor="middle">Coll. Aller: {col_info["da_lbl"].split("(")[0].strip()} ({col_info["mat"][:4]}.)</text>')

    tip_cr = f'Collecteur Retour ({col_info["mat"]}) | Tube: {col_info["dr_lbl"]} | Long: {col_info["l_ret"]} m | Débit: {q_tot_lh:.1f} L/h (v={col_info["v_ret"]:.2f} m/s) | PdC: {col_info["dp_ret"]:.2f} mCE'
    svg.append(f'<g class="hover-elem"><title>{tip_cr}</title><line x1="130" y1="{y_retour}" x2="{x_last + 48}" y2="{y_retour}" stroke="#f2b705" stroke-width="5" stroke-dasharray="9,5"/></g>')
    svg.append(f'<text x="275" y="{y_retour + 15}" fill="#996600" font-size="8.5" font-weight="bold" text-anchor="middle">Coll. Retour: {col_info["dr_lbl"].split("(")[0].strip()} (v={col_info["v_ret"]:.2f} m/s)</text>')

    svg.append('<g class="hover-elem"><title>Production ECS</title><rect x="45" y="175" width="85" height="180" rx="35" fill="url(#ballonGrad)" stroke="#660000" stroke-width="2"/><text x="87" y="240" fill="white" font-size="13" font-weight="bold" text-anchor="middle">Production</text><text x="87" y="257" fill="white" font-size="13" font-weight="bold" text-anchor="middle">ECS</text><circle cx="87" cy="288" r="11" fill="white" stroke="black" stroke-width="1.5"/><line x1="87" y1="288" x2="94" y2="281" stroke="black" stroke-width="1.5"/></g>')
    svg.append(f'<g class="hover-elem"><title>Pompe ECS | Débit: {q_tot_lh:.1f} L/h ({q_tot_lh/1000:.2f} m³/h) | HMT: {hmt_pompe:.2f} mCE</title><circle cx="175" cy="{y_retour}" r="16" fill="white" stroke="black" stroke-width="2"/><polygon points="165,{y_retour} 183,{y_retour-10} 183,{y_retour+10}" fill="white" stroke="black" stroke-width="1.5"/></g><rect x="126" y="362" width="102" height="19" rx="3" fill="#fff8dc" stroke="#f2b705"/><text x="177" y="375" fill="#333" font-size="9.5" font-weight="bold" text-anchor="middle">{q_tot_lh:.0f} L/h | {hmt_pompe:.2f} mCE</text>')

    coords_colonnes = dict()
    for i, b in enumerate(lignes_calc):
        xc, xr = x_first + i * step_x, x_first + i * step_x + 48
        coords_colonnes[b["nom"]] = (xc, xr)
        is_def = (i == idx_defav)
        if is_def:
            svg.append(f'<rect x="{xc - 74}" y="6" width="156" height="358" rx="8" fill="#fff0f0" stroke="#cc0000" stroke-width="1.5" stroke-dasharray="4,3"/><text x="{xc + 4}" y="20" fill="#cc0000" font-size="9.5" font-weight="bold" text-anchor="middle">★ PLUS DÉFAVORISÉE</text>')
        svg.append(f'<rect x="{xc - 68}" y="25" width="144" height="44" rx="5" fill="white" stroke="{"#cc0000" if is_def else "#bbbbbb"}" stroke-width="1.2"/><text x="{xc + 4}" y="40" fill="#111" font-size="10.5" font-weight="bold" text-anchor="middle">{b["nom"][:14]} ({b["mat"]})</text><text x="{xc + 4}" y="53" fill="#b30000" font-size="9" font-weight="bold" text-anchor="middle">Aller: {b["da_lbl"].split("(")[0].strip()} ({b["q_prob_ls"]:.2f} L/s)</text><text x="{xc + 4}" y="65" fill="#444" font-size="9" text-anchor="middle">Bouc: {b["q_lh"]:.0f} L/h | Kv {b["kv_req"]:.2f}</text>')
        svg.append(f'<g class="hover-elem"><title>Aller {b["nom"]} ({b["mat"]}) | Tube: {b["da_lbl"]} | Long: {b["l_a"]} m | Puisage: {b["q_prob_ls"]:.2f} L/s (v={b["v_puisage"]:.2f} m/s)</title><line x1="{xc}" y1="74" x2="{xc}" y2="{y_aller}" stroke="#e61919" stroke-width="5"/></g>')
        nb_vis = min(max(b["nb_app"], 1), 6)
        for k in range(nb_vis):
            ya = 100 + k * (165 / max(nb_vis, 1))
            svg.append(f'<line x1="{xc - 36}" y1="{ya}" x2="{xc}" y2="{ya}" stroke="#e61919" stroke-width="2.5"/><circle cx="{xc - 38}" cy="{ya}" r="3.5" fill="#111"/>')
        svg.append(f'<text x="{xc - 42}" y="274" fill="#333" font-size="8.5" font-weight="bold" text-anchor="middle">{b["nb_app"]} app.</text>')
        svg.append(f'<g class="hover-elem"><title>Retour {b["nom"]} ({b["mat"]}) | Tube: {b["dr_lbl"]} | Long: {b["l_r"]} m | Vitesse: {b["v_r"]:.2f} m/s | PdC: {b["dp_res"]:.2f} mCE</title><line x1="{xc}" y1="90" x2="{xr}" y2="90" stroke="#f2b705" stroke-width="4" stroke-dasharray="7,4"/><line x1="{xr}" y1="90" x2="{xr}" y2="{y_retour}" stroke="#f2b705" stroke-width="4" stroke-dasharray="7,4"/></g>')
        svg.append(dessiner_symbole_svg(xr, 312, b["vanne_sym"], horizontal=False, tip_text=f'Organe équil.: {b["vanne"]} | Kvs: {b["kvs"]} | Kv requis: {b["kv_req"]:.2f} ({b["ouv"]:.0f}%)'))

    for acc in acc_places:
        pct, tip_a = acc["pct"] / 100.0, f'{acc["nom"]} (Qté: {acc["qte"]}) | Kvs: {acc["kvs"]} | PdC: {acc["dp"]:.3f} mCE'
        if acc["pos"] == "Collecteur Général Retour":
            svg.append(dessiner_symbole_svg(205 + pct * max(x_last + 30 - 205, 50), y_retour, acc["symbole"], horizontal=True, tip_text=tip_a))
        elif acc["pos"] == "Collecteur Général Aller":
            svg.append(dessiner_symbole_svg(150 + pct * max(x_last - 15 - 150, 50), y_aller, acc["symbole"], horizontal=True, tip_text=tip_a))
        elif acc["pos"].endswith(" (Aller)") and acc["pos"].replace(" (Aller)", "") in coords_colonnes:
            xc_pos, _ = coords_colonnes[acc["pos"].replace(" (Aller)", "")]
            svg.append(dessiner_symbole_svg(xc_pos, 95 + pct * (y_aller - 115), acc["symbole"], horizontal=False, tip_text=tip_a))
        elif acc["pos"].endswith(" (Retour)") and acc["pos"].replace(" (Retour)", "") in coords_colonnes:
            _, xr_pos = coords_colonnes[acc["pos"].replace(" (Retour)", "")]
            svg.append(dessiner_symbole_svg(xr_pos, 100 + pct * (285 - 100), acc["symbole"], horizontal=False, tip_text=tip_a))

    fin_svg = chr(60) + "/svg" + chr(62)
    svg.append(fin_svg)
    return "".join(svg)
c1, c2, c3, c4, c5 = st.columns(list((1, 1, 1, 1.1, 1.4)))
t_dep = c1.number_input("T° Départ (°C)", 55.0, 70.0, 60.0, 1.0)
t_ret = c2.number_input("T° Retour (°C)", 50.0, 60.0, 52.0, 0.5)
t_amb = c3.number_input("T° Ambiante (°C)", 5.0, 35.0, 18.0, 1.0)
isol = c4.selectbox("Isolation (DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))
with c5:
    st.write("")
    if st.button("➕ Ajouter une boucle sur le schéma", type="primary", use_container_width=True):
        num = len(st.session_state.boucles) + 1
        st.session_state.boucles.append({"nom": f"Colonne {num}", "mat": "Cuivre", "l_a": 35.0, "mode_da": "Auto (DTU)", "da_manuel": "20x22 (Ø int 20 mm)", "dr": "14x16 (Ø int 14 mm)", "l_r": 35.0, "vanne": list(st.session_state.cat_acc.keys())[0], "appareils": {"Douche": 3, "Lavabo": 3}})
        st.rerun()

with st.expander("📏 Dimensionnement des Collecteurs Généraux (Aller & Retour)", expanded=True):
    liste_mats = list(GAMMES_TUBES.keys())
    cc1, cc2, cc3, cc4, cc5 = st.columns(list((1.2, 1, 1.5, 1, 1.5)))
    st.session_state.collecteurs["mat"] = cc1.selectbox("Matériau Collecteurs", liste_mats, index=liste_mats.index(st.session_state.collecteurs["mat"]))
    col_mat = st.session_state.collecteurs["mat"]
    diams_col_dispo = list(GAMMES_TUBES[col_mat]["diametres"].keys())

    st.session_state.collecteurs["l_all"] = cc2.number_input("Long. Coll. Aller (m)", 1.0, 300.0, float(st.session_state.collecteurs["l_all"]), 1.0)
    mode_col_a = cc3.radio("Ø Coll. Aller", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.collecteurs["mode_da"] == "Auto (DTU)" else 1, horizontal=True)
    st.session_state.collecteurs["mode_da"] = mode_col_a
    if mode_col_a == "Manuel":
        idx_cda = diams_col_dispo.index(st.session_state.collecteurs["da_man"]) if st.session_state.collecteurs["da_man"] in diams_col_dispo else 0
        st.session_state.collecteurs["da_man"] = cc3.selectbox("Tube Coll. Aller", diams_col_dispo, index=idx_cda, label_visibility="collapsed")

    st.session_state.collecteurs["l_ret"] = cc4.number_input("Long. Coll. Retour (m)", 1.0, 300.0, float(st.session_state.collecteurs["l_ret"]), 1.0)
    idx_cdr = diams_col_dispo.index(st.session_state.collecteurs["dr_man"]) if st.session_state.collecteurs["dr_man"] in diams_col_dispo else 0
    st.session_state.collecteurs["dr_man"] = cc5.selectbox("Ø Coll. Retour (Norme v ≤ 1 m/s)", diams_col_dispo, index=idx_cdr)

tous_acc = st.session_state.cat_acc
liste_acc = list(tous_acc.keys())
coeff_k_base = {"Classe 2": 0.25, "Classe 3": 0.20, "Classe 4": 0.15}[isol]
dt_amb = ((t_dep + t_ret) / 2) - t_amb
dt_boucle = max(t_dep - t_ret, 1.0)

lignes_calc = list()
app_totaux_immeuble = dict()
for b in st.session_state.boucles:
    for k_app, q_app in b["appareils"].items():
        app_totaux_immeuble[k_app] = app_totaux_immeuble.get(k_app, 0) + q_app

    mat_nom = b["mat"] if b["mat"] in GAMMES_TUBES else "Cuivre"
    diams_mat = GAMMES_TUBES[mat_nom]["diametres"]
    liste_diams_mat = list(diams_mat.keys())
    rug = GAMMES_TUBES[mat_nom]["rug_mm"]
    f_isol = GAMMES_TUBES[mat_nom]["facteur_isol"]

    nb_app, _, _, q_prob_ls, da_auto_lbl, da_auto_mm, v_puis_auto = calcul_dtu_aller(b["appareils"], mat_nom, v_max_dtu=1.5)
    if b.get("mode_da", "Auto (DTU)") == "Auto (DTU)":
        da_lbl, da_mm, v_puisage = da_auto_lbl, da_auto_mm, v_puis_auto
    else:
        da_lbl = b["da_manuel"] if b["da_manuel"] in diams_mat else liste_diams_mat[0]
        da_mm = diams_mat[da_lbl]
        v_puisage = (q_prob_ls / 1000.0) / (math.pi * ((da_mm / 1000.0) / 2.0)**2)

    dr_lbl = b["dr"] if b["dr"] in diams_mat else liste_diams_mat[0]
    dr_mm = diams_mat[dr_lbl]
    v_nom = b["vanne"] if b["vanne"] in tous_acc else liste_acc[0]
    kvs_v = tous_acc[v_nom]["kvs"]
    sym_v = tous_acc[v_nom]["symbole"]

    pertes = (b["l_a"] + b["l_r"]) * coeff_k_base * f_isol * dt_amb
    q_lh = pertes / (1.163 * dt_boucle)
    q_m3h = q_lh / 1000.0
    q_m3s = q_m3h / 3600.0

    dp_a, _ = calcul_pdc_mce(q_m3s, da_mm, b["l_a"], rug)
    dp_r, v_r = calcul_pdc_mce(q_m3s, dr_mm, b["l_r"], rug)
    dp_res_tube = (dp_a + dp_r) * 1.25
    dp_min_v = ((q_m3h / kvs_v)**2) / 0.0981

    lignes_calc.append({"nom": b["nom"], "mat": mat_nom, "l_a": b["l_a"], "da_lbl": da_lbl, "da_mm": da_mm, "l_r": b["l_r"], "dr_lbl": dr_lbl, "dr_mm": dr_mm, "nb_app": nb_app, "q_prob_ls": q_prob_ls, "v_puisage": v_puisage, "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_r": v_r, "dp_res_tube": dp_res_tube, "dp_acc_col": 0.0, "dp_min_v": dp_min_v, "vanne": v_nom, "kvs": kvs_v, "vanne_sym": sym_v})

_, _, _, q_col_prob_ls, cda_auto_lbl, cda_auto_mm, v_col_puis_auto = calcul_dtu_aller(app_totaux_immeuble, col_mat, v_max_dtu=2.0)
if mode_col_a == "Auto (DTU)":
    cda_lbl, cda_mm, v_col_puis = cda_auto_lbl, cda_auto_mm, v_col_puis_auto
else:
    cda_lbl = st.session_state.collecteurs["da_man"]
    cda_mm = GAMMES_TUBES[col_mat]["diametres"][cda_lbl]
    v_col_puis = (q_col_prob_ls / 1000.0) / (math.pi * ((cda_mm / 1000.0) / 2.0)**2)

cdr_lbl = st.session_state.collecteurs["dr_man"]
cdr_mm = GAMMES_TUBES[col_mat]["diametres"][cdr_lbl]
rug_col = GAMMES_TUBES[col_mat]["rug_mm"]
f_isol_col = GAMMES_TUBES[col_mat]["facteur_isol"]

pertes_collecteurs = (st.session_state.collecteurs["l_all"] + st.session_state.collecteurs["l_ret"]) * coeff_k_base * f_isol_col * dt_amb
q_pertes_col_lh = pertes_collecteurs / (1.163 * dt_boucle)
q_tot_lh = sum(x["q_lh"] for x in lignes_calc) + q_pertes_col_lh
q_tot_m3h = q_tot_lh / 1000.0
q_tot_m3s = q_tot_m3h / 3600.0

dp_coll_all, _ = calcul_pdc_mce(q_tot_m3s, cda_mm, st.session_state.collecteurs["l_all"], rug_col)
dp_coll_ret, v_coll_ret = calcul_pdc_mce(q_tot_m3s, cdr_mm, st.session_state.collecteurs["l_ret"], rug_col)
dp_collecteurs_tot = (dp_coll_all + dp_coll_ret) * 1.25
col_info = {"mat": col_mat, "l_all": st.session_state.collecteurs["l_all"], "da_lbl": cda_lbl, "q_prob_ls": q_col_prob_ls, "v_all_puis": v_col_puis, "dp_all": dp_coll_all*1.25, "l_ret": st.session_state.collecteurs["l_ret"], "dr_lbl": cdr_lbl, "v_ret": v_coll_ret, "dp_ret": dp_coll_ret*1.25}
options_pos = list(("Collecteur Général Retour", "Collecteur Général Aller"))
for x in lignes_calc:
    options_pos.append(f"{x['nom']} (Aller)")
    options_pos.append(f"{x['nom']} (Retour)")

acc_places = list()
dp_acc_collecteur = 0.0
for acc in st.session_state.accessoires_reseau:
    pos = acc["pos"] if acc["pos"] in options_pos else "Collecteur Général Retour"
    if pos in ("Collecteur Général Retour", "Collecteur Général Aller"):
        dp = (((q_tot_m3h / acc["kvs"])**2) / 0.0981) * acc["qte"]
        dp_acc_collecteur += dp
    else:
        nom_col_cible = pos.replace(" (Aller)", "").replace(" (Retour)", "")
        col_cible = next((x for x in lignes_calc if x["nom"] == nom_col_cible), None)
        q_col = col_cible["q_m3h"] if col_cible else q_tot_m3h
        dp = (((q_col / acc["kvs"])**2) / 0.0981) * acc["qte"]
        if col_cible:
            col_cible["dp_acc_col"] += dp
    acc_places.append({"nom": acc["nom"], "kvs": acc["kvs"], "symbole": acc.get("symbole", "Vanne isol."), "pos": pos, "pct": acc.get("pct", 50), "qte": acc["qte"], "dp": dp})

for x in lignes_calc:
    x["dp_res"] = x["dp_res_tube"] + x["dp_acc_col"]
    x["dp_tot"] = x["dp_res"] + max(x["dp_min_v"], 0.30 * x["dp_res"], 0.15)

idx_defav = max(range(len(lignes_calc)), key=lambda i: lignes_calc[i]["dp_tot"])
hmt_branches_max = lignes_calc[idx_defav]["dp_tot"]
hmt_pompe_finale = hmt_branches_max + dp_collecteurs_tot + dp_acc_collecteur

for x in lignes_calc:
    dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
    x["kv_req"] = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
    x["ouv"] = min(100.0, round((x["kv_req"] / x["kvs"]) * 100, 0))

st.caption("💡 Survolez les collecteurs, colonnes, compteurs, clapets ou vannes avec votre souris pour lire leurs caractéristiques :")
svg_html = generer_svg_synoptique(lignes_calc, acc_places, col_info, idx_defav, q_tot_lh, hmt_pompe_finale)
st.markdown(svg_html, unsafe_allow_html=True)

cols_ui = st.columns(len(st.session_state.boucles))
a_supprimer = None
for i, col_box in enumerate(cols_ui):
    with col_box:
        with st.container(border=True):
            h1, h2 = st.columns(list((4, 1)))
            st.session_state.boucles[i]["nom"] = h1.text_input("Nom", value=st.session_state.boucles[i]["nom"], key=f"nom_{i}", label_visibility="collapsed")
            if len(st.session_state.boucles) > 1 and h2.button("🗑️", key=f"del_b_{i}", help="Supprimer cette boucle"):
                a_supprimer = i

            idx_m = liste_mats.index(st.session_state.boucles[i]["mat"]) if st.session_state.boucles[i]["mat"] in liste_mats else 0
            new_mat = st.selectbox("Matériau canalisation", liste_mats, index=idx_m, key=f"mat_{i}")
            st.session_state.boucles[i]["mat"] = new_mat
            diams_dispo = list(GAMMES_TUBES[new_mat]["diametres"].keys())

            with st.expander(f"🚿 Appareils sanitaires ({lignes_calc[i]['nb_app']} app. | {lignes_calc[i]['q_prob_ls']:.2f} L/s)", expanded=False):
                app_dict = st.session_state.boucles[i]["appareils"]
                a_retirer_app = None
                for app_nom, qte_app in list(app_dict.items()):
                    ac1, ac2, ac3 = st.columns(list((2.5, 1.5, 0.8)))
                    ac1.write(f"{app_nom}")
                    app_dict[app_nom] = ac2.number_input("Qté", 1, 50, int(qte_app), 1, key=f"qapp_{i}_{app_nom}", label_visibility="collapsed")
                    if ac3.button("✖", key=f"delapp_{i}_{app_nom}"):
                        a_retirer_app = app_nom
                if a_retirer_app:
                    del app_dict[a_retirer_app]
                    st.rerun()
                add_c1, add_c2 = st.columns(list((3, 1.2)))
                app_a_ajouter = add_c1.selectbox("Ajouter", list(DEBITS_APPAREILS_DTU.keys()), key=f"selapp_{i}", label_visibility="collapsed")
                if add_c2.button("➕", key=f"btnaddapp_{i}"):
                    app_dict[app_a_ajouter] = app_dict.get(app_a_ajouter, 0) + 1
                    st.rerun()

            st.session_state.boucles[i]["mode_da"] = st.radio("Dimensionnement Ø Aller", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.boucles[i].get("mode_da", "Auto (DTU)") == "Auto (DTU)" else 1, horizontal=True, key=f"mda_{i}")
            sc1, sc2 = st.columns(2)
            st.session_state.boucles[i]["l_a"] = sc1.number_input("Long. Aller (m)", 1.0, 500.0, float(st.session_state.boucles[i]["l_a"]), 1.0, key=f"la_{i}")
            if st.session_state.boucles[i]["mode_da"] == "Auto (DTU)":
                sc2.text_input("Ø Aller (Calculé DTU)", value=lignes_calc[i]["da_lbl"], disabled=True, key=f"da_ro_{i}")
            else:
                idx_da = diams_dispo.index(st.session_state.boucles[i]["da_manuel"]) if st.session_state.boucles[i]["da_manuel"] in diams_dispo else 0
                st.session_state.boucles[i]["da_manuel"] = sc2.selectbox("Ø Aller", diams_dispo, index=idx_da, key=f"da_man_{i}")

            sc3, sc4 = st.columns(2)
            st.session_state.boucles[i]["l_r"] = sc3.number_input("Long. Retour (m)", 1.0, 500.0, float(st.session_state.boucles[i]["l_r"]), 1.0, key=f"lr_{i}")
            idx_dr = diams_dispo.index(st.session_state.boucles[i]["dr"]) if st.session_state.boucles[i]["dr"] in diams_dispo else 0
            st.session_state.boucles[i]["dr"] = sc4.selectbox("Ø Retour", diams_dispo, index=idx_dr, key=f"dr_{i}")

            idx_v = liste_acc.index(st.session_state.boucles[i]["vanne"]) if st.session_state.boucles[i]["vanne"] in liste_acc else 0
            st.session_state.boucles[i]["vanne"] = st.selectbox("Organe d'équilibrage", liste_acc, index=idx_v, key=f"van_{i}")

            calc = lignes_calc[i]
            badge_v = "✅" if 0.20 <= calc["v_r"] <= 0.50 else "⚠️"
            st.markdown(f"**Réglage :** `Kv = {calc['kv_req']:.2f}` ({calc['ouv']:.0f}%) | {badge_v} `v_ret = {calc['v_r']:.2f} m/s`")

if a_supprimer is not None:
    st.session_state.boucles.pop(a_supprimer)
    st.rerun()

st.error(f"🎯 **Boucle la plus défavorisée :** **{lignes_calc[idx_defav]['nom']}**  |  **Pompe ECS :** Débit = **{q_tot_lh:.1f} L/h** ({q_tot_m3h:.2f} m³/h) — HMT totale = **{hmt_pompe_finale:.2f} mCE** (Collecteurs: {dp_collecteurs_tot:.2f} mCE + Acc: {dp_acc_collecteur:.2f} mCE)")

st.divider()
st.subheader("🔧 Accessoires sur le Synoptique (Positionnement précis & Symboles normalisés)")

with st.expander("➕ Poser un nouvel accessoire sur le réseau", expanded=False):
    mode_acc = st.radio("Source", list(("Catalogue", "Manuel")), horizontal=True, key="m_acc_src")
    pa1, pa2, pa3, pa4 = st.columns(list((2.2, 1.5, 1.2, 0.8)))
    if mode_acc == "Catalogue":
        nom_sel = pa1.selectbox("Choisir dans le catalogue", liste_acc, key="sel_acc_pos")
        kvs_sel = tous_acc[nom_sel]["kvs"]
        sym_sel = tous_acc[nom_sel]["symbole"]
    else:
        nom_sel = pa1.text_input("Nom accessoire", "Clapet anti-retour", key="man_acc_nom")
        kvs_sel = pa1.number_input("Kvs", 0.1, 100.0, 4.5, 0.1, key="man_acc_kvs")
        sym_sel = pa1.selectbox("Symbole schématique", list(("Clapet A.R.", "Compteur", "Vanne équil.", "Vanne isol.")), key="man_acc_sym")
    pos_sel = pa2.selectbox("Tronçon", options_pos, key="pos_acc_new")
    pct_sel = pa3.slider("Position (%)", 10, 90, 50, key="pct_acc_new")
    qte_sel = pa4.number_input("Qté", 1, 20, 1, 1, key="qte_acc_new")
    if st.button("Poser sur le schéma", type="primary"):
        st.session_state.accessoires_reseau.append({"nom": nom_sel, "kvs": kvs_sel, "symbole": sym_sel, "pos": pos_sel, "pct": pct_sel, "qte": qte_sel})
        st.rerun()

acc_a_suppr = None
for idx_a, acc in enumerate(st.session_state.accessoires_reseau):
    ac_c1, ac_c2, ac_c3, ac_c4, ac_c5 = st.columns(list((2.4, 1.8, 1.5, 1.0, 0.4)))
    ac_c1.markdown(f"**{acc['nom']}** (`{acc.get('symbole', 'Vanne')}` | Qté:{acc['qte']})")
    idx_p = options_pos.index(acc["pos"]) if acc["pos"] in options_pos else 0
    nouvelle_pos = ac_c2.selectbox("Tronçon", options_pos, index=idx_p, key=f"mv_acc_{idx_a}", label_visibility="collapsed")
    nouveau_pct = ac_c3.slider("Position", 10, 90, int(acc.get("pct", 50)), key=f"pct_acc_{idx_a}", label_visibility="collapsed")
    if nouvelle_pos != acc["pos"] or nouveau_pct != acc.get("pct", 50):
        st.session_state.accessoires_reseau[idx_a]["pos"] = nouvelle_pos
        st.session_state.accessoires_reseau[idx_a]["pct"] = nouveau_pct
        st.rerun()
    ac_c4.write(f"`{acc_places[idx_a]['dp']:.3f} mCE`")
    if ac_c5.button("🗑️", key=f"rm_acc_{idx_a}", help="Supprimer"):
        acc_a_suppr = idx_a

if acc_a_suppr is not None:
    st.session_state.accessoires_reseau.pop(acc_a_suppr)
    st.rerun()

with st.expander("⚙️ Gérer le Catalogue des Références (Ajouter ou Supprimer)"):
    cg1, cg2 = st.columns(2)
    with cg1:
        new_marque = st.text_input("Marque", "IMI TA", key="add_m")
        new_modele = st.text_input("Référence", "TA-Therm", key="add_ref")
        new_dn = st.selectbox("Taille (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40")), key="add_dn")
        new_sym = st.selectbox("Type de symbole", list(("Vanne équil.", "Clapet A.R.", "Compteur", "Vanne isol.")), key="add_sym")
        new_kvs = st.number_input("Kvs", 0.10, 100.0, 1.50, 0.05, key="add_kvs")
        if st.button("Ajouter au catalogue"):
            st.session_state.cat_acc[f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"] = {"kvs": new_kvs, "symbole": new_sym}
            st.rerun()
    with cg2:
        if len(liste_acc) > 1:
            acc_del_cat = st.selectbox("Référence à supprimer", liste_acc, key="del_cat_s")
            if st.button("Supprimer du catalogue"):
                del st.session_state.cat_acc[acc_del_cat]
                st.rerun()
