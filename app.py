import streamlit as st
import streamlit.components.v1 as components
import math
import json
import datetime
import pandas as pd

st.set_page_config(page_title="HydroECS Pro | Bureau d'Études CVC", page_icon="💧", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    div[data-testid="stMetric"] { background-color: #ffffff; border: 1px solid #e5e7eb; border-left: 5px solid #C4161C; padding: 12px 16px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }
    div[data-testid="stMetric"] label { font-size: 0.82rem; color: #1D1D1B; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; }
    .pro-header { background: linear-gradient(90deg, #1D1D1B 0%, #2b2b28 100%); color: white; padding: 14px 22px; border-radius: 10px; border-bottom: 4px solid #C4161C; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }
    .pro-header h2 { margin: 0; font-size: 1.35rem; font-weight: 700; color: #ffffff; }
    .rihet-logo { background: #ffffff; padding: 5px 14px; border-radius: 6px; font-family: Arial, sans-serif; font-weight: 900; font-size: 1.45rem; letter-spacing: -0.02em; line-height: 1; }
    .rihet-r { color: #C4161C; }
    .rihet-rest { color: #1D1D1B; }
    div.stButton > button[kind="primary"] { background-color: #C4161C !important; border-color: #C4161C !important; color: #ffffff !important; }
    div.stButton > button[kind="primary"]:hover { background-color: #9e1116 !important; border-color: #9e1116 !important; }
</style>
""", unsafe_allow_html=True)

DEBITS_APPAREILS_DTU = {"Douche": 0.20, "Lavabo": 0.20, "Évier": 0.20, "Baignoire (≤ 150 L)": 0.33, "Bidet": 0.20, "Lave-mains": 0.10, "Bac à laver": 0.33, "Poste d'eau": 0.33}
ZONES_DTU_VITESSE = {"Sous-sol / Vide sanitaire / Local tech. (2,0 m/s max)": 2.0, "Gaine technique (1,5 m/s max)": 1.5, "Faux-plafond / Apparent / Habitable (1,0 m/s max)": 1.0}
GAMMES_TUBES = {
    "Cuivre": {"rug_mm": 0.0015, "facteur_isol": 1.00, "diametres": {"10x12 (Ø int 10 mm)": 10.0, "12x14 (Ø int 12 mm)": 12.0, "14x16 (Ø int 14 mm)": 14.0, "16x18 (Ø int 16 mm)": 16.0, "20x22 (Ø int 20 mm)": 20.0, "26x28 (Ø int 26 mm)": 26.0, "32x35 (Ø int 32 mm)": 32.0, "40x42 (Ø int 40 mm)": 40.0, "50x54 (Ø int 50 mm)": 50.0, "60x64 (Ø int 60 mm)": 60.0}},
    "Multicouche": {"rug_mm": 0.007, "facteur_isol": 0.92, "diametres": {"16x2.0 (Ø int 12 mm)": 12.0, "20x2.0 (Ø int 16 mm)": 16.0, "26x3.0 (Ø int 20 mm)": 20.0, "32x3.0 (Ø int 26 mm)": 26.0, "40x3.5 (Ø int 33 mm)": 33.0, "50x4.0 (Ø int 42 mm)": 42.0, "63x4.5 (Ø int 54 mm)": 54.0, "75x5.0 (Ø int 65 mm)": 65.0}},
    "PER / PE-Xa": {"rug_mm": 0.007, "facteur_isol": 0.90, "diametres": {"12x1.1 (Ø int 9.8 mm)": 9.8, "16x1.5 (Ø int 13 mm)": 13.0, "20x1.9 (Ø int 16.2 mm)": 16.2, "25x2.3 (Ø int 20.4 mm)": 20.4, "32x2.9 (Ø int 26.2 mm)": 26.2, "40x3.7 (Ø int 32.6 mm)": 32.6, "50x4.6 (Ø int 40.8 mm)": 40.8}}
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

if "chantier" not in st.session_state:
    st.session_state.chantier = {"nom_projet": "Résidence Les Jardins — 42 Logements", "adresse": "12 Rue de la République, 35000 Rennes", "moa": "SCI Habitat Ouest", "moe": "Rihet", "redacteur": "Chargé d'Affaires CVC", "indice": "Ind. A — EXE", "date_etude": datetime.date.today().strftime("%d/%m/%Y"), "observations": "Réseau bouclé conformément au NF DTU 60.11 P1-2. Calorifugeage continu sur l'ensemble du réseau aller/retour."}
if "cat_acc" not in st.session_state:
    st.session_state.cat_acc = dict(CATALOGUE_DEFAUT)
if "collecteurs" not in st.session_state:
    st.session_state.collecteurs = {"zone": "Sous-sol / Vide sanitaire / Local tech. (2,0 m/s max)", "mat": "Cuivre", "l_all": 18.0, "mode_da": "Auto (DTU)", "da_man": "32x35 (Ø int 32 mm)", "l_ret": 18.0, "mode_dr": "Auto (DTU)", "dr_man": "20x22 (Ø int 20 mm)"}
if "boucles" not in st.session_state:
    st.session_state.boucles = list((
        {"nom": "Colonne 1", "mat": "Cuivre", "l_a": 25.0, "mode_da": "Auto (DTU)", "da_manuel": "20x22 (Ø int 20 mm)", "mode_dr": "Auto (DTU)", "dr": "14x16 (Ø int 14 mm)", "l_r": 25.0, "vanne": "IMI TA - TA-Therm DN15 (Kvs 1.10)", "appareils": {"Douche": 3, "Lavabo": 3, "Évier": 3}},
        {"nom": "Colonne 2", "mat": "Multicouche", "l_a": 40.0, "mode_da": "Auto (DTU)", "da_manuel": "26x3.0 (Ø int 20 mm)", "mode_dr": "Auto (DTU)", "dr": "20x2.0 (Ø int 16 mm)", "l_r": 40.0, "vanne": "Oventrop - Aquastrom T plus DN15 (Kvs 0.95)", "appareils": {"Douche": 4, "Lavabo": 4, "Baignoire (≤ 150 L)": 2}},
        {"nom": "Colonne 3", "mat": "Cuivre", "l_a": 55.0, "mode_da": "Auto (DTU)", "da_manuel": "26x28 (Ø int 26 mm)", "mode_dr": "Auto (DTU)", "dr": "16x18 (Ø int 16 mm)", "l_r": 55.0, "vanne": "Caleffi - ThermoSetter 116 DN15 (Kvs 1.25)", "appareils": {"Douche": 5, "Lavabo": 5, "Évier": 5}}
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
        g.append(f'<rect x="{x-13}" y="{y-10}" width="26" height="20" rx="2" fill="white" stroke="#0369a1" stroke-width="1.8"/>')
        g.append(f'<circle cx="{x}" cy="{y}" r="7" fill="#e0f2fe" stroke="#0369a1" stroke-width="1.2"/>')
        g.append(f'<text x="{x}" y="{y+3}" fill="#0369a1" font-size="7.5" font-weight="bold" text-anchor="middle">m³</text>')
    elif symbole == "Clapet A.R.":
        if horizontal:
            g.append(f'<rect x="{x-11}" y="{y-9}" width="22" height="18" fill="white" stroke="#1e293b" stroke-width="1.3"/>')
            g.append(f'<polygon points="{x-6},{y-6} {x-6},{y+6} {x+5},{y}" fill="#1e293b"/>')
            g.append(f'<line x1="{x+6}" y1="{y-6}" x2="{x+6}" y2="{y+6}" stroke="#1e293b" stroke-width="2"/>')
        else:
            g.append(f'<rect x="{x-9}" y="{y-11}" width="18" height="22" fill="white" stroke="#1e293b" stroke-width="1.3"/>')
            g.append(f'<polygon points="{x-6},{y-6} {x+6},{y-6} {x},{y+5}" fill="#1e293b"/>')
            g.append(f'<line x1="{x-6}" y1="{y+6}" x2="{x+6}" y2="{y+6}" stroke="#1e293b" stroke-width="2"/>')
    elif symbole == "Vanne équil.":
        if horizontal:
            g.append(f'<polygon points="{x-10},{y-7} {x-10},{y+7} {x},{y}" fill="#fef3c7" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x+10},{y-7} {x+10},{y+7} {x},{y}" fill="#fef3c7" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y-13}" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<circle cx="{x}" cy="{y-14}" r="3.5" fill="#d97706" stroke="#1e293b" stroke-width="1"/>')
        else:
            g.append(f'<polygon points="{x-7},{y-10} {x+7},{y-10} {x},{y}" fill="#fef3c7" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x-7},{y+10} {x+7},{y+10} {x},{y}" fill="#fef3c7" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x+13}" y2="{y}" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<circle cx="{x+14}" cy="{y}" r="3.5" fill="#d97706" stroke="#1e293b" stroke-width="1"/>')
    else:
        if horizontal:
            g.append(f'<polygon points="{x-9},{y-7} {x-9},{y+7} {x},{y}" fill="white" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x+9},{y-7} {x+9},{y+7} {x},{y}" fill="white" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y-11}" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x-5}" y1="{y-11}" x2="{x+5}" y2="{y-11}" stroke="#1e293b" stroke-width="2"/>')
        else:
            g.append(f'<polygon points="{x-7},{y-9} {x+7},{y-9} {x},{y}" fill="white" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<polygon points="{x-7},{y+9} {x+7},{y+9} {x},{y}" fill="white" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x}" y1="{y}" x2="{x+11}" y2="{y}" stroke="#1e293b" stroke-width="1.5"/>')
            g.append(f'<line x1="{x+11}" y1="{y-5}" x2="{x+11}" y2="{y+5}" stroke="#1e293b" stroke-width="2"/>')
    g.append('</g>')
    return "".join(g)
def generer_svg_synoptique(lignes_calc, acc_places, col_info, idx_defav, q_tot_lh, hmt_pompe_tot):
    nb = len(lignes_calc)
    w_total, h_total = max(940, 330 + nb * 255), 445
    x_first, step_x = 340, 255
    x_last = x_first + (nb - 1) * step_x
    y_aller, y_retour = 285, 338

    svg = list()
    svg.append(f'<svg id="synoptique-svg" viewBox="0 0 {w_total} {h_total}" style="width:100%; max-height:480px; height:auto; background:#ffffff; border:1px solid #cbd5e1; border-radius:10px; font-family:Inter,Arial,sans-serif; user-select:none;">')
    svg.append('<style>.hover-elem { cursor: pointer; } .draggable-acc { cursor: grab; } .draggable-acc:active { cursor: grabbing; }</style>')
    svg.append('<defs><pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M 20 0 L 0 0 0 20" fill="none" stroke="#f1f5f9" stroke-width="1"/></pattern><linearGradient id="ballonGrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#991b1b"/><stop offset="45%" stop-color="#dc2626"/><stop offset="100%" stop-color="#7f1d1d"/></linearGradient></defs>')
    svg.append(f'<rect width="{w_total}" height="{h_total}" fill="url(#grid)"/>')

    tip_ca = f'Collecteur Aller ({col_info["mat"]}) | {col_info["da_lbl"]} | {col_info["l_all"]} m | {col_info["q_prob_ls"]:.2f} L/s (v={col_info["v_all_puis"]:.2f} m/s) | PdC: {col_info["dp_all"]:.2f} mCE'
    svg.append(f'<g class="hover-elem"><title>{tip_ca}</title><line x1="130" y1="{y_aller}" x2="{x_last}" y2="{y_aller}" stroke="#dc2626" stroke-width="5.5"/></g>')
    svg.append(f'<text x="235" y="{y_aller - 9}" fill="#991b1b" font-size="8.5" font-weight="bold" text-anchor="middle">Coll. Aller: {col_info["da_lbl"].split("(")[0].strip()} ({col_info["mat"][:4]}.)</text>')

    tip_cr = f'Collecteur Retour ({col_info["mat"]}) | {col_info["dr_lbl"]} | {col_info["l_ret"]} m | {q_tot_lh:.1f} L/h (v={col_info["v_ret"]:.2f} m/s) | PdC: {col_info["dp_ret"]:.2f} mCE'
    svg.append(f'<g class="hover-elem"><title>{tip_cr}</title><line x1="130" y1="{y_retour}" x2="{x_last + 48}" y2="{y_retour}" stroke="#eab308" stroke-width="5" stroke-dasharray="9,5"/></g>')
    svg.append(f'<text x="275" y="{y_retour + 15}" fill="#854d0e" font-size="8.5" font-weight="bold" text-anchor="middle">Coll. Retour: {col_info["dr_lbl"].split("(")[0].strip()} (v={col_info["v_ret"]:.2f} m/s)</text>')

    svg.append('<g class="hover-elem"><title>Production ECS</title><rect x="45" y="175" width="85" height="180" rx="35" fill="url(#ballonGrad)" stroke="#7f1d1d" stroke-width="2"/><text x="87" y="240" fill="white" font-size="13" font-weight="bold" text-anchor="middle">Production</text><text x="87" y="257" fill="white" font-size="13" font-weight="bold" text-anchor="middle">ECS</text><circle cx="87" cy="288" r="11" fill="white" stroke="#0f172a" stroke-width="1.5"/><line x1="87" y1="288" x2="94" y2="281" stroke="#0f172a" stroke-width="1.5"/></g>')
    svg.append(f'<g class="hover-elem"><title>Pompe Bouclage ECS | Débit: {q_tot_lh:.1f} L/h | HMT: {hmt_pompe_tot:.2f} mCE ({hmt_pompe_tot*9.81:.1f} kPa)</title><circle cx="175" cy="{y_retour}" r="16" fill="white" stroke="#0f172a" stroke-width="2"/><polygon points="165,{y_retour} 183,{y_retour-10} 183,{y_retour+10}" fill="white" stroke="#0f172a" stroke-width="1.5"/></g>')
    svg.append(f'<rect x="115" y="362" width="124" height="20" rx="4" fill="#fef9c3" stroke="#eab308"/><text id="pompe-label" x="177" y="376" fill="#0f172a" font-size="9" font-weight="bold" text-anchor="middle">{q_tot_lh:.0f} L/h | {hmt_pompe_tot:.2f} mCE</text>')

    pipes_js = list(({"nom": "Collecteur Général Aller", "type": "H", "y": y_aller, "x1": 145, "x2": max(x_last - 10, 220), "q": q_tot_lh / 1000.0}, {"nom": "Collecteur Général Retour", "type": "H", "y": y_retour, "x1": 205, "x2": max(x_last + 35, 260), "q": q_tot_lh / 1000.0}))
    coords_colonnes = dict()
    for i, b in enumerate(lignes_calc):
        xc, xr = x_first + i * step_x, x_first + i * step_x + 48
        coords_colonnes[b["nom"]] = (xc, xr)
        pipes_js.append({"nom": f"{b['nom']} (Aller)", "type": "V", "x": xc, "y1": 85, "y2": y_aller - 10, "q": b["q_m3h"]})
        pipes_js.append({"nom": f"{b['nom']} (Retour)", "type": "V", "x": xr, "y1": 95, "y2": 290, "q": b["q_m3h"]})
        is_def = (i == idx_defav)
        if is_def:
            svg.append(f'<rect x="{xc - 46}" y="8" width="100" height="14" rx="7" fill="#fef2f2" stroke="#C4161C" stroke-width="0.8"/><text x="{xc + 4}" y="18" fill="#C4161C" font-size="8" font-weight="bold" text-anchor="middle">★ Défavorisée</text>')
        svg.append(f'<rect x="{xc - 68}" y="25" width="144" height="44" rx="5" fill="{"#fffafa" if is_def else "white"}" stroke="{"#C4161C" if is_def else "#94a3b8"}" stroke-width="1.2"/><text x="{xc + 4}" y="40" fill="#0f172a" font-size="10.5" font-weight="bold" text-anchor="middle">{b["nom"][:14]} ({b["mat"]})</text><text x="{xc + 4}" y="53" fill="#C4161C" font-size="9" font-weight="bold" text-anchor="middle">Aller: {b["da_lbl"].split("(")[0].strip()} ({b["q_prob_ls"]:.2f} L/s)</text><text x="{xc + 4}" y="65" fill="#475569" font-size="9" text-anchor="middle">Ret: {b["dr_lbl"].split("(")[0].strip()} | Kv {b["kv_req"]:.2f}</text>')
        svg.append(f'<g class="hover-elem"><title>Aller {b["nom"]} ({b["mat"]}) | {b["da_lbl"]} | {b["l_a"]} m | v={b["v_puisage"]:.2f} m/s</title><line x1="{xc}" y1="74" x2="{xc}" y2="{y_aller}" stroke="#dc2626" stroke-width="5"/></g>')
        nb_vis = min(max(b["nb_app"], 1), 6)
        for k in range(nb_vis):
            ya = 100 + k * (165 / max(nb_vis, 1))
            svg.append(f'<line x1="{xc - 36}" y1="{ya}" x2="{xc}" y2="{ya}" stroke="#dc2626" stroke-width="2.5"/><circle cx="{xc - 38}" cy="{ya}" r="3.5" fill="#0f172a"/>')
        svg.append(f'<text x="{xc - 42}" y="274" fill="#334155" font-size="8.5" font-weight="bold" text-anchor="middle">{b["nb_app"]} app.</text>')
        svg.append(f'<g class="hover-elem"><title>Retour {b["nom"]} ({b["mat"]}) | {b["dr_lbl"]} | v={b["v_r"]:.2f} m/s | PdC: {b["dp_res"]:.3f} mCE</title><line x1="{xc}" y1="90" x2="{xr}" y2="90" stroke="#eab308" stroke-width="4" stroke-dasharray="7,4"/><line x1="{xr}" y1="90" x2="{xr}" y2="{y_retour}" stroke="#eab308" stroke-width="4" stroke-dasharray="7,4"/></g>')
        svg.append(dessiner_symbole_svg(xr, 312, b["vanne_sym"], horizontal=False, tip_text=f'Organe équil.: {b["vanne"]} | Kv: {b["kv_req"]:.2f} ({b["ouv"]:.0f}%)'))
    for idx_a, acc in enumerate(acc_places):
        pct = acc["pct"] / 100.0
        ax_p, ay_p, horiz = 220 + idx_a * 35, y_retour, True
        if acc["pos"] == "Collecteur Général Aller":
            ax_p, ay_p, horiz = 150 + pct * max(x_last - 165, 50), y_aller, True
        elif acc["pos"] == "Collecteur Général Retour":
            ax_p, ay_p, horiz = 205 + pct * max(x_last - 175, 50), y_retour, True
        elif acc["pos"].endswith(" (Aller)") and acc["pos"].replace(" (Aller)", "") in coords_colonnes:
            ax_p, ay_p, horiz = coords_colonnes[acc["pos"].replace(" (Aller)", "")][0], 95 + pct * (y_aller - 115), False
        elif acc["pos"].endswith(" (Retour)") and acc["pos"].replace(" (Retour)", "") in coords_colonnes:
            ax_p, ay_p, horiz = coords_colonnes[acc["pos"].replace(" (Retour)", "")][1], 100 + pct * 185, False
        sym_html = dessiner_symbole_svg(0, 0, acc["symbole"], horizontal=horiz, tip_text=f'{acc["nom"]} | Sur: {acc["pos"]} | PdC: {acc["dp"]:.3f} mCE')
        svg.append(f'<g class="draggable-acc" data-idx="{idx_a}" data-kvs="{acc["kvs"]}" data-qte="{acc["qte"]}" data-nom="{acc["nom"]}" transform="translate({ax_p},{ay_p})">{sym_html}</g>')

    yl = 398
    svg.append(f'<rect x="15" y="{yl}" width="{w_total - 30}" height="36" rx="6" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>')
    svg.append(f'<text x="28" y="{yl + 22}" fill="#0f172a" font-size="9.5" font-weight="bold">LÉGENDE :</text>')
    svg.append(f'<line x1="95" y1="{yl + 18}" x2="125" y2="{yl + 18}" stroke="#dc2626" stroke-width="4"/><text x="131" y="{yl + 21}" fill="#334155" font-size="9">Distribution ECS (Aller)</text>')
    svg.append(f'<line x1="255" y1="{yl + 18}" x2="285" y2="{yl + 18}" stroke="#eab308" stroke-width="4" stroke-dasharray="6,3"/><text x="291" y="{yl + 21}" fill="#334155" font-size="9">Bouclage ECS (Retour)</text>')
    svg.append(dessiner_symbole_svg(435, yl + 18, "Compteur", horizontal=True, tip_text="Compteur ECS"))
    svg.append(f'<text x="454" y="{yl + 21}" fill="#334155" font-size="9">Compteur</text>')
    svg.append(dessiner_symbole_svg(530, yl + 18, "Clapet A.R.", horizontal=True, tip_text="Clapet anti-retour"))
    svg.append(f'<text x="548" y="{yl + 21}" fill="#334155" font-size="9">Clapet A.R.</text>')
    svg.append(dessiner_symbole_svg(635, yl + 18, "Vanne équil.", horizontal=True, tip_text="Vanne équilibrage"))
    svg.append(f'<text x="652" y="{yl + 21}" fill="#334155" font-size="9">Vanne équilibrage</text>')
    svg.append(dessiner_symbole_svg(765, yl + 18, "Vanne isol.", horizontal=True, tip_text="Vanne isolement"))
    svg.append(f'<text x="782" y="{yl + 21}" fill="#334155" font-size="9">Vanne isolement</text>')

    svg.append(chr(60) + "/svg" + chr(62))
    svg_str, pipes_str = "".join(svg), json.dumps(pipes_js)
    b_open, b_close = chr(60) + "script" + chr(62), chr(60) + "/script" + chr(62)
    js_body = (
        f'const pipes = {pipes_str}; const baseHmt = {hmt_pompe_tot}; const qTotLh = {q_tot_lh};'
        + 'const svgEl = document.getElementById("synoptique-svg"); const infoBar = document.getElementById("info-bar"); let dragged = null;'
        + 'function getMousePos(evt) { const CTM = svgEl.getScreenCTM(); return { x: (evt.clientX - CTM.e) / CTM.a, y: (evt.clientY - CTM.f) / CTM.d }; }'
        + 'svgEl.addEventListener("mousedown", e => { const g = e.target.closest(".draggable-acc"); if (g) dragged = g; });'
        + 'window.addEventListener("mousemove", e => { if (!dragged) return; const pt = getMousePos(e); let bestP = pipes[0], minD = 99999, sx = pt.x, sy = pt.y; pipes.forEach(p => { if (p.type === "H") { const cx = Math.max(p.x1, Math.min(p.x2, pt.x)); const d = Math.hypot(pt.x - cx, pt.y - p.y); if (d < minD) { minD = d; bestP = p; sx = cx; sy = p.y; } } else { const cy = Math.max(p.y1, Math.min(p.y2, pt.y)); const d = Math.hypot(pt.x - p.x, pt.y - cy); if (d < minD) { minD = d; bestP = p; sx = p.x; sy = cy; } } }); dragged.setAttribute("transform", "translate(" + sx + "," + sy + ")"); infoBar.innerHTML = "📍 <b>" + dragged.dataset.nom + "</b> déplacé sur : <b>" + bestP.nom + "</b> (validez ce tronçon dans l onglet 2 pour le PDF)."; });'
        + 'window.addEventListener("mouseup", () => { dragged = null; });'
    )
    header = '<div id="info-bar" style="font-size:13px; color:#1e293b; margin-bottom:6px; padding:7px 12px; background:#f8fafc; border-radius:6px; border:1px solid #cbd5e1;">🖱️ <b>Synoptique Normalisé Rihet :</b> Survolez les éléments pour lire les caractéristiques hydrauliques, ou glissez les accessoires.</div>'
    return header + svg_str + b_open + js_body + b_close
with st.sidebar:
    st.markdown("### ⚙️ Paramètres Généraux")
    t_dep = st.number_input("T° Départ ECS (°C)", 55.0, 70.0, 60.0, 1.0)
    t_ret = st.number_input("T° Retour Bouclage (°C)", 50.0, 60.0, 52.0, 0.5)
    t_amb = st.number_input("T° Ambiante Locaux (°C)", 5.0, 35.0, 18.0, 1.0)
    isol = st.selectbox("Classe Isolation (NF DTU 45.2)", list(("Classe 2", "Classe 3", "Classe 4")))

    st.divider()
    st.markdown("### 📏 Collecteurs Généraux")
    liste_mats = list(GAMMES_TUBES.keys())
    liste_zones = list(ZONES_DTU_VITESSE.keys())
    zone_actuelle = st.session_state.collecteurs.get("zone", liste_zones[0])
    idx_z = liste_zones.index(zone_actuelle) if zone_actuelle in liste_zones else 0
    st.session_state.collecteurs["zone"] = st.selectbox("Zone de passage (DTU 60.11)", liste_zones, index=idx_z)
    v_max_col_dtu = ZONES_DTU_VITESSE[st.session_state.collecteurs["zone"]]

    st.session_state.collecteurs["mat"] = st.selectbox("Matériau Collecteurs", liste_mats, index=liste_mats.index(st.session_state.collecteurs["mat"]))
    col_mat = st.session_state.collecteurs["mat"]
    diams_col_dispo = list(GAMMES_TUBES[col_mat]["diametres"].keys())

    st.session_state.collecteurs["l_all"] = st.number_input("Longueur Coll. Aller (m)", 1.0, 300.0, float(st.session_state.collecteurs["l_all"]), 1.0)
    mode_col_a = st.radio("Dimensionnement Ø Coll. Aller", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.collecteurs["mode_da"] == "Auto (DTU)" else 1, horizontal=True)
    st.session_state.collecteurs["mode_da"] = mode_col_a
    if mode_col_a == "Manuel":
        idx_cda = diams_col_dispo.index(st.session_state.collecteurs["da_man"]) if st.session_state.collecteurs["da_man"] in diams_col_dispo else 0
        st.session_state.collecteurs["da_man"] = st.selectbox("Tube Coll. Aller", diams_col_dispo, index=idx_cda)

    st.session_state.collecteurs["l_ret"] = st.number_input("Longueur Coll. Retour (m)", 1.0, 300.0, float(st.session_state.collecteurs["l_ret"]), 1.0)
    mode_col_r = st.radio("Dimensionnement Ø Coll. Retour", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.collecteurs.get("mode_dr", "Auto (DTU)") == "Auto (DTU)" else 1, horizontal=True)
    st.session_state.collecteurs["mode_dr"] = mode_col_r
    if mode_col_r == "Manuel":
        idx_cdr = diams_col_dispo.index(st.session_state.collecteurs["dr_man"]) if st.session_state.collecteurs["dr_man"] in diams_col_dispo else 0
        st.session_state.collecteurs["dr_man"] = st.selectbox("Tube Coll. Retour", diams_col_dispo, index=idx_cdr)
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
    rug, f_isol = GAMMES_TUBES[mat_nom]["rug_mm"], GAMMES_TUBES[mat_nom]["facteur_isol"]
    nb_app, _, _, q_prob_ls, da_auto_lbl, da_auto_mm, v_puis_auto = calcul_dtu_aller(b["appareils"], mat_nom, v_max_dtu=1.5)
    if b.get("mode_da", "Auto (DTU)") == "Auto (DTU)":
        da_lbl, da_mm, v_puisage = da_auto_lbl, da_auto_mm, v_puis_auto
    else:
        da_lbl = b["da_manuel"] if b["da_manuel"] in diams_mat else next(iter(diams_mat))
        da_mm = diams_mat[da_lbl]
        v_puisage = (q_prob_ls / 1000.0) / (math.pi * ((da_mm / 1000.0) / 2.0)**2)

    pertes = (b["l_a"] + b["l_r"]) * coeff_k_base * f_isol * dt_amb
    q_lh = pertes / (1.163 * dt_boucle)
    q_m3h = q_lh / 1000.0
    q_m3s = q_m3h / 3600.0

    if b.get("mode_dr", "Auto (DTU)") == "Auto (DTU)":
        dr_lbl = next(iter(diams_mat))
        dr_mm = diams_mat[dr_lbl]
        for lbl_r, d_mm_r in diams_mat.items():
            _, v_test_r = calcul_pdc_mce(q_m3s, d_mm_r, 1.0, rug)
            if v_test_r <= 0.50:
                dr_lbl, dr_mm = lbl_r, d_mm_r
                break
    else:
        dr_lbl = b["dr"] if b["dr"] in diams_mat else next(iter(diams_mat))
        dr_mm = diams_mat[dr_lbl]

    v_nom = b["vanne"] if b["vanne"] in tous_acc else next(iter(tous_acc))
    kvs_v, sym_v = tous_acc[v_nom]["kvs"], tous_acc[v_nom]["symbole"]
    dp_a, _ = calcul_pdc_mce(q_m3s, da_mm, b["l_a"], rug)
    dp_r, v_r = calcul_pdc_mce(q_m3s, dr_mm, b["l_r"], rug)
    dp_res_tube = (dp_a + dp_r) * 1.25
    dp_min_v = ((q_m3h / kvs_v)**2) / 0.0981
    lignes_calc.append({"nom": b["nom"], "mat": mat_nom, "l_a": b["l_a"], "da_lbl": da_lbl, "da_mm": da_mm, "l_r": b["l_r"], "dr_lbl": dr_lbl, "dr_mm": dr_mm, "nb_app": nb_app, "q_prob_ls": q_prob_ls, "v_puisage": v_puisage, "pertes": pertes, "q_lh": q_lh, "q_m3h": q_m3h, "v_r": v_r, "dp_res_tube": dp_res_tube, "dp_acc_col": 0.0, "dp_min_v": dp_min_v, "vanne": v_nom, "kvs": kvs_v, "vanne_sym": sym_v})

_, _, _, q_col_prob_ls, cda_auto_lbl, cda_auto_mm, v_col_puis_auto = calcul_dtu_aller(app_totaux_immeuble, col_mat, v_max_dtu=v_max_col_dtu)
max_da_col_mm = max((x["da_mm"] for x in lignes_calc), default=0.0)
diams_col_dict = GAMMES_TUBES[col_mat]["diametres"]
rug_col, f_isol_col = GAMMES_TUBES[col_mat]["rug_mm"], GAMMES_TUBES[col_mat]["facteur_isol"]

if mode_col_a == "Auto (DTU)":
    cda_lbl, cda_mm, v_col_puis = cda_auto_lbl, cda_auto_mm, v_col_puis_auto
    if cda_mm < max_da_col_mm:
        for lbl_a, d_mm_a in diams_col_dict.items():
            if d_mm_a >= max_da_col_mm:
                cda_lbl, cda_mm = lbl_a, d_mm_a
                v_col_puis = (q_col_prob_ls / 1000.0) / (math.pi * ((cda_mm / 1000.0) / 2.0)**2)
                break
else:
    cda_lbl = st.session_state.collecteurs["da_man"]
    cda_mm = diams_col_dict[cda_lbl]
    v_col_puis = (q_col_prob_ls / 1000.0) / (math.pi * ((cda_mm / 1000.0) / 2.0)**2)

pertes_collecteurs = (st.session_state.collecteurs["l_all"] + st.session_state.collecteurs["l_ret"]) * coeff_k_base * f_isol_col * dt_amb
q_tot_lh = sum(x["q_lh"] for x in lignes_calc) + (pertes_collecteurs / (1.163 * dt_boucle))
q_tot_m3h = q_tot_lh / 1000.0
q_tot_m3s = q_tot_m3h / 3600.0

if mode_col_r == "Auto (DTU)":
    cdr_lbl = list(diams_col_dict.keys())[-1]
    cdr_mm = diams_col_dict[cdr_lbl]
    for lbl_r, d_mm_r in diams_col_dict.items():
        dp_test, v_test = calcul_pdc_mce(q_tot_m3s, d_mm_r, 1.0, rug_col)
        if v_test <= 0.50 and (dp_test * 1000.0) <= 15.0:
            cdr_lbl, cdr_mm = lbl_r, d_mm_r
            break
else:
    cdr_lbl = st.session_state.collecteurs["dr_man"] if st.session_state.collecteurs["dr_man"] in diams_col_dict else next(iter(diams_col_dict))
    cdr_mm = diams_col_dict[cdr_lbl]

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
hmt_base_sans_acc = hmt_branches_max + dp_collecteurs_tot
hmt_pompe_finale = hmt_base_sans_acc + dp_acc_collecteur

for x in lignes_calc:
    dp_cible_v = max(hmt_branches_max - x["dp_res"], x["dp_min_v"])
    x["kv_req"] = x["q_m3h"] / math.sqrt(dp_cible_v * 0.0981)
    x["ouv"] = min(100.0, round((x["kv_req"] / x["kvs"]) * 100, 0))

ch = st.session_state.chantier
st.markdown(f'<div class="pro-header"><div><h2>💧 HydroECS — {ch["nom_projet"]}</h2><span style="color:#e5e7eb; font-size:0.85rem;">📍 {ch["adresse"]} &nbsp;|&nbsp; MOA : {ch["moa"]} &nbsp;|&nbsp; {ch["indice"]} ({ch["date_etude"]})</span></div><div class="rihet-logo"><span class="rihet-r">R</span><span class="rihet-rest">ihet</span></div></div>', unsafe_allow_html=True)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Débit Pompe ECS", f"{q_tot_lh:.1f} L/h", f"{q_tot_m3h:.2f} m³/h")
k2.metric("HMT Totale Pompe", f"{hmt_pompe_finale:.2f} mCE", f"{hmt_pompe_finale * 9.81:.1f} kPa")
k3.metric("Boucle Défavorisée", lignes_calc[idx_defav]["nom"], f"PdC réseau : {lignes_calc[idx_defav]['dp_res']:.2f} mCE")
k4.metric("Déperditions Réseau", f"{sum(x['pertes'] for x in lignes_calc) + pertes_collecteurs:.0f} W", f"ΔT boucle : {dt_boucle:.1f} K")

sig_refresh = f"<!-- v_{len(acc_places)}_{sum(a['qte'] for a in acc_places)}_{len(lignes_calc)}_{cda_lbl}_{cdr_lbl}_{'_'.join(a['pos'] for a in acc_places)} -->"
html_interactif = generer_svg_synoptique(lignes_calc, acc_places, col_info, idx_defav, q_tot_lh, hmt_pompe_finale) + sig_refresh
components.html(html_interactif, height=555)

cols_lentes = list((x["nom"] for x in lignes_calc if x["v_r"] < 0.20))
if cols_lentes or col_info["v_ret"] < 0.20:
    liste_alertes = cols_lentes + (list(("Collecteur Retour",)) if col_info["v_ret"] < 0.20 else list())
    st.warning(f"⚠️ **Alerte Réglementaire NF DTU 60.11 (Risque stagnation / légionelles) :** Vitesse de bouclage inférieure à **0,20 m/s** détectée sur : **{', '.join(liste_alertes)}**. Réduisez le Ø retour ou resserrez le ΔT départ/retour.")

tab_col, tab_acc, tab_cat, tab_chantier = st.tabs(list(("🏗️ 1. Colonnes & Appareils", "🔧 2. Accessoires Réseau", "⚙️ 3. Catalogue Fabricants", "📋 4. Renseignements Chantier")))

with tab_col:
    top_c1, top_c2 = st.columns(list((3, 1)))
    top_c1.caption("Configurez chaque colonne montante et son retour. Les diamètres Aller et Retour se calculent selon le NF DTU 60.11.")
    if top_c2.button("➕ Ajouter une colonne", type="primary", use_container_width=True):
        num = len(st.session_state.boucles) + 1
        st.session_state.boucles.append({"nom": f"Colonne {num}", "mat": "Cuivre", "l_a": 35.0, "mode_da": "Auto (DTU)", "da_manuel": "20x22 (Ø int 20 mm)", "mode_dr": "Auto (DTU)", "dr": "14x16 (Ø int 14 mm)", "l_r": 35.0, "vanne": next(iter(st.session_state.cat_acc)), "appareils": {"Douche": 3, "Lavabo": 3}})
        st.rerun()

    cols_ui = st.columns(len(st.session_state.boucles))
    a_supprimer = None
    for i, col_box in enumerate(cols_ui):
        with col_box:
            with st.container(border=True):
                h1, h2 = st.columns(list((4, 1)))
                new_nom = h1.text_input("Nom", value=st.session_state.boucles[i]["nom"], key=f"nom_{i}", label_visibility="collapsed")
                if new_nom != st.session_state.boucles[i]["nom"]:
                    st.session_state.boucles[i]["nom"] = new_nom
                    st.rerun()
                if len(st.session_state.boucles) > 1 and h2.button("🗑️", key=f"del_b_{i}", help="Supprimer"):
                    a_supprimer = i

                idx_m = liste_mats.index(st.session_state.boucles[i]["mat"]) if st.session_state.boucles[i]["mat"] in liste_mats else 0
                new_mat = st.selectbox("Matériau", liste_mats, index=idx_m, key=f"mat_{i}")
                if new_mat != st.session_state.boucles[i]["mat"]:
                    st.session_state.boucles[i]["mat"] = new_mat
                    st.rerun()
                diams_dispo = list(GAMMES_TUBES[new_mat]["diametres"].keys())

                with st.expander(f"🚿 Appareils ({lignes_calc[i]['nb_app']} app. | {lignes_calc[i]['q_prob_ls']:.2f} L/s)", expanded=False):
                    app_dict = st.session_state.boucles[i]["appareils"]
                    a_retirer_app = None
                    for app_nom, qte_app in list(app_dict.items()):
                        ac1, ac2, ac3 = st.columns(list((2.5, 1.5, 0.8)))
                        ac1.write(f"{app_nom}")
                        nq = ac2.number_input("Qté", 1, 50, int(qte_app), 1, key=f"qapp_{i}_{app_nom}", label_visibility="collapsed")
                        if nq != qte_app:
                            app_dict[app_nom] = nq
                            st.rerun()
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

                new_mda = st.radio("Ø Aller", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.boucles[i].get("mode_da", "Auto (DTU)") == "Auto (DTU)" else 1, horizontal=True, key=f"mda_{i}")
                if new_mda != st.session_state.boucles[i].get("mode_da", "Auto (DTU)"):
                    st.session_state.boucles[i]["mode_da"] = new_mda
                    st.rerun()

                sc1, sc2 = st.columns(2)
                n_la = sc1.number_input("Long. Aller (m)", 1.0, 500.0, float(st.session_state.boucles[i]["l_a"]), 1.0, key=f"la_{i}")
                if n_la != st.session_state.boucles[i]["l_a"]:
                    st.session_state.boucles[i]["l_a"] = n_la
                    st.rerun()
                if new_mda == "Auto (DTU)":
                    sc2.text_input("Ø Aller (DTU)", value=lignes_calc[i]["da_lbl"], disabled=True, key=f"da_ro_{i}")
                else:
                    idx_da = diams_dispo.index(st.session_state.boucles[i]["da_manuel"]) if st.session_state.boucles[i]["da_manuel"] in diams_dispo else 0
                    n_da = sc2.selectbox("Ø Aller", diams_dispo, index=idx_da, key=f"da_man_{i}")
                    if n_da != st.session_state.boucles[i]["da_manuel"]:
                        st.session_state.boucles[i]["da_manuel"] = n_da
                        st.rerun()

                new_mdr = st.radio("Ø Retour", list(("Auto (DTU)", "Manuel")), index=0 if st.session_state.boucles[i].get("mode_dr", "Auto (DTU)") == "Auto (DTU)" else 1, horizontal=True, key=f"mdr_{i}")
                if new_mdr != st.session_state.boucles[i].get("mode_dr", "Auto (DTU)"):
                    st.session_state.boucles[i]["mode_dr"] = new_mdr
                    st.rerun()

                sc3, sc4 = st.columns(2)
                n_lr = sc3.number_input("Long. Retour (m)", 1.0, 500.0, float(st.session_state.boucles[i]["l_r"]), 1.0, key=f"lr_{i}")
                if n_lr != st.session_state.boucles[i]["l_r"]:
                    st.session_state.boucles[i]["l_r"] = n_lr
                    st.rerun()
                if new_mdr == "Auto (DTU)":
                    sc4.text_input("Ø Retour (DTU)", value=lignes_calc[i]["dr_lbl"], disabled=True, key=f"dr_ro_{i}")
                else:
                    idx_dr = diams_dispo.index(st.session_state.boucles[i]["dr"]) if st.session_state.boucles[i]["dr"] in diams_dispo else 0
                    n_dr = sc4.selectbox("Ø Retour", diams_dispo, index=idx_dr, key=f"dr_{i}")
                    if n_dr != st.session_state.boucles[i]["dr"]:
                        st.session_state.boucles[i]["dr"] = n_dr
                        st.rerun()

                idx_v = liste_acc.index(st.session_state.boucles[i]["vanne"]) if st.session_state.boucles[i]["vanne"] in liste_acc else 0
                n_van = st.selectbox("Organe d'équilibrage", liste_acc, index=idx_v, key=f"van_{i}")
                if n_van != st.session_state.boucles[i]["vanne"]:
                    st.session_state.boucles[i]["vanne"] = n_van
                    st.rerun()

                calc = lignes_calc[i]
                badge_v = "✅" if 0.20 <= calc["v_r"] <= 0.50 else "⚠️"
                tours_est = (calc["ouv"] / 100.0) * 4.0
                st.info(f"**Débit :** `{calc['q_lh']:.1f} L/h` | **PdC :** `{calc['dp_res']*9.81:.2f} kPa` ({calc['dp_res']:.3f} mCE)\n\n**Réglage :** `Kv={calc['kv_req']:.2f}` (~`{tours_est:.1f} tr` / `{calc['ouv']:.0f}%`) | {badge_v} `v={calc['v_r']:.2f} m/s`")

    if a_supprimer is not None:
        st.session_state.boucles.pop(a_supprimer)
        st.rerun()

with tab_acc:
    ca_left, ca_right = st.columns(list((1, 1.4)))
    with ca_left:
        st.markdown("#### ➕ Ajouter un accessoire sur le réseau")
        mode_acc = st.radio("Source", list(("Catalogue", "Manuel")), horizontal=True, key="m_acc_src")
        if mode_acc == "Catalogue":
            nom_sel = st.selectbox("Référence catalogue", liste_acc, key="sel_acc_pos")
            kvs_sel, sym_sel = tous_acc[nom_sel]["kvs"], tous_acc[nom_sel]["symbole"]
        else:
            nom_sel = st.text_input("Désignation", "Clapet anti-retour", key="man_acc_nom")
            kvs_sel = st.number_input("Kvs", 0.1, 100.0, 4.5, 0.1, key="man_acc_kvs")
            sym_sel = st.selectbox("Symbole schématique", list(("Clapet A.R.", "Compteur", "Vanne équil.", "Vanne isol.")), key="man_acc_sym")
        pos_sel = st.selectbox("Affectation réseau (Synchronisé PDF & Synoptique)", options_pos, key="pos_acc_new")
        qte_sel = st.number_input("Quantité", 1, 20, 1, 1, key="qte_acc_new")
        if st.button("Poser sur le réseau", type="primary"):
            pct_auto = min(88, 18 + len(st.session_state.accessoires_reseau) * 16)
            st.session_state.accessoires_reseau.append({"nom": nom_sel, "kvs": kvs_sel, "symbole": sym_sel, "pos": pos_sel, "pct": pct_auto, "qte": qte_sel})
            st.rerun()
    with ca_right:
        st.markdown("#### 📋 Accessoires installés (Calculs & Export PDF)")
        acc_a_suppr = None
        for idx_a, acc in enumerate(st.session_state.accessoires_reseau):
            r1, r2, r3, r4 = st.columns(list((2.3, 1.8, 1.1, 0.5)))
            r1.markdown(f"**{acc['nom']}** (x{acc['qte']})")
            idx_p = options_pos.index(acc["pos"]) if acc["pos"] in options_pos else 0
            new_p = r2.selectbox("Tronçon", options_pos, index=idx_p, key=f"sync_pos_{idx_a}", label_visibility="collapsed")
            if new_p != acc["pos"]:
                st.session_state.accessoires_reseau[idx_a]["pos"] = new_p
                st.rerun()
            r3.write(f"`{acc_places[idx_a]['dp']*9.81:.2f} kPa`")
            if r4.button("🗑️", key=f"rm_acc_{idx_a}"):
                acc_a_suppr = idx_a
        if acc_a_suppr is not None:
            st.session_state.accessoires_reseau.pop(acc_a_suppr)
            st.rerun()

with tab_cat:
    cg1, cg2 = st.columns(2)
    with cg1:
        st.markdown("#### ➕ Enregistrer une nouvelle référence")
        new_marque = st.text_input("Marque", "IMI TA", key="add_m")
        new_modele = st.text_input("Modèle / Référence", "TA-Therm", key="add_ref")
        new_dn = st.selectbox("Diamètre Nominal (DN)", list(("DN15", "DN20", "DN25", "DN32", "DN40")), key="add_dn")
        new_sym = st.selectbox("Symbole schématique", list(("Vanne équil.", "Clapet A.R.", "Compteur", "Vanne isol.")), key="add_sym")
        new_kvs = st.number_input("Kvs Catalogue", 0.10, 100.0, 1.50, 0.05, key="add_kvs")
        if st.button("Ajouter au catalogue", type="primary"):
            st.session_state.cat_acc[f"{new_marque} - {new_modele} {new_dn} (Kvs {new_kvs:.2f})"] = {"kvs": new_kvs, "symbole": new_sym}
            st.rerun()
    with cg2:
        st.markdown("#### 🗑️ Supprimer une référence du catalogue")
        if len(liste_acc) > 1:
            acc_del_cat = st.selectbox("Sélectionner la référence à retirer", liste_acc, key="del_cat_s")
            if st.button("Supprimer définitivement"):
                del st.session_state.cat_acc[acc_del_cat]
                st.rerun()

with tab_chantier:
    st.markdown("#### 📋 Cartouche & Renseignements Administratifs du Chantier")
    st.caption("Ces informations s'affichent en tête d'étude et seront automatiquement intégrées dans la page de garde de votre rapport PDF.")
    ch1, ch2 = st.columns(2)
    with ch1:
        n_proj = st.text_input("Nom du Projet / Affaire", value=st.session_state.chantier["nom_projet"])
        n_adr = st.text_input("Adresse du Chantier", value=st.session_state.chantier["adresse"])
        n_moa = st.text_input("Maître d'Ouvrage (MOA)", value=st.session_state.chantier["moa"])
        n_moe = st.text_input("Maître d'Œuvre / Bureau d'Études (MOE)", value=st.session_state.chantier["moe"])
    with ch2:
        n_red = st.text_input("Chargé d'Affaires / Rédacteur", value=st.session_state.chantier["redacteur"])
        n_ind = st.text_input("Phase & Indice de révision", value=st.session_state.chantier["indice"])
        n_dat = st.text_input("Date de l'étude", value=st.session_state.chantier["date_etude"])
        n_obs = st.text_area("Hypothèses & Observations techniques", value=st.session_state.chantier["observations"], height=68)

    if st.button("💾 Enregistrer les renseignements chantier", type="primary"):
        st.session_state.chantier = {"nom_projet": n_proj, "adresse": n_adr, "moa": n_moa, "moe": n_moe, "redacteur": n_red, "indice": n_ind, "date_etude": n_dat, "observations": n_obs}
        st.success("Informations du chantier mises à jour !")
        st.rerun()

