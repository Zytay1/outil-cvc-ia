"""HydroECS RIHET — outil de calcul et contrôle des réseaux ramifiés à retour direct.
Lancement : streamlit run app.py. Importable sans lancer l'interface.
"""

from __future__ import annotations

from contextlib import contextmanager
import contextlib
import csv
import hashlib
import html
import io
import json
import math
import re
import uuid
from copy import deepcopy
from datetime import date

VERSION = "2.8.6"
AUTO = "Auto"
FREE = "Cotes manuelles"
UNSET = "À sélectionner"
CALC, CHECK = "Dimensionnement", "Vérification"
HOME, OTHER = "Habitation ou bureaux", "Autre usage (hôtel, santé, tertiaire…)"
CU, MC, PER = "Cuivre", "Multicouche", "PEX / PER"
# Di, De en mm, lambda tube indicative W/(m.K). Valeurs à confirmer sur la fiche du tube.
TUBES = {
    CU: (
        380.0,
        [
            (10, 12),
            (12, 14),
            (14, 16),
            (16, 18),
            (20, 22),
            (26, 28),
            (30, 32),
            (32, 35),
            (40, 42),
            (50, 54),
            (60, 64),
            (72.1, 76.1),
            (84.9, 88.9),
        ],
    ),
    MC: (0.43, [(12, 16), (16, 20), (20, 26), (26, 32), (33, 40), (42, 50), (54, 63), (65, 75)]),
    PER: (0.4, [(9.8, 12), (13, 16), (16.2, 20), (20.4, 25), (26.2, 32), (32.6, 40), (40.8, 50)]),
}
MIN_D = {CU: 12, MC: 12, PER: 13}
APPS = {
    "Douche": (0.20, 2),
    "Lavabo": (0.20, 1.5),
    "Évier": (0.20, 2.5),
    "Baignoire ≤ 150 l": (0.33, 3),
    "Bidet": (0.20, 1),
    "Lave-mains": (0.10, 0.5),
    "Bac à laver": (0.33, None),
    "Poste 1/2": (0.33, 2),
}
STAT, THERM, TA = "Statique", "Thermostatique", "IMI TA-Therm ZERO DN 15/20"
MISSING = "Non renseigné"
SIDES = ("Aller", "Retour")  # valeurs internes des accessoires des études archivées
PIPE_LABEL = {"a": "Aller ECS", "r": "Retour BECS"}
PIPE_HELP = {
    "a": "Longueur réelle du tuyau d’eau chaude vers les points de puisage. Mesurer ce tronçon une fois, sans le retour.",
    "r": "Longueur réelle du tuyau de bouclage ramenant l’eau vers la production. Elle peut différer de l’aller.",
}
COLLECTOR_RETURN_LIMIT = 1.0  # borne exclue, NF DTU 60.11 P1-2 § 5.4.6
EPS = 1e-8
C = 4180 / 3600  # Wh/(l.K) pour rho = 1 000 kg/m³
G = 9.81  # kPa/mCE
MEAS_UNSET = "Méthode non précisée"
MEAS_DIRECT = "Sans mesure Δp aux prises de la vanne"
MEAS_TAPS = "Débit déduit de la Δp aux prises de la vanne"
MEAS_MODES = (MEAS_UNSET, MEAS_DIRECT, MEAS_TAPS)
MEAS_LABELS = {MEAS_UNSET: "Non précisée", MEAS_DIRECT: "Sans prises Δp", MEAS_TAPS: "Prises Δp"}
MEAS_SOURCE = "https://cegibat.grdf.fr/sites/default/files/assets/GUIDE%20bouclage-Fev%202021-FF.pdf#page=61"


def measurement_fields():
    return dict(measure_mode=MEAS_UNSET, measure_dp=None)


def measurement_floor(v):
    """Minimum de projet pour une vanne statique, jamais un résultat mesuré."""
    if v["kind"] != STAT or v["measure_mode"] == MEAS_UNSET:
        return None
    if v["measure_dp"] is not None:
        return v["measure_dp"]
    # Recommandations COSTIC, §4.2.5 : 200 mmCE pour le réglage,
    # 300 mmCE lorsqu'on déduit le débit par mesure de pression différentielle.
    return (0.30 if v["measure_mode"] == MEAS_TAPS else 0.20) * G


# Les diagnostics transportent la destination dès le calcul, sans analyser les
# libellés, les noms de tronçons ou les désignations d'accessoires.
class Finding(str):
    """Compatible avec les rapports texte et le moteur indépendant de Streamlit."""

    def __new__(cls, message, field="", node="", scope="", tip=""):
        obj = super().__new__(cls, message)
        obj.field = field
        obj.node = node
        obj.scope = scope or node or "p"
        obj.tip = tip
        return obj


def valve_field(v):
    if not v["turns"].strip():
        return "turns"
    if v["passage"] <= 0:
        return "passage"
    return "source" if not v["source"].strip() else "name"


class InputError(ValueError):
    """Donnée manquante, incohérente ou configuration hors domaine."""


def require(test, message):
    if not test:
        raise InputError(message)


def uid():
    return uuid.uuid4().hex[:12]


def labels(material):
    return {f"{i:g}/{o:g}": (i, o) for i, o in TUBES[material][1]}


# NF EN 12828, exemple de classes, tube nu de diamètre extérieur <= 0,4 m.
# ATEE, fiche de calcul BAR-TH-160 v39, tableau 4. Ul en W/(m.K), De en m.
ISO_PHYS = "Épaisseur et λ"
ISO_UL = "Ul saisi en W/(m·K)"
ISO_CLASSES = {
    f"Classe {i}": pair
    for i, pair in enumerate(
        [(3.3, 0.22), (2.6, 0.20), (2.0, 0.18), (1.5, 0.16), (1.1, 0.14), (0.8, 0.12)], 1
    )
}
ISO_OPTIONS = [ISO_PHYS, *ISO_CLASSES, ISO_UL]
KV_MODE, FIX_MODE, REF_MODE = "Kv", "kPa fixes", "kPa à débit de référence"
LOSS_MODES = [KV_MODE, FIX_MODE, REF_MODE]
# Hypothèses éditables, exemples de raccords sertis. Debrunner Acifer, p. 55, tableau 9.
FITTINGS = {
    "bend90": ("Coudes 90°", 0.7),
    "bend45": ("Coudes 45°", 0.5),
    "split": ("Tés en séparation", 1.3),
    "merge": ("Tés en réunion", 0.9),
    "through": ("Tés en passage direct ou autre", 0.0),
}


def pipe_options():
    return dict(
        thermal=ISO_PHYS,
        ul_input=0.0,
        fit_source="",
        skip_margin=False,
        fittings={k: dict(qty=0, coef=z) for k, (label, z) in FITTINGS.items()},
    )


def loss_options():
    return dict(loss_mode=KV_MODE, kpa=0.0, q_ref=0.0)


def fitting_count(b):
    return sum(f["qty"] for f in b["fittings"].values())


def fitting_zeta(b):
    return math.fsum(f["qty"] * f["coef"] for f in b["fittings"].values())


def access_loss(e, q):
    """Perte totale au débit de circulation q en l/h. Appareils en série."""
    if e["loss_mode"] == KV_MODE:
        value = kv_loss(q, e["kv"])
    else:
        value = e["kpa"]
        if e["loss_mode"] == REF_MODE:
            require(e["q_ref"] > 0, "Débit de référence manquant.")
            value *= (q / e["q_ref"]) ** 2
    return e["count"] * value


def device_description(e):
    if e["loss_mode"] == KV_MODE:
        return "Kv " + fmt(e["kv"], 4)
    return (
        fmt(e["kpa"], 3)
        + " kPa"
        + (" fixes" if e["loss_mode"] == FIX_MODE else " à " + fmt(e["q_ref"], 2) + " l/h")
    )


def pipe(L=15.0, mat=CU, size=AUTO):
    return dict(
        L=float(L),
        mat=mat,
        size=size,
        di=0.0,
        de=0.0,
        ambient=18.0,
        insulation=25.0,
        conductivity=0.04,
        tube_k=TUBES[mat][0],
        roughness=0.1,
        zeta=0.0,
        **pipe_options(),
    )


# Les données du constructeur sont embarquées pour le fonctionnement hors ligne.
TANK, PLATE, MANUAL = "Ballon ECS", "Échangeur à plaques", "Autre production • saisie directe"
KNOWN, DIRECT, DESIGN = (
    "Kv effectif connu",
    "Perte de charge connue (kPa)",
    "Calcul du Kv sur perte de charge de projet",
)
OV = "Oventrop Aquastrom C II 1 mm · DN15"
STADS = [f"IMI TA STAD-R · DN{n}" for n in (15, 20, 25)]
THERMS = [f"IMI TA-Therm ZERO · DN{n}" for n in (15, 20)]
IMI_URL = "https://assets.imi-hydronic.com/Documents/Catalogues/France/PDF_low/"
OV_URL = "https://aredis-robinetterie.com/wp-content/uploads/2025/01/01115-VANNE-DEQUILIBRAGE-OVENTROP-AQUASTROM-C2-ACS.pdf"
SOURCES = {
    OV: OV_URL,
    **{x: IMI_URL + "STAD-R_FR_low.pdf#page=4" for x in STADS},
    **{x: IMI_URL + "TA-Therm_ZERO_FR_low.pdf#page=2" for x in THERMS + [TA]},
}
# Couples position / Kv. Pour l'Aquastrom la plage recommandée est 1 à 6,5,
# même si le tableau fournit également la valeur en position 7.
STATIC_DATA = {
    OV: (
        "1658152",
        "Oventrop 1658152 • V1.0, p. 2-3",
        1.0,
        [0.06, 0.10, 0.15, 0.19, 0.23, 0.28, 0.33, 0.38, 0.44, 0.73, 1.35, 1.96],
        2.63,
    ),
    STADS[0]: (
        "52 873-615",
        "IMI STAD-R p. 4 et 6",
        1.0,
        [0.099, 0.155, 0.277, 0.452, 0.678, 0.962, 1.27],
        1.27,
    ),
    STADS[1]: (
        "52 873-620",
        "IMI STAD-R p. 4 et 6",
        0.5,
        [0.118, 0.248, 0.447, 0.709, 1.03, 1.34, 1.93, 2.63],
        2.63,
    ),
    STADS[2]: (
        "52 873-625",
        "IMI STAD-R p. 4 et 6",
        0.5,
        [0.521, 0.728, 1.0, 1.26, 1.81, 2.65, 3.85, 4.91],
        4.91,
    ),
}


# Références sanitaires documentées. Les générations hydrauliques restent distinctes.
TA_REFS = dict(zip(THERMS, ("52 820-015", "52 820-020")))
THERM_DATA = {}
CHARTS = {}
IMI_STEPS = (
    (None, .136, .533, .599, 1.19, 1.89, 2.62),
    (.091, .226, .781, 1.03, 2.09, 3.40, 4.10),
    (.134, .347, 1.22, 2.13, 3.36, 4.74, 6.76),
    (.264, .618, 1.95, 3.64, 5.22, 6.25, 11.4),
    (.461, .931, 2.71, 5.26, 7.77, 9.16, 15.8),
    (.799, 1.46, 3.71, 6.65, 9.82, 12.8, 21.5),
    (1.22, 2.07, 4.51, 7.79, 11.9, 16.2, 27.0),
    (1.36, 2.56, 5.39, 8.59, 14.2, 19.3, 32.3),
)
ZERO_URL = "https://cdn.tessa.imihy.eimed-project.de/627049/STAD_ZERO_FR_low.pdf"
C_URL = "https://www.domomat.com/oventrop-aquastromc-fichetechnique-domomat.pdf"
VT_URL = "https://www.sanitaire-distribution.fr/bibl/fiches_techniques_ensemble/ds084915.pdf"
PLUS_URL = "https://aredis-robinetterie.com/wp-content/uploads/2020/04/01070-VANNE-DEQUILIBRAGE-OVENTROP-ECS-AQUASTROM-T-PLUS-FF.pdf"


def load_valves():
    for series, code in (("STAD ZERO", "52 853-2"), ("STAD PN25 F sans vidange", "52 851-0"),
                         ("STAD PN25 F avec vidange", "52 851-6"), ("STADA PN25 M avec vidange", "52 852-6")):
        for i, dn in enumerate((10, 15, 20, 25, 32, 40, 50)):
            model = f"IMI TA {series} · DN{dn}"
            col = [row[i] for row in IMI_STEPS if row[i] is not None]
            STATIC_DATA[model] = (code + str(dn), "IMI " + series + " • valeurs Kv p. 3",
                                  .5 if i else 1., col, col[-1])
            SOURCES[model] = ZERO_URL if "ZERO" in series else IMI_URL + "STAD_PN25_FR_low.pdf"
            STADS.append(model)
    for dn in (15, 20):
        for suffix, code in (("sans thermomètre", "1"), ("prise de pression", "8")):
            model = f"IMI TA-Therm ZERO {suffix} · DN{dn}"
            TA_REFS[model] = "52 820-" + code + str(dn)
            SOURCES[model] = SOURCES[TA]
            THERMS.append(model)
    # Aquastrom C, édition 2020, p. 3. Ne pas utiliser la courbe de la C II.
    for i, (dn, lo, hi) in enumerate(((15, 1., 6.5), (20, 1.5, 6.5), (25, 1.5, 7.), (32, 1., 8.))):
        for label, code in (("M",4207104), ("M prélèvement",4207504), ("F",4208104),
                            ("F prélèvement",4208504), ("F de base",4208152)):
            model = f"Oventrop Aquastrom C {label} · DN{dn}"
            CHARTS[model] = (lo, hi)
            STATIC_DATA[model] = (str(code + 2*i), "Oventrop Aquastrom C • 2020 p. 3 • saisie sur abaque", lo, [], 0.)
            SOURCES[model] = C_URL
    for series, url, female, male, press, sizes in (
        ("VT", VT_URL, 4205704, 4206704, 4205752, (15, 20)),
        ("T plus", PLUS_URL, 4205504, 4206504, 4205552, (15, 20, 25)),
    ):
        for i, dn in enumerate(sizes):
            versions = [("F", female+2*i), ("M", male+2*i)]
            if series == "T plus":
                versions.extend([("F sans accessoires",4205604+2*i), ("M sans accessoires",4206604+2*i)])
            versions.extend((f"à sertir Ø{od}", press+j) for j, (d, od) in
                            enumerate(((15,15),(15,18),(20,22),(25,28))) if d == dn)
            if series == "VT":
                residual = ((.035,.045,.058,.069,.081,.098), (.100,.140,.180,.220,.260,.300))[i]
                offset = ((.035,.071,.104,.136,.165,.193), (.100,.151,.201,.250,.299,.347))[i]
                # Sur la position 1 les deux points publiés coïncident.
                points = [(f"Position {j+1} · résiduel" + (" et écart P de 2 K" if not j else ""), v)
                          for j,v in enumerate(residual)]
                points.extend((f"Position {j+1} · écart P de 2 K", v) for j,v in enumerate(offset) if j)
                default, tmin = residual[-1], 50.
            else:
                ref = f"Position {i+2},0 · "
                default, offset, hot, cold = ((.11,.31,.23,.66), (.31,.44,.50,.87), (.42,.60,.65,1.10))[i]
                points = [(ref+"résiduel",default), (ref+"écart P de 2 K",offset)]
                tmin = 40.
            for label, code in versions:
                model = f"Oventrop Aquastrom {series} {label} · DN{dn}"
                special = ([("Eau à 40 °C", (.47,.55)[i])] if series == "VT" else
                           [(ref+"désinfection",hot), (ref+"eau à 40 °C",cold)])
                THERM_DATA[model] = dict(article=str(code), source="Oventrop Aquastrom "+series,
                                         points=dict((kv, name) for name,kv in points), other=special,
                                         default=default, tmin=tmin)
                SOURCES[model] = url
                THERMS.append(model)


load_valves()
CATALOG = tuple(STATIC_DATA) + tuple(THERMS)


def article_no(model):
    if model in STATIC_DATA:
        return STATIC_DATA[model][0]
    return TA_REFS[model] if model in TA_REFS else THERM_DATA[model]["article"]


def catalogue_rows(model, rate):
    """Données publiées uniquement. Le modèle eau du moteur emploie Q en l/h."""
    require(math.isfinite(rate) and 0 < rate <= 1e7, "Débit de consultation hors domaine.")
    if model in CHARTS:
        lo, hi = CHARTS[model]
        points = [(f"Abaque p. 3 · {fmt(lo,1)} à {fmt(hi,1)}", None)]
    elif model in STATIC_DATA:
        points = [(fmt(t,1)+" tr", kv) for t, kv in curve(valve(model)["turns"])]
        if model == OV:
            points = [("0,5 tr · hors plage conseillée", .05)] + points + [("7,0 tr · hors plage conseillée", 2.63)]
    elif model in TA_REFS:
        points = [("À la consigne", .30), ("Pleine ouverture · Kvs", 1.10)]
    else:
        db = THERM_DATA[model]
        points = [(name, kv) for kv,name in db["points"].items()] + db["other"]
    return [{"Réglage ou régime": label, "Kv (m³/h)": kv,
             "Δp (kPa)": kv_loss(rate, kv) if kv else None} for label, kv in points]


def valve_export(rate):
    stream = io.StringIO()
    out = csv.writer(stream, delimiter=";")
    out.writerow(["Modèle", "Article", "Réglage ou régime", "Kv (m³/h)", "Débit (l/h)", "Δp (kPa)", "Fiche PDF"])
    for model in CATALOG:
        for row in catalogue_rows(model, rate):
            name, kv, dp = row.values()
            out.writerow([model, article_no(model), name, fmt(kv,3) if kv else "",
                          fmt(rate,4), fmt(dp,8) if dp is not None else "", SOURCES[model]])
    return stream.getvalue().encode("utf-8-sig")


def one_loop(p):
    parents = {n["parent"] for n in p["nodes"]}
    return sum(n["id"] not in parents for n in p["nodes"]) == 1


def single_return(p):
    return p["single_return"] and one_loop(p)


def blank_project():
    p = project()
    p.update(single_return=True)
    p["nodes"][0]["name"] = "Boucle 1"
    return p


def valve(model=MISSING):
    v = dict(
        kind=MISSING, name="", source="", kv=0.0, turns="", passage=0.0, setting=55.0, preset="", proof="",
        **measurement_fields(),
    )
    if model in STATIC_DATA:
        article, source, start, values, kvs = STATIC_DATA[model]
        data = "\n".join(f"{start+j*.5:g};{val:g}" for j, val in enumerate(values))
        v.update(
            kind=STAT,
            preset=model,
            name=f"{model} • {article}",
            source=source,
            kv=kvs,
            turns=data,
            passage=1.0 if model == OV else 0.0,
        )
    elif model in THERM_DATA:
        db = THERM_DATA[model]
        v.update(kind=THERM, preset=model, name=model+" • "+db["article"],
                 source=db["source"], kv=db["default"], setting=57.)
    elif model in TA_REFS:
        article = TA_REFS[model]
        v.update(
            kind=TA, preset=model, name=f"{model} • {article}", source="IMI TA-Therm ZERO p. 2 et 6", kv=0.30
        )
    elif model in (STAT, THERM, TA):
        v.update(kind=model)
    else:
        require(model == MISSING, "Modèle inconnu.")
    return v


def check_valve(v, common=False):
    require(
        v["kind"] in ((STAT, MISSING) if common else (MISSING, STAT, THERM, TA)),
        "Type de vanne incompatible.",
    )
    require(v["measure_mode"] in MEAS_MODES, "Méthode de contrôle de la vanne inconnue.")
    require(
        v["measure_dp"] is None or v["measure_dp"] > 0,
        "La Δp minimale personnalisée doit être strictement positive.",
    )
    if v["preset"]:
        require(v["preset"] in STATIC_DATA or v["preset"] in THERMS, "Référence de vanne inconnue.")
        fixed = valve(v["preset"])
        for key in ("kind", "name", "source", "kv", "turns", "passage"):
            if v["preset"] in CHARTS and key in ("kv", "turns", "passage"):
                continue
            if key == "kv" and v["preset"] in THERM_DATA:
                require(v[key] in THERM_DATA[v["preset"]]["points"], "Régime hors fiche constructeur.")
                continue
            if key == "passage" and v["preset"] in STADS:
                continue
            require(v[key] == fixed[key], "Données constructeur modifiées. Utiliser une vanne personnalisée.")


def valve_label(v):
    return v["name"] if v["preset"] else (TA if v["kind"] == TA else v["name"] or v["kind"])


def valve_source(v):
    src = "IMI TA-Therm ZERO p. 2" if v["kind"] == TA else v["source"].strip()
    if v["preset"] in THERM_DATA:
        src += " • " + THERM_DATA[v["preset"]]["points"][v["kv"]]
    if (v["preset"] in STADS or v["preset"] in CHARTS) and v["proof"].strip():
        src += " • 1 mm : " + v["proof"].strip()
    return src or "—"


def useful_kv(v):
    if v["kind"] == TA:
        return 0.30
    if v["preset"] == OV:
        return STATIC_DATA[OV][3][-1]
    return v["kv"]


def extra_settings():
    return dict(
        prod_mode=MANUAL,
        tank_dp=0.0,
        plate_dp=None,
        plate_q=None,
        prod_note="",
        plate_note="",
        manual_note="",
        general_mode=KNOWN,
        general_dp=None,
        design_dp=None,
        general_valve=valve(),
    )


def copy_valves(p, source):
    parents = {n["parent"] for n in p["nodes"]}
    leaves = [n for n in p["nodes"] if n["id"] not in parents]
    ref = next((x["valve"] for x in leaves if x["id"] == source), None)
    require(ref and ref["kind"] != MISSING, "Choisir une vanne sur une boucle terminale.")
    for n in leaves:
        if n["id"] != source:
            previous = n["valve"]
            n["valve"] = deepcopy(ref)
            for key in measurement_fields():
                n["valve"][key] = previous[key]
    return len(leaves)


def prod_key(p):
    return {TANK: "prod_note", PLATE: "plate_note", MANUAL: "manual_note"}[p["prod_mode"]]


def common_losses(p, total, limits, warnings):
    """Le débit total est exprimé en l/h. Les pertes sont en kPa."""
    mode = p["prod_mode"]
    k = {MANUAL: "generator", TANK: "tank_dp", PLATE: "plate_dp"}[mode]
    dp = p[k]
    require(dp is None or dp >= 0, Finding("La perte de production doit être positive ou nulle.", k))
    note = mode
    if dp is None:
        limits.append(Finding("Perte de production inconnue. HMT complète indisponible.", k))
    if mode == PLATE:
        q = p["plate_q"]
        require(
            q is None or q > 0, Finding("Le débit constructeur doit être strictement positif.", "plate_q")
        )
        require(
            dp is None or dp > 0,
            Finding("La perte de l’échangeur doit être strictement positive.", "plate_dp"),
        )
        note += f" • {fmt(dp,3)} kPa à {fmt(q,2)} l/h"
        if q is None:
            limits.append(Finding("Débit de référence de l’échangeur manquant. HMT incomplète.", "plate_q"))
            dp = None
        elif dp is not None:
            require(total / q < 1e100, Finding("Débit de référence trop faible.", "plate_q"))
            dp *= (total / q) ** 2
            require(
                math.isfinite(dp) and dp > 0,
                Finding("Vérifier le point de référence de l’échangeur.", "plate_q"),
            )
            if not math.isclose(q, total, rel_tol=1e-6):
                warnings.append(
                    Finding(
                        "Échangeur • perte estimée selon le carré du débit. Vérifier la courbe constructeur et le débit réellement traversant.",
                        "plate_q",
                    )
                )
    if mode == TANK and dp == 0:
        note += " • perte sanitaire supposée négligeable"
        if not p["prod_note"].strip():
            warnings.append(
                Finding(
                    "Ballon • confirmer la perte sanitaire négligeable au débit retenu.",
                    "prod_note",
                    tip="Documenter le raccordement ou indiquer la perte constructeur côté sanitaire.",
                )
            )
    if single_return(p):
        return dp, note, 0., None
    method = p["general_mode"]
    key = {KNOWN: "general_kv", DIRECT: "general_dp", DESIGN: "design_dp"}[method]
    value = p[key]
    kv = loss = None
    if value is None:
        limits.append(
            Finding(
                "Réglage du retour général à compléter. HMT complète indisponible.",
                key,
                tip="La vanne générale est traversée par le débit total. Choisir le mode de saisie correspondant aux données disponibles.",
            )
        )
    elif method == KNOWN:
        require(value >= 0.001, Finding("Kv général invalide.", key))
        kv = value
        loss = kv_loss(total, kv)
    else:
        require(
            value > 0 or (method == DIRECT and value == 0),
            Finding("La perte de projet doit être positive. Vérifier la valeur en kPa.", key),
        )
        loss = value
        if loss:
            kv = total / 1000 * math.sqrt(100 / loss)
            require(math.isfinite(kv) and kv > 0, Finding("Valeur en kPa hors plage de calcul.", key))
    return dp, note, loss, kv


def static_setting(v, kv, name, node, issues, limits):
    """Tours documentés, estimation et statut. Aucune extrapolation."""
    scope = node + "van" if node else "common"

    def finding(text, field):
        return Finding(name + " — " + text, field, node, scope)

    def invalid(text, field):
        issues.append(finding(text, field))
        return None, None, "Hors plage"

    field = "kind" if v["preset"] and v["preset"] not in CHARTS else "turns"
    require(v["passage"] >= 0, finding("Ouverture minimale négative.", "passage"))
    if kv is None:
        return None, None, "Donnée manquante"
    if kv > useful_kv(v) + EPS:
        return invalid("Kv requis supérieur à la plage utile. Revoir la vanne ou la perte de projet.", "kind")
    if not v["turns"].strip():
        limits.append(
            finding(
                "tours indisponibles. Fournir la courbe, la source et le seuil de passage de 1 mm.",
                valve_field(v),
            )
        )
        return None, None, "Courbe à fournir"
    try:
        pts = curve(v["turns"])
    except InputError as exc:
        raise InputError(finding(str(exc), field)) from exc
    if v["preset"] in CHARTS:
        lo, hi = CHARTS[v["preset"]]
        require(lo <= pts[0][0] and pts[-1][0] <= hi,
                finding("Courbe hors plage de l’abaque Oventrop.", "turns"))
    require(pts[-1][1] <= v["kv"] + EPS, finding("Courbe supérieure au Kvs.", field))
    pos = interp(kv, [(y, x) for x, y in pts])
    target = None
    if (
        v["passage"] <= 0
        or not v["source"].strip()
        or not v["name"].strip()
        or ((v["preset"] in STADS or v["preset"] in CHARTS) and not v["proof"].strip())
    ):
        target = valve_field(v)
        if (v["preset"] in STADS or v["preset"] in CHARTS):
            target = "passage" if v["passage"] <= 0 else "proof"
        limits.append(
            finding(
                "tours indisponibles pour le chantier. Documenter le seuil de 1 mm, le modèle et la source.",
                target,
            )
        )
    if pos is None:
        return invalid("Kv hors plage documentée. Vérifier le modèle et la courbe.", field)
    if v["passage"] > 0 and pos + EPS < v["passage"]:
        return invalid(
            "Réglage inférieur au passage minimal de 1 mm.", "kind" if v["preset"] == OV else "passage"
        )
    if target:
        return (
            None,
            pos,
            "Seuil 1 mm à vérifier" if target in ("passage", "proof") else "Référence à compléter",
        )
    if v["preset"] in STADS and not any(abs(kv-y) <= EPS for x,y in pts):
        limits.append(finding("Position intermédiaire IMI à vérifier sur HyTools, HySelect ou TA-SCOPE.", "kind"))
        return None, pos, "Interpolation à confirmer"
    if v["measure_mode"] == MEAS_UNSET:
        limits.append(finding(
            "méthode de contrôle non précisée. La Δp requise pour le contrôle n’a pas été vérifiée.",
            "measure_mode",
        ))
        return pos, None, "Préréglage théorique"
    return pos, None, "Préréglage calculé"


def setting_record(label, v, q, dp, kv, turns, estimate, status):
    istherm = v["kind"] in (TA, THERM)
    if istherm:
        setting = fmt(v["setting"], 1) + " °C"
        if v["preset"] in THERM_DATA:
            setting += " • " + THERM_DATA[v["preset"]]["points"][v["kv"]].split(" · ")[0]
    elif turns is not None:
        setting = fmt(turns, 1 if v["preset"] == OV else 3) + " tr"
    else:
        setting = "—"
    floor = measurement_floor(v)
    return dict(
        measure_mode=MEAS_LABELS[v["measure_mode"]] if v["kind"] == STAT else "—",
        measure_floor=floor,
        label=label,
        model=valve_label(v),
        q=q,
        dp=dp,
        kv=kv,
        setting=setting,
        status=status,
        estimate=estimate,
    )


def accessory():
    return dict(id=uid(), name="Accessoire", side="Retour", kv=1.0, count=1, source="", **loss_options())


def terminal():
    return dict(id=uid(), name="Antenne", length=1.0, diameter=12.0, temp=50.0, toilet=True)


def terminal_volume(t):
    return math.pi * t["diameter"] ** 2 * t["length"] / 4000


def scope_text(p):
    if p["loop_only"]:
        return "Bouclage seul · antennes et températures aux puisages hors périmètre"
    count = sum(len(n["ends"]) for n in p["nodes"])
    return f"{count} antenne(s) · " + (
        "recensement confirmé par le rédacteur" if count and p["terminals_ok"] else "recensement à confirmer"
    )


def segment(name, parent="", L=15.0, mat=CU):
    return dict(
        id=uid(),
        name=name,
        parent=parent,
        a=pipe(L, mat),
        r=pipe(L, mat),
        vmax=1.5,
        riser=False,
        q=0.0,
        draw=0.0,
        min_a=0.0,
        fixtures={name: 0 for name in APPS},
        valve=valve(),
        equipment=[],
        ends=[],
    )


def project():
    return dict(
        schema=8,
        single_return=False,
        **extra_settings(),
        title="Nouvelle étude",
        number="",
        address="",
        owner="",
        designer="RIHET",
        author="",
        index="A",
        day=date.today().isoformat(),
        notes="",
        mode=CALC,
        usage=HOME,
        start=60.0,
        target=52.0,
        he=10.0,
        margin=10.0,
        generator=None,
        general_kv=None,
        common_dp=0.0,
        loop_only=False,
        terminals_ok=False,
        nodes=[segment("Départ général")],
    )


def demonstration():
    p = project()
    p.update(
        title="Démonstration · trois colonnes",
        number="ESSAI",
        generator=3.0,
        general_kv=4.0,
        notes="Exemple fictif. Pertes de production et Kv indicatifs. Vérifier les données du chantier.",
    )
    root = p["nodes"][0]
    root.update(a=pipe(18), r=pipe(18), vmax=2.0)
    for j, (L, m) in enumerate([(25, CU), (40, MC), (55, CU)], 1):
        n = segment(f"Colonne {j}", root["id"], L, m)
        n["fixtures"].update({"Douche": j + 2, "Lavabo": j + 2, "Évier": j + 2})
        if j == 2:
            n["fixtures"].update({"Évier": 0, "Baignoire ≤ 150 l": 2})
        n["valve"].update(kind=STAT, name="Exemple statique", kv=1.5)
        p["nodes"].append(n)
    root["fixtures"] = {k: sum(n["fixtures"][k] for n in p["nodes"][1:]) for k in APPS}
    return p


def example_with_settings():
    p = demonstration()
    p.update(
        general_mode=DESIGN,
        design_dp=5.0,
        general_valve=valve(OV),
        general_kv=None,
        prod_mode=TANK,
        prod_note="Ballon à retour direct, hypothèse de démonstration.",
        generator=None,
        notes="Exemple fictif • perte de 5 kPa retenue sur le retour commun pour illustrer le calcul du Kv. Revoir les hypothèses pour chaque opération.",
    )
    for n in p["nodes"][1:]:
        n["valve"] = valve(OV)
        n["valve"]["measure_mode"] = MEAS_TAPS
    p["general_valve"]["measure_mode"] = MEAS_TAPS
    return p


def vitre():
    """Trame partielle. Aucune longueur inventée. Aucun calcul EXE sans complément."""
    p = project()
    p.update(
        title="Hôtel Petit Billot · Vitré",
        number="25CH1199",
        usage=OTHER,
        mode=CHECK,
        nodes=[],
        notes="SYN-00 A. Hypothèse de jonctions à confirmer. Scinder TR12 au té TR13. TR4 et TR6 à décrire en antennes. "
        "Vérifier simultanéité, sens, mitigeur, production, calorifuge, températures et organes.",
    )
    ids = {0: ""}
    for i, parent, da, dr, draw, q in [
        (1, 0, 40, 26, 1.34, 800),
        (2, 1, 40, 26, 1.13, 500),
        (3, 1, 26, 14, 0.75, 250),
        (5, 2, 30, 20, 1.08, 500),
        (7, 5, 30, 20, 1.0, 500),
        (8, 7, 26, 14, 0.72, 500),
        (9, 8, 26, 14, 0.60, 500),
        (10, 9, 20, 14, 0.46, 500),
        (11, 7, 26, 14, 0.72, 500),
        (12, 11, 26, 14, 0.60, 500),
        (13, 12, 20, 14, 0.46, 250),
    ]:
        n = segment("TR" + str(i), ids[parent], 0)
        ids[i] = n["id"]
        n.update(draw=draw, q=float(q))
        n["a"]["size"] = f"{da}/{da+2}"
        n["r"]["size"] = f"{dr}/{dr+2}"
        p["nodes"].append(n)
    # TR12 : l'extrémité au-delà du piquage TR13 est à documenter.
    n = segment("TR12 aval à relever", ids[12], 0)
    p["nodes"].append(n)
    return p


def encode(p):
    return json.dumps(p, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False).encode("utf-8")


def fingerprint(p):
    return hashlib.sha256(encode(p)).hexdigest()[:12]


def validate_schema(data):
    """Schéma fermé pour l'import JSON. Les études incomplètes peuvent être sauvegardées."""
    examples = {"nodes": segment(""), "ends": terminal(), "equipment": accessory()}
    ids = set()

    def check(v, model, key):
        msg = f"Structure ou valeur invalide pour « {key} »."
        if key == "tank_dp" and v is None:
            return  # donnée manquante, HMT non calculable
        if isinstance(model, dict):
            require(isinstance(v, dict) and set(v) == set(model), msg)
            for k, example in model.items():
                check(v[k], example, k)
        elif isinstance(model, list):
            require(isinstance(v, list) and len(v) <= 300, msg)
            for row in v:
                check(row, examples[key], key)
        elif isinstance(model, str):
            require(isinstance(v, str) and len(v) <= 3000, msg)
            if key not in ("notes", "turns"):
                require(len(v) <= 300, msg)
            require(all(ord(ch) >= 32 or ch in ("\t", "\r", "\n") for ch in v), msg)
            if key == "id":
                require(
                    re.fullmatch(r"[a-zA-Z0-9_-]{1,50}", v) and v not in ids,
                    "Identifiant en double ou invalide.",
                )
                ids.add(v)
        elif type(model) is bool:
            require(type(v) is bool, msg)
        elif type(model) is int:
            require(type(v) is int and 0 <= v <= 100000, msg)
        elif model is not None or v is not None:
            require(type(v) in (float, int) and abs(v) <= 1e7 and math.isfinite(v), msg)

    check(data, project(), "étude")
    require(
        data["schema"] == 8 and data["mode"] in (CALC, CHECK) and data["usage"] in (HOME, OTHER),
        "Version ou mode inconnu.",
    )
    require(data["nodes"], "Étude vide.")
    require(
        data["prod_mode"] in (TANK, PLATE, MANUAL) and data["general_mode"] in (KNOWN, DIRECT, DESIGN),
        "Mode de production ou de réglage inconnu.",
    )
    check_valve(data["general_valve"], True)
    for n in data["nodes"]:
        for s in ("a", "r"):
            b = n[s]
            require(
                b["thermal"] in ISO_OPTIONS
                and b["mat"] in TUBES
                and b["size"] in [AUTO, UNSET, FREE, *labels(b["mat"])],
                "Tube incompatible avec le matériau.",
            )
        check_valve(n["valve"])
        for a in n["equipment"]:
            require(a["side"] in SIDES and a["loss_mode"] in LOSS_MODES, "Position d’accessoire inconnue.")
    return data


def decode(blob):
    require(len(blob) < 4_000_000, "Fichier trop volumineux (4 Mo maximum).")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Clé JSON dupliquée.")
        return dict(pairs)

    return migrate(json.loads(blob.decode("utf-8-sig"), object_pairs_hook=unique))


def migrate(data):
    """Import 2.0 et 2.1. Conserver intégralement les hypothèses thermiques et les Kv."""
    if isinstance(data, dict) and data.get("schema") == 2:
        data = deepcopy(data)

        def extend(obj, options):
            require(isinstance(obj, dict) and not set(obj).intersection(options), "Ancien format incohérent.")
            obj.update(options)

        try:
            for n in data["nodes"]:
                for s in ("a", "r"):
                    extend(n[s], pipe_options())
                for e in n["equipment"]:
                    extend(e, loss_options())
            data["schema"] = 3
        except (KeyError, TypeError) as err:
            raise InputError("Sauvegarde V2 incomplète.") from err
    if isinstance(data, dict) and data.get("schema") == 3:
        # Les accessoires déjà posés sont des copies locales indépendantes.
        data = deepcopy(data)
        for key in ("pump", "pump_curve", "catalog"):
            data.pop(key, None)
        data.update(schema=4, loop_only=False)
    if isinstance(data, dict) and data.get("schema") == 4:
        data = deepcopy(data)
        require(not set(data).intersection(extra_settings()), "Données de production V4 incohérentes.")
        common = extra_settings()
        for key in measurement_fields():
            common["general_valve"].pop(key)
        data.update(schema=5, **common)
        try:
            for n in data["nodes"]:
                require(
                    isinstance(n["valve"], dict) and not {"preset", "proof"}.intersection(n["valve"]),
                    "Vanne V4 invalide.",
                )
                n["valve"].update(preset="", proof="")
        except (KeyError, TypeError) as err:
            raise InputError("Sauvegarde V4 incomplète.") from err
    if isinstance(data, dict) and data.get("schema") == 5:
        data = deepcopy(data)
        try:
            for v in [data["general_valve"], *(n["valve"] for n in data["nodes"])]:
                require(isinstance(v, dict) and not set(v).intersection(measurement_fields()), "Vanne V5 invalide.")
                v.update(measurement_fields())
            data["schema"] = 6
        except (KeyError, TypeError) as err:
            raise InputError("Sauvegarde V5 incomplète.") from err
    if isinstance(data, dict) and data.get("schema") == 6:
        require("single_return" not in data, "Sauvegarde V6 incohérente.")
        # Une ancienne étude peut réellement comporter deux organes en série.
        data = dict(data, schema=7, single_return=False)
    if isinstance(data, dict) and data.get("schema") == 7:
        data = deepcopy(data)
        data.pop("j_col", None)
        data.pop("vmax_col", None)
        require(isinstance(data.get("nodes"),list), "Liste des tronçons manquante.")
        for n in data["nodes"]:
            require(isinstance(n,dict) and "riser" not in n, "Tronçon V7 invalide.")
            n["riser"] = False
        data["schema"] = 8
    return validate_schema(data)


def hierarchy(nodes):
    N = {n["id"]: n for n in nodes}
    require(len(N) == len(nodes) > 0, "Repères internes en double ou réseau vide.")
    names = [n["name"].strip().casefold() for n in nodes]
    seen = set()
    for node, normalized in zip(nodes, names):
        require(
            normalized and normalized not in seen,
            Finding("Utiliser un nom unique et non vide par tronçon.", "name", node["id"]),
        )
        seen.add(normalized)
    children = {i: [] for i in N}
    roots = []
    for i, n in N.items():
        parent = n["parent"]
        if not parent:
            roots.append(i)
        else:
            require(parent in N, Finding(f"{n['name']} : parent inconnu.", "parent", i))
            children[parent].append(i)
    order = roots[:]
    for i in order:
        order.extend(children[i])
    if len(order) != len(N):
        raise InputError(
            Finding(
                "Cycle détecté. Seuls les arbres à retour direct sont pris en charge.",
                "parent",
                next(i for i in N if i not in order),
            )
        )
    paths = {}
    leaves = {}
    for i in order:
        paths[i] = paths.get(N[i]["parent"], []) + [i]
    for i in reversed(order):
        leaves[i] = [j for c in children[i] for j in leaves[c]] or [i]
    return N, children, order, paths, leaves


def effective_network(p):
    """Distinguer le collecteur commun d’une simple suite de tubes d’une boucle.

    Le calcul ne modifie pas les cotes relevées. Elles restent disponibles en
    vérification, même après un passage temporaire en dimensionnement.
    """
    nodes, children, order, paths, leaves = hierarchy(p["nodes"])
    for i in order:
        if len(leaves[i]) < 2:
            continue
        n = nodes[i]
        # NF DTU 60.11 P1-1 §3.1, méthode générale, selon le lieu de passage.
        effective = dict(n, vmax=1.5 if n["riser"] else 2.0)
        if p["mode"] == CALC:
            effective.update(a=dict(n["a"],size=AUTO), r=dict(n["r"],size=AUTO), q=0.)
        nodes[i] = effective
    return nodes, children, order, paths, leaves


def return_too_fast(v):
    # Refuser une égalité à 1 m/s même après un arrondi machine de la section.
    return v >= COLLECTOR_RETURN_LIMIT or math.isclose(v, COLLECTOR_RETURN_LIMIT, rel_tol=1e-14)


def speed(q, d):
    """l/h et mm vers m/s."""
    return 4 * q / (3.6 * math.pi * d * d)


def flow(v, d):
    return v * 3.6 * math.pi * d * d / 4


def u_linear(b, diam, he):
    di, de = diam
    if b["thermal"] in ISO_CLASSES:
        require(0 < de <= 400, "Classes applicables jusqu’à 400 mm de diamètre extérieur nu.")
        slope, intercept = ISO_CLASSES[b["thermal"]]
        return slope * (de / 1000) + intercept
    if b["thermal"] == ISO_UL:
        require(0 < b["ul_input"] <= 100, "Renseigner Ul en W/(m.K).")
        return b["ul_input"]
    ext = de + 2 * b["insulation"]
    return (
        2
        * math.pi
        / (math.log(de / di) / b["tube_k"] + math.log(ext / de) / b["conductivity"] + 2000 / (he * ext))
    )


def water_out(t, ta, ul, length, q):
    # Intégration de la perte linéique U(T-Ta) à débit, Ul et ambiance constants.
    return ta + (t - ta) * math.exp(-ul * length / (C * q))


def nu_water(t):
    # Viscosité dynamique approchée de l'eau / masse volumique conventionnelle.
    return 2.414e-5 * 10 ** (247.8 / (t + 133.15)) / 1000


def friction(q, d, L, eps, nu):
    """Darcy-Weisbach. Sorties en kPa et nombre de Reynolds."""
    v = speed(q, d)
    re = v * d / (1000 * nu)
    require(q > 0 and d > 0 and L >= 0 and 0 <= eps < d / 5 and nu > 0, "Domaine de frottement invalide.")
    if re < 2300:
        f = 64 / re
    else:
        z = 7.0
        for _ in range(40):
            nxt = -2 * math.log10(eps / (3.7 * d) + 2.51 * z / re)
            if abs(nxt - z) < 1e-10:
                break
            z = nxt
        else:
            raise InputError("Échec de la résolution de Colebrook.")
        f = 1 / nxt**2
    return f * 1000 * L / d * v * v / 2, re


def kv_loss(q, kv):
    return 100 * (q / 1000 / kv) ** 2


def curve(raw):
    """Une paire par ligne, séparateur point-virgule. Virgule décimale acceptée."""
    pts = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            x, y = map(float, line.replace(",", ".").split(";"))
        except ValueError:
            raise InputError("Courbe illisible. Saisir une paire x;y par ligne.") from None
        require(0 <= x < 1e7 and 0 < y < 1e7, "Valeur de courbe hors domaine.")
        require(
            not pts or (x > pts[-1][0] and y > pts[-1][1]),
            "Courbe non croissante ou abscisse en double.",
        )
        pts.append((x, y))
    require(len(pts) >= 2, "Fournir au moins deux points de courbe.")
    return pts


def interp(x, pts):
    for (a, b), (c, d) in zip(pts, pts[1:]):
        if a - EPS <= x <= c + EPS:
            return b + (x - a) * (d - b) / (c - a)
    return None


def inlet_draw(p, N, ch, order):
    """Réseau aller au puisage. Un débit manuel concerne toute la section."""
    out = {}
    warnings = []
    for i in reversed(order):
        n = N[i]
        msg = n["name"] + " — "
        # Quantités totales desservies, déjà cumulées par le rédacteur.
        apps = n["fixtures"]
        count = sum(apps.values())
        gross = sum(v * APPS[k][0] for k, v in apps.items())
        weight = None if apps["Bac à laver"] else sum(v * (APPS[k][1] or 0) for k, v in apps.items())
        q = n["draw"]
        manual = q > 0
        require(
            q >= 0 and n["min_a"] >= 0 and 0 < n["vmax"] <= 5,
            Finding(
                msg + "débit, diamètre minimal ou vitesse aller invalide.",
                "min_a" if n["min_a"] < 0 else ("vmax" if not 0 < n["vmax"] <= 5 else "draw"),
                i,
            ),
        )
        # En vérification seule des boucles, les sections sont imposées.
        # Le débit sanitaire de pointe ne sert pas au calcul en circulation.
        if not manual and p["mode"] == CHECK and p["loop_only"] and p["usage"] == OTHER:
            out[i] = dict(draw=0., count=count, weight=weight, manual=False)
            continue
        if not manual:
            require(
                p["usage"] == HOME,
                Finding(msg + "renseigner le débit de puisage de projet pour cet usage.", "draw", i),
            )
            require(
                not any(out[c]["manual"] for c in ch[i]),
                Finding(
                    msg + "confirmer le débit total de puisage en amont des valeurs imposées.", "draw", i
                ),
            )
            if count > 5:
                q = gross * 0.8 / math.sqrt(count - 1)
            else:
                coeff = f" Coefficients cumulés : {weight:g}." if weight is not None else ""
                require(
                    count and n["min_a"] > 0,
                    Finding(
                        msg
                        + f"{count} appareil(s)."
                        + coeff
                        + " Renseigner le Ø minimal issu de l’abaque P1-1 ou un débit de projet justifié.",
                        "min_a" if count else "draw",
                        i,
                        tip="Saisir le débit de projet ou compléter les appareils et, pour un petit groupe, le diamètre minimal justifié.",
                    ),
                )
                q = 0.0
                warnings.append(
                    Finding(
                        msg + "dimensionné par Ø d’abaque saisi. Vitesse de puisage non évaluée sans débit.",
                        "draw",
                        i,
                    )
                )
        if manual and count <= 5 and n["min_a"] <= 0:
            warnings.append(
                Finding(msg + "débit imposé. Vérifier le Ø minimal de l’aller auprès du BE.", "min_a", i)
            )
        if q and any(out[c]["draw"] > q + EPS for c in ch[i]):
            warnings.append(
                Finding(
                    msg + "débit de puisage inférieur à celui d’un tronçon aval. Vérifier la simultanéité.",
                    "draw",
                    i,
                )
            )
        out[i] = dict(draw=q, count=count, weight=weight, manual=manual)
    return out, warnings


def compute(p):
    """Retourne des diagnostics, sans mutation du projet. Les écarts ne sont jamais corrigés en silence."""
    validate_schema(p)
    N, ch, order, paths, leaves = effective_network(p)
    leaves_ids = [i for i in order if not ch[i]]
    fixed = {i for i in leaves_ids if N[i]["q"] > 0}
    verify = p["mode"] == CHECK
    start = p["start"]
    target = p["target"]
    require(
        50 < target < start <= 90,
        Finding(
            "Exiger 50 °C < objectif de point froid < départ ≤ 90 °C. Objectif de calcul avec marge (§ 5).",
            "start" if not 50 < start <= 90 else "target",
        ),
    )
    require(
        0 < p["he"] <= 200 and 0 <= p["margin"] <= 100,
        Finding("Échange extérieur ou majoration invalide.", "he" if not 0 < p["he"] <= 200 else "margin"),
    )
    require(p["common_dp"] >= 0, Finding("Pertes communes négatives.", "common_dp"))
    issues = []
    warnings = []
    limits = []
    if p["usage"] == OTHER:
        limits.append(
            Finding(
                "Hors habitation/bureaux. Critères techniques de comparaison à confirmer au marché.",
                "usage",
                tip="Vérifier l’usage et les hypothèses du marché. Cette réserve reste affichée hors habitation et bureaux.",
            )
        )
    if not p["nodes"] or len(p["nodes"]) > 300:
        raise InputError("Prévoir entre 1 et 300 tronçons.")
    if not p["title"].strip():
        limits.append(Finding("Nom d’affaire manquant.", "title"))
    if not p["loop_only"]:
        if not any(n["ends"] for n in p["nodes"]):
            limits.append(
                Finding(
                    "Aucune antenne renseignée. Vérification des puisages non effectuée.",
                    "add_end",
                    tip="Sélectionne le tronçon où le tube final est piqué, puis ajoute une antenne. Pour étudier uniquement la circulation, coche Bouclage seul.",
                )
            )
        elif not p["terminals_ok"]:
            limits.append(
                Finding(
                    "Recensement des antennes et températures de puisage à confirmer.",
                    "terminals_ok",
                    tip="Vérifie la liste de toute l’installation et la température maximale prévue à chaque point avant de confirmer.",
                )
            )
    for i, n in N.items():
        name = n["name"] + " — "
        require(0 <= n["q"] <= 1e6, Finding(name + "débit de retour invalide.", "q", i))
        if n["q"]:
            require(n["q"] >= 0.01, Finding(name + "débit trop faible pour cette plage de calcul.", "q", i))
        if verify and not ch[i]:
            require(n["q"] > 0, Finding(name + "saisir le débit de retour en vérification.", "q", i))
        if ch[i] and n["valve"]["kind"] != MISSING:
            raise InputError(
                Finding(
                    name
                    + "ce tronçon est devenu intermédiaire. Déplacer ou retirer sa vanne de fin de boucle.",
                    "kind",
                    i,
                    i + "van",
                )
            )
        for side in ("a", "r"):
            b = n[side]
            require(
                0.001 <= b["L"] <= 10000,
                Finding(name + PIPE_LABEL[side] + " — saisir la longueur de ce tube, entre 0,001 et 10 000 m.", "L", i, i + side),
            )
            require(
                -50 <= b["ambient"] < target,
                Finding(name + "ambiance hors domaine de refroidissement.", "ambient", i, i + side),
            )
            tag = name + ("aller" if side == "a" else "retour") + " — "
            if b["thermal"] == ISO_PHYS:
                require(
                    0 <= b["insulation"] <= 500 and 0 < b["conductivity"] <= 2 and 0 < b["tube_k"] <= 1000,
                    Finding(
                        tag + "épaisseur ou conductivité invalide.",
                        (
                            "insulation"
                            if not 0 <= b["insulation"] <= 500
                            else ("conductivity" if not 0 < b["conductivity"] <= 2 else "tube_k")
                        ),
                        i,
                        i + side,
                    ),
                )
            elif b["thermal"] == ISO_UL:
                require(
                    0 < b["ul_input"] <= 100,
                    Finding(
                        tag + "renseigner un Ul positif en W/(m.K) pour le tube isolé.",
                        "ul_input",
                        i,
                        i + side,
                    ),
                )
                if b["size"] == AUTO:
                    warnings.append(
                        Finding(
                            tag + "Ul imposé. Vérifier la valeur pour le diamètre retenu.",
                            "ul_input",
                            i,
                            i + side,
                        )
                    )
            elif b["size"] == FREE:
                require(
                    b["de"] <= 400,
                    Finding(tag + "classe limitée à 400 mm de diamètre extérieur.", "de", i, i + side),
                )
            for key, fit in b["fittings"].items():
                require(
                    0 <= fit["coef"] <= 1e4 and (not fit["qty"] or fit["coef"] > 0),
                    Finding(
                        tag + FITTINGS[key][0] + " — renseigner un coefficient zêta positif adapté.",
                        "coef",
                        i,
                        i + side + key,
                    ),
                )
            if fitting_count(b) and not b["fit_source"].strip():
                limits.append(
                    Finding(
                        tag
                        + "coefficients des raccords à confirmer pour le matériau, le diamètre et le trajet de l’eau.",
                        "fit_source",
                        i,
                        i + side,
                    )
                )
            require(
                0 <= b["roughness"] <= 1 and 0 <= b["zeta"] <= 1e4,
                Finding(
                    name + "rugosité ou coefficient singulier invalide.",
                    "roughness" if not 0 <= b["roughness"] <= 1 else "zeta",
                    i,
                    i + side,
                ),
            )
            require(
                b["size"] != UNSET,
                Finding(
                    name + "choisir à nouveau le tube après changement de matériau.", "size", i, i + side
                ),
            )
            if verify:
                require(
                    b["size"] != AUTO,
                    Finding(name + "fixer les deux tubes en vérification.", "size", i, i + side),
                )
        for a in n["equipment"]:
            require(
                a["count"] >= 1 and a["name"].strip(),
                Finding(
                    name + "préciser le nom et la quantité de l’accessoire.",
                    "count" if a["count"] < 1 else "name",
                    i,
                    a["id"],
                ),
            )
            tag = name + a["name"] + " — "
            if a["loss_mode"] == KV_MODE:
                require(0.001 <= a["kv"] <= 100000, Finding(tag + "Kv invalide.", "kv", i, a["id"]))
            else:
                require(
                    0 < a["kpa"] <= 1e6,
                    Finding(tag + "saisir une perte unitaire positive en kPa.", "kpa", i, a["id"]),
                )
                if a["loss_mode"] == REF_MODE:
                    require(
                        0.01 <= a["q_ref"] <= 1e6,
                        Finding(tag + "renseigner le débit de référence en l/h.", "q_ref", i, a["id"]),
                    )
                else:
                    warnings.append(
                        Finding(
                            tag + "perte fixe. Revérifier au débit de bouclage retenu.", "kpa", i, a["id"]
                        )
                    )
            if not a["source"].strip():
                limits.append(Finding(tag + "source de la perte de charge à préciser.", "source", i, a["id"]))
    draw, w = inlet_draw(p, N, ch, order)
    if verify and p["loop_only"] and p["usage"] == OTHER:
        first_missing = next((i for i in order if not draw[i]["draw"]), None)
        if first_missing is not None:
            limits.append(Finding(
                "Calcul de circulation seule. Le puisage et les vitesses de pointe ne sont pas vérifiés sur les sections sans débit sanitaire de projet.",
                "draw", first_missing, tip="Le débit de bouclage ne remplace pas le débit de puisage. Pour contrôler le puisage, fournir les débits de projet par tronçon."
            ))
    warnings.extend(w)
    diam = {}
    candidates = {}
    index = {}
    for i in reversed(order):
        n = N[i]
        for s in ("a", "r"):
            b = n[s]
            options = labels(b["mat"])
            if b["size"] == AUTO:
                opts = [d for d in options.values() if d[0] >= MIN_D[b["mat"]]]
                if s == "a":
                    need = max([n["min_a"]] + [diam[c, "a"][0] for c in ch[i]])
                    opts = [
                        d
                        for d in opts
                        if d[0] >= need and speed(draw[i]["draw"] * 3600, d[0]) <= n["vmax"] + EPS
                    ]
                require(
                    opts,
                    Finding(
                        n["name"] + " — aller hors gamme, revoir le réseau ou la série de tubes.",
                        "size",
                        i,
                        i + s,
                    ),
                )
            else:
                if b["size"] == FREE:
                    require(
                        2 <= b["di"] < b["de"] <= 500,
                        Finding(
                            n["name"] + " — renseigner 2 ≤ Di < De ≤ 500 mm.",
                            "di" if b["di"] < 2 else "de",
                            i,
                            i + s,
                        ),
                    )
                    opts = [(b["di"], b["de"])]
                else:
                    opts = [options[b["size"]]]
            candidates[i, s] = opts
            index[i, s] = 0
            diam[i, s] = opts[0]

    def raise_size(i, s):
        k = (i, s)
        index[k] += 1
        require(
            index[k] < len(candidates[k]),
            Finding(
                N[i]["name"]
                + (" — aller" if s == "a" else " — retour")
                + " hors gamme. Revoir la conception.",
                "size",
                i,
                i + s,
            ),
        )
        diam[k] = candidates[k][index[k]]

    # Chaque feuille est une boucle. Les parties partagées n'introduisent aucun débit autonome.
    # Pour une suite de tronçons sans té, le débit reste celui de la même boucle.
    q = {i: N[i]["q"] for i in leaves_ids}
    for iteration in range(1, 151):
        u = {(i, s): u_linear(N[i][s], diam[i, s], p["he"]) for i in order for s in ("a", "r")}
        for j in leaves_ids:
            if j in fixed:
                continue
            own = [i for i in paths[j] if len(leaves[i]) == 1]
            # Estimation initiale au demi-écart, puis vérification des températures réelles.
            loss = sum(
                u[i, s] * N[i][s]["L"] * ((start + target) / 2 - N[i][s]["ambient"])
                for i in own
                for s in ("a", "r")
            )
            floor = max(flow(0.20, diam[i, "r"][0]) for i in own)
            q[j] = max(q[j], floor, 2 * loss / (C * (start - target)))
        Q = {i: math.fsum(q[j] for j in leaves[i]) for i in order}
        changed = False
        for i in reversed(order):
            n = N[i]
            if n["r"]["size"] == AUTO:
                v = speed(Q[i], diam[i, "r"][0])
                if (len(leaves[i]) == 1 and v > 0.50 + EPS) or (
                    len(leaves[i]) > 1 and return_too_fast(v)
                ):
                    raise_size(i, "r")
                    changed = True
            if n["a"]["size"] == AUTO:
                if speed(Q[i], diam[i, "a"][0]) > n["vmax"] + EPS or any(
                    diam[c, "a"][0] > diam[i, "a"][0] for c in ch[i]
                ):
                    raise_size(i, "a")
                    changed = True
        if changed:
            continue
        entry = {}
        end = {}
        mix = {}
        back = {}
        for i in order:
            b = N[i]["a"]
            entry[i] = end.get(N[i]["parent"], start)
            end[i] = water_out(entry[i], b["ambient"], u[i, "a"], b["L"], Q[i])
        for i in reversed(order):
            b = N[i]["r"]
            mix[i] = math.fsum(back[c] * Q[c] for c in ch[i]) / Q[i] if ch[i] else end[i]
            back[i] = water_out(mix[i], b["ambient"], u[i, "r"], b["L"], Q[i])
        # Une consigne non atteinte sur un retour commun agit sur son sous-arbre.
        factors = {}
        for i in order:
            if back[i] < target - 1e-6:
                ratio = (start - back[i]) / (start - target)
                for j in leaves[i]:
                    if j not in fixed:
                        factors[j] = max(factors.get(j, 1), min(5.0, max(1.002, ratio)))
        if not factors:
            break
        for j, f in factors.items():
            q[j] *= f
    else:
        raise InputError(
            Finding(
                "Températures ou diamètres non convergés après 150 passes. Revoir les débits imposés, les pertes et les gammes.",
                "target",
                tip="Contrôler le couple départ et température minimale, puis les débits imposés et les diamètres.",
            )
        )
    total = math.fsum(q.values())
    roots = [i for i in order if not N[i]["parent"]]
    final = math.fsum(Q[i] * back[i] for i in roots) / total
    cold = min(order, key=back.get)
    loss_total = 0.0
    result = []
    dp = {}
    endings = []
    for i in order:
        n = N[i]
        msg = n["name"] + " — "
        leaf = not ch[i]
        collective = len(leaves[i]) > 1
        if n["q"] and not leaf and abs(n["q"] - Q[i]) > 0.01:
            issues.append(
                Finding(msg + f"retour indiqué {n['q']:.2f} l/h, somme aval {Q[i]:.2f} l/h.", "q", i)
            )
        if ch[i]:
            require(abs(math.fsum(Q[c] for c in ch[i]) - Q[i]) < 0.01, msg + "bilan de débit non fermé.")
        if back[i] < target - 1e-6:
            issues.append(
                Finding(
                    msg + f"point froid à {back[i]:.3f} °C, objectif {target:g} °C non atteint.",
                    "q",
                    i,
                    tip="Contrôler les débits terminaux et le calorifuge. Le débit du collecteur correspond à la somme des retours.",
                )
            )
        if diam[i, "r"][0] > diam[i, "a"][0]:
            issues.append(
                Finding(
                    msg + "retour plus grand que l’aller. Revoir la conception (§ 5.4).", "size", i, i + "r"
                )
            )
        if diam[i, "a"][0] < n["min_a"]:
            issues.append(Finding(msg + "aller inférieur au diamètre minimal saisi.", "size", i, i + "a"))
        if any(diam[i, "a"][0] < diam[c, "a"][0] for c in ch[i]):
            warnings.append(
                Finding(msg + "diamètre aller inférieur à celui d’un tronçon aval.", "size", i, i + "a")
            )
        parts = {}
        for s, side, t0, t1 in [("a", "Aller", entry[i], end[i]), ("r", "Retour", mix[i], back[i])]:
            b = n[s]
            di, de = diam[i, s]
            prefix = msg + PIPE_LABEL[s] + " — "
            if di < MIN_D[b["mat"]] or (b["mat"] == PER and de < 16) or (b["mat"] == CU and de < 14):
                issues.append(
                    Finding(prefix + "diamètre inférieur au minimum pour le matériau.", "size", i, i + s)
                )
            if (b["thermal"] == ISO_PHYS and b["insulation"] <= 0) or u[i, s] > 0.0033 * de + 0.22 + EPS:
                issues.append(
                    Finding(
                        prefix + "isolation absente ou Ul supérieur au plafond du § 4.2.",
                        (
                            "ul_input"
                            if b["thermal"] == ISO_UL
                            else ("insulation" if b["thermal"] == ISO_PHYS else "thermal")
                        ),
                        i,
                        i + s,
                    )
                )
            v = speed(Q[i], di)
            vp = speed(draw[i]["draw"] * 3600, di) if s == "a" and draw[i]["draw"] else None
            if s == "a" and max(v, vp or 0) > n["vmax"] + EPS:
                issues.append(Finding(prefix + "vitesse supérieure au critère de projet.", "size", i, i + s))
            if s == "r":
                if not collective and v < 0.2 - EPS:
                    issues.append(Finding(prefix + "vitesse inférieure à 0,20 m/s.", "size", i, i + s))
                if not collective and v > 0.50 + EPS:
                    warnings.append(Finding(prefix + "dépassement du conseil de 0,50 m/s.", "size", i, i + s))
                if collective and return_too_fast(v):
                    issues.append(
                        Finding(
                            prefix + "la vitesse du collecteur BECS doit rester strictement inférieure à 1 m/s (§ 5.4.6).", "size", i, i + s
                        )
                    )
                if collective and v < 0.20:
                    warnings.append(
                        Finding(
                            prefix
                            + "faible vitesse dans le collecteur. Contrôler les conditions d’exploitation.",
                            "size",
                            i,
                            i + s,
                        )
                    )
            lin, reynold = friction(Q[i], di, b["L"], b["roughness"], nu_water((t0 + t1) / 2))
            if 2300 <= reynold < 4000:
                warnings.append(
                    Finding(
                        prefix + "régime de transition, incertitude sur le frottement.",
                        "size",
                        i,
                        i + s,
                        tip=f"Reynolds {reynold:.0f} en circulation. Vérifier le diamètre intérieur, le débit et la rugosité. Ce conseil signale une incertitude sur le frottement.",
                    )
                )
            margin = 0.0 if b["skip_margin"] else lin * p["margin"] / 100
            fit_loss = fitting_zeta(b) * v**2 / 2
            extra = margin + fit_loss + b["zeta"] * v**2 / 2
            devices = math.fsum(access_loss(a, Q[i]) for a in n["equipment"] if a["side"] == side)
            watts = C * Q[i] * (t0 - t1)
            loss_total += watts
            parts[s] = dict(
                di=di,
                de=de,
                v=v,
                vp=vp,
                ul=u[i, s],
                t0=t0,
                t1=t1,
                w=watts,
                lin=lin,
                extra=extra,
                margin=margin,
                fit_loss=fit_loss,
                other_loss=b["zeta"] * v**2 / 2,
                devices=devices,
                dp=lin + extra + devices,
                re=reynold,
            )
        dp[i] = parts["a"]["dp"] + parts["r"]["dp"]
        result.append(
            dict(
                id=i,
                name=n["name"],
                parent=N[n["parent"]]["name"] if n["parent"] else "Production",
                role="Collecteur" if collective else ("Boucle" if leaf else "En série"),
                q=Q[i],
                **draw[i],
                **parts,
            )
        )
        for t in ([] if p["loop_only"] else n["ends"]):
            require(
                t["name"].strip(), Finding(msg + "préciser le repère du point desservi.", "name", i, t["id"])
            )
            require(
                t["length"] > 0 and t["diameter"] > 0 and 0 < t["temp"] <= start,
                Finding(
                    msg
                    + t["name"]
                    + " — vérifier la longueur, le diamètre intérieur et la température (positive et au plus égale au départ).",
                    "length" if t["length"] <= 0 else ("diameter" if t["diameter"] <= 0 else "temp"),
                    i,
                    t["id"],
                ),
            )
            vol = terminal_volume(t)
            upstream = sum(math.pi * diam[k, "a"][0] ** 2 * N[k]["a"]["L"] / 4000 for k in paths[i])
            tag = msg + t["name"] + " — "
            if t["length"] > 8:
                issues.append(Finding(tag + "antenne supérieure à 8 m (§ 4.3).", "length", i, t["id"]))
            if vol > 3 + EPS:
                issues.append(
                    Finding(
                        tag + "tube final supérieur à 3 l (critère de projet, art. 36 selon champ).",
                        "diameter",
                        i,
                        t["id"],
                        "Contrôler le diamètre intérieur et la longueur de cette antenne.",
                    )
                )
            if t["temp"] > (50 if t["toilet"] else 60):
                issues.append(
                    Finding(tag + "température de puisage supérieure au seuil retenu.", "temp", i, t["id"])
                )
            endings.append(dict(node=n["name"], **t, volume=vol, full=vol + upstream))
    residual = abs(loss_total - C * total * (start - final))
    require(residual <= max(1e-6, 0.001 * loss_total), "Échec du bilan énergétique.")
    if p["margin"]:
        for node in N.values():
            for side_key, side_name in zip(("a", "r"), SIDES):
                tube = node[side_key]
                if not tube["skip_margin"] and (
                    tube["zeta"]
                    or fitting_count(tube)
                    or any(e["side"] == side_name for e in node["equipment"])
                ):
                    warnings.append(
                        Finding(
                            node["name"]
                            + " — "
                            + side_name
                            + " — Singularités détaillées et majoration cumulées. Vérifier l’absence de double compte.",
                            "skip_margin",
                            node["id"],
                            node["id"] + side_key,
                            "Vérifier les pertes déjà détaillées. Exclure la majoration de ce tube uniquement si elle couvre les mêmes singularités. Le taux global est réglé dans les critères du bureau d’études.",
                        )
                    )
    # Chaque perte commune figure une seule fois dans chaque chemin traversé.
    circuits = []
    has_valves = True
    for j in leaves_ids:
        n = N[j]
        v = n["valve"]
        kind = v["kind"]
        msg = n["name"] + " — "
        network = math.fsum(dp[i] for i in paths[j])
        kval = useful_kv(v)
        if kind == MISSING:
            limits.append(
                Finding(
                    msg + "organe de boucle non défini. Seule la perte réseau est disponible.",
                    "kind",
                    j,
                    j + "van",
                )
            )
            has_valves = False
            kval = None
        else:
            if v["preset"] in CHARTS:
                require(0.001 <= kval <= 100000, Finding(
                    msg + "fournir le Kvs vérifié de l’Aquastrom C pour calculer la HMT.", "kv",j,j+"van"))
            require(
                0.001 <= kval <= 100000,
                Finding(msg + "renseigner un Kv strictement positif.", "kv", j, j + "van"),
            )
            if kind != TA and not (v["source"].strip() and v["name"].strip()):
                limits.append(
                    Finding(
                        msg + "référence ou source de vanne manquante.",
                        "name" if not v["name"].strip() else "source",
                        j,
                        j + "van",
                        "Indiquer la référence exacte et la source de la caractéristique de la vanne.",
                    )
                )
            if kind in (THERM, TA):
                require(
                    0 < v["setting"] < start,
                    Finding(msg + "consigne de vanne incompatible avec le départ.", "setting", j, j + "van"),
                )
                if v["preset"] in THERM_DATA:
                    low = THERM_DATA[v["preset"]]["tmin"]
                    require(low <= v["setting"] <= 65, Finding(
                        msg + f"Consigne hors plage Oventrop ({low:g} à 65 °C).", "setting", j, j+"van"))
                if kind == TA:
                    require(
                        35 <= v["setting"] <= 80,
                        Finding(msg + "consigne hors plage IMI.", "setting", j, j + "van"),
                    )
                limits.append(
                    Finding(
                        msg
                        + "thermostatique au point déclaré uniquement. Vérifier la modulation et le passage sur la notice.",
                        "setting",
                        j,
                        j + "van",
                        "Vérifier la modulation sur la notice du fabricant pour la consigne saisie.",
                    )
                )
                if abs(back[j] - v["setting"]) > 0.5:
                    warnings.append(
                        Finding(
                            msg
                            + "retour à la vanne éloigné de sa consigne de plus de 0,5 K. Kv effectif à vérifier.",
                            "setting" if kind == TA else "kv",
                            j,
                            j + "van",
                        )
                    )
        hydraulic_min = kv_loss(q[j], kval) if kval else 0.0
        floor = measurement_floor(v)
        minimum = max(hydraulic_min, floor or 0.0)
        circuits.append(
            dict(
                id=j,
                name=n["name"],
                q=q[j],
                network=network,
                minimum=minimum,
                hydraulic_min=hydraulic_min,
                measure_floor=floor,
                need=network + minimum,
                kind=kind,
                kv=None,
                turns=None,
                available=None,
                temp=back[j],
            )
        )
    critical = max(circuits, key=lambda b: b["need"])
    base = critical["need"]
    production, prod_desc, general, gkv = common_losses(p, total, limits, warnings)
    single = single_return(p)
    gv = valve() if single else p["general_valve"]
    gt = ge = None
    gs = "Kv calculé" if p["general_mode"] == DESIGN else "Donnée de projet"
    g_floor = measurement_floor(gv)
    common_below = False
    if g_floor is not None and general is not None:
        required = max(g_floor, kv_loss(total, useful_kv(gv)) if useful_kv(gv) > 0 else 0.0)
        if p["general_mode"] == DESIGN and general + EPS < required:
            warnings.append(Finding(
                f"Retour général : Δp de projet relevée de {fmt(general, 3)} à {fmt(required, 3)} kPa.",
                "design_dp",
                tip="La Δp retenue couvre le critère de contrôle et le Kv maximal utile de la vanne.",
            ))
            general = required
            gkv = total / 1000 * math.sqrt(100 / general)
        elif p["general_mode"] != DESIGN and general + EPS < g_floor:
            common_below = True
            limits.append(Finding(
                f"Retour général : Δp calculée {fmt(general, 3)} kPa, sous le minimum de projet de {fmt(g_floor, 3)} kPa.",
                "measure_mode", "", "common",
                "La valeur imposée est conservée. Revoir la vanne, le réglage ou la méthode de contrôle.",
            ))
    if general is None:
        gs = "À compléter"
    if gv["kind"] == STAT:
        require(0 <= gv["kv"] <= 100000, Finding("Kvs général hors plage.", "kv", "", "common"))
        if gv["kv"] <= 0:
            limits.append(
                Finding("Retour général — Kvs à préciser pour déterminer les tours.", "kv", "", "common")
            )
            gs = "Kvs à préciser"
        elif general == 0:
            issues.append(
                Finding(
                    "Une vanne de réglage traversée par un débit positif ne peut pas avoir une perte nulle.",
                    "general_dp",
                )
            )
            gs = "Perte incohérente"
        else:
            gt, ge, gs = static_setting(gv, gkv, "Retour général", "", issues, limits)
    if common_below and gt is not None:
        gt, gs = None, "Δp de projet insuffisante"
    settings = [setting_record("Retour général", gv, total, general, gkv, gt, ge, gs)]
    if single:
        settings = []
    elif gv["kind"] == MISSING:
        settings[0]["model"] = "Sans modèle indiqué"
        if general == 0:
            limits.append(
                Finding(
                    "Perte générale nulle. Justifier la configuration et vérifier le réglage du retour commun.",
                    "general_dp",
                )
            )
            settings[0]["status"] = "À justifier"
    for row in circuits:
        j = row["id"]
        v = N[j]["valve"]
        msg = N[j]["name"] + " — "
        estimate = None
        status = "Vanne à choisir" if v["kind"] == MISSING else "Réseau incomplet"
        if has_valves:
            avail = base - row["network"]
            require(
                avail > 0,
                Finding(msg + "perte de réglage sous la résolution numérique.", "kind", j, j + "van"),
            )
            row["available"] = avail
            row["kv"] = row["q"] / 1000 * math.sqrt(100 / avail)
            if v["kind"] == STAT:
                row["turns"], estimate, status = static_setting(v, row["kv"], row["name"], j, issues, limits)
            else:
                status = "Consigne à vérifier"
                if v["preset"] in THERM_DATA and THERM_DATA[v["preset"]]["tmin"] == 50 and avail > 100+EPS:
                    issues.append(Finding(msg+"Aquastrom VT au-delà de 100 kPa. Revoir la position ou la vanne.", "kv", j, j+"van"))
                    status = "Δp hors plage"
                if avail > row["minimum"] + 0.01:
                    warnings.append(
                        Finding(
                            msg
                            + "pression excédentaire sur thermostatique. Vérifier le point de fonctionnement.",
                            "setting" if v["kind"] == TA else "kv",
                            j,
                            j + "van",
                        )
                    )
        settings.append(
            setting_record(
                "Retour unique" if single else "Retour · " + row["name"], v, row["q"], row["available"], row["kv"], row["turns"], estimate, status
            )
        )
    h = (
        None
        if not has_valves or general is None or production is None
        else (base + general + production + p["common_dp"]) / G
    )
    if p["target"] - back[cold] > 1e-6:
        limits.append(Finding("Consigne thermique non satisfaite avec les valeurs imposées.", "target"))
    return dict(
        rows=result,
        branches=circuits,
        total=total,
        watts=loss_total,
        return_t=final,
        cold=back[cold],
        point=N[cold]["name"],
        hmt=h,
        critical=critical["name"],
        network=max(b["network"] for b in circuits),
        general=general,
        general_kv=gkv,
        general_turns=gt,
        production=production,
        prod_desc=prod_desc,
        settings=settings,
        critical_id=critical["id"],
        issues=issues,
        warnings=warnings,
        limits=limits,
        terminals=endings,
        error_w=residual,
        iterations=iteration,
        reference=fingerprint(p),
    )


def freeze_study(p, d):
    """Copie de contrôle aux diamètres et débits calculés. Ne réutilise pas les identifiants de widgets."""
    require(d["reference"] == fingerprint(p), "La saisie a changé. Recalculer avant de figer.")
    require(not d["issues"], "Lever les écarts avant de figer.")
    clone = deepcopy(p)
    clone["mode"] = CHECK
    clone["title"] = p["title"][:255] + " • Vérification"
    source = {x["id"]: x for x in d["rows"]}
    terminal_ids = {x["id"] for x in d["branches"]}
    for n in clone["nodes"]:
        y = source[n["id"]]
        auto_common = y["role"] == "Collecteur" and p["mode"] == CALC
        if auto_common:
            n["q"] = 0.
        for side in ("a", "r"):
            b = n[side]
            if auto_common or b["size"] == AUTO:
                b["size"] = next(
                    label
                    for label, dims in labels(b["mat"]).items()
                    if dims == (y[side]["di"], y[side]["de"])
                )
        if n["id"] in terminal_ids:
            n["q"] = y["q"]
    return clone


def fmt(x, digits=2):
    if x is None:
        return "—"
    if isinstance(x, str):
        return x
    return f"{x:.{digits}f}".replace(".", ",")


def tables(p, d):
    """Les mêmes données alimentent les tableaux de l'écran et la note PDF."""
    N = effective_network(p)[0]
    groups = []

    def add(title, headers, rows):
        if rows:
            groups.append((title, headers.split("|"), rows))

    add(
        "Débits et températures",
        "Tronçon|Parent|Rôle|Puisage l/s|BECS l/h|Entrée °C|Fin aller °C|Mélange °C|Fin BECS °C",
        [
            [
                x["name"],
                x["parent"],
                x["role"],
                fmt(x["draw"] or None, 3),
                fmt(x["q"]),
                fmt(x["a"]["t0"]),
                fmt(x["a"]["t1"]),
                fmt(x["r"]["t0"]),
                fmt(x["r"]["t1"]),
            ]
            for x in d["rows"]
        ],
    )
    for s in ("a", "r"):
        add(
            PIPE_LABEL[s] + " · canalisations",
            "Tronçon|Tube|Di/De mm|Choix|Longueur (m)|v boucl. m/s|v puis. m/s|Ul W/m.K|W",
            [
                [
                    x["name"],
                    N[x["id"]][s]["mat"],
                    f"{x[s]['di']:g}/{x[s]['de']:g}",
                    "Auto" if N[x["id"]][s]["size"] == AUTO else "Imposé",
                    fmt(N[x["id"]][s]["L"], 3),
                    fmt(x[s]["v"], 3),
                    fmt(x[s]["vp"], 3),
                    fmt(x[s]["ul"], 4),
                    fmt(x[s]["w"], 1),
                ]
                for x in d["rows"]
            ],
        )
    add(
        "Pertes de charge au bouclage",
        "Tronçon|Sens|Re|Pa/m|Tubes kPa|Maj. kPa|Raccords kPa|Autres zêta kPa|Access. kPa|Total kPa",
        [
            [
                x["name"],
                side,
                fmt(x[s]["re"], 0),
                fmt(x[s]["lin"] * 1000 / N[x["id"]][s]["L"], 1),
                *[fmt(x[s][k], 3) for k in ("lin", "margin", "fit_loss", "other_loss", "devices", "dp")],
            ]
            for x in d["rows"]
            for s, side in zip(("a", "r"), SIDES)
        ],
    )
    add(
        "Équilibrage des chemins",
        "Boucle|Organe|l/h|Réseau kPa|Vanne réf. kPa|Disponible kPa|Kv cible|Tours théoriques",
        [
            [
                x["name"],
                x["kind"],
                fmt(x["q"]),
                fmt(x["network"]),
                fmt(x["minimum"] if x["kind"] != MISSING else None),
                fmt(x["available"]),
                fmt(x["kv"], 3),
                fmt(x["turns"], 3),
            ]
            for x in d["branches"]
        ],
    )
    add(
        "Antennes non bouclées",
        "Tronçon|Antenne|m|Di mm|Volume l|Cumul aller l|Puisage °C|Toilette|Contrôle",
        [
            [
                x["node"],
                x["name"],
                fmt(x["length"]),
                fmt(x["diameter"]),
                fmt(x["volume"], 3),
                fmt(x["full"], 3),
                fmt(x["temp"]),
                "Oui" if x["toilet"] else "Non",
                ", ".join(
                    label
                    for flag, label in [
                        (x["length"] > 8, "Longueur"),
                        (x["volume"] > 3 + EPS, "Volume"),
                        (x["temp"] > (50 if x["toilet"] else 60), "Température"),
                    ]
                    if flag
                )
                or "Seuils respectés",
            ]
            for x in d["terminals"]
        ],
    )
    add(
        "Hypothèses par tronçon",
        "Tronçon|Sens|Air °C|Isolation|Isol. mm|Lambda isol.|Lambda tube|Rug. mm|Autres zêta|Maj. %",
        [
            [
                n["name"],
                side,
                fmt(n[s]["ambient"]),
                n[s]["thermal"],
                fmt(n[s]["insulation"] if n[s]["thermal"] == ISO_PHYS else None),
                fmt(n[s]["conductivity"] if n[s]["thermal"] == ISO_PHYS else None, 4),
                fmt(n[s]["tube_k"] if n[s]["thermal"] == ISO_PHYS else None, 3),
                fmt(n[s]["roughness"], 5),
                fmt(n[s]["zeta"]),
                fmt(0 if n[s]["skip_margin"] else p["margin"], 2),
            ]
            for n in p["nodes"]
            for s, side in zip(("a", "r"), SIDES)
        ],
    )
    add(
        "Entrées de calcul",
        "Tronçon|Appareils desservis|Nombre total|Coeff. usage|Ø mini mm|V max m/s|Projet l/s|BECS saisi l/h",
        [
            [
                x["name"],
                ", ".join(f"{k} × {v}" for k, v in N[x["id"]]["fixtures"].items() if v) or "—",
                str(x["count"]),
                fmt(x["weight"], 1),
                fmt(N[x["id"]]["min_a"] or None),
                fmt(N[x["id"]]["vmax"]),
                fmt(N[x["id"]]["draw"] or None, 3),
                fmt(N[x["id"]]["q"] or None),
            ]
            for x in d["rows"]
        ],
    )
    add(
        "Coudes et tés au débit de bouclage",
        "Tronçon|Sens|Raccord|Qté|Zêta unitaire|Zêta total|v m/s|Perte kPa|Justificatif",
        [
            [
                x["name"],
                side,
                FITTINGS[key][0],
                str(f["qty"]),
                fmt(f["coef"], 4),
                fmt(f["qty"] * f["coef"], 4),
                fmt(x[s]["v"], 4),
                fmt(f["qty"] * f["coef"] * x[s]["v"] ** 2 / 2, 5),
                N[x["id"]][s]["fit_source"] or "À confirmer",
            ]
            for x in d["rows"]
            for s, side in zip(("a", "r"), SIDES)
            for key, f in N[x["id"]][s]["fittings"].items()
            if f["qty"]
        ],
    )
    add(
        "Accessoires localisés",
        "Tronçon|Sens|Référence|Qté|Donnée unitaire|BECS l/h|Unité kPa|Total kPa|Source",
        [
            [
                x["name"],
                a["side"],
                a["name"],
                str(a["count"]),
                device_description(a),
                fmt(x["q"], 2),
                fmt(access_loss(a, x["q"]) / a["count"], 4),
                fmt(access_loss(a, x["q"]), 4),
                a["source"] or "À vérifier",
            ]
            for x in d["rows"]
            for a in N[x["id"]]["equipment"]
        ],
    )
    add(
        "Organes et justificatifs",
        "Boucle|Modèle|Kvs ou Kv|Réglage °C|Retour °C|Seuil 1 mm (tr)|Source",
        [
            [
                x["name"],
                valve_label(v),
                fmt(0.3 if v["kind"] == TA else v["kv"] or None, 4),
                fmt(v["setting"] if v["kind"] in (TA, THERM) else None),
                fmt(x["temp"]),
                fmt(v["passage"] or None if v["kind"] == STAT else None),
                valve_source(v),
            ]
            for x in d["branches"]
            for v in [N[x["id"]]["valve"]]
        ],
    )
    add(
        "Réglages de chantier",
        "Circuit|Vanne|l/h|Δp calculée (kPa)|Δp mini. projet (kPa)|Contrôle|Kv cible ou connu|Préréglage|État",
        [
            [
                s["label"],
                s["model"],
                fmt(s["q"], 1),
                fmt(s["dp"], 3),
                fmt(s["measure_floor"], 3),
                s["measure_mode"],
                fmt(s["kv"], 4),
                s["setting"],
                s["status"],
            ]
            for s in d["settings"]
        ],
    )
    return groups


def csv_export(groups):
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    for title, headers, rows in groups:
        w.writerow([title])
        w.writerow(headers)
        for row in rows:
            w.writerow(
                [
                    (
                        "'" + x
                        if x.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"-[\d,]+", x)
                        else x
                    )
                    for x in row
                ]
            )
        w.writerow([])
    return f.getvalue().encode("utf-8-sig")


def verdict(d):
    if d["issues"]:
        return "Diagnostic uniquement · écarts à corriger"
    if d["limits"]:
        return "Étude à compléter"
    return "Calcul à valider par le BE"


def pressure_breakdown(p, d):
    """Décompte au débit calculé de chaque tronçon du circuit dimensionnant."""
    by_id, _, _, paths, _ = hierarchy(p["nodes"])
    idx = {x["id"]: x for x in d["rows"]}
    branch = next(b for b in d["branches"] if b["id"] == d["critical_id"])
    path = paths[branch["id"]]
    detail = []
    subtotal = 0.0
    for key in path:
        row = idx[key]
        a, r = row["a"]["dp"], row["r"]["dp"]
        subtotal += a + r
        detail.append(
            [by_id[key]["name"], fmt(row["q"]), fmt(a, 4), fmt(r, 4), fmt(a + r, 4), fmt(subtotal, 4)]
        )
    costs = [
        ("Réseau aller et retour", "Somme des tronçons du chemin retenu", subtotal),
        ("Vanne de retour", branch["name"], branch["minimum"] if branch["kind"] != MISSING else None),
        ("Réglage général", p["general_mode"] + " • Kv " + fmt(d["general_kv"], 4), d["general"]),
        ("Production ECS", d["prod_desc"], d["production"]),
        ("Autres pertes communes", "Hors postes précédents", p["common_dp"]),
    ]
    if single_return(p):
        costs.pop(2)
    if d["hmt"] is not None:
        require(
            math.isclose(math.fsum(v for _, _, v in costs), d["hmt"] * G, rel_tol=1e-8, abs_tol=1e-8),
            "Incohérence de la décomposition de la HMT.",
        )
    return detail, [
        [k, n, fmt(v, 4) if v is not None else "Non renseigné", fmt(v / G, 4) if v is not None else "—"]
        for k, n, v in costs
    ]


RIHET_LOGO = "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QHNz87///epVV12xd+/ehDhVRZFBXWqh15n3zW+++TdXXXXlwoXPWuASVEMvdRNQHsT48ROGDx8BaTySKbbs16//DTf84u6779L71qidL/61tbV10aJFkUhWdnbWDTfc2LNnT58sL/WH159T19/t17/+VXNz88svL9q7d69PEGINYIUTOZgxY8akSZO6GuFLSkpOPvnkO++8Q8OUqiSknO8XX3yBMRaNmkVFxRdccIFV2afneEqja455iNfs2rXr/vvv59xkjD355P+1tLRQBeNAt69HO5pbF/ft22/06DE+93EmER4AiotLrrjiyoceepBqEI7C0GlOWj377DPnnvsDH62MSfwACoWqqanps88++/TTTxwkyN27dy9YsEBqoEUJDD0YAwqwMmvWrIkTJ0J6j6QJX3zppZc99NCDqXLHGWPnnDNHqu5KSPFT+PGrV6+aN+/+Dz/8YMuWLXpQeZXYmiupkwVDhw6dNWtWZWVlmhM+eS8zNzd39uyzNPE7/2EyxhjnEA6HffyWA9ZSjOJUAFi9evWiRS9t3rwZTddKbXxUMCz0oBYhdRgAHH/8CSlv/5FehC8sLLzlllsjkYieA3ySv3fvPs6tfHrwoD1OhbKmPsBA9ysDKjwsWTOHHnrYscce27dv365MeAAIh8PHH3+CYRgo21E94NQYAAB897tneHaPVG0rzrnY3VYthFJjumpHYgoETxONIOLE5hVXXHnQQQdDJox2ET47O/v+++cdfvh0i1nVPL3TE1GzLawPc+bM8W8Gq/VPVCxFo799VuRpmttIEcOxY8eWlJRkxFFZSAma9COPPFpSUgIKZIS9NHJFlFeg25PbJfPNZVejDe9AySWqlXqa845UsFb8Ztiw4ffcc6/TBLFbED4nJ6eystJhejc/cWs/oGrVoVOfPn1DobBvbpfLrahAHmqXoQl7Pz370L1ifcjOzp479y9jxoyBzBmpyR0999wLBx10UCQSoUBDqOy19eG+++b27t3bP8erSMMau0yDcitSFA08iDJG2mHim06aNKVHjx6ZIuRTSXgAeP75F8ePnyA2hcJg1/EmGsOGDU2o9SWFb0gVgGvMfqpXkXvmFGixwTnPzc2/6667PAOOXZbwAPDQQ/PHjx+vLX+T7WfTNDlnieRouGQlqLwuVYigWLGaqj2Qa+tMAK6ewQYAC2V02bJlaXhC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"


def _pipe_path(canvas, data):
    """Tracés internes du synoptique. Les courbes quadratiques sont converties en cubiques PDF."""
    parts = iter(re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?", data))
    path = canvas.beginPath()
    x = y = sx = sy = 0.0
    command = ""
    for token in parts:
        if token.isalpha():
            command = token
            if token.upper() == "Z":
                path.close()
                x, y = sx, sy
                continue
            token = next(parts)
        relative = command.islower()
        cmd = command.upper()
        dx, dy = (x, y) if relative else (0.0, 0.0)
        if cmd == "V":
            y = float(token) + dy
            path.lineTo(x, y)
        elif cmd == "H":
            x = float(token) + dx
            path.lineTo(x, y)
        elif cmd in ("M", "L"):
            x, y = float(token) + dx, float(next(parts)) + dy
            if cmd == "M":
                path.moveTo(x, y)
                sx, sy = x, y
                command = "l" if relative else "L"
            else:
                path.lineTo(x, y)
        elif cmd == "Q":
            a, b = float(token) + dx, float(next(parts)) + dy
            u, v = float(next(parts)) + dx, float(next(parts)) + dy
            path.curveTo((x + 2 * a) / 3, (y + 2 * b) / 3, (u + 2 * a) / 3, (v + 2 * b) / 3, u, v)
            x, y = u, v
        else:
            raise ValueError("Commande de tracé non prise en charge : " + cmd)
    return path


def _map_windows(root, width, height, area, room):
    """Plan intégral, puis agrandissements A4 uniquement si le texte serait trop petit."""
    yield (0, 0, width, height)
    if min(area / width, room / height) >= 0.69:
        return
    # Une fenêtre tient quatre colonnes du dessin. Les cases sont regroupées
    # par position réelle, y compris les collecteurs centrés entre deux colonnes.
    cards = []
    for group in root:
        if group.get("data-panel") == "section":
            x, y = map(float, group.get("transform")[10:-1].split())
            cards.append((x, y))
    while cards:
        y0 = min(y for x, y in cards)
        x0 = min(x for x, y in cards if y <= y0 + 134)
        left = max(0, min(x0 - 8, width - 964))
        top = max(0, min(y0 - 18, height - 532))
        right, bottom = min(width, left + 964), min(height, top + 532)
        # Recaler une vue proche de la chaufferie sur le bas du dessin.
        if 0 < height - bottom < 64 and height - 532 <= y0 - 2:
            top, bottom = height - 532, height
        remaining = [
            (x, y)
            for x, y in cards
            if not (left <= x and x + 224 <= right and top <= y and y + 134 <= bottom)
        ]
        require(len(remaining) < len(cards), "Agrandissement du synoptique impossible.")
        yield (left, top, right, bottom)
        cards = remaining


def _map_drawing(svg, area, room):
    """Rendu vectoriel du SVG interne uniquement. Aucun fichier ni service externe."""
    from xml.etree import ElementTree as ET
    from reportlab.platypus import Flowable
    from reportlab.lib.colors import toColor

    root = ET.fromstring(svg)
    w, h = float(root.get("width")), float(root.get("height"))
    windows = list(_map_windows(root, w, h, area, room))

    def tag(el):
        return el.tag.rsplit("}", 1)[-1]

    tank = root.find(".//{*}linearGradient[@id='tank']")
    colors = [toColor(stop.get("stop-color")) for stop in tank]
    offsets = [float(stop.get("offset", 0)) for stop in tank]
    step = int(root.find(".//{*}pattern").get("width"))
    grid_color = toColor(root.find(".//{*}pattern/{*}path").get("stroke"))

    from functools import lru_cache

    @lru_cache(maxsize=64)
    def color(value):
        if len(value) == 4 and value.startswith("#"):
            value = "#" + "".join(ch * 2 for ch in value[1:])
        return toColor(value)

    # Chaque zone hors champ est écartée avant la conversion, sans masquer les collecteurs.
    regions = {el: tuple(map(float, el.get("data-region").split())) for el in root if el.get("data-region")}

    class Plan(Flowable):
        def __init__(self, box):
            super().__init__()
            self.width, self.height = area, room
            self.box = box

        def draw(self):
            c = self.canv
            left, top, right, bottom = self.box
            scale = min(area / (right - left), room / (bottom - top))
            c.saveState()
            c.translate((area - (right - left) * scale) / 2, (room + (bottom - top) * scale) / 2)
            c.scale(scale, -scale)
            c.translate(-left, -top)
            clip = c.beginPath()
            clip.rect(left, top, right - left, bottom - top)
            c.clipPath(clip, stroke=0, fill=0)
            c.setLineJoin(1)

            def visit(el):
                kind = tag(el)
                if kind in ("title", "defs"):
                    return
                attr = el.get
                if kind == "g":
                    move = attr("transform")
                    if move:
                        tx, ty = map(float, move[10:-1].split())
                        # Les encadrés coupés en bord d’agrandissement figurent
                        # en entier sur une autre feuille et sur le plan général.
                        if attr("data-panel") == "section" and not (
                            left <= tx and tx + 224 <= right and top <= ty and ty + 134 <= bottom
                        ):
                            return
                        c.saveState()
                        c.translate(tx, ty)
                    for child in el:
                        visit(child)
                    if move:
                        c.restoreState()
                    return

                def num(key, default=0):
                    return float(attr(key, default))

                x, y = num("x"), num("y")
                fill, stroke = attr("fill", "black"), attr("stroke", "none")
                if fill == "url(#grid)":
                    c.setStrokeColor(grid_color)
                    c.setLineWidth(1)
                    if scale > 0.17:
                        c.lines(
                            [
                                (i, top, i, bottom)
                                for i in range(math.ceil(left / step) * step, math.ceil(right), step)
                            ]
                            + [
                                (left, j, right, j)
                                for j in range(math.ceil(top / step) * step, math.ceil(bottom), step)
                            ]
                        )
                    return
                if fill not in ("none", "url(#tank)"):
                    c.setFillColor(color(fill))
                if stroke != "none":
                    c.setLineWidth(num("stroke-width", 1))
                    c.setStrokeColor(color(stroke))
                    c.setDash([float(v) for v in attr("stroke-dasharray", "").split()])
                if kind == "text":
                    value = el.text or ""
                    size = num("font-size", 12)
                    c.saveState()
                    c.translate(x, y)
                    c.scale(1, -1)
                    if value == "★":
                        pts = [
                            (
                                math.cos(math.pi / 2 + i * math.pi / 5) * r * size - size * 0.5,
                                math.sin(math.pi / 2 + i * math.pi / 5) * r * size + size * 0.36,
                            )
                            for i, r in enumerate([0.48, 0.21] * 5)
                        ]
                        star = c.beginPath()
                        star.moveTo(*pts[0])
                        for pt in pts[1:]:
                            star.lineTo(*pt)
                        star.close()
                        c.drawPath(star, fill=1, stroke=0)
                    else:
                        value = (
                            value.replace("━", "—")
                            .replace("┄", "- -")
                            .replace("≤", "<=")
                            .replace("≥", ">=")
                            .replace("−", "-")
                        )
                        font = "Helvetica-Bold" if num("font-weight", 400) >= 600 else "Helvetica"
                        c.setFont(font, size)
                        cap = num("data-max-width")
                        length = c.stringWidth(value, font, size)
                        if cap and length > cap:
                            c.scale(cap / length, 1)
                        draw = {"middle": c.drawCentredString, "end": c.drawRightString}.get(
                            attr("text-anchor"), c.drawString
                        )
                        draw(0, 0, value)
                    c.restoreState()
                    return
                if kind == "path":
                    shape = _pipe_path(c, attr("d"))
                elif kind == "rect":
                    rw = w if attr("width") == "100%" else num("width")
                    rh = h if attr("height") == "100%" else num("height")
                    shape = c.beginPath()
                    shape.roundRect(x, y, rw, rh, num("rx"))
                elif kind == "circle":
                    shape = c.beginPath()
                    shape.circle(num("cx"), num("cy"), num("r"))
                else:
                    raise ValueError("Élément du synoptique inconnu : " + kind)
                if fill == "url(#tank)":
                    c.saveState()
                    c.clipPath(shape, stroke=0, fill=0)
                    c.linearGradient(x, y, x + rw, y, colors, offsets)
                    c.restoreState()
                    fill = "none"
                c.drawPath(shape, fill=int(fill != "none"), stroke=int(stroke != "none"))

            for el in root:
                if el in regions:
                    a, b, u, v = regions[el]
                    if u < left or a > right or v < top or b > bottom:
                        continue
                visit(el)
            c.restoreState()

    return [Plan(box) for box in windows]


PDF_SECTIONS = (
    "Synoptique hydraulique", "Justification de la HMT", "Débits et températures",
    "Aller ECS · canalisations", "Retour BECS · canalisations", "Pertes de charge au bouclage",
    "Équilibrage des chemins", "Organes et justificatifs", "Réglages de chantier",
    "Hypothèses par tronçon", "Entrées de calcul", "Coudes et tés au débit de bouclage",
    "Accessoires localisés", "Antennes non bouclées", "Méthode et domaine de validité",
)


def clean_pdf_text(value):
    text = str(value)
    for old, new in (("Consigne à vérifier", "Consigne déclarée"),
                     ("Interpolation à confirmer", "Interpolation non validée"),
                     ("Seuil 1 mm à vérifier", "Seuil 1 mm non documenté"),
                     ("Référence à compléter", "Référence incomplète"),
                     ("recensement à confirmer", "recensement non confirmé"),
                     ("hypothèses à vérifier sur site", "hypothèses de calcul")):
        text = text.replace(old, new)
    return re.sub(r"(?:^|(?<=\. ))(?:Vérifier|Contrôler|Revérifier) [^.]*\.?", "", text).strip()


def pdf_section_choices(st, key, detailed):
    st.caption("La synthèse générale reste incluse. Sélectionne les chapitres à ajouter.")
    with st.expander("Personnaliser le contenu du PDF", expanded=True):
        return tuple(title for i, title in enumerate(PDF_SECTIONS)
                     if st.checkbox(title, value=detailed, key=f"{key}_{detailed}_{i}"))


def pdf_export(p, d, detailed=True, sections=None):
    sections = set(PDF_SECTIONS if detailed else () ) if sections is None else set(sections)
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, PageBreak
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4, landscape

    require(d["reference"] == fingerprint(p), "Recalcul nécessaire avant édition.")
    out = io.BytesIO()
    width, height = landscape(A4)
    area = width - 84
    pdf = SimpleDocTemplate(
        out,
        pagesize=(width, height),
        leftMargin=35,
        rightMargin=35,
        topMargin=58,
        bottomMargin=44,
        title="RIHET — Bouclage ECS",
        author="RIHET",
    )
    ink = "#202B35"
    red = "#BC1326"
    green = "#243D50"

    def plain(s):
        return (
            str(s)
            .replace("≤", "<=")
            .replace("≥", ">=")
            .replace("Δ", "__HYDRO_DELTA__")
            .replace("λ", "lambda")
            .replace("ζ", "zêta")
            .replace("→", "vers")
            .replace("−", "-")
            .encode("cp1252", "replace")
            .decode("cp1252")
            .replace("__HYDRO_DELTA__", "Δ")
        )

    def para(s, size=10, bold=False, c=ink, keep=False):
        style = ParagraphStyle(
            "S",
            fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size,
            leading=size * 1.28,
            textColor=HexColor(c),
            keepWithNext=keep,
            spaceAfter=0,
        )
        return Paragraph(html.escape(plain(s)).replace("\n", "<br/>"), style)

    def frame(canv, doc):
        canv.setFillColor(HexColor(red))
        canv.rect(0, height - 5, width, 5, fill=1, stroke=0)
        from reportlab.lib.utils import ImageReader
        import base64

        canv.saveState()
        canv.translate(40, height - 44)
        canv.rotate(90)
        canv.drawImage(ImageReader(io.BytesIO(base64.b64decode(RIHET_LOGO))), 0, -83, width=26.45, height=83)
        canv.restoreState()
        canv.setFillColor(HexColor(ink))
        canv.setFont("Helvetica-Bold", 10)
        canv.drawString(
            143,
            height - 33,
            "BOUCLAGE ECS     /     " + ("RAPPORT DÉTAILLÉ" if detailed else "FICHE DE SYNTHÈSE"),
        )
        canv.setFont("Helvetica", 8)
        canv.drawString(
            40,
            22,
            plain(
                f"HydroECS {VERSION}     /     {d['reference']}     /     {short(p['number'] or p['title'],36)}     /     Ind. {short(p['index'],12)}     /     Validation BE requise"
            ),
        )
        canv.drawRightString(width - 40, 22, f"Page {doc.page}")

    def short(s, n):
        s = plain(s).replace("\n", " ")
        return s if len(s) <= n else s[: n - 3] + "..."

    story = []

    def line(s, sz=10, bd=False, color=ink, gap=5):
        s = clean_pdf_text(s)
        if not s.strip():
            return
        block = para(s, sz, bd, color)
        block.style.spaceAfter = gap
        story.append(block)

    def tab(title, headers, rows):
        story.append(para(title, 12, True, green, True))
        data = [[para(x, 8.4, True, "#FFFFFF") for x in headers]]
        data += [[para(clean_pdf_text(x), 8.5, j == 0) for j, x in enumerate(row)] for row in rows]
        ratios = [
            min(2.4, max(1.0, max(len(str(v[j])) for v in [headers] + rows) / 16))
            for j in range(len(headers))
        ]
        t = Table(
            data,
            colWidths=[area * r / sum(ratios) for r in ratios],
            repeatRows=1,
            splitInRow=1,
            spaceBefore=5,
        )
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), HexColor(ink)),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#F0F4F5"), HexColor("#FBFCFC")]),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        t.spaceAfter = 11
        story.append(t)

    line(p["title"] or "Opération à renseigner", 19, True)
    line(
        "    /    ".join(x for x in [p["number"], p["address"], "Indice " + p["index"], p["day"]] if x),
        10,
        False,
        red,
        9,
    )
    line(
        f"MOA  {p['owner'] or '—'}      MOE / BE  {p['designer'] or '—'}      Rédaction  {p['author'] or '—'}"
    )
    line(
        f"{p['mode']}     /     {p['usage']}     /     {len(d['branches'])} boucle(s)     /     {d['iterations']} passe(s)"
    )
    line(
        f"Débit de bouclage   {fmt(d['total']/1000,4)} m³/h        /        HMT indicative   "
        + (fmt(d["hmt"]) + " mCE" if d["hmt"] is not None else "incomplète"),
        15,
        True,
        green,
    )
    tab(
        "Résultats au point étudié",
        [
            "Débit total l/h",
            "Pertes W",
            "Départ °C",
            "Objectif °C",
            "Minimum °C",
            "Retour °C",
            "HMT indicative mCE",
        ],
        [
            [
                fmt(x)
                for x in [d["total"], d["watts"], p["start"], p["target"], d["cold"], d["return_t"], d["hmt"]]
            ]
        ],
    )
    line(
        f"Point froid au retour de {d['point']}. Chemin déterminant vers {d['critical']}. Écart du bilan thermique {fmt(d['error_w'],6)} W.",
        10,
        True,
    )
    line(
        f"Production {fmt(d['production'])} kPa. Vanne unique sur le retour. Autres pertes communes {fmt(p['common_dp'])} kPa."
        if single_return(p) else f"Perte de production {fmt(d['production'])} kPa. Kv général {fmt(d['general_kv'],3)}. Perte de réglage général {fmt(d['general'])} kPa. Autres pertes communes {fmt(p['common_dp'])} kPa."
    )
    line(d["prod_desc"] + ("" if single_return(p) else "   /   " + p["general_mode"]), 9)
    if p[prod_key(p)].strip():
        line("Justificatif de production • " + p[prod_key(p)], 9)
    line(scope_text(p), 10, True, green)
    line(
        f"Échange extérieur {fmt(p['he'])} W/(m².K). Majoration sur pertes linéaires {fmt(p['margin'])} %. Critère du collecteur BECS (§ 5.4.6) : vitesse strictement inférieure à 1 m/s au débit cumulé des retours."
    )
    if p["notes"]:
        line(p["notes"])
    line("Résultats établis selon les hypothèses saisies ; validation BE requise.", 9, True)
    if "Synoptique hydraulique" in sections:
        # Source unique pour l'affichage, le SVG téléchargeable et le rapport.
        drawings = _map_drawing(hydraulic_svg(p, d), area, 422)
        for idx, drawing in enumerate(drawings):
            heading = "Synoptique hydraulique"
            if len(drawings) > 1:
                heading += "  /  " + (
                    "Vue d’ensemble" if not idx else f"Agrandissement {idx} sur {len(drawings)-1}"
                )
            story.append(PageBreak())
            line(heading, 16, True)
            line(
                "RÉSEAU • A = aller ECS au puisage (l/s)   /   R = retour BECS (l/h)   /   Ø intérieur et extérieur (mm)   /   Vitesses (m/s)   /   Étoile = chemin déterminant",
                9,
            )
            story.append(drawing)
    if 'Justification de la HMT' in sections:
        story.append(PageBreak())
        detail, costs = pressure_breakdown(p, d)
        line("Justification de la hauteur manométrique", 16, True)
        line(
            "La HMT résulte du chemin le plus pénalisant, vanne terminale incluse, auquel s’ajoutent les pertes communes. Les branches en parallèle ne s’additionnent pas. Conversion retenue : 1 mCE = 9,81 kPa.",
            9.5,
        )
        if d["hmt"] is None:
            line(
                "HMT incomplète. Le chemin présenté est provisoire. Les données absentes ne sont pas assimilées à zéro.",
                11,
                True,
                red,
            )
        else:
            line(
                f"Point de calcul    {fmt(d['total'],2)} l/h    /    {fmt(d['total']/1000,4)} m³/h    /    {fmt(d['hmt'],2)} mCE    /    {fmt(d['hmt']*G,3)} kPa",
                12,
                True,
                red,
            )
        tab("Décomposition des pertes", ["Poste", "Donnée retenue", "Perte en kPa", "Hauteur en mCE"], costs)
        tab(
            "Chemin vers " + d["critical"],
            ["Tronçon", "Débit l/h", "Aller ECS kPa", "Retour BECS kPa", "Total kPa", "Cumul kPa"],
            detail,
        )
        line(
            "Pour un organe caractérisé par un Kv, la perte en kPa vaut 100 × (Q / Kv)², avec Q en m³/h. Une vanne thermostatique est évaluée au seul point de fonctionnement déclaré.",
            9,
        )
        line(
            "Le cumul du réseau inclut les pertes linéaires, les majorations, les raccords et les accessoires localisés. Chaque tronçon est évalué à son débit propre.",
            9,
        )
    groups = tables(p, d)
    for title, headers, rows in groups:
        if title not in sections or title == "Réglages de chantier":
            continue
        story.append(PageBreak())
        if title == "Coudes et tés au débit de bouclage":
            headers = headers[:-1]
            rows = [r[:-1] for r in rows]
        if title == "Entrées de calcul":
            line("Les quantités saisies représentent le total desservi par chaque tronçon, sans cumul supplémentaire.", 9)
        tab(title, headers, rows)
    if 'Réglages de chantier' in sections:
        story.append(PageBreak())
        line("Fiche de réglage chantier", 16, True)
        line(
            p["title"] + "   /   " + p["number"] + "   /   Ind. " + p["index"] + "   /   " + p["day"],
            10,
            True,
            green,
        )
        if d["issues"] or d["limits"]:
            line("DOCUMENT PROVISOIRE • Lever les écarts et réserves avant tout réglage.", 11, True, red)
        line(
            "Une seule vanne sur le retour de la boucle, comptée une fois au débit de circulation sans puisage."
            if single_return(p) else "Débit de circulation sans puisage. La première ligne concerne uniquement le retour commun. Les autres lignes concernent les retours des boucles terminales. La Δp minimale de projet dépend de la méthode de contrôle ; elle ne remplace ni la notice de la vanne ni la plage de l’appareil de mesure.",
            9,
        )
        title, headers, rows = groups[-1]
        tab(title, headers, rows)
        gv = valve() if single_return(p) else p["general_valve"]
        if gv["kind"] == STAT:
            line(
                "Vanne du retour général • "
                + valve_label(gv)
                + "   /   Kvs "
                + fmt(gv["kv"], 3)
                + "   /   Seuil 1 mm en tours "
                + fmt(gv["passage"] or None, 3)
                + "   /   "
                + valve_source(gv),
                9,
            )
        line(
            "Les tours sont interpolés sur la courbe de chaque vanne statique. Un tiret indique un réglage indisponible. Les consignes thermostatiques sont déclarées.",
            9,
        )
        if any(n["valve"]["preset"] == OV for n in p["nodes"]) or gv["preset"] == OV:
            line(
                "Oventrop 1658152 • plage de 1 à 6,5 tours. Kv maximal de calcul 1,96. Les préréglages sont arrondis au dixième de tour sur cette fiche.",
                9,
            )
        if p["prod_mode"] == PLATE:
            line(
                "Échangeur côté sanitaire • perte estimée = perte de référence × (débit total / débit de référence)².",
                9,
            )
        tab(
            "Relevés de mise en service",
            ["Circuit", "Débit mesuré (l/h)", "Δp mesurée (kPa)", "Retour (°C)", "Réglage final", "Date et visa"],
            [[s["label"], "", "", "", "", ""] for s in d["settings"]],
        )
    if 'Méthode et domaine de validité' in sections:
        story.append(PageBreak())
        line("Méthode et domaine de validité", 16, True, green)
        for t in NOTES:
            line(t, 9.5, gap=7)
        line(
            "Pour la traçabilité, conserver avec cette note le fichier JSON de même empreinte, les courbes et les notices jointes au dossier d’étude.",
            9,
            True,
        )
    pdf.build(story, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()


NOTES = [
    "Référence de calcul : NF DTU 60.11 P1-2, août 2013, § 4 et 5, pour habitation et bureaux. Autres usages selon marché. À la mise en service puis en exploitation, ajuster les températures calculées à la baisse selon les contraintes réglementaires et les conditions réelles.",
    "Arbre aller et retour direct de même topologie, une production, un circulateur, aucun puisage pendant le bouclage. Les débits imposés sont des hypothèses à vérifier sur site. L'outil ne résout pas la distribution réelle d'une installation non équilibrée.",
    "Isolation par épaisseur et lambda selon le § 5.3.1, par Ul fourni ou par plafond de classe en fonction du diamètre extérieur nu (NF EN 12828, ATEE BAR-TH-160 v39, tableau 4). La classe saisie doit être justifiée par le produit posé.",
    "Pertes des raccords en kPa au bouclage, par quantité × zêta × vitesse au carré / 2. Valeurs initiales indicatives, Debrunner Acifer, système à sertir, tableau 9 p. 55. Vérifier les coefficients du fabricant et la section de référence. Attribuer une seule fois les singularités, les accessoires et les majorations.",
    "Accessoires en série. Au choix, Kv, perte fixe unitaire à actualiser si le débit change ou perte à un débit connu avec correction quadratique pour une résistance fixe.",
    "Eau à 1 000 kg/m³ et 4 180 J/(kg.K). Température calculée par intégration exponentielle à Ul constant par tronçon, mélange pondéré par les débits.",
    "Initialisation au demi-écart sur la partie propre des boucles, seuil 0,20 m/s puis itérations sur le point froid. 0,50 m/s conseillé en retour de boucle. Collecteur BECS strictement sous 1 m/s. Aller ECS commun selon P1-1 § 3.1, 2 m/s en sous-sol, vide sanitaire ou local technique, 1,5 m/s en colonne montante.",
    "Darcy-Weisbach, viscosité approchée à la température moyenne, 64/Re sous 2 300 puis Colebrook. Les kPa incluent les majorations et accessoires renseignés. Les pertes des chemins excluent la vanne terminale, le générateur et les équipements généraux distincts.",
    "L'aller au puisage est un préchoix sur vitesse ou minimum saisi. Vérifier NF DTU 60.11 P1-1, pression disponible, simultanéité et abaque des petits groupes. Guide Cegibat, Le dimensionnement des réseaux bouclés, p. 42 à 47.",
    "Organes statiques selon données saisies. IMI TA-Therm ZERO DN 15/20, notice TA-Therm_ZERO_FR_low.pdf p. 2, Kv 0,30 au préréglage. Aucune simulation dynamique de régulateur, du mitigeur ou du générateur.",
    "Arrêté du 23 juin 1978 modifié, art. 36. Vérifier l'applicabilité aux points à risque, volumes, stockage, dispositifs anti-brûlure et températures réelles. Contrôles de projet des tubes finaux à 8 m et 3 l. Ne vaut pas attestation de conformité.",
]


# Le SVG ne contient aucun script. Les actions sont liées par le composant Streamlit.
def hydraulic_svg(p, d, selected=None, interactive=False):
    """Distribution à retour direct. Les nœuds sont disposés par profondeur et par boucle."""
    N, children, order, paths, leaves = effective_network(p)
    rows = {r["id"]: r for r in d["rows"]} if d else {}
    roots = [i for i in order if not N[i]["parent"]]
    header = roots[0] if len(roots) == 1 and children[roots[0]] else None
    starts = children[header] if header else roots
    slots = [j for i in starts for j in leaves[i]]
    coords = {i: 364 + 240 * k for k, i in enumerate(slots)}
    depth = {i: len(paths[i]) - int(bool(header)) for i in order}
    layers = max(depth.values())
    base = 364 + 234 * (layers - 1)
    width, height = 244 + 240 * len(slots), base + 92
    red, gold, dark, muted = "#ce2332", "#e7aa09", "#172e41", "#506678"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="Arial,sans-serif" aria-label="Réseau ECS à retour direct">',
        """<defs>
          <pattern id="grid" width="18" height="18" patternUnits="userSpaceOnUse"><path d="M18 0H0V18" fill="none" stroke="#eaf0f5"/></pattern>
          <linearGradient id="tank"><stop stop-color="#991327"/><stop offset=".4" stop-color="#e33a45"/><stop offset="1" stop-color="#981027"/></linearGradient>
          </defs><rect width="100%" height="100%" fill="white"/><rect width="100%" height="100%" fill="url(#grid)"/>""",
    ]
    emit = out.append
    esc = html.escape

    def text(x, y, value, size=12, col=dark, weight=400, anchor="start", cap=0):
        emit(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" data-max-width="{cap}" font-size="{size}" fill="{col}" font-weight="{weight}">{esc(str(value))}</text>'
        )

    def line(path, back=False, thin=False):
        color = gold if back else red
        dash = 'stroke-dasharray="8 5"' if back else ""
        emit(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{2.4 if thin else 4}" stroke-linejoin="round" {dash}/>'
        )

    def dot(x, y, c):
        emit(f'<circle cx="{x}" cy="{y}" r="4.3" fill="{c}"/>')

    def target(i, action, label, region=None):
        attrs = (
            f' data-id="{esc(i)}" data-action="{action}" tabindex="0" role="button" aria-label="{esc(label)}"'
            if interactive
            else ""
        )
        if region and not interactive:
            attrs += ' data-region="' + " ".join(map(str, region)) + '"'
        emit(f"<g{attrs}><title>{esc(label)}</title>")

    def pipe_name(b):
        return f"{b['di']:g}/{b['de']:g}" if b["size"] == FREE else b["size"]

    def length_m(n, side):
        return fmt(n[side]["L"], 3).rstrip("0").rstrip(",") + " m"

    def short(value, n):
        return value if len(value) <= n else value[: n - 1] + "…"

    def card(i, x, y):
        n = N[i]
        r = rows.get(i)
        active = i == selected
        crit = bool(d and d["critical"] == n["name"])
        border = "#007d82" if active else ("#d5333d" if crit else "#a5b7c5")
        emit(f'<g data-panel="section" transform="translate({x-112} {y})">')
        target(i, "select", "Sélectionner " + n["name"])
        emit(
            f'<rect width="224" height="{164 if interactive else 134}" rx="9" stroke="{border}" stroke-width="{2.6 if active else 1.3}" fill="white"/>'
        )
        emit(
            f'<path d="M2 28V10Q2 2 10 2H214Q222 2 222 10V28Z" fill="{"#dcf5f2" if active else "#edf3f7"}"/>'
        )
        display_name = short(n["name"], 18 if crit else 21)
        text(10, 19, display_name, 12 if len(display_name) > 17 else 13, dark, 700, cap=186 if crit else 203)
        if crit:
            text(213, 19, "★", 15, red, 700, "end")
        if r:
            for side, mark, yy, color in [("a", "A", 47, red), ("r", "R", 69, "#895700")]:
                b = r[side]
                text(10, yy, mark, 12, color, 700)
                text(26, yy, f"Ø{b['di']:g}/{b['de']:g}", 12, color, 700, cap=55)
                flow_label = (
                    (fmt(r["draw"], 3) + " l/s" if r["draw"] else "—")
                    if side == "a"
                    else fmt(r["q"], 1) + " l/h"
                )
                text(143, yy, flow_label, 11.5, dark, 600, "end", cap=60)
                v = b["vp"] if side == "a" else b["v"]
                bad = (
                    (v is not None and v > n["vmax"] + EPS)
                    if side == "a"
                    else (
                        (v < 0.20 - EPS or v > 0.50 + EPS)
                        if len(leaves[i]) == 1
                        else return_too_fast(v)
                    )
                )
                text(
                    215,
                    yy,
                    (fmt(v, 3) + " m/s") if v is not None else "—",
                    11.5,
                    red if bad else dark,
                    700,
                    "end",
                    cap=68,
                )
            text(10, 89, "Aller en circulation", 11, muted)
            text(214, 89, fmt(r["a"]["v"], 3) + " m/s", 11.5, muted, 600, "end")
            text(10, 106, "Retour  " + fmt(r["r"]["t1"], 1) + " °C", 11, muted)
        else:
            for s, mark, yy, col in [("a", "Aller", 47, red), ("r", "Retour", 68, "#895700")]:
                text(10, yy, PIPE_LABEL[s] + "  " + short(pipe_name(n[s]), 15), 12, col, 700)
            text(10, 88, "Saisie • calcul suspendu", 11, "#92470c", 700)
            text(10, 106, "BECS  " + (fmt(n["q"], 1) + " l/h" if n["q"] else "auto"), 11, muted)
        text(
            214,
            106,
            short(n["a"]["mat"] if n["a"]["mat"] == n["r"]["mat"] else "Mixte", 15),
            11,
            muted,
            600,
            "end",
        )
        # Une ligne de longueurs par carte, y compris les collecteurs intermédiaires.
        for side, cx, color in [("a", 56, red), ("r", 166, "#895700")]:
            text(cx, 125, PIPE_LABEL[side] + " " + length_m(n, side), 10.5, color, 700, "middle", cap=106)
        emit("</g>")
        if interactive:
            for cmd, label, left, w in [
                ("extend", "Prolonger", 6, 81),
                ("parallel", "En parallèle", 90, 94),
                ("delete", "Supprimer", 187, 31),
            ]:
                target(i, cmd, label + " · " + n["name"])
                emit(
                    f'<rect x="{left}" y="132" rx="5" width="{w}" height="26" fill="{"#ffebeb" if cmd=="delete" else "#e8f1f5"}"/>'
                )
                if cmd == "delete":
                    emit(
                        '<path transform="translate(0 18)" d="M196 122H209 M200 120H205 M198 124L199 133H206L207 124 M202.5 124V131" fill="none" stroke="#b6192d" stroke-width="1.5"/>'
                    )
                else:
                    text(left + w / 2, 149, "+ " + label, 11, dark, 700, "middle")
                emit("</g>")
        emit("</g>")

    # Le retour coupe les départs avec un pont blanc, sans connexion hydraulique.
    def bus(kids, origin, y):
        xs = [coords[c] for c in kids]
        a0, a1 = min(origin - 30, min(xs) - 30), max(origin - 30, max(xs) - 30)
        b0, b1 = min(origin + 30, min(xs) + 30), max(origin + 30, max(xs) + 30)
        line(f"M{a0} {y}H{a1}")
        line(f"M{b0} {y+42}H{b1}", True)
        for c in kids:
            x = coords[c]
            dot(x - 30, y, red)
            dot(x + 30, y + 42, gold)

    def crossing(x, y):
        emit(f'<path d="M{x} {y-8}v16" stroke="white" stroke-width="10"/>')
        emit(f'<path d="M{x} {y-8}v16" stroke="{gold}" stroke-width="4"/>')

    for i in reversed(order):
        if children[i]:
            coords[i] = (coords[children[i][0]] + coords[children[i][-1]]) / 2
    bus(starts, 121, base)
    line(f"M91 {base+42}H151", True)
    # Production et circulateur commun.
    emit(
        f'<g transform="translate(24 {base-93})"><title>Production ECS</title>'
        '<rect width="86" height="163" rx="34" fill="url(#tank)" stroke="#931126" stroke-width="1.6"/>'
    )
    text(43, 48, "Production", 13, "white", 700, "middle")
    text(43, 67, "ECS", 16, "white", 700, "middle")
    emit(
        '<circle cx="43" cy="106" r="13" fill="white" stroke="#394857" stroke-width="2"/><path d="M43 106l6 -7" stroke="#18283b" stroke-width="2"/>'
    )
    text(43, 139, fmt(p["start"], 1) + " °C", 12, "white", 700, "middle")
    emit("</g>")
    emit(
        f'<g transform="translate(169 {base+42})"><title>Circulateur de bouclage</title><circle r="17" fill="#ffffff" stroke="{dark}" stroke-width="2"/><path d="M-12 0L9 -10V10Z" fill="{dark}"/></g>'
    )
    text(
        169,
        base + 78,
        fmt(d["hmt"]) + " mCE" if d and d["hmt"] is not None else "HMT à vérifier",
        11,
        dark,
        700,
        "middle",
    )
    text(167, base + 24, fmt(d["total"], 1) + " l/h" if d else "Circulateur", 12, dark, 700, "middle")
    if not single_return(p):
        # Organe commun, après la réunion des retours et avant le circulateur.
        emit(f'<g transform="translate(268 {base+42})"><title>Réglage du retour général</title>'
             f'<path d="M-11 -9V9L11 -9V9Z" fill="white" stroke="{dark}" stroke-width="2"/>'
             f'<path d="M0 0v-15m-6 0h12" stroke="{dark}" stroke-width="2"/></g>')
        text(268, base+66, "Retour général", 10, dark, 700, "middle")
    if header:
        card(header, 123, base - 346)
        text(15, base - 156, "COLLECTEUR" if len(slots)>1 else "TRONÇON EN SÉRIE", 11, muted, 700)
        text(15, base - 136, "Aller ECS   " + length_m(N[header], "a"), 12, red, 700)
        text(15, base - 117, "Retour BECS   " + length_m(N[header], "r"), 12, "#895700", 700)
        text(155, base - 156, str(len(slots))+" boucle(s)", 11, muted)
    else:
        text(24, base - 211, "DÉPART PRODUCTION", 12, muted, 700)
        text(24, base - 185, str(len(slots)) + " boucle(s)", 15, dark, 700)
    for i in order:
        if i == header:
            continue
        x = coords[i]
        y = base - (depth[i] - 1) * 234
        left, right = x - 30, x + 30
        n = N[i]
        target(
            i,
            "select",
            "Tronçon "
            + n["name"]
            + " · "
            + "Aller ECS " + length_m(n, "a")
            + " / Retour BECS " + length_m(n, "r"),
            region=(
                min(x - 112, coords[leaves[i][0]] - 36),
                y - 248,
                max(x + 112, coords[leaves[i][-1]] + 36),
                y + 52,
            ),
        )
        if children[i]:
            top = y - 234
            bus(children[i], x, top)
            line(f"M{left} {y}V{top}")
            line(f"M{right} {y+42}V{top+42}", True)
            if len(children[i]) > 1:
                emit(
                    f'<path d="M{left} {top+34}v16" stroke="white" stroke-width="10"/><path d="M{left} {top+34}v16" stroke="{red}" stroke-width="4"/>'
                )
            cy = top + 65
        else:
            top = y - 168
            cy = y - 346
            line(f"M{left} {y}V{top}")
            line(f"M{left} {top}H{right}V{y+42}", True)
            count = sum(n["fixtures"].values())
            for j in range(min(count, 3)):
                yy = top + 27 + j * 25
                line(f"M{left} {yy}h-36", thin=True)
                dot(left - 36, yy, dark)
            text(left - 35, top + 99, str(count) + " app.", 11, muted, 600, "middle")
            emit(
                f'<path d="M{right-6} {top+38}l6 12 6 -12Z" fill="{gold}"/>'
            )
            v = n["valve"]
            tint = dark if v["kind"] != MISSING else "#8b9ba8"
            emit(
                f'<g transform="translate({right} {y-43})"><title>Vanne de retour • {esc(v["kind"]+" "+v["name"])}</title><path d="M-9 -11H9L-9 11H9Z" fill="white" stroke="{tint}" stroke-width="2"/><path d="M0 0h15m0 -6v12" fill="none" stroke="{tint}" stroke-width="2"/></g>'
            )
            text(
                right + 21,
                y - 40,
                ("À saisir" if v["kind"] == MISSING else ("Stat." if v["kind"] == STAT else "Therm.")),
                10,
                tint,
                700,
            )
        crossing(right, y)
        emit("</g>")
        card(i, x, cy)
    # Accessoires regroupés par sens. Les désignations et Kv sont consultables au survol.
    for i in order:
        for s, side in enumerate(SIDES):
            items = [a for a in N[i]["equipment"] if a["side"] == side]
            b = N[i][("a", "r")[s]]
            if not items and not fitting_count(b):
                continue
            x = 218 if i == header else coords[i] + (30 if s else -30)
            y = (
                base + s * 42
                if i == header
                else base - (depth[i] - 1) * 234 + (22 if s else (-12 if children[i] else -102))
            )
            details = [f"{e['count']} × {e['name']} ({device_description(e)})" for e in items]
            details.extend(
                f"{f['qty']} × {FITTINGS[key][0]} (ζ {f['coef']:g})"
                for key, f in b["fittings"].items()
                if f["qty"]
            )
            if i in rows:
                calc = rows[i][("a", "r")[s]]
                details.append(
                    "Raccords et accessoires " + fmt(calc["devices"] + calc["fit_loss"], 4) + " kPa"
                )
            info = " • ".join(details)
            target(i, "select", side + " · " + info, region=(x - 25, y - 12, x + 25, y + 12))
            emit(f'<circle cx="{x}" cy="{y}" r="10" fill="white" stroke="{dark}" stroke-width="1.6"/>')
            text(x, y + 3.5, sum(a["count"] for a in items) + fitting_count(b), 10, dark, 700, "middle")
            emit("</g>")
    text(
        width - 14,
        height - 13,
        "ALLER ECS     /     RETOUR BECS     •     Ø INT./EXT. EN MM",
        10,
        muted,
        700,
        "end",
    )
    emit("</svg>")
    return "".join(out)


def map_defaults(p):
    """Données minimales du panneau, sans exposer de projet éditable au navigateur."""
    N, children, order, _, leaves = effective_network(p)
    return {
        i: dict(
            name=n["name"],
            up=n["parent"],
            parent=N[n["parent"]]["name"] if n["parent"] else "Production",
            kids=[N[j]["name"] for j in children[i]],
            common_auto=p["mode"] == CALC and len(leaves[i]) > 1,
            q=n["q"],
            draw=n["draw"],
            fixtures=n["fixtures"],
            count=sum(n["fixtures"].values()),
            equipment=len(n["equipment"]),
            ends=len(n["ends"]),
            valve=n["valve"]["kind"],
            **{
                s: dict(
                    L=n[s]["L"],
                    thermal=n[s]["thermal"],
                    ul_input=n[s]["ul_input"],
                    insulation=n[s]["insulation"],
                    conductivity=n[s]["conductivity"],
                    fittings=n[s]["fittings"],
                    skip_margin=n[s]["skip_margin"],
                    size=n[s]["size"],
                    mat=n[s]["mat"],
                    options=list(dict.fromkeys([AUTO, *labels(n[s]["mat"]), n[s]["size"]])),
                )
                for s in ("a", "r")
            },
        )
        for i, n in N.items()
    }


def map_command(study, event):
    """Appliquer une seule édition sur une copie. Conserver les identifiants des autres branches."""
    p = deepcopy(study)
    nodes = p["nodes"]
    N, kids, _, _, leaves = hierarchy(nodes)
    i = event.get("id")
    op = event.get("op")
    require(isinstance(i, str) and i in N, "Sélection expirée.")
    n = N[i]
    common_auto = p["mode"] == CALC and len(leaves[i]) > 1
    parent = n["parent"]
    require(op in ("edit", "parallel", "extend", "delete", "copy"), "Commande inconnue.")
    if op == "delete":
        require(len(nodes) > 1, "Conserver au moins un tronçon.")
        require(event.get("accept") is True, "Confirmation de suppression requise.")
        for c in kids[i]:
            N[c]["parent"] = parent
        nodes.remove(n)
        selected = parent or (kids[i] or [nodes[0]["id"]])[0]
    else:

        def number(key, limit):
            v = event.get(key)
            require(
                type(v) in (float, int) and math.isfinite(v) and 0 <= v <= limit,
                "Valeur numérique invalide pour " + key + ".",
            )
            return float(v)

        if op == "edit":
            new = n
        else:
            require(len(nodes) < 300, "Le réseau est limité à 300 tronçons.")
            if op == "copy":
                new = deepcopy(n)
                new["id"] = uid()
                for e in new["equipment"] + new["ends"]:
                    e["id"] = uid()
            else:
                new = segment("", i if op == "extend" else parent)
                for side in ("a", "r"):
                    new[side] = deepcopy(n[side])
                    new[side]["zeta"] = 0.0
                    new[side]["skip_margin"] = False
                    for fit in new[side]["fittings"].values():
                        fit["qty"] = 0
                    if p["mode"] == CALC:
                        new[side]["size"] = AUTO
                if op == "extend" and not kids[i]:
                    require(event.get("transfer") is True, "Confirmer le déplacement de la fin de boucle.")
                    new["valve"], n["valve"] = n["valve"], valve()
                    new["q"], n["q"] = n["q"], 0.0
                    if event.get("move") is True:
                        new["fixtures"] = deepcopy(n["fixtures"])
                        new["ends"], n["ends"] = n["ends"], []
                        new["draw"], new["min_a"] = n["draw"], n["min_a"]
            nodes.append(new)
        name = event.get("name")
        require(isinstance(name, str) and 0 < len(name.strip()) <= 300, "Saisir un nom de tronçon.")
        new["name"] = name.strip()
        for side in ("a", "r"):
            b = new[side]
            b["L"] = number(side, 10000)
            if op == "edit":
                if not common_auto:
                    size = event.get(side + "size")
                    require(size in [AUTO, *labels(b["mat"]), b["size"]], "Tube indisponible.")
                    b["size"] = size
                if side + "_thermal" in event:
                    pre = side + "_"
                    b["thermal"] = event[pre + "thermal"]
                    require(b["thermal"] in ISO_OPTIONS, "Isolation inconnue.")
                    if b["thermal"] == ISO_UL:
                        b["ul_input"] = number(pre + "ul_input", 100)
                    elif b["thermal"] == ISO_PHYS:
                        b["insulation"] = number(pre + "insulation", 500)
                        b["conductivity"] = number(pre + "conductivity", 2)
                    b["skip_margin"] = event[pre + "skip_margin"]
                    for key, f in b["fittings"].items():
                        qty = number(pre + key, 1e5)
                        require(qty.is_integer(), "La quantité doit être entière.")
                        f.update(qty=int(qty), coef=number(pre + key + "_z", 1e4))
        if op == "edit":
            new["draw"] = number("draw", 1e7)
            if not common_auto:
                new["q"] = number("q", 1e6)
        if op in ("edit", "parallel", "extend") and "fixtures" in event:
            require(
                isinstance(event["fixtures"], dict) and set(event["fixtures"]) == set(APPS),
                "Liste des appareils invalide.",
            )
            require(op != "extend" or kids[i], "Vérifier le transfert des appareils.")
            new["fixtures"] = deepcopy(event["fixtures"])
            if op != "edit":
                new["draw"] = number("draw", 1e7)
                new["q"] = number("q", 1e6)
        selected = new["id"]
    if op != "edit" or N[i]["fixtures"] != next(t["fixtures"] for t in study["nodes"] if t["id"] == i):
        p["terminals_ok"] = False
    validate_schema(p)
    hierarchy(nodes)
    return p, selected


MAP_HTML = """
<section id="hydro">
 <div class="tools">
  <strong>Synoptique</strong>
  <button id="edit" title="Saisie rapide du tronçon sélectionné">Modifier</button>
  <button id="copy" title="Copier les données locales en parallèle">Dupliquer</button>
  <button id="undo">Annuler</button>
  <span class="space"></span>
  <button id="less" aria-label="Réduire">−</button><button id="fit" title="Adapter à la largeur">Ajuster</button><button id="more" aria-label="Agrandir">+</button>
  <button id="overview">Vue globale</button><button id="focusNode">Centrer</button>
 </div>
 <div class="key"><b class="red">━ Aller ECS</b><b class="yellow">┅ Retour BECS</b><span>Ø intérieur / extérieur en mm</span><span>★ Boucle déterminante</span></div>
 <div class="screen"><div id="canvas"></div></div>
 <div id="note" role="status"></div>
 <div id="veil" hidden>
  <form id="box">
   <h3 id="title"></h3><div id="explain"></div><div id="inputs"></div>
   <div id="alert" role="alert"></div>
   <div class="end"><button type="button" id="cancel">Fermer</button><button type="submit" id="submit"></button></div>
  </form>
 </div>
</section>
"""
MAP_CSS = """
#hydro{background:white;color:#163047;font:14px/1.35 Arial,sans-serif;position:relative;border:1px solid #c9d6df;border-radius:12px;overflow:hidden}
*{box-sizing:border-box}
.tools,.key,.end{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.tools{padding:10px 12px 6px}
.tools strong{font-size:17px;margin-right:8px}
.space{flex:1}
button,input,select{font:inherit;border:1px solid #c7d4df;border-radius:6px;color:#163047;background:white;min-width:0;padding:7px 10px}
button{font-weight:600;cursor:pointer;font-size:13px}
button:hover{background:#e8f4f4;border-color:#22848b}
button:disabled{opacity:.42;cursor:default}
button:focus-visible,input:focus,select:focus{outline:2px solid #00868a}
#edit,#submit{background:#096d70;color:white;border-color:#096d70}
#submit.danger{background:#b2152f;border-color:#b2152f}
.key{padding:4px 13px 10px;gap:5px 18px;font-size:12px;color:#476176}
.red{color:#bb1e30}.yellow{color:#845b00}
.screen{overflow:auto;max-height:560px;border-block:1px solid #dde7ed;overscroll-behavior-x:contain}
svg{display:block;max-width:none;user-select:none;margin:0 auto}
g[data-action]{cursor:pointer}
g[data-action]:hover>rect,g[data-action]:focus>rect{stroke:#087579;stroke-width:2;fill:#edfafa}
g[data-action=delete]:hover>rect{fill:#ffced1;stroke:#b2152f}
g[data-action]:hover>path{filter:brightness(.85)}
#note{font-size:13px;background:#f3f8fa;color:#214258;padding:9px 13px;overflow-wrap:anywhere}
#veil[hidden]{display:none}
#veil{position:absolute;inset:0;background:#101e3466;display:flex;align-items:center;justify-content:center;z-index:5;padding:10px}
#box{background:white;padding:18px;border-radius:12px;width:min(470px,100%);box-shadow:0 12px 32px #112c4430;max-height:100%;overflow:auto}
h3{margin:0 0 8px;font-size:18px;overflow-wrap:anywhere}
#explain{font-size:13px;color:#41596b;white-space:pre-line;overflow-wrap:anywhere}
#inputs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:12px 0}
label{display:flex;flex-direction:column;gap:4px;font-size:13px;font-weight:600}
.wide{grid-column:span 2}
label.tick{display:block;font-weight:400}
input,select{width:100%;font-size:14px;font-weight:400}
input[type=checkbox]{width:auto;margin:0 7px 0 0}
.end{justify-content:flex-end}
.appliances{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin-top:8px}
summary{font-size:13px;font-weight:600;cursor:pointer;color:#096d70}
#alert{color:#ae1631;font-size:13px;margin:8px 0}
"""
MAP_CSS += """
#hydro{background:#132438;color:#f0f7ff;border:1px solid #213b55;border-radius:15px;font:14px/1.4 "Source Sans 3",system-ui,sans-serif;container-type:inline-size}
.tools{background:#14273b;padding:13px 15px;gap:7px}
.tools strong{font-size:17px;letter-spacing:-.35px}
.tools button{color:#e1ebf5;background:#243d56;border-color:#2d4963;padding:7px 10px;font-size:12px;border-radius:7px}
.tools button:hover{background:#355673;color:white}
.tools #edit{background:#51ddc3;color:#0e3741;border-color:#51ddc3}
.tools #more,.tools #less{font-size:17px;line-height:16px;min-width:30px}
#note{padding:11px 16px;font-size:13px;background:#192f45;color:#c7daeb}
.key{padding:10px 16px;color:#b7cde0;background:#14273b;gap:6px 16px}
.key .red{color:#ff8188}.key .yellow{color:#ffd26e}
.screen{background:#102135;border-color:#2a4057;max-height:clamp(360px,55vh,620px);min-height:370px;display:grid;align-items:center;scrollbar-color:#516e88 #132438}
#box{color:#152c43}
#canvas svg>rect[fill="white"]{fill:#102135}
svg #grid path{stroke:#20364c}
svg [fill="#172e41"]{fill:#e2eefb}
svg [stroke="#172e41"]{stroke:#dfebf7}
svg [stroke="white"]{stroke:#102135}
svg [fill="#506678"],svg [fill="#8b9ba8"]{fill:#afc6db}
svg [stroke="#a5b7c5"]{stroke:#3d5974}
svg [fill="#ce2332"]{fill:#ff8087}
svg [stroke="#ce2332"]{stroke:#ff6975}
svg [stroke="#d5333d"]{stroke:#ff7984}
svg [fill="#895700"],svg [fill="#926310"],svg [fill="#92470c"]{fill:#ffcf77}
svg [fill="#e7aa09"]{fill:#ffc557}
svg [stroke="#e7aa09"]{stroke:#ffc557}
svg [fill="#edf3f7"]{fill:#263e56}
svg [fill="#dcf5f2"]{fill:#145452}
svg [stroke="#007d82"]{stroke:#49ddc3}
svg [data-panel] rect[fill="white"]{fill:#172d42}
svg g[data-action=select]:hover>rect,svg g[data-action=select]:focus>rect{fill:#1b3d51;stroke:#42d7bb}
svg [fill="#e8f1f5"]{fill:#29465f}
svg [fill="#ffebeb"]{fill:#4b3040}
svg [stroke="#b6192d"]{stroke:#ff97a3}
svg g[data-action=parallel]:hover>rect,svg g[data-action=extend]:hover>rect,svg g[data-action=parallel]:focus>rect,svg g[data-action=extend]:focus>rect{fill:#116f72}
svg g[data-action=delete]:hover>rect{fill:#7b293e}
svg g:not([data-panel])>path[fill="white"]{fill:#132438}
svg g>circle[fill="#ffffff"]{fill:#132438}
#veil{background:#091728b0}
#veil input,#veil select,#veil button{font-size:14px}
@container(max-width:820px){.tools strong{width:100%;margin-bottom:3px}.tools{gap:4px;padding:10px}.tools button{padding:6px 8px}.key{gap:4px 13px}}
@container(max-width:570px){.tools .space{display:none}.tools strong{width:auto}.screen{min-height:270px;max-height:395px}.key{font-size:11px}#inputs{gap:8px}#box{padding:12px}.tools{padding:9px}.tools button{font-size:11px}}
@media(max-height:850px){.tools{padding-block:8px}.key{padding-block:5px}#note{padding-block:8px}}
@container(min-width:730px) and (max-width:820px){.tools strong{width:auto}}
"""
MAP_JS = r"""
export default function({data,parentElement,setTriggerValue}) {
 const el = s => parentElement.querySelector(s);
 const root=el('#hydro'), canvas=el('#canvas'), frame=el('.screen'), tools=el('.tools');
 const previous=root.view || {};
 const changed=previous.id !== data.selected || previous.project !== data.project;
 const view=root.view={id:data.selected,project:data.project,z:previous.z||0};
 // Le SVG est entièrement construit côté serveur. Les libellés sont échappés en Python.
 canvas.innerHTML=data.svg;
 root.setAttribute("aria-label","Synoptique interactif de bouclage ECS");
 for(const t of canvas.querySelectorAll("text[data-max-width]")){
   const max=Number(t.dataset.maxWidth);
   if(max>0&&t.getComputedTextLength()>max){t.setAttribute("textLength",String(max));t.setAttribute("lengthAdjust","spacingAndGlyphs")}
 }
 const svg=el('svg'), W=svg.viewBox.baseVal.width, H=svg.viewBox.baseVal.height;
 const selected=data.nodes[data.selected];
 let pending=false;
 function send(op,id,values={}) {
   if(pending)return;
   pending=true;
   el('#note').textContent="Actualisation du réseau…";
   setTriggerValue('command',{op,id,revision:data.revision,...values});
 }
 function center(){
   const obj=Array.from(svg.querySelectorAll('[data-action=select]')).find(e=>e.dataset.id===data.selected && e.querySelector('rect'));
   if(!obj)return;
   const box=obj.getBoundingClientRect(), r=frame.getBoundingClientRect();
   frame.scrollLeft+=box.left-r.left-(r.width-box.width)/2;
   frame.scrollTop+=box.top-r.top-(r.height-box.height)/2;
   if(!data.nodes[data.selected].up)frame.scrollTop=frame.scrollHeight;
 }
 function zoom(z){
   view.z=z;
   const k=z || Math.min(1.12,Math.max(.76,Math.min((frame.clientWidth-2)/W,(Math.max(370,Math.min(620,window.innerHeight*.55))-4)/H < .76 ? 1.12 : (Math.max(370,Math.min(620,window.innerHeight*.55))-4)/H)));
   svg.style.width=(W*k)+'px'; svg.style.height=(H*k)+'px';
   el('#fit').textContent=Math.round(k*100)+' %';
   return k;
 }
 let k=zoom(view.z);
 const resize=new ResizeObserver(()=>{if(frame.clientWidth>0)k=zoom(view.z)});
 resize.observe(frame);
 el('#less').onclick=()=>{k=zoom(Math.max(.24,k/1.2));center()};
 el('#more').onclick=()=>{k=zoom(Math.min(2.5,k*1.2));center()};
 el('#fit').onclick=()=>{k=zoom(Math.max(.1,Math.min(1.12,(frame.clientWidth-2)/W)));center()};
 el('#overview').onclick=()=>{k=zoom(Math.min(1.12,(frame.clientWidth-2)/W,552/H));};
 el('#focusNode').onclick=()=>{if(k<.73)k=zoom(0);center()};
 el('#undo').disabled=!data.undo;
 el('#undo').onclick=()=>send('undo',data.selected);
 el('#undo').title="Annuler la dernière modification du schéma, avant toute nouvelle saisie";
 el('#note').textContent=selected.name+"  •  Alimenté par "+selected.parent+"  •  "+(data.valid?"Clique sur une carte pour la sélectionner. Un second clic ouvre la saisie rapide.":"Calcul suspendu. Compléter les données signalées en haut de page.");
 el('#veil').hidden=true;
 const modal=el('#veil'), box=el('#box');
 const close=()=>{modal.hidden=true;frame.inert=tools.inert=false};
 close();
 el('#cancel').onclick=close;
 modal.onkeydown=e=>{if(e.key==='Escape')close()};
 modal.onclick=e=>{if(e.target===modal)close()};
 function dialog(op,id){
   const n=data.nodes[id], fields=el('#inputs'), submit=el('#submit');
   const kids=n.kids.length, end=op==='extend'&&!kids;
   const del=op==='delete', edit=op==='edit';
   const title={delete:"Supprimer",extend:"Prolonger",parallel:"Ajouter en parallèle",copy:"Dupliquer",edit:"Modifier"};
   let info="";
   if(del){
     info="Ce tronçon et ses données locales seront retirés ("+n.count+" appareils, "+n.ends+" antennes, "+n.equipment+" lignes d’accessoires).";
     if(kids)info+="\nLes branches "+n.kids.join(", ")+" seront raccordées à "+n.parent+". Les longueurs ne sont pas additionnées. Vérifier les débits et les raccordements.";
     if(Object.keys(data.nodes).length===1) info="Le réseau doit conserver au moins un tronçon.";
   }
   if(op==='parallel') info="Nouvelle branche alimentée par "+n.parent+", comme "+n.name+".";
   if(op==='extend')info="Le nouveau tronçon partira de l’extrémité de "+n.name+"."+(end?" La vanne terminale et le débit de boucle seront transférés à la nouvelle extrémité.":" Les autres branches restent raccordées.");
   if(op==='copy')info="Copie en parallèle des seules données locales, y compris les appareils, les accessoires et les réglages. Vérifier les valeurs reprises.";
   if(edit)info=n.common_auto?"Collecteur automatique. Le débit BECS est la somme des débits des boucles desservies.":"Ø intérieur / extérieur en mm. En dimensionnement, laisser 0 pour un débit de bouclage automatique.";
   if(!del)info+="\nSaisir chaque trajet séparément. Aller ECS vers les robinets, retour BECS vers la production. Ne pas additionner les deux longueurs.";
   if(op==='parallel'||op==='extend')info+="\nVérifier les longueurs préremplies. Matériaux et isolation repris. "+(data.auto?"Diamètres automatiques.":"Diamètres repris à vérifier.")+" Compléter les données dans Tronçons.";
   el('#title').textContent=title[op]+" · "+n.name;
   el('#explain').textContent=info;
   fields.replaceChildren();
   el('#alert').textContent="";
   let controls={};
   function field(key,label,value,type='text',options=[]){
     const l=document.createElement('label'), c=document.createElement(type==='select'?'select':'input');
     l.textContent=label;
     if(type==='select'){
       options.forEach(s=>c.add(new Option(s,s)));
     } else c.type=type;
     if(type==='checkbox'){l.className='tick wide'; c.checked=value;l.prepend(c)}
     else{c.value=value;c.required=true;l.append(c)}
     if(type==='number'){c.min=0;c.step='any'}
     if(key==='name'){c.maxLength=300;l.className='wide'}
     c.oninvalid=()=>{const group=c.closest('details'); if(group) group.open=true;};
     controls[key]=c;fields.append(l);
   }
   if(!del){
     const used=Object.values(data.nodes).map(r=>r.name.trim().toLowerCase());
     let idx=1;while(used.includes('tr'+idx))idx++;
     field('name',"Nom du tronçon",edit?n.name:'TR'+idx);
     field('a','Longueur aller ECS (m)',n.a.L,'number');
     field('r','Longueur retour BECS (m)',n.r.L,'number');
     for(const side of ['a','r']){controls[side].min='0.001';controls[side].max='10000'}
     if(edit && !n.common_auto){
        field('asize','Aller ECS · '+n.a.mat,n.a.size,'select',n.a.options);
        field('rsize','Retour BECS · '+n.r.mat,n.r.size,'select',n.r.options);
        field('q','Débit BECS (l/h)',n.q,'number');
     }
     if(edit)field('draw','Puisage de projet (l/s) · 0 = auto',n.draw,'number');
     if(edit && n.common_auto){
        controls.draw.parentElement.className='wide';
     }
     if(edit || op==='parallel' || (op==='extend' && kids)){
       if(!edit){
         field('draw','Puisage de projet (l/s)',0,'number');
         field('q','Débit BECS (l/h)',0,'number');
       }
       const details=document.createElement('details'), summary=document.createElement('summary');
       details.className='wide';
       summary.textContent='Total des appareils desservis (aval compris)'+(edit?' ('+n.count+')':' • à renseigner si puisage automatique');
       details.append(summary);
       const grid=document.createElement('div');grid.className='appliances';details.append(grid);
       fields.append(details);
       Object.entries(n.fixtures).forEach(([name,qty])=>{
         const key='dev_'+name;
         field(key,name,edit?qty:0,'number');
         const c=controls[key];c.step=1;c.max=100000;
         grid.append(c.parentElement);
       });
     }
     if(edit)for(const side of ['a','r']){
       const tube=n[side], pre=side+'_';
       const details=document.createElement('details'), summary=document.createElement('summary');
       details.className='wide';
       summary.textContent=(side==='a'?'Aller ECS':'Retour BECS')+' • isolation, coudes et tés';
       details.append(summary);
       const grid=document.createElement('div');grid.className='appliances';details.append(grid);
       fields.append(details);
       function put(key,title,value,type='number',options=[]){
          field(pre+key,title,value,type,options);
          const c=controls[pre+key];
          grid.append(c.parentElement);
          return c;
       }
       const mode=put('thermal','Isolation',tube.thermal,'select',data.iso);
       mode.parentElement.className='wide';
       const u=put('ul_input','Ul du tube isolé (W/m·K)',tube.ul_input);
       u.parentElement.className='wide';u.max=100;
       const t=put('insulation','Épaisseur (mm)',tube.insulation);t.max=500;
       const k=put('conductivity','λ isolant (W/m·K)',tube.conductivity);k.max=2;
       function update(){
          for(const input of [t,k,u]){
             const show=input===u?mode.value===data.iso[data.iso.length-1]:mode.value===data.iso[0];
             input.disabled=!show;input.parentElement.style.display=show?'flex':'none';
          }
       }
       mode.onchange=update;update();
       const note=document.createElement('div');note.className='wide';
       note.textContent='Quantités et ζ unitaires • vérifier les valeurs fabricant, en particulier le trajet dans les tés.';
       grid.append(note);
       for(const [key,title] of Object.entries(data.fitNames)){
          const f=tube.fittings[key];
          const qt=put(key,title,f.qty);qt.step=1;qt.max=100000;
          const coef=put(key+'_z','ζ unitaire',f.coef);coef.max=10000;
       }
       put('skip_margin','Exclure la majoration de '+data.margin+' % sur ce tube',tube.skip_margin,'checkbox');
     }
     if(end)field('move','Reprendre le total des appareils et transférer les antennes en bout de ligne avec les données de puisage',true,'checkbox');
   }
   submit.textContent=del?"Confirmer la suppression":edit?"Appliquer":"Créer le tronçon";
   submit.className=del?'danger':'';
   submit.disabled=del?Object.keys(data.nodes).length===1:!edit&&Object.keys(data.nodes).length>=300;
   if(!del && submit.disabled)el('#alert').textContent="Limite de 300 tronçons atteinte.";

   box.onsubmit=e=>{
     e.preventDefault();
     const obj={accept:del,transfer:end};
     for(const [key,c] of Object.entries(controls))if(!c.disabled)obj[key]=c.type==='checkbox'?c.checked:c.type==='number'?c.valueAsNumber:c.value.trim();
     if(edit)for(const side of ['a','r']){
        const pre=side+'_';
        const bad=Object.keys(data.fitNames).find(x=>obj[pre+x]>0 && !(obj[pre+x+'_z']>0));
        const wrong=bad?pre+bad+'_z':obj[pre+'ul_input']===0?pre+'ul_input':obj[pre+'conductivity']===0?pre+'conductivity':null;
        if(wrong){
          const c=controls[wrong];c.closest('details').open=true;c.focus();
          el('#alert').textContent="Indiquer une valeur strictement positive pour ce champ.";return;
        }
     }
     for(const key of Object.keys(obj)){
       if(key.startsWith('dev_')){
         if(!obj.fixtures)obj.fixtures={};
         obj.fixtures[key.slice(4)]=obj[key];delete obj[key];
       }
     }
     if(!del&&(!obj.name||Object.entries(data.nodes).some(([j,m])=>(!edit||id!==j)&&m.name.trim().toLowerCase()===obj.name.toLowerCase()))){
       el('#alert').textContent="Donner un nom unique au tronçon.";return;
     }
     close();send(op,id,obj);
   };
   frame.inert=tools.inert=true;modal.hidden=false;box.scrollTop=0;
   if(window.innerHeight<root.clientHeight+350)root.scrollIntoView({block:'center',behavior:'instant'});
   (del?el('#cancel'):controls.name).focus({preventScroll:true});
 }
 el('#edit').onclick=()=>dialog("edit",data.selected);
 el('#copy').onclick=()=>dialog("copy",data.selected);
 function act(e){
   const item=e.target.closest('g[data-action]'); if(!item)return;
   const {action,id}=item.dataset;
   if(action==='select'){
     if(id===data.selected)dialog("edit",id);else send('select',id);
   } else dialog(action,id);
 }
 svg.onclick=act;
 svg.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act(e)}};
 const raf=requestAnimationFrame(()=>{if(changed)center()});
 return ()=>{resize.disconnect();cancelAnimationFrame(raf)};
}
"""


def diagnostics(p):
    """Contrôles disponibles même avant la saisie des longueurs."""
    N, ch, order, paths, leaves = effective_network(p)
    data = []
    for i in order:
        n = N[i]
        r = n["r"]
        di = (
            (r["di"] if r["di"] > 0 else None)
            if r["size"] == FREE
            else labels(r["mat"]).get(r["size"], (None, None))[0]
        )
        subtotal = sum(N[c]["q"] for c in ch[i]) if ch[i] and all(N[c]["q"] > 0 for c in ch[i]) else None
        data.append(
            {
                "Repère": n["name"],
                "BECS saisi l/h": n["q"] or None,
                "Somme filles l/h": subtotal,
                "Écart l/h": n["q"] - subtotal if n["q"] and subtotal else None,
                "V saisie m/s": round(speed(n["q"], di), 4) if n["q"] > 0 and di else None,
            }
        )
    return data


# Navigation à usage unique après le rendu des champs. Aucune valeur de
# l'étude n'est passée au JavaScript. Le seul sélecteur dynamique est un jeton interne.
NAV_JS = r"""
export default function({data,parentElement}) {
  const selector=".st-key-"+data.anchor;
  const doc=parentElement.ownerDocument || document;
  let timer=0, stop=false, attempts=0, lastAction=0;
  const visible=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
  function retry(delay=70){
    if (!stop && ++attempts<=70) timer=setTimeout(run,delay);
  }
  function run(){
    if (stop) return;
    const mark=doc.querySelector(selector);
    if (!mark) return retry();
    const side=doc.querySelector('[data-testid="stSidebar"]');
    const onSide=mark.closest('[data-testid="stSidebar"]');
    const closed=!side || side.dataset.collapsed==="true" || side.getAttribute("aria-expanded")==="false" || side.getBoundingClientRect().right<=1;
    const open=doc.querySelector('[data-testid="stExpandSidebarButton"],[data-testid="stSidebarCollapsedControl"] button,[data-testid="collapsedControl"] button');
    const hide=doc.querySelector('[data-testid="stSidebarCollapseButton"] button,button[data-testid="stSidebarCollapseButton"]');
    const main=doc.querySelector('[data-testid="stMain"]');
    const overlay=side && main && (main.getBoundingClientRect().left < side.getBoundingClientRect().right-30);
    if(onSide && closed){
       if (open && visible(open) && !lastAction){lastAction=1;open.click();return retry(340)}
       return retry(90);
    }
    if(!onSide && !closed && overlay && hide && !lastAction){
       lastAction=1;hide.click();return retry(350);
    }
    const panel=mark.closest('[role="tabpanel"],[data-testid="stTabPanel"]');
    if(panel){
       const tabs=panel.closest('[data-testid="stTabs"]');
       const index=Array.from(tabs.querySelectorAll('[data-testid="stTabPanel"]')).indexOf(panel);
       const tab=tabs.querySelectorAll('[role="tab"]')[index];
       if(tab && tab.getAttribute("aria-selected")!=="true"){
          tab.click(); return retry(120);
       }
    }
    const box=mark.closest("details:not([open])");
    if(box){box.querySelector("summary")?.click();return retry(480)}
    if(!visible(mark))return retry();
    const control=mark.querySelector('input:not([type="hidden"]),textarea,select,[role="combobox"]') || mark.querySelector('button');
    if(!control && !data.back)return retry();
    if(data.back){
       const exp=mark.querySelector("details:not([open])");
       if(exp){exp.querySelector("summary")?.click();return retry(480)}
    }
    function position(){
       if(stop||!mark.isConnected)return;
       const place=(!data.back && mark.getBoundingClientRect().height>window.innerHeight-110)?
             (control.closest('[data-testid="stCheckbox"]')||control):mark;
       place.scrollIntoView({block:data.back?'start':'center',inline:'nearest',behavior:'instant'});
    }
    position();
    if(!data.back && !control.disabled) control.focus({preventScroll:true});
    timer=setTimeout(position,260);
  }
  timer=setTimeout(run,100);
  return ()=>{stop=true;clearTimeout(timer)};
}
"""


SECTION_JS = r"""
export default function({data,parentElement}) {
 const doc=parentElement.ownerDocument;
 let count=0,timer;
 const seek=()=>{
    const selector=data.area==="top"?".st-key-mast":data.area==="notes"?".st-key-note_list":".st-key-detailbox";
    const panel=doc.querySelector(selector);
    if(!panel){if(++count<30)timer=setTimeout(seek,100);return}
    if(data.area==="notes"){panel.querySelector("details:not([open]) summary")?.click()}
    else if(data.area!=="top"){
      const tab=[...panel.querySelectorAll('[role=tab]')].find(t=>t.innerText.trim()===data.area);
      if(!tab){if(++count<30)timer=setTimeout(seek,90);return}
      if(tab.getAttribute("aria-selected")!=="true")tab.click();
      tab.scrollIntoView({block:"nearest",inline:"nearest",behavior:"instant"});
    }
    const position=()=>panel.scrollIntoView({block:"start",behavior:"instant"});
    position();timer=setTimeout(position,270);
 };
 timer=setTimeout(seek,90);
 return ()=>clearTimeout(timer);
}
"""


def main():
    import streamlit as st

    st.set_page_config(page_title="HydroECS • RIHET", page_icon="💧", layout="wide")
    st.markdown(
        """<style>
    [data-testid=stAppViewContainer],.stApp{background:#f1f4f8;color:#142a40}
    .stApp{--text-color:#142a40;--background-color:#fff;--secondary-background-color:#f1f4f8;--primary-color:#c51131;--border-color:#dbe3eb;color-scheme:light}
    header[data-testid=stHeader]{background:#f1f4f8;height:2.5rem}
    [data-testid=stMainBlockContainer]{padding:2.9rem clamp(14px,2.4vw,48px) 4rem;max-width:1760px}
    [data-testid=stMainBlockContainer]>div[data-testid=stVerticalBlock]{gap:14px}
    [data-testid=stMain] button{transition:background .15s, border-color .15s}
    .st-key-mast,.st-key-steps,.st-key-guide,.st-key-detailbox,.st-key-note_list{background:#fff;border:1px solid #dfe6ee;border-radius:15px;box-shadow:0 2px 6px #19355104}
    .st-key-mast{padding:10px 18px;gap:8px}
    .hx-brand{display:flex;align-items:center;gap:16px;min-height:44px;font-family:Inter,Arial,sans-serif}
    .hx-logo{display:grid;place-items:center;overflow:hidden;height:39px;width:98px;flex-shrink:0}
    .hx-logo img{height:94px;max-width:none;transform:translateY(-27px) rotate(-90deg)}
    .hx-title{padding-left:16px;border-left:1px solid #d5dfe6;font-size:21px;font-weight:750;line-height:1.1;letter-spacing:-.7px;color:#162739}
    .hx-project{min-width:0;margin-left:10px;overflow:hidden;white-space:nowrap;line-height:1.45}
    .hx-project b{font-size:15px;color:#22374c;display:block;text-overflow:ellipsis;overflow:hidden}
    .hx-project small{font-size:12px;color:#617489}
    .st-key-mast [data-testid=stButton] button,.st-key-mast [data-testid=stDownloadButton] button,.st-key-guide button[kind=secondary],.st-key-detailbox button[kind=secondary]{border-radius:8px;border-color:#d2dde7;background:white;color:#1c344b}
    .st-key-mast button p,.st-key-guide button p{font-size:14px;font-weight:600;white-space:normal}
    .st-key-mast button:hover,.st-key-guide button[kind=secondary]:hover{border-color:#0a8c85!important;background:#f3fbfa!important;color:#096967!important}
    div.st-key-pdf_top button{background:#c11330!important;border-color:#c11330!important;color:white!important}
    .st-key-steps{padding:7px;gap:0}
    .st-key-steps [data-testid=stHorizontalBlock]{gap:6px;flex-wrap:nowrap}
    .st-key-steps button[kind]{min-height:42px;width:100%;border-radius:9px;justify-content:center;gap:10px;box-shadow:none;background:transparent;color:#4e6479;border:none;padding:6px 4px}
    .st-key-steps button p{font-size:15px;font-weight:600}
    .st-key-steps button[kind=primary]{background:#ffedf1;color:#b60e2c}
    .st-key-steps button[kind=secondary]:hover{background:#f1f5f9;color:#142e44}
    .st-key-steps button:before{display:grid;place-items:center;background:#edf2f7;border-radius:50%;width:26px;height:26px;font:bold 13px Arial;color:#50657b;flex-shrink:0}
    .st-key-steps button[kind=primary]:before{background:#c41432;color:white}
    .st-key-stage1 button:before{content:'1'}.st-key-stage2 button:before{content:'2'}.st-key-stage3 button:before{content:'3'}.st-key-stage4 button:before{content:'4'}.st-key-stage5 button:before{content:'5'}.st-key-stage6 button:before{content:'6'}
    .st-key-kpis [data-testid=stHorizontalBlock]{gap:12px}
    .st-key-kpis [data-testid=stMetric]{background:#16283b;border:1px solid #233b53;border-radius:12px;padding:12px 19px 10px;min-height:80px;color:#f8fbff;font-variant-numeric:tabular-nums}
    .st-key-kpis [data-testid=stMetricLabel] p{font-weight:500;font-size:14px;color:#bbcede}
    .st-key-kpis [data-testid=stMetricValue]{font-size:clamp(20px,1.8vw,28px);font-weight:650;letter-spacing:-.5px;line-height:1.25;color:#fafcff}
    .st-key-kpis [data-testid=stColumn]:first-child [data-testid=stMetricValue],.st-key-kpis [data-testid=stColumn]:last-child [data-testid=stMetricValue]{color:#6be6d4}
    .st-key-guide{padding:19px 21px;gap:12px;min-height:unset}
    .st-key-guide [data-testid=stVerticalBlock]{gap:11px}
    .st-key-guide [data-testid=stWidgetLabel] p{font-size:13px;font-weight:600;color:#2d465e}
    .st-key-guide [data-baseweb=select]>div,.st-key-guide [data-baseweb=input],.st-key-guide [data-testid=stNumberInputContainer]{background:#f5f7fa;border-color:#dce4ec;border-radius:8px;color:#173248}
    .st-key-guide input,.st-key-guide [data-baseweb=select] *{font-size:14px}
    .st-key-guide [data-testid=stNumberInputContainer] button{display:none}
    .st-key-guide [data-testid=stNumberInputContainer] input{width:100%}
    .hx-cap{font:700 11px/1.35 Arial;letter-spacing:1.5px;text-transform:uppercase;color:#b91330;display:flex;align-items:center;gap:7px}
    .hx-cap:before{content:'';background:#c61735;width:14px;height:3px;border-radius:3px}
    .hx-h{font-weight:710;font-size:23px;line-height:1.22;letter-spacing:-.45px;margin:6px 0;color:#122d41;overflow-wrap:anywhere}
    .hx-body{font-size:14px;color:#53687d;line-height:1.4;margin:0 0 3px;overflow-wrap:anywhere}
    .hx-values{display:flex;gap:10px;background:#e8f6f3;padding:13px 15px;border-radius:10px;color:#075b56;flex-wrap:wrap}
    .hx-values div{flex:1;min-width:80px}.hx-values b{display:block;font-size:18px;line-height:1.35;color:#0a5652;letter-spacing:-.3px}.hx-values small{font-size:12px;color:#28665e}
    .hx-values.warn{background:#fff2db}.hx-values.warn b,.hx-values.warn small{color:#8e5100}
    .st-key-guide button[kind=primary]{background:#c71430;border:1px solid #c71430;color:#fff}
    .st-key-guide button[kind=primary]:hover{background:#a50622}
    .st-key-guide button[kind=tertiary]{justify-content:flex-start;padding:0 2px;color:#007a76}
    .st-key-guide [data-testid=stCaptionContainer] p{font-size:13px;line-height:1.45;color:#567084}
    .st-key-note_list{padding:0 14px;gap:5px}
    .st-key-note_list details{border:none!important}
    .st-key-note_list summary p{font-weight:600;color:#7a4918}
    .st-key-detailbox{padding:18px 22px 24px;gap:10px}
    .st-key-detailbox [role=tablist]{gap:19px;overflow-x:auto}
    .st-key-detailbox [role=tab] p{font-size:14px;font-weight:600}
    .st-key-detailbox [role=tab][aria-selected=true]{color:#b0112b}
    .st-key-detailbox [data-testid=stMetric]{padding:12px;background:#f2f6f9;border-radius:8px}
    .st-key-detailbox [data-testid=stMetricValue]{font-size:22px}
    .hx-subtitle{display:flex;justify-content:space-between;align-items:center;gap:14px;color:#172e43;font-size:19px;letter-spacing:-.2px;font-weight:700}
    .hx-subtitle small{font-size:13px;color:#577287;font-weight:500;letter-spacing:0}
    .st-key-detailbox,.st-key-note_list,.st-key-mast{scroll-margin-top:56px}
    .st-key-note_list button[kind=tertiary]{justify-content:space-between;text-align:left;width:100%;min-height:42px;padding:8px 12px;border:1px solid #dfe6ed;border-radius:8px}
    .st-key-note_list button > div,.st-key-note_list button > div > span{width:100%;justify-content:space-between}
    .st-key-note_list button p{text-align:left;overflow-wrap:anywhere;white-space:normal}
    .st-key-note_list button:hover{background:#00848512;border-color:#138382}
    [class*="st-key-notice_target_"]{background:#0084850c;border-radius:10px;box-shadow:0 0 0 3px #008485;scroll-margin-block:85px}
    @media(min-width:951px){
        .st-key-board>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:last-child{flex:0 0 clamp(325px,26vw,412px)!important;width:clamp(325px,26vw,412px)!important}
        .st-key-board>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:first-child{min-width:0;flex:1 1 auto!important;position:sticky;top:3rem;align-self:start}
    }
    @media(max-width:1100px){
        .hx-project{display:none}.st-key-steps button[kind]{gap:4px}.st-key-steps button p{font-size:13px}
        .st-key-kpis [data-testid=stMetric]{padding:10px 12px}
        .st-key-guide{padding:15px}.st-key-kpis [data-testid=stMetricLabel] p{font-size:12px}
    }
    @media(max-width:950px){
        .st-key-board>[data-testid=stHorizontalBlock]{flex-wrap:wrap}
        .st-key-board>[data-testid=stHorizontalBlock]>[data-testid=stColumn]{min-width:100%;width:100%}
        .st-key-steps [data-testid=stHorizontalBlock]{display:grid;grid-template-columns:repeat(3,1fr)}
        .st-key-steps [data-testid=stColumn],.st-key-kpis [data-testid=stColumn],.st-key-mast [data-testid=stColumn]{width:100%!important;min-width:0!important}
        .st-key-mast [data-testid=stHorizontalBlock]{display:grid;grid-template-columns:repeat(3,1fr);gap:5px}
        .st-key-mast [data-testid=stColumn]:first-child{grid-column:1/-1}
        .hx-project{display:block}.st-key-kpis [data-testid=stHorizontalBlock]{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}
        .st-key-guide [data-testid=stHorizontalBlock]{flex-wrap:nowrap}
        .st-key-guide [data-testid=stColumn]{min-width:0!important}
    }
    @media(max-width:680px){
        .hx-project,.hx-subtitle small{display:none}.st-key-mast{padding:8px 10px}
        .st-key-mast button p,.st-key-steps button p{font-size:12px}
        .st-key-steps button:before{width:17px;height:17px;font-size:11px}
        .st-key-steps button[kind]{padding:4px 0}.st-key-steps [data-testid=stHorizontalBlock]{gap:2px}
        .st-key-kpis [data-testid=stHorizontalBlock]{grid-template-columns:repeat(5,minmax(125px,1fr));overflow:auto}
        .st-key-kpis [data-testid=stMetric]{padding:9px 10px;min-height:64px}
        .st-key-kpis [data-testid=stMetricValue]{font-size:18px}.st-key-detailbox{padding:12px}
        .st-key-mast [data-testid=stIconMaterial]{display:none}
    }
    .st-key-steps button[kind] > *{width:auto!important;flex:0 1 auto!important}
    .hx-state{color:#805311;background:#fff2d6;padding:6px 10px;border-radius:20px;font:bold 12px Arial;flex-shrink:0;white-space:nowrap;margin-left:auto}
    .hx-state.error{color:#ad1733;background:#ffe8ec}
    .hx-state.ok{color:#09695e;background:#def7ef}
    @media(max-width:1180px){.hx-state{display:none}}
    @media(max-width:680px){
        .st-key-mast button[kind]{padding-inline:3px;white-space:nowrap}
        .st-key-mast button[kind] p{font-size:12px;white-space:nowrap}
        .st-key-kpis [data-testid=stHorizontalBlock]{grid-template-columns:repeat(6,1fr);gap:4px}
        .st-key-kpis [data-testid=stColumn]{grid-column:span 2}
        .st-key-kpis [data-testid=stColumn]:nth-child(n+4){grid-column:span 3}
        .st-key-kpis [data-testid=stMetric]{padding:4px 7px;min-height:53px}
        .st-key-kpis [data-testid=stMetricLabel] p{font-size:11px}
    }
    @media(max-height:850px){
        [data-testid=stMainBlockContainer]>div[data-testid=stVerticalBlock]{gap:9px}
        .st-key-mast{padding:6px 12px}.st-key-steps{padding:4px}
        .st-key-steps button[kind]{padding-block:3px;min-height:36px}
        .st-key-kpis [data-testid=stMetric]{padding-block:6px;min-height:60px}
        .st-key-guide{gap:7px;padding:13px 15px}
        .st-key-guide [data-testid=stVerticalBlock]{gap:7px}
        .hx-values{padding:7px 12px}.hx-h{font-size:21px}
    }
    .st-key-guide [data-testid=stNumberInputContainer] input{color:#19344e!important;-webkit-text-fill-color:#19344e;caret-color:#19344e}
    .st-key-guide [data-testid=stNumberInputContainer] input::placeholder{-webkit-text-fill-color:#576e83}
    .st-key-guide [data-testid=stTooltipIcon],.st-key-guide [data-testid=stCaptionContainer] p{color:#4b6176!important}
    .st-key-guide [data-testid=stCaptionContainer]{opacity:1}
    .st-key-guide [data-baseweb=select]>div,.st-key-guide [data-baseweb=input]{background-color:#f5f7fa!important;color:#19344e!important}
    .st-key-guide [data-baseweb=select] :is(div,input,svg),.st-key-guide [data-baseweb=input] input{color:#19344e!important}
    .st-key-guide [data-baseweb=select] svg{fill:currentColor}
    @media(prefers-color-scheme:dark){
        .st-key-detailbox,.st-key-note_list{background:#15283a;color:#ecf4ff;border-color:#263e57}
        .st-key-detailbox .hx-subtitle,.st-key-detailbox .hx-subtitle small,.st-key-detailbox [role=tab] p,.st-key-note_list summary p{color:#f3f7fc}
        .st-key-detailbox [role=tab][aria-selected=true] p{color:#68e0ce}
        .st-key-detailbox [data-testid=stMetric]{background:#223a50}
        .st-key-guide [data-testid=stRadio] p,.st-key-guide [data-testid=stRadio] label{color:#183449}
        .st-key-guide [data-testid=stLinkButton] a{background:#fff;color:#0c645c;border-color:#cddce9}
    }

    </style>""",
        unsafe_allow_html=True,
    )
    state = st.session_state

    def replace(data, select=None):
        state.pop("valve_choices", None)
        state.study = data
        state.selection = select if select in {n["id"] for n in data["nodes"]} else data["nodes"][0]["id"]
        state.generation = uid()

    if "study" not in state:
        replace(example_with_settings())
    elif state.study.get("schema") in (2, 3, 4, 5, 6, 7):
        replace(migrate(state.study), state.get("selection"))
        state.pop("hydro_undo", None)
    if "message" in state:
        st.warning(state.pop("message"))
    p = state.study
    nodes = p["nodes"]
    prefix = state.generation + "-"

    def k(s):
        return prefix + s

    # Un événement du formulaire précédent peut arriver après un import.
    active_ids = {n["id"] for n in nodes}
    if state.get("selection") not in active_ids:
        state.selection = nodes[0]["id"]
    for field_key in (k("node"), k("tap_node")):
        if field_key in state and state[field_key] not in active_ids:
            state[field_key] = state.selection

    def current_node(node):
        return prefix == state.generation + "-" and node in active_ids

    # Les clics ne modifient que l'interface, jamais les hypothèses de l'étude.
    def go_to(label, field, node, scope, hint):
        if node:
            if node not in {n["id"] for n in state.study["nodes"]}:
                return
            state.selection = node
            state[state.generation + "-node"] = node
            state[state.generation + "-tap_node"] = node
        state.return_point = (state.generation, state.selection, scope, field)
        state.jump_request = dict(field=field, node=node, scope=scope, hint=hint, label=label, token=uid())

    def back_to_notes():
        state.pop("return_point", None)
        state.jump_request = dict(field="back", token=uid())

    jump = state.pop("jump_request", {})
    going_back = jump.get("field") == "back"
    target_key = "notice_target_" + jump.get("token", "idle")

    def message_link(item, category, index):
        if not isinstance(item, Finding) or not item.field:
            st.text(category + " • " + str(item))
            return
        text = category + " • " + str(item)
        safe = re.sub(r"([\\`*_{}\[\]()<>#!|~$])", r"\\\1", text)
        st.button(
            safe,
            key=k("finding_" + str(index)),
            type="tertiary",
            width="stretch",
            icon=":material/arrow_forward:",
            icon_position="right",
            help="Accéder au champ à vérifier",
            on_click=go_to,
            args=(str(item), item.field, item.node, item.scope, item.tip),
        )

    @contextmanager
    def focus_zone(scope, field_name):
        if (scope, field_name) != (jump.get("scope"), jump.get("field")):
            yield
            if state.get("return_point") == (state.generation, state.selection, scope, field_name):
                st.button(
                    "Retour aux remarques",
                    icon=":material/arrow_upward:",
                    key=k("back_notes"),
                    type="tertiary",
                    on_click=back_to_notes,
                )
            return
        with st.container(key=target_key, border=True):
            st.caption("À vérifier")
            if jump["hint"]:
                st.caption(jump["hint"])
            else:
                st.text(jump["label"])
            yield
            st.button(
                "Retour aux remarques",
                icon=":material/arrow_upward:",
                key=k("back_notes"),
                type="tertiary",
                on_click=back_to_notes,
            )

    def field(obj, key, label, scope="p", **kw):
        with focus_zone(scope, key):
            widget(obj, key, label, scope, **kw)

    def widget(obj, key, label, scope="p", options=None, kind="", step=None, help=None, show=str, quick=False):
        basic = k(scope + "-" + key)
        keyw = basic + ("-guide" if quick else "")
        twin = basic if quick else basic + "-guide"

        def save():
            # Un clic sur une remarque peut retirer un widget avant son callback.
            if prefix != state.get("generation", "") + "-" or keyw not in state:
                return
            value = state[keyw]
            if type(value) is float and (not math.isfinite(value) or abs(value) > 1e7):
                state[keyw] = obj[key]
                state.message = "Saisie numérique hors domaine. La valeur précédente est conservée."
                return
            if value is None and key not in (
                "tank_dp",
                "general_kv",
                "generator",
                "plate_dp",
                "plate_q",
                "general_dp",
                "design_dp",
                "measure_dp",
            ):
                state[keyw] = obj[key]
                state.message = "Le champ ne peut pas être vide. La valeur précédente est conservée."
                return
            if key == "mat" and value != obj[key]:
                if obj["size"] != AUTO:
                    obj["size"] = UNSET
                obj["tube_k"] = TUBES[value][0]
                for sibling in ("tube_k", "size"):
                    state.pop(k(scope + "-" + sibling), None)
            if value != obj[key] and (
                key == "loop_only" or "toilet" in obj or key == "parent" or scope.endswith("app")
            ):
                p["terminals_ok"] = False
                state.pop(k("p-terminals_ok"), None)
            obj[key] = value
            if twin in state:
                state[twin] = value

        v = obj[key]
        # Le formulaire et le panneau partagent le modèle, y compris lors
        # d’un changement de vanne ou de matériau dans l’autre vue.
        if keyw in state and state[keyw] != v:
            state[keyw] = v
        initial = None if keyw in state else v
        kw = dict(key=keyw, on_change=save, help=help)
        if options is not None:
            st.selectbox(label, options, index=options.index(v) if initial is not None else None, format_func=show, **kw)
        elif type(v) is bool:
            st.checkbox(label, value=initial, **kw)
        elif kind == "memo":
            st.text_area(label, value=initial, max_chars=3000, **kw)
        elif isinstance(v, str):
            st.text_input(label, value=initial, max_chars=300, **kw)
        elif type(v) is int and key not in (
            "tank_dp",
            "generator",
            "general_kv",
            "plate_dp",
            "plate_q",
            "design_dp",
            "measure_dp",
            "general_dp",
            "passage",
            "setting",
            "length",
            "diameter",
            "temp",
            "coef",
            "conductivity",
            "insulation",
            "ul_input",
            "kpa",
            "q_ref",
            "kv",
        ):
            st.number_input(label, min_value=0, max_value=100000, step=1, value=initial, **kw)
        else:
            st.number_input(
                label,
                value=float(initial) if initial is not None else None,
                step=step or 0.1,
                format="%.5f" if step and step < 0.01 else "%.3f",
                placeholder="À renseigner",
                **kw,
            )

    def device_fields(e, j, rate=None):
        left, right = st.columns(2)
        with left:
            field(e, "loss_mode", "Mode de perte de charge", j, options=LOSS_MODES)
        with right:
            if e["loss_mode"] == KV_MODE:
                field(e, "kv", "Kv en service", j, step=0.01)
            else:
                field(e, "kpa", "PdC unitaire (kPa)", j, step=0.01)
                if e["loss_mode"] == REF_MODE:
                    field(e, "q_ref", "Débit de référence (l/h)", j, step=1.0)
        if e["loss_mode"] == FIX_MODE:
            st.caption(
                "Valeur fixe par appareil au débit de bouclage étudié. Si le débit change, revérifier la perte."
            )
        if e["loss_mode"] == REF_MODE:
            st.caption(
                "Perte corrigée par le carré du rapport des débits. Réservé aux accessoires à résistance fixe."
            )
        if rate is not None:
            st.caption(
                f"{e['count']} × {fmt(access_loss(e,rate)/e['count'],4)} kPa = {fmt(access_loss(e,rate),4)} kPa à {fmt(rate,2)} l/h"
            )

    def switch():
        if not current_node(state.get(k("node"))):
            return
        state.selection = state[k("node")]
        state[k("tap_node")] = state.selection

    def refresh(sel=None, review=False):
        if review:
            p["terminals_ok"] = False
        replace(p, sel or state.selection)
        st.rerun()

    def display(i):
        if not i:
            return "Production"
        return next((n["name"] + " · " + i[:4] for n in nodes if n["id"] == i), "Parent absent")

    def choose_model(v, scope, label, common=False, intermediate=False, node="", quick=False):
        current = v["preset"] or v["kind"]
        options = [MISSING, OV, *STADS, *CHARTS, STAT]
        if not common:
            options.extend([*THERMS, THERM])
        if current == TA:
            options.append(TA)
        if intermediate:
            options = list(dict.fromkeys([MISSING, current]))

        def shown(x):
            if x in CATALOG:
                return x + " · " + article_no(x) + (" · abaque" if x in CHARTS else "")
            return {
                MISSING: "Sans modèle • Kv ou kPa seuls" if common else "Choisir une vanne",
                STAT: "Statique personnalisée",
                THERM: "Thermostatique personnalisée",
            }.get(x, x)

        key = k(scope + "-model") + ("-guide" if quick else "")

        def update_valve():
            if prefix != state.get("generation", "") + "-" or key not in state:
                return
            selected = state.get(key)
            if selected not in options:
                selected = MISSING
                state[key] = selected
            if selected == current:
                return
            # Rétablir uniquement les données de la même référence.
            store = state.setdefault("valve_choices", {})
            store[(prefix, scope, current)] = deepcopy(v)
            saved = store.get((prefix, scope, selected))
            replacement = deepcopy(saved) if saved is not None else valve(selected)
            for attr in measurement_fields():
                replacement[attr] = v[attr]
            v.clear()
            v.update(replacement)
            other = k(scope + "-model") + ("" if quick else "-guide")
            if other in state:
                state[other] = selected
            for attr in v:
                state.pop(k(scope + "-" + attr), None)
                state.pop(k(scope + "-" + attr)+"-guide", None)
            if node and not intermediate and current_node(node):
                state.selection = node
                state[k("node")] = node
                state[k("tap_node")] = node

        with (contextlib.nullcontext() if quick else focus_zone(scope, "kind")):
            st.selectbox(
                label,
                options,
                index=None if key in state else options.index(current),
                format_func=shown,
                key=key,
                on_change=update_valve,
                label_visibility="visible" if quick or common or intermediate else "collapsed",
            )

    def valve_details(v, scope, flow=None):
        family = v["kind"]
        model = v["preset"]
        if family == MISSING:
            st.caption("Sélectionne un modèle ou une vanne personnalisée.")
            return
        if model or family == TA:
            st.text(valve_label(v))
            st.caption("Vérifier la référence, la révision de la fiche et les justificatifs sanitaires pour cette installation.")
            st.markdown("[Ouvrir la fiche technique](" + SOURCES[model or TA] + ")")
        else:
            field(v, "name", "Référence exacte et DN", scope)
            field(
                v,
                "kv",
                "Kvs à pleine ouverture" if family == STAT else "Kv effectif à la consigne",
                scope,
                step=0.001,
                help="Coefficient constructeur en m³/h pour 1 bar.",
            )
            field(v, "source", "Source de la caractéristique", scope)
        if family == STAT:
            field(v, "measure_mode", "Méthode de contrôle du débit", scope, options=MEAS_MODES)
            if v["measure_mode"] != MEAS_UNSET:
                field(
                    v, "measure_dp", "Δp minimale de projet personnalisée (kPa)", scope, step=0.1,
                    help="Laisser vide pour la recommandation COSTIC. Saisir une valeur positive justifiée par la vanne et l’appareil de mesure.",
                )
                default = (0.30 if v["measure_mode"] == MEAS_TAPS else 0.20) * G
                st.markdown(f"Repère : **{fmt(default, 3)} kPa** ([COSTIC § 4.2.5]({MEAS_SOURCE})). Vérifier la notice et l’appareil de mesure.")
            else:
                st.caption("Le calcul ne vérifie pas l’aptitude à la mesure tant que la méthode de contrôle n’est pas choisie.")
            if model in CHARTS:
                lo, hi = CHARTS[model]
                st.info(f"Abaque p. 3, plage {fmt(lo,1)} à {fmt(hi,1)}. Compléter avec les valeurs vérifiées pour cette référence. La C II possède une courbe différente.")
                field(v, "kv", "Kvs à pleine ouverture", scope, step=0.001)
            if model and model not in CHARTS:
                st.caption("Kvs " + fmt(v["kv"], 3) + " • " + v["source"])
                if not flow:
                    st.caption("Pour les pertes par position, sélectionner le débit du retour dans Vannes ECS.")
                with st.expander("Courbe constructeur • tours, Kv et perte de charge"):
                    if flow:
                        st.caption("Pertes théoriques au débit de la boucle de " + fmt(flow,2) + " l/h.")
                    st.dataframe(
                        [{"Tours": t, "Kv": kv, **({"Δp (kPa)": round(kv_loss(flow,kv),6)} if flow else {})} for t, kv in curve(v["turns"])],
                        hide_index=True,
                        width="stretch",
                    )
            else:
                field(
                    v,
                    "turns",
                    "Tours et Kv • une paire par ligne",
                    scope,
                    kind="memo",
                    help="Format tours;Kv. Exemple de syntaxe 2;0,35. Fournir au moins deux points croissants issus de la même fiche.",
                )
            if model == OV:
                st.caption(
                    "Plage recommandée de 1 à 6,5 tours. Passage de 1 mm retenu dès 1 tour. Kv utile maximal de 1,96. Affichage au dixième de tour. Vérifier le débit sur site."
                )
            else:
                if model in STADS or model in CHARTS:
                    st.caption(
                        "La fiche Kv ne confirme pas le passage de 1 mm. Les tours restent estimatifs jusqu’à justification du seuil."
                    )
                field(
                    v,
                    "passage",
                    "Ouverture minimale pour 1 mm de passage (tours)",
                    scope,
                    step=0.01,
                    help="Laisser 0 si le seuil constructeur est inconnu. Un millimètre ne correspond pas nécessairement à un tour.",
                )
                if model in STADS or model in CHARTS:
                    field(v, "proof", "Justificatif du passage de 1 mm", scope)
        else:
            field(v, "setting", "Consigne de la vanne (°C)", scope, step=0.5)
            if model in THERM_DATA:
                db = THERM_DATA[model]
                field(v, "kv", "Point hydraulique retenu", scope, options=list(db["points"]),
                      show=lambda value: db["points"][value]+" · Kv "+fmt(value,3))
                st.caption(f"Consigne de {db['tmin']:g} à 65 °C. Point initial au débit résiduel, à confirmer. Voir Vannes ECS pour les pertes par position.")
            if family == TA:
                st.caption(
                    "Kv nominal 0,30 au préréglage. Plage 35 à 80 °C. Vérifier le point réel sur la notice."
                )
            st.caption("Commande thermostatique • pas de réglage manuel en tours. Modulation hors calcul.")
            if flow and model in THERMS:
                st.caption("Au point choisi, la perte théorique est de " + fmt(kv_loss(flow,v["kv"]),3) + " kPa. Comparer à la pression disponible sur la boucle.")
                with st.expander("Points constructeur • Kv et perte de charge"):
                    st.dataframe(catalogue_rows(model,flow),hide_index=True,width="stretch")

    def show_valve_result(s):
        st.write("**" + s["setting"] + "** · " + s["status"])
        if s["measure_floor"] is not None:
            st.caption(
                f"{s['measure_mode']} · Δp minimale de projet {fmt(s['measure_floor'], 3)} kPa · Δp calculée {fmt(s['dp'], 3)} kPa"
            )
        if s["estimate"] is not None:
            st.caption(
                "Estimation théorique de "
                + fmt(s["estimate"], 3)
                + " tour(s). À confirmer avant utilisation sur chantier."
            )

    # Les étapes et le panneau de droite ne modifient pas le modèle hydraulique.
    esc = html.escape
    steps = ("Affaire", "Production", "Réseau", "Équilibrage", "Contrôles", "Rapport")
    stage = state.setdefault("stage", 3)
    current = next((t for t in nodes if t["id"] == state.selection), nodes[0])
    parents = {t["parent"] for t in nodes}
    tips = [n for n in nodes if n["id"] not in parents]
    def pick(node):
        if not current_node(node):
            return
        state.selection = node
        for ctl in ("node", "tap_node"):
            state[k(ctl)] = node

    def advance(num):
        state.stage = num
        if num == 4 and state.selection in parents and tips:
            pick(tips[0]["id"])
        state.scroll_area = "top"

    def link(area):
        state.scroll_area = area

    def more(label, tab):
        st.button(label, key=k("more_"+tab), type="tertiary", icon=":material/arrow_downward:",
                  icon_position="right", on_click=link, args=(tab,))

    def intro(title, text):
        st.html(f'<div class="hx-cap">Étape {stage} sur 6 &nbsp; / &nbsp; {steps[stage-1]}</div><div class="hx-h">{esc(title)}</div><div class="hx-body">{esc(text)}</div>')

    def pair(values, warning=False):
        items = "".join(f"<div><small>{esc(a)}</small><b>{esc(b)}</b></div>" for a,b in values)
        st.html('<div class="hx-values'+(' warn' if warning else '')+'">'+items+'</div>')

    def mini(obj, attr, label, scope="p", **kw):
        widget(obj,attr,label,scope,quick=True,**kw)

    def select_guide(options,title):
        ids = [t["id"] for t in options]
        if state.selection not in ids:
            return
        token = k("select_guide_" + str(stage) + "_" + state.selection)
        # La sélection reste partagée entre le dessin, le guide et les formulaires.
        st.selectbox(title,ids,index=ids.index(state.selection),key=token,
                     format_func=lambda id:next(t["name"] for t in options if t["id"]==id),
                     on_change=lambda:pick(state[token]))

    d = None
    blocked = None
    try:
        d = compute(p)
    except (InputError, ArithmeticError) as err:
        blocked = err.args[0] if err.args else str(err)
    filename = "HydroECS_" + re.sub(r"[^a-zA-Z0-9_-]", "_", p["number"] or "etude")[:40] + "_" + fingerprint(p)
    if not d:
        status, shade = "À renseigner", "error"
    elif d["issues"]:
        count=len(d["issues"])
        status, shade = str(count)+" écart"+("s" if count>1 else ""), "error"
    elif d["limits"]:
        count=len(d["limits"])
        status, shade = str(count)+" réserve"+("s" if count>1 else ""), ""
    else:
        status, shade = "À valider", "ok"
    with st.container(key="mast"):
        brand, open_btn, save_btn, export_btn = st.columns([5.8,1.14,1.33,1.36],vertical_alignment="center",gap="small")
        with brand:
            st.html(f'''<div class="hx-brand"><div class="hx-logo"><img alt="Rihet" src="data:image/png;base64,{RIHET_LOGO}"></div>
            <div class="hx-title">HydroECS</div><div class="hx-project"><b>{esc(p["title"] or "Nouvelle étude")}</b>
            <small>{esc(p["number"] or "Sans numéro")} &nbsp; · &nbsp; Ind. {esc(p["index"])} &nbsp; · &nbsp; {esc(p["mode"])} &nbsp; · &nbsp; v{VERSION}</small></div><div class="hx-state {shade}" title="Voir l’étape Contrôles">{status}</div></div>''')
        open_btn.button("Ouvrir", key="open_top", width="stretch", icon=":material/folder_open:", on_click=link, args=("Fichiers",),
                        help="Ouvrir une sauvegarde ou démarrer une étude vierge")
        save_btn.download_button("Enregistrer",encode(p),filename+".json","application/json",icon=":material/download:",
                                 key=k("json"),help="Télécharger l’étude JSON pour la rouvrir ultérieurement.",width="stretch",on_click="ignore")
        export_btn.button("Rapport PDF",key="pdf_top",icon=":material/picture_as_pdf:",width="stretch",on_click=advance,args=(6,))
    with st.container(key="steps"):
        for no, (col, title) in enumerate(zip(st.columns(6,gap="small"),steps),1):
            col.button(title,key="stage"+str(no),type="primary" if stage==no else "secondary",
                       on_click=advance,args=(no,),width="stretch")
    if p["mode"] == CHECK and p["loop_only"] and p["usage"] == OTHER and any(not n["draw"] for n in nodes):
        st.caption("Circulation seule • Les tirets de la ligne A correspondent à un puisage non renseigné. La vitesse de circulation à l’aller est affichée sous la ligne R.")
    if d:
        with st.container(key="kpis"):
            for box, (label, val) in zip(st.columns(5), [
                ("Débit de bouclage", fmt(d["total"],1)+" l/h"),
                ("Point froid", fmt(d["cold"])+" °C"),
                ("Retour général",fmt(d["return_t"])+" °C"),
                ("Déperditions", fmt(d["watts"],0)+" W"),
                ("HMT de diagnostic" if d["issues"] else "HMT indicative",
                 fmt(d["hmt"])+" mCE" if d["hmt"] is not None else "Incomplète")]):
                box.metric(label,val)
    else:
        with st.container(key="note_list"):
            st.error("Calcul en attente. " + str(blocked))
            if isinstance(blocked,Finding):
                message_link(blocked, "Corriger", "suspended")

    with st.container(key="board"):
        drawing_space, inspector = st.columns([2.6,1],gap="medium")

    # Les événements sont consommés avant le calcul afin d'éviter une image de retard.
    def diagram_changed():
        evt = state["hydro_map"].get("command")
        if not isinstance(evt, dict):
            return
        try:
            current = state.study
            stamp = fingerprint(current)
            require(
                evt.get("revision") == state.generation + "-" + stamp,
                "Étude actualisée entre-temps. Réessayer la commande.",
            )
            ids = [t["id"] for t in current["nodes"]]
            choice = evt.get("id")
            require(choice in ids, "Le tronçon sélectionné a changé.")
            op = evt.get("op")
            if op == "select":
                if state.stage != 4:
                    state.stage=3
                state.selection = choice
                state[state.generation + "-node"] = choice
                state[state.generation + "-tap_node"] = choice
            elif op == "undo":
                snap = state.get("hydro_undo")
                require(snap and snap[0] == stamp, "Annulation indisponible après modification des données.")
                replace(snap[1], snap[2])
                state.pop("hydro_undo", None)
            else:
                changed, selected = map_command(current, evt)
                state.stage=3
                state.hydro_undo = (fingerprint(changed), current, state.selection)
                replace(changed, selected)
        except (InputError, TypeError, KeyError, ValueError) as err:
            state.message = str(err)

    with drawing_space:
        try:
            hydromap = st.components.v2.component("rihet_hydraulic", html=MAP_HTML, css=MAP_CSS, js=MAP_JS)
            stamp = fingerprint(p)
            if state.get("hydro_undo") and state.hydro_undo[0] != stamp:
                state.pop("hydro_undo", None)
            hydromap(
                data=dict(
                    svg=hydraulic_svg(p, d, state.selection, True),
                    nodes=map_defaults(p),
                    iso=ISO_OPTIONS,
                    fitNames={k: info[0] for k, info in FITTINGS.items()},
                    margin=p["margin"],
                    selected=state.selection,
                    project=state.generation,
                    revision=state.generation + "-" + stamp,
                    undo=bool(state.get("hydro_undo")),
                    auto=p["mode"] == CALC,
                    valid=bool(d),
                ),
                key="hydro_map",
                on_command_change=diagram_changed,
            )
        except InputError as err:
            st.warning("Synoptique en attente. " + str(err))

    with inspector, st.container(key="guide"):
        cid = current["id"]
        row = next((x for x in d["rows"] if x["id"] == cid), None) if d else None
        if stage == 1:
            intro("Quelle est l’opération ?", "Ces informations apparaîtront en tête du rapport. Les données affichées sont celles de l’étude ouverte.")
            mini(p,"title","Nom de l’opération")
            c1,c2=st.columns([2,1])
            with c1:
                mini(p,"number","Numéro d’affaire")
            with c2:
                mini(p,"index","Indice du dossier")
            mini(p,"usage","Usage du bâtiment",options=[HOME,OTHER])
            mini(p,"mode","Travail à réaliser",options=[CALC,CHECK])
            more("Coordonnées et observations","Affaire et méthode")
            more("Créer ou importer une étude","Fichiers")
        elif stage == 2:
            intro("Comment l’eau est-elle chauffée ?", "Saisis les températures du réseau et la perte de charge du côté sanitaire au débit de bouclage.")
            mini(p,"prod_mode","Production",options=[TANK,PLATE,MANUAL])
            a1,a2=st.columns(2)
            with a1:
                mini(p,"start","Départ ECS (°C)",step=.5)
            with a2:
                mini(p,"target","Minimum visé (°C)",step=.5)
            if p["prod_mode"] == PLATE:
                mini(p,"plate_q","Débit de la fiche (l/h)",step=10.)
                mini(p,"plate_dp","Perte à ce débit (kPa)",step=.1)
            elif p["prod_mode"] == TANK:
                mini(p,"tank_dp","Perte sanitaire (kPa)",step=.1)
                st.caption("Laisse vide si la perte est inconnue. Indique 0 uniquement si elle est négligeable. Le serpentin primaire est exclu.")
            else:
                mini(p,"generator","Perte de la production (kPa)",step=.1)
            if d:
                pair([("Débit total",fmt(d["total"],1)+" l/h"),("Perte calculée",fmt(d["production"],2)+" kPa" if d["production"] is not None else "À saisir")])
            more("Justificatif et pertes communes","Production ECS")
        elif stage == 3:
            is_common = bool(row and row["role"]=="Collecteur")
            subtitle = ("Ce collecteur dessert plusieurs boucles. Mesure chaque trajet une seule fois." if is_common else
                        "Saisis les deux longueurs séparément. Ajoute une branche directement sur le plan.")
            intro(current["name"] or "Tronçon à nommer", subtitle)
            select_guide(nodes,"Tronçon sélectionné")
            a1,a2=st.columns(2,gap="small")
            for c,s in zip((a1,a2),("a","r")):
                with c:
                    mini(current[s],"L",PIPE_LABEL[s]+" (m)",cid+s,step=1.,help=PIPE_HELP[s])
                    mini(current[s],"mat","Tube "+("ECS" if s=="a" else "BECS"),cid+s,options=list(TUBES))
            if row:
                pair([("Ø "+PIPE_LABEL[s],f"{row[s]['di']:g}/{row[s]['de']:g} mm") for s in ("a","r")])
                st.caption("Retour de "+fmt(row["q"],1)+" l/h à "+fmt(row["r"]["v"],3)+" m/s. "+("Diamètres automatiques." if is_common and p["mode"]==CALC else "Ø intérieur / extérieur."))
            else:
                mini(current,"draw","Débit de puisage de projet (l/s)",cid,step=.01,help="Laisser 0 si le calcul par les appareils est possible.")
                st.caption("Complète les appareils ou indique un débit de projet justifié.")
            more("Appareils, isolation et accessoires","Tronçons")
        elif stage == 4:
            if tips and cid not in parents:
                intro("Quelle vanne sur ce retour ?", "Choisis la référence du fabricant. Le réglage dépend du débit de cette boucle.")
                select_guide(tips,"Retour de boucle")
                v = current["valve"]
                choose_model(v,cid+"van","Modèle de vanne",node=cid,quick=True)
                if v["kind"] == STAT:
                    mini(v,"measure_mode","Contrôle du débit",cid+"van",options=MEAS_MODES)
                if v["kind"] in (TA,THERM):
                    mini(v,"setting","Consigne (°C)",cid+"van",step=.5)
                    if v["preset"] in THERM_DATA:
                        pts=THERM_DATA[v["preset"]]["points"]
                        mini(v,"kv","Point hydraulique",cid+"van",options=list(pts),show=lambda value:pts[value]+" · Kv "+fmt(value,3))
                if d:
                    record=next((x for t,x in zip(d["branches"],d["settings"][-len(d["branches"]):]) if t["id"]==cid),None)
                    if record:
                        pair([("Débit",fmt(record["q"],1)+" l/h"),("Préréglage",record["setting"])],record["setting"]=="—")
                        st.caption(record["status"]+" · Δp "+fmt(record["dp"],3)+" kPa · Kv cible "+fmt(record["kv"],4))
                if v["preset"]:
                    st.link_button("Fiche constructeur",SOURCES[v["preset"]],icon=":material/open_in_new:",width="stretch")
                more("Détail du réglage par boucle","Équilibrage")
            else:
                intro("Retour commun", "Sélectionne la colonne à régler sur le dessin, ou accède au réglage du retour général.")
                if tips:
                    st.button("Voir la première boucle",key=k("first_tip"),on_click=pick,args=(tips[0]["id"],))
            if not single_return(p):
                more("Réglage du retour général","Production ECS")
        elif stage == 5:
            intro("Que reste-t-il à vérifier ?", "Ouvre une remarque pour accéder directement à la donnée concernée. Les réglages restent à confirmer sur site.")
            if d:
                pair([("Écarts",str(len(d["issues"]))),("Réserves",str(len(d["limits"]))),("Conseils",str(len(d["warnings"])))],bool(d["issues"] or d["limits"]))
                items=d["issues"]+d["limits"]+d["warnings"]
                if items:
                    message_link(items[0],"À vérifier","guide")
                else:
                    st.success("Aucune remarque dans le périmètre calculé.")
                st.caption("Point froid au retour de "+d["point"]+". Chemin déterminant vers "+d["critical"]+".")
            st.button("Voir toutes les remarques",key=k("open_notes"),on_click=link,args=("notes",),width="stretch")
            more("Vérifier les antennes","Antennes")
            more("Détail des calculs","Calculs")
        else:
            intro("Préparer le rapport", "Choisis le niveau de détail. Le rapport complet reprend le synoptique, les calculs et les réglages des vannes.")
            if d:
                pair([("Tronçons",str(len(nodes))),("Boucles",str(len(d["branches"])))])
                if d["issues"] or d["limits"]:
                    st.caption(f"Document provisoire · {len(d['issues'])} écart(s) et {len(d['limits'])} réserve(s).")
                edition_quick=st.radio("Format du rapport",["Rapport détaillé","Fiche de synthèse"],key=k("quick_edition"))
                detailed=edition_quick=="Rapport détaillé"
                sections = pdf_section_choices(st, k("quick_sections"), detailed)
                qt=(d["reference"],detailed,VERSION,sections)
                if state.get("guide_pdf",(None,))[0]!=qt:
                    state.pop("guide_pdf",None)
                if st.button("Générer le rapport",type="primary",icon=":material/picture_as_pdf:",width="stretch",key=k("quick_pdf")):
                    try:
                        with st.spinner("Préparation du PDF…"):
                            state.guide_pdf=(qt,pdf_export(p,d,detailed,sections))
                    except Exception as exc:
                        st.error("Édition impossible. "+str(exc))
                if "guide_pdf" in state:
                    tag=re.sub(r"[^a-zA-Z0-9_-]","_",p["index"])[:16]
                    st.download_button("Télécharger le PDF",state.guide_pdf[1],filename+("_Rapport_" if detailed else "_Synthese_")+"Ind"+tag+".pdf",
                                       mime="application/pdf",on_click="ignore",key=k("save_guide_pdf"),width="stretch")
            else:
                st.warning("Le calcul doit être complété avant l’édition.")
                st.button("Voir la donnée manquante",key=k("blocked_pdf"),on_click=link,args=("notes",))
            more("Exporter le synoptique","Export du synoptique")
            more("Vérifier le bilan avant édition","Rapports PDF")
        prev,next_step=st.columns([1,2.1],gap="small")
        prev.button("Retour",key="prev_guide",on_click=advance,args=(stage-1,),disabled=stage==1,width="stretch")
        if stage<6:
            next_step.button(steps[stage],icon=":material/arrow_forward:",icon_position="right",key="next_guide",
                             on_click=advance,args=(stage+1,),width="stretch",type="primary")
        else:
            next_step.button("Revoir le réseau",on_click=advance,args=(3,),key="review_guide",width="stretch")

    if d:
        with st.container(key="note_list"):
            title_notes=f"{verdict(d)}  ·  {len(d['issues'])} écart(s)  ·  {len(d['limits'])} réserve(s)  ·  {len(d['warnings'])} conseil(s)"
            with st.expander(title_notes,expanded=bool(d["issues"]),icon=":material/fact_check:"):
                st.caption(f"Point froid au retour de {d['point']}   /   Chemin déterminant vers {d['critical']}   /   {d['iterations']} passe(s)   /   Étude {d['reference']}")
                if p["loop_only"]:
                    st.caption(scope_text(p))
                st.caption("Clique sur une remarque pour ouvrir la donnée concernée. Aucun réglage ne sera modifié automatiquement.")
                for group, tag in [("issues", "Écart"), ("limits", "Réserve"), ("warnings", "Conseil")]:
                    for index, item in enumerate(d[group]):
                        message_link(item, tag, group + str(index))
                st.caption("Avant tout réglage ou commande, lever les écarts et réserves et valider les hypothèses du projet.")
    with st.container(key="detailbox"):
        heading,up=st.columns([5,1.3],vertical_alignment="center")
        with heading:
            st.html('<div class="hx-subtitle">Détails de l’étude <small>Paramètres, calculs et éditions</small></div>')
        up.button("Retour au plan",key="up_guide",on_click=link,args=("top",),icon=":material/arrow_upward:",width="stretch")
        net, balance, ends_tab, prod, results, library, report, plan, info, files = st.tabs(
            ["Tronçons","Équilibrage","Antennes","Production ECS","Calculs","Vannes ECS","Rapports PDF",
             "Export du synoptique","Affaire et méthode","Fichiers"]
        )
    with files:
        with st.expander("Ouvrir ou créer une étude",expanded=True):
            st.caption("Télécharger le JSON avant de remplacer la session.")
            src = st.selectbox(
                "Modèle",
                ["Étude vierge", "Exemple 3 colonnes", "Trame Vitré à compléter", "Fichier JSON"],
                key=k("source"),
            )
            upload = (
                st.file_uploader("Projet HydroECS", type="json", key=k("upload"))
                if src == "Fichier JSON"
                else None
            )
            def load_study():
                # Appliquer le changement avant le rendu du plan et des liens.
                src = state[k("source")]
                upload = state.get(k("upload"))
                try:
                    if src == "Fichier JSON":
                        require(upload is not None, "Charger un fichier JSON.")
                        data = decode(upload.getvalue())
                    else:
                        data = {
                            "Étude vierge": blank_project,
                            "Exemple 3 colonnes": example_with_settings,
                            "Trame Vitré à compléter": vitre,
                        }[src]()
                    state.pop("hydro_undo", None)
                    replace(data)
                    state.stage = 1 if src=="Étude vierge" else 3
                    state.scroll_area="top"
                    for stale in ("guide_pdf","current_report","jump","return_notes","jump_request","return_point","file_error"):
                        state.pop(stale, None)
                except (ValueError, TypeError, OverflowError, RecursionError) as err:
                    state["file_error"] = "Import impossible. " + str(err)
            st.button("Remplacer l’étude ouverte", key=k("replace"), on_click=load_study)
            if "file_error" in state:
                st.error(state.pop("file_error"))
    with prod:
        field(p, "mode", "Mode", options=[CALC, CHECK])
        st.caption(
            "Vérification : fixer les tubes et les débits de fin de boucle."
            if p["mode"] == CHECK
            else "Collecteurs automatiques. Sur une boucle, choisir Auto ou imposer un diamètre. Un débit nul laisse le calcul libre."
        )
        field(p, "usage", "Usage", options=[HOME, OTHER])
        field(p, "start", "Départ réseau (°C)", step=0.5)
        field(
            p,
            "target",
            "Minimum visé en tout point (°C)",
            step=0.5,
            help="Objectif de calcul strictement supérieur à 50 °C et inférieur au départ.",
        )
        with st.expander("Critères du bureau d’études"):
            field(p, "he", "Échange extérieur (W/m².K)")
            field(
                p,
                "margin",
                "Majoration linéaire (%)",
                help="Appliquée aux tubes en plus des pertes détaillées. Éviter les doubles comptes.",
            )
        st.subheader("Production ECS")
        field(p, "prod_mode", "Type de production ECS", options=[TANK, PLATE, MANUAL])
        if p["prod_mode"] == TANK:
            field(p, "tank_dp", "Perte du ballon côté sanitaire (kPa)", step=0.1)
            st.caption(
                "Laisser vide si la perte est inconnue. Indiquer 0 si elle est négligeable. Exclure le serpentin primaire."
            )
        elif p["prod_mode"] == PLATE:
            field(p, "plate_dp", "Perte constructeur côté ECS (kPa)", step=0.1)
            field(p, "plate_q", "Débit de référence (l/h)", step=10.0)
            st.caption(
                "Estimation par le carré du rapport des débits. Le calcul suppose que tout le retour traverse l’échangeur. Pour un débit partiel ou une courbe différente, utiliser la saisie directe."
            )
        else:
            field(
                p,
                "generator",
                "Perte sanitaire au débit de bouclage (kPa)",
                help="Perte de charge de la production au débit réellement traversant. Saisir zéro uniquement si justifié.",
            )
        field(p, prod_key(p), "Référence ou justification de production")
        st.subheader("Retour du bouclage")
        if one_loop(p):
            field(p, "single_return", "Une seule vanne sur le retour",
                  help="À décocher uniquement si un second organe distinct est installé en série sur le retour commun.")
        if single_return(p):
            st.caption("Choisir la vanne dans Équilibrage. Sa perte est comptée une seule fois.")
        else:
            st.caption(
                "Une seule vanne sur le retour commun. Ne pas la compter dans les accessoires ou sur une boucle."
            )
            field(p, "general_mode", "Donnée disponible", options=[DIRECT, KNOWN, DESIGN])
            if p["general_mode"] == KNOWN:
                field(
                    p,
                    "general_kv",
                    "Kv effectif au réglage retenu",
                    step=0.001,
                    help="Kv correspondant à la position réelle de la vanne générale.",
                )
            elif p["general_mode"] == DIRECT:
                field(p, "general_dp", "Perte de la vanne générale (kPa)", step=0.1)
                st.caption("Valeur fixe à actualiser si le débit change.")
            else:
                field(p, "design_dp", "Perte à créer sur le retour général (kPa)", step=0.1)
                st.caption(
                    "Le logiciel calcule le Kv cible avec le débit total de bouclage puis les tours si la courbe est disponible."
                )
            gv = p["general_valve"]
            choose_model(gv, "common", "Vanne générale (facultative)", common=True)
            if gv["kind"] != MISSING:
                valve_details(gv, "common")
        field(
            p,
            "common_dp",
            "Autres pertes communes (kPa)",
            help="Hors production, vanne générale et accessoires déjà saisis.",
        )
        st.caption("Les sélections et calculs restent dans cette session. Conserver un JSON par indice.")
        if d:
            st.caption("Au débit de " + fmt(d["total"], 1) + " l/h")
            if single_return(p):
                st.caption("Production " + fmt(d["production"],3) + " kPa • Une vanne de retour")
            else:
                st.write(
                    "Production **"
                    + fmt(d["production"], 3)
                    + " kPa**  •  Retour général **"
                    + fmt(d["general"], 3)
                    + " kPa**"
                )
                st.caption(
                    "Kv général " + fmt(d["general_kv"], 4) + "  •  Préréglage " + d["settings"][0]["setting"]
                )
    with library:
        st.subheader("Vannes d’équilibrage ECS")
        st.caption(f"{len(CATALOG)} références documentées • Consultation indépendante de l’étude. Pour changer la vanne d’une boucle, ouvrir Équilibrage.")
        rates = {f"{i+1} · {r['label']}": r["q"] for i,r in enumerate(d["settings"])} if d else {}
        left, right = st.columns([1.3,1])
        with right:
            mode = st.selectbox("Débit de comparaison", [*rates, "Débit libre"], key=k("catflow"))
            if mode in rates:
                rate = rates[mode]
            else:
                rate = st.number_input("Débit à tester (l/h)", min_value=.001, max_value=1e7,
                                       value=100., format="%.3f", key=k("catrate"))
            st.write("Débit utilisé **"+fmt(rate,3)+" l/h**")
        with left:
            brand = st.radio("Fabricant", ["Oventrop","IMI"], horizontal=True, key=k("catbrand"))
            group = st.radio("Fonction", ["Statique","Thermostatique"], horizontal=True, key=k("catgroup"))
            models = [m for m in CATALOG if m.startswith(brand) and ((m in STATIC_DATA) == (group=="Statique"))]
            model = st.selectbox("Référence et diamètre", models, format_func=lambda m:m+" · "+article_no(m),
                                 key=k("catmodel"+brand+group))
            st.link_button("Consulter la fiche technique PDF", SOURCES[model])
        st.markdown("**" + model + "  /  " + article_no(model) + "**")
        st.caption("La perte de charge dépend du débit et de l’ouverture. Calcul pour l’eau en kPa avec 100 × (Q / Kv)², Q en m³/h. Une valeur calculable peut dépasser les limites d’emploi.")
        if model in CHARTS:
            lo,hi = CHARTS[model]
            st.info(f"Lire la page 3 de la fiche 2020, positions recommandées de {fmt(lo,1)} à {fmt(hi,1)}. Pas de table chiffrée vérifiée pour cette génération.")
            st.markdown("**Convertir un point de l’abaque**")
            st.caption("Choisir une position, puis relever le débit et la perte sur la même droite. 10 mbar valent 1 kPa.")
            a,b,c = st.columns(3)
            pos = a.number_input("Position lue", lo, hi, value=None, step=.5, key=k(model+"readpos"))
            qx = b.number_input("Débit lu (l/h)", .001, 1e7, value=None, key=k(model+"readq"))
            dx = c.number_input("Perte lue (kPa)", .001, 1e7, value=None, format="%.3f", key=k(model+"readdp"))
            if pos and qx and dx:
                inferred = qx / 1000 * math.sqrt(100 / dx)
                st.write(f"Position {fmt(pos,2)} · Kv estimé {fmt(inferred,5)} · Perte à {fmt(rate,2)} l/h **{fmt(kv_loss(rate,inferred),4)} kPa**")
                st.caption("Lecture manuelle indicative. Aucun transfert automatique vers le dimensionnement.")
        else:
            if model in STATIC_DATA:
                st.caption("Kvs à pleine ouverture " + fmt(STATIC_DATA[model][-1],3) + (" • Plage recommandée de 1 à 6,5 tours." if model == OV else " • Vérifier le passage de 1 mm et les positions intermédiaires avec IMI."))
            else:
                st.caption("Les points sont liés à la température et au régime de la vanne. Les positions ne sont pas des tours.")
            st.dataframe(catalogue_rows(model,rate), hide_index=True, width="stretch",
                         column_config={"Δp (kPa)": st.column_config.NumberColumn(format="%.6f"),
                                        "Kv (m³/h)": st.column_config.NumberColumn(format="%.3f")})
        st.download_button("Exporter toutes les références et leurs pertes à ce débit (CSV)",
                           valve_export(rate), "HydroECS_vannes.csv", "text/csv", key=k("exportvalves"))
        st.caption("F et M désignent les raccords femelle et mâle. Fiches accessibles en ligne. Vérifier la révision, la disponibilité, les justificatifs sanitaires et le passage utile de la référence retenue.")
    with net:
        st.caption(
            "Sélectionnez le tronçon sur le dessin ou dans la liste. Prolonger ajoute un tube à sa suite. En parallèle crée une branche alimentée au même endroit."
        )
        byid = {n["id"]: n for n in nodes}
        sc, btn1, btn2 = st.columns([3, 1, 1], vertical_alignment="bottom")
        sc.selectbox(
            "Tronçon à modifier",
            list(byid),
            format_func=display,
            key=k("node"),
            index=list(byid).index(state.selection),
            on_change=switch,
        )
        i = state.selection
        n = byid[i]

        def free():
            count = len(nodes) + 1
            while any(m["name"] == "TR" + str(count) for m in nodes):
                count += 1
            return "TR" + str(count)

        # Les raccourcis sous le plan conservent les mêmes règles que ses boutons.
        def add_section(op):
            try:
                changed, selected = map_command(
                    p, dict(op=op, id=i, name=free(), a=n["a"]["L"], r=n["r"]["L"], transfer=True, move=True)
                )
                state.hydro_undo = (fingerprint(changed), p, state.selection)
                replace(changed, selected)
                st.rerun()
            except InputError as err:
                st.warning(str(err))

        if btn1.button(
            "Prolonger",
            key=k("child"),
            disabled=len(nodes) >= 300,
            help="Reprend les longueurs. En bout de boucle, reprend le total des appareils et déplace les antennes, la vanne et le débit à la nouvelle extrémité. Pour personnaliser, utiliser le dessin.",
        ):
            add_section("extend")
        if btn2.button(
            "Ajouter en parallèle",
            key=k("sibling"),
            disabled=len(nodes) >= 300,
            help="Reprend les longueurs, le matériau et l’isolation. Renseigner les appareils du nouveau tronçon.",
        ):
            add_section("parallel")
        parented = any(t["parent"] == i for t in nodes)
        desc = {i}
        for _ in range(len(nodes)):
            before = len(desc)
            desc.update(t["id"] for t in nodes if t["parent"] in desc)
            if before == len(desc):
                break
        shared = sum(not any(t["parent"]==x for t in nodes) for x in desc) > 1
        auto_common = shared and p["mode"] == CALC
        calculated = next((row for row in d["rows"] if row["id"] == i), None) if d else None
        options = [""] + [j for j in byid if j not in desc]
        if n["parent"] not in options:
            options.append(n["parent"])
        a, b, c = st.columns([1.3, 1.3, 1])
        with a:
            field(n, "name", "Nom unique", i)
        with b:
            field(n, "parent", "Alimenté par", i, options=options, show=display)
        with c:
            if auto_common:
                with focus_zone(i, "q"):
                    st.caption("Débit BECS calculé")
                    st.write("**" + (fmt(calculated["q"],1)+" l/h" if calculated else "Somme des retours") + "**")
            else:
                field(
                    n,
                    "q",
                    "Débit BECS (l/h) · 0 = libre",
                    i,
                    step=5.0,
                    help="En fin de boucle, valeur imposée. Sur tronçon intermédiaire, valeur de contrôle comparée à la somme aval.",
                )
        if shared:
            route = "colonne montante" if n["riser"] else "sous-sol, vide sanitaire ou local technique"
            designation = "Collecteur automatique" if auto_common else "Contrôle du collecteur"
            st.caption(f"{designation} · Aller ECS en {route} (voir Puisage et appareils). Le retour BECS doit rester sous 1 m/s au débit cumulé des boucles.")
            if auto_common and (n["q"] or any(n[t]["size"] != AUTO for t in ("a","r"))):
                st.caption("Les valeurs relevées du collecteur sont conservées pour le mode Vérification. En dimensionnement, les diamètres et le débit BECS sont recalculés.")
        elif parented:
            st.caption(
                "Tronçon intermédiaire. Les débits des branches aval sont additionnés automatiquement."
            )
        st.caption("Mesurer chaque tuyau séparément, sans cumuler les deux trajets. Une longueur commune à plusieurs boucles se saisit une seule fois.")
        for col, s, side in zip(st.columns(2), ("a", "r"), SIDES):
            b = n[s]
            scope = i + s
            with col, st.container(border=True):
                st.markdown("#### " + PIPE_LABEL[s])
                st.caption("Vers les points de puisage" if s=="a" else "Vers la production d’eau chaude")
                field(b, "L", "Longueur " + ("aller ECS" if s == "a" else "retour BECS") + " (m)",
                      scope, step=1.0, help=PIPE_HELP[s])
                a1, a2 = st.columns(2)
                with a1:
                    field(b, "mat", "Matériau", scope, options=list(TUBES))
                with a2:
                    if auto_common:
                        with focus_zone(scope, "size"):
                            st.caption("Ø int. / ext. calculé")
                            st.write(f"**{calculated[s]['di']:g}/{calculated[s]['de']:g} mm**" if calculated else "Automatique")
                    else:
                        field(
                            b,
                            "size",
                            "Ø intérieur / extérieur (mm)",
                            scope,
                            options=[AUTO, FREE, *labels(b["mat"])] + ([UNSET] if b["size"] == UNSET else []),
                        )
                if not auto_common and b["size"] == FREE:
                    with a1:
                        field(b, "di", "Ø intérieur (mm)", scope, step=0.01)
                    with a2:
                        field(b, "de", "Ø extérieur (mm)", scope, step=0.01)
                field(b, "ambient", "Air ambiant (°C)", scope, step=1.0)
                field(
                    b,
                    "thermal",
                    "Isolation du tronçon",
                    scope,
                    options=ISO_OPTIONS,
                    help="Classe selon le diamètre extérieur du tube nu, Ul de l’ensemble isolé, ou calcul à partir de l’épaisseur et de la conductivité.",
                )
                if b["thermal"] == ISO_PHYS:
                    t1, t2 = st.columns(2)
                    with t1:
                        field(b, "insulation", "Isolant (mm)", scope, step=1.0)
                    with t2:
                        field(b, "conductivity", "λ isolant (W/m.K)", scope, step=0.001)
                elif b["thermal"] == ISO_UL:
                    field(b, "ul_input", "Ul du tube isolé (W/m·K)", scope, step=0.001)
                    st.caption(
                        "Coefficient linéique de l’ensemble tube et isolant. Pour un λ d’isolant, utiliser Épaisseur et λ."
                    )
                else:
                    slope, intercept = ISO_CLASSES[b["thermal"]]
                    st.caption(
                        f"Ul maximal de la classe retenu pour le calcul • {fmt(slope,1)} × Ø extérieur nu (m) + {fmt(intercept)}. Vérifier la classe du produit posé."
                    )
                part = next((x[s] for x in d["rows"] if x["id"] == i), None) if d else None
                if part:
                    st.caption(
                        f"Ul retenu {fmt(part['ul'],5)} W/(m·K)  ·  Déperdition {fmt(part['w']/b['L'],2)} W/m"
                    )
                with st.expander("Coudes, tés et autres singularités", expanded=bool(fitting_count(b))):
                    st.caption(
                        "Compter chaque raccord une fois sur le trajet considéré. Les ζ proposés sont indicatifs. Adapter au modèle, au diamètre et au sens du flux."
                    )
                    for key, (title, initial) in FITTINGS.items():
                        fit = b["fittings"][key]
                        left, right = st.columns([1.5, 1])
                        with left:
                            field(fit, "qty", title, scope + key, help="Quantité sur ce tube uniquement.")
                        with right:
                            field(
                                fit,
                                "coef",
                                "ζ unitaire",
                                scope + key,
                                step=0.01,
                                help=title + " • coefficient du fabricant rapporté à la vitesse du tronçon.",
                            )
                    if any(f["qty"] and f["coef"] <= 0 for f in b["fittings"].values()):
                        st.warning("Préciser le ζ du raccord avant le calcul.")
                    field(b, "fit_source", "Fiche ou justification des ζ", scope)
                    field(
                        b,
                        "zeta",
                        "Autres singularités · somme des ζ",
                        scope,
                        help="Hors coudes, tés et accessoires déjà comptabilisés.",
                    )
                    field(
                        b,
                        "skip_margin",
                        f"Exclure la majoration de {fmt(p['margin'],1)} % sur ce tube",
                        scope,
                    )
                    if p["margin"] and not b["skip_margin"] and (fitting_count(b) or b["zeta"]):
                        st.caption(
                            "La majoration forfaitaire reste ajoutée. Cocher la case si elle couvre les mêmes singularités."
                        )
                    if part:
                        st.caption(
                            f"Raccords • ζ total {fmt(fitting_zeta(b),3)} · {fmt(part['fit_loss'],5)} kPa. Autres ζ · {fmt(part['other_loss'],5)} kPa. Majoration · {fmt(part['margin'],5)} kPa."
                        )
                with st.expander("Caractéristiques du tube"):
                    if b["thermal"] == ISO_PHYS:
                        field(b, "tube_k", "λ tube équivalent (W/m.K)", scope, step=0.01)
                    field(
                        b,
                        "roughness",
                        "Rugosité (mm)",
                        scope,
                        step=0.001,
                        help="0,10 mm pour le scénario avec dépôts du § 5.5. Adapter au projet.",
                    )
                if d:
                    y = next(r for r in d["rows"] if r["id"] == i)[s]
                    st.caption(
                        f"Ø {y['di']:g}/{y['de']:g} mm    ·    {fmt(y['v'],3)} m/s au bouclage    ·    {fmt(y['w'],1)} W    ·    {fmt(y['dp'],3)} kPa"
                    )
        with st.expander("Puisage et appareils", expanded=not d):
            st.caption(
                "Débit de projet de toute la section, hors circulation. Pour ≤ 5 appareils, saisir le diamètre minimal lu dans l’abaque ou un débit justifié. Saisir le total des appareils alimentés par ce tronçon, aval compris. Aucun cumul automatique."
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                field(n, "draw", "Débit de projet (l/s) · 0 = auto", i, step=0.01)
            with c2:
                field(n, "min_a", "Ø int. mini d’abaque (mm)", i)
            with c3:
                if shared:
                    field(n, "riser", "Passage de l’aller ECS", i, options=[False, True],
                          show=lambda x: "Colonne montante" if x else "Sous-sol, vide sanitaire ou local technique",
                          help="Le lieu de passage détermine la vitesse de calcul selon la méthode générale du DTU 60.11 P1-1.")
                else:
                    field(n, "vmax", "Vitesse max. aller (m/s)", i, step=0.1)
            cols = st.columns(4)
            for j, name in enumerate(APPS):
                with cols[j % 4]:
                    field(n["fixtures"], name, name, i + "app")
            st.caption(
                f"Appareils desservis : {sum(n['fixtures'].values())}. Pour les petits groupes, voir les coefficients d’usage et l’abaque du guide p. 47."
            )
        v = n["valve"]
        if parented:
            if v["kind"] != MISSING:
                choose_model(
                    v,
                    i + "van",
                    "Retirer la vanne de fin de boucle pour ce tronçon intermédiaire",
                    intermediate=True,
                )
            st.caption("Tronçon intermédiaire. Les vannes des retours se règlent dans Équilibrage.")
        else:
            with st.container(border=True):
                st.text("Vanne sur le retour • " + valve_label(v))
                st.button(
                    "Régler cette boucle",
                    key=k(i + "openbal"),
                    on_click=go_to,
                    args=("Vanne de la boucle", "kind", i, i + "van", "Choisir un modèle pour ce retour."),
                )
        with st.expander("Accessoires du tronçon · Kv ou kPa", expanded=bool(n["equipment"])):
            st.caption(
                "Quantité en série. Un seul calcul par accessoire. Ne pas ressaisir la même perte dans les singularités ou les pertes communes."
            )
            for e in n["equipment"]:
                j = e["id"]
                st.divider()
                cols = st.columns([2, 1, 1])
                with cols[0]:
                    field(e, "name", "Référence", j)
                with cols[1]:
                    field(e, "side", "Position", j, options=list(SIDES))
                with cols[2]:
                    field(e, "count", "Quantité", j)
                device_fields(e, j, next(x["q"] for x in d["rows"] if x["id"] == i) if d else None)
                field(e, "source", "Notice ou hypothèse", j)
                dest = st.selectbox(
                    "Tronçon destinataire",
                    list(byid),
                    index=list(byid).index(i),
                    format_func=display,
                    key=k(j + "dest"),
                )
                l, r = st.columns(2)
                if l.button("Déplacer sur ce tronçon", key=k(j + "move"), disabled=dest == i):
                    n["equipment"].remove(e)
                    byid[dest]["equipment"].append(e)
                    refresh(dest)
                if r.button("Retirer cet accessoire", key=k(j + "del")):
                    n["equipment"].remove(e)
                    refresh()
            if st.button("Ajouter un accessoire", key=k(i + "addacc"), disabled=len(n["equipment"]) >= 300):
                n["equipment"].append(accessory())
                refresh()
        with st.expander("Dupliquer ou supprimer le tronçon sélectionné"):
            st.caption(
                "La duplication reprend les données locales en parallèle, sans descendants. Une suppression emporte les accessoires et antennes de cette ligne."
            )
            if st.button("Dupliquer", key=k(i + "clone"), disabled=len(nodes) >= 300):
                new = deepcopy(n)
                new.update(id=uid(), name=free())
                for a in new["ends"] + new["equipment"]:
                    a["id"] = uid()
                nodes.append(new)
                refresh(new["id"], review=True)
            ok = st.checkbox("Confirmer la suppression de cette ligne", key=k(i + "ok"))
            if st.button("Supprimer", key=k(i + "remove"), disabled=not ok or parented or len(nodes) == 1):
                nodes.remove(n)
                refresh(n["parent"] or nodes[0]["id"], review=True)
            if parented:
                st.caption("Réaffecter les descendants avant suppression.")

    with balance:
        st.subheader("Équilibrage des retours")
        st.caption(
            "Une seule vanne équipe le retour de cette boucle. Sélectionner son modèle sur la ligne ci-dessous."
            if single_return(p) else "Le retour commun se règle dans l’onglet Production ECS. Sélectionne une vanne sur chaque ligne de ce tableau. Le modèle et la méthode de contrôle de la boucle sélectionnée se règlent sous le tableau."
        )
        if d and not single_return(p):
            common = d["settings"][0]
            with st.container(border=True):
                st.markdown("**Retour général**")
                st.text(common["model"])
                st.caption(
                    f"Débit total {fmt(d['total'],1)} l/h   •   Perte {fmt(d['general'],3)} kPa   •   Kv {fmt(d['general_kv'],4)}"
                )
                show_valve_result(common)
        parents = {x["parent"] for x in nodes}
        terminals = [x for x in nodes if x["id"] not in parents]
        results_by_id = (
            {branch["id"]: line for branch, line in zip(d["branches"], d["settings"][-len(d["branches"]):])} if d else {}
        )
        if terminals:
            active = next((x for x in terminals if x["id"] == state.selection), terminals[0])
            st.markdown("#### Boucles terminales")
            st.caption(
                "Le Kv cible est calculé pour équilibrer les chemins. Les pertes indiquées correspondent à la pression disponible sur la vanne. Les consignes en °C sont saisies."
            )
            widths = [1.6, 3.2, 1, 1, 1.1, 1.5, 1.1]
            for col, title in zip(
                st.columns(widths), ["Retour", "Vanne et DN", "l/h", "kPa", "Kv cible", "Réglage", "Détail"]
            ):
                col.markdown("**" + title + "**")
            for branch in terminals:
                bid = branch["id"]
                vb = branch["valve"]
                row = results_by_id.get(bid)
                cols = st.columns(widths, vertical_alignment="center")
                cols[0].text(("• " if bid == active["id"] else "") + ("Retour unique" if single_return(p) else branch["name"]))
                with cols[1]:
                    choose_model(vb, bid + "van", "Vanne de " + branch["name"], node=bid)
                for col, key, prec in zip(cols[2:5], ["q", "dp", "kv"], [1, 3, 4]):
                    col.text(fmt(row[key], prec) if row else "—")
                cols[5].text(
                    (row["setting"] if row["setting"] != "—" else row["status"]) if row else "En attente"
                )
                cols[6].button(
                    "Détails",
                    key=k(bid + "editval"),
                    on_click=go_to,
                    args=(
                        branch["name"],
                        "detail",
                        bid,
                        bid + "van",
                        "Vérifie les caractéristiques de la vanne sélectionnée.",
                    ),
                )
            vid = active["id"]
            sv = active["valve"]
            with st.container(border=True):
                st.subheader("Boucle sélectionnée")
                st.text("Retour unique" if single_return(p) else active["name"])
                with focus_zone(vid + "van", "detail"):
                    st.button(
                        "Revoir le modèle",
                        key=k(vid + "returnmodel"),
                        on_click=go_to,
                        args=(
                            active["name"],
                            "kind",
                            vid,
                            vid + "van",
                            "Sélectionne une vanne pour cette boucle.",
                        ),
                    )
                rec = results_by_id.get(vid)
                if rec:
                    show_valve_result(rec)
                valve_details(sv, vid + "van", rec["q"] if rec else None)
                if len(terminals) > 1 and sv["kind"] != MISSING:
                    st.divider()
                    st.caption(
                        "Recopie le modèle, ses caractéristiques et sa consigne thermostatique. La méthode de contrôle de chaque boucle et la vanne générale sont conservées. Les préréglages sont recalculés séparément."
                    )

                    def apply_all():
                        backup = deepcopy(p)
                        copy_valves(p, vid)
                        replace(p, vid)
                        state.hydro_undo = (fingerprint(p), backup, vid)
                        state.copied_models = len(terminals)

                    st.button(
                        "Appliquer cette vanne à toutes les boucles",
                        key=k(vid + "apply"),
                        on_click=apply_all,
                        type="primary",
                    )
                if "copied_models" in state:
                    st.success(
                        f"Modèle appliqué à {state.pop('copied_models')} boucles. Annulation disponible sur le synoptique avant la prochaine modification."
                    )
            if d:
                st.markdown("#### Fiche de réglage chantier")
                if d["issues"] or d["limits"]:
                    st.warning("Document provisoire. Lever les écarts et réserves avant tout réglage.")
                _, headers, lines = tables(p, d)[-1]
                st.dataframe([dict(zip(headers, row)) for row in lines], width="stretch", hide_index=True)
                st.caption("Cette fiche et le tableau des relevés sont inclus dans le rapport PDF détaillé.")
    with ends_tab:
        st.subheader("Antennes • du piquage au point de puisage")
        st.markdown(
            "Une **antenne** est le tube d’eau chaude qui part de la boucle et va jusqu’à un ou plusieurs appareils **sans tuyau de retour**. Sa saisie permet de vérifier la longueur, le volume d’eau et la température prévue au robinet."
        )
        st.caption(
            "Le débit de recirculation ne traverse pas ces tubes. Pour le dimensionnement au puisage, renseigne le total desservi par chaque tronçon dans « Tronçons » puis « Puisage et appareils »."
        )
        field(
            p,
            "loop_only",
            "Bouclage seul • exclure le contrôle des antennes",
            help="Les antennes déjà saisies restent enregistrées. Cette exclusion est indiquée dans le rapport.",
        )
        if p["loop_only"]:
            st.info(
                "Seul le bouclage est étudié. Décoche cette option pour afficher les antennes et contrôler les puisages. Les données restent enregistrées."
            )
        else:
            with st.expander("Exemple de saisie • une douche à 4 m de la colonne"):
                st.markdown(
                    """1. Choisis la colonne où se trouve le piquage. Chaque antenne part de la fin du tronçon sélectionné. Si le piquage est au milieu, scinde la canalisation à cet endroit pour obtenir un cumul exact.
2. Clique sur **Ajouter une antenne** et nomme-la « Douche chambre 12 ».
3. Saisis la longueur réelle du tube, par exemple **4 m**, et le diamètre **intérieur** du tube, par exemple **12 mm**. Le volume calculé est de **0,452 L**.
4. Indique la température maximale prévue au robinet, par exemple **50 °C**, et coche « Pièce destinée à la toilette » pour la salle d’eau.
5. Pour plusieurs appareils, vérifie le parcours jusqu’au plus éloigné. Sépare les parcours si les conditions diffèrent. Le calcul suppose un diamètre constant par parcours."""
                )
                st.caption(
                    "Les valeurs d’exemple sont à remplacer par les données du plan et du projet. Les volumes des parcours qui partagent une partie de tube ne doivent pas être additionnés."
                )

            def change_tap():
                if not current_node(state.get(k("tap_node"))):
                    return
                state.selection = state[k("tap_node")]
                state[k("node")] = state.selection

            def new_tap():
                t = terminal()
                names = {t0["name"] for t0 in n["ends"]}
                num = 1
                while "Antenne " + str(num) in names:
                    num += 1
                t["name"] = "Antenne " + str(num)
                n["ends"].append(t)
                p["terminals_ok"] = False
                state.pop(k("p-terminals_ok"), None)
                go_to(
                    "Saisir le repère",
                    "name",
                    i,
                    t["id"],
                    "Indique le local et le point desservi, puis remplace les valeurs proposées par celles du projet.",
                )

            with focus_zone("p", "add_end"):
                dest, add = st.columns([2, 1], vertical_alignment="bottom")
                dest.selectbox(
                    "Tronçon où se trouve le piquage",
                    list(byid),
                    format_func=display,
                    index=list(byid).index(i),
                    key=k("tap_node"),
                    on_change=change_tap,
                )
                add.button(
                    "Ajouter une antenne",
                    key=k(i + "end"),
                    type="primary",
                    on_click=new_tap,
                    disabled=len(n["ends"]) >= 300,
                    width="stretch",
                )
            st.caption(
                "Seuils de contrôle du projet • longueur 8 m, volume final 3 L, température maximale de 50 °C en pièce de toilette et 60 °C ailleurs. Vérifier le champ d’application de l’article 36 et les cas particuliers."
            )
            for t in n["ends"]:
                j = t["id"]
                with st.container(border=True):
                    cols = st.columns([1.5, 1, 1, 1])
                    with cols[0]:
                        field(t, "name", "Point desservi", j)
                    with cols[1]:
                        field(
                            t,
                            "length",
                            "Longueur (m)",
                            j,
                            step=0.1,
                            help="Du piquage jusqu’au robinet, en suivant le tube.",
                        )
                    with cols[2]:
                        field(
                            t,
                            "diameter",
                            "Ø intérieur (mm)",
                            j,
                            step=0.1,
                            help="Diamètre de passage, à vérifier sur la fiche du tube.",
                        )
                    with cols[3]:
                        field(
                            t,
                            "temp",
                            "T° max. au robinet (°C)",
                            j,
                            step=0.5,
                            help="Température maximale prévue au point de puisage après limitation éventuelle.",
                        )
                    field(t, "toilet", "Pièce destinée à la toilette (salle de bains, douche…)", j)
                    if min(t["length"], t["diameter"]) > 0:
                        vol = terminal_volume(t)
                        st.markdown(f"**Volume du tube final · {fmt(vol,3)} L**")
                        flags = [
                            label
                            for fail, label in [
                                (t["length"] > 8, "longueur > 8 m"),
                                (vol > 3 + EPS, "volume > 3 L"),
                                (t["temp"] > (50 if t["toilet"] else 60), "température au-dessus du seuil"),
                                (not 0 < t["temp"] <= p["start"], "température incompatible avec le départ"),
                            ]
                            if fail
                        ]
                        if flags:
                            st.warning("À vérifier • " + ", ".join(flags))
                    if st.button("Retirer cette antenne", key=k(j + "del")):
                        n["ends"].remove(t)
                        refresh(review=True)
            listed = [
                {
                    "Tronçon": node["name"],
                    "Point desservi": t["name"],
                    "Longueur (m)": t["length"],
                    "Ø int. (mm)": t["diameter"],
                    "Volume (L)": fmt(terminal_volume(t), 3) if min(t["length"], t["diameter"]) > 0 else "—",
                    "T° max. (°C)": t["temp"],
                    "Pièce de toilette": "Oui" if t["toilet"] else "Non",
                }
                for node in nodes
                for t in node["ends"]
            ]
            if listed:
                st.markdown("#### Ensemble de l’installation")
                st.dataframe(listed, hide_index=True, width="stretch")
                field(
                    p,
                    "terminals_ok",
                    "Antennes recensées et températures vérifiées pour toute l’installation",
                    help="Valide le recensement. Les écarts éventuels restent visibles.",
                )
            else:
                st.info(
                    "Aucune antenne saisie. Choisis le tronçon de départ et ajoute le premier point desservi."
                )
    with plan:
        st.subheader("Schéma hydraulique à retour direct")
        st.caption(
            "Le fichier SVG reprend le dessin et les valeurs affichées, sans les boutons. Les pastilles numérotées sur les tubes regroupent les raccords et accessoires par sens. Survoler les pastilles pour afficher le détail. Le rapport détaillé reprend ce même synoptique avec les diamètres, débits et vitesses."
        )
        try:
            drawing = hydraulic_svg(p, d)
            st.download_button(
                "Télécharger le synoptique (SVG)",
                drawing.encode("utf-8"),
                "Synoptique_ECS.svg",
                "image/svg+xml",
                on_click="ignore",
            )
            st.markdown("#### Contrôle indépendant des valeurs saisies")
            st.caption(
                "Valeurs lues sur plan ou mesurées. L’écart compare le parent aux enfants directs lorsque tous sont renseignés."
            )
            st.dataframe(diagnostics(p), hide_index=True, width="stretch")
        except InputError as err:
            st.warning(str(err))
    with results:
        if not d:
            st.info(
                "Corriger les points signalés avant l’édition de la note. Le projet JSON reste téléchargeable."
            )
        else:
            if p["mode"] == CALC and not d["issues"]:
                st.caption(
                    "Le JSON de vérification reprend les tubes sélectionnés et les débits calculés en fin de boucle. Enregistrez-le puis ouvrez-le dans l’onglet Fichiers pour saisir les relevés de chantier."
                )
                st.download_button(
                    "Créer une copie de vérification JSON",
                    encode(freeze_study(p, d)),
                    filename + "_verification.json",
                    "application/json",
                    key=k("freeze"),
                )
            groups = tables(p, d)
            st.download_button(
                "Détail des calculs CSV", csv_export(groups), filename + ".csv", mime="text/csv", key=k("csv")
            )
            st.caption(
                "HMT au débit étudié. Les pertes des chemins excluent les équipements généraux et la vanne terminale. Le Kv cible est théorique."
            )
            for title, headers, rows in groups:
                st.markdown("#### " + title)
                st.dataframe([dict(zip(headers, row)) for row in rows], hide_index=True, width="stretch")
            st.caption(
                f"Résidu du bilan énergétique : {d['error_w']:.3g} W. Empreinte de la saisie : {d['reference']}."
            )
    with report:
        st.subheader("Rapport de l’installation")
        st.caption(
            "Les coordonnées de l’opération, le rédacteur, la date, l’indice et les observations se renseignent dans « Affaire et méthode »."
        )
        if not d:
            state.pop("current_report", None)
            st.warning(
                "Corrige les données qui bloquent le calcul pour éditer le rapport de cette installation."
            )
        else:
            st.text(
                f"{p['title']}   •   {p['number'] or 'N° à compléter'}   •   Indice {p['index']}   •   {p['day']}"
            )
            st.caption(scope_text(p))
            a, b, c = st.columns(3)
            a.metric("Débit de bouclage", fmt(d["total"] / 1000, 4) + " m³/h")
            b.metric("HMT indicative", fmt(d["hmt"]) + " mCE" if d["hmt"] is not None else "Incomplète")
            c.metric("Boucles", str(len(d["branches"])))
            with st.expander("Détail de la HMT • chemin vers " + d["critical"]):
                _, costs = pressure_breakdown(p, d)
                st.dataframe(
                    [
                        dict(zip(["Poste", "Donnée retenue", "Perte (kPa)", "Hauteur (mCE)"], row))
                        for row in costs
                    ],
                    hide_index=True,
                    width="stretch",
                )
                st.caption(
                    "Le chemin retenu inclut sa vanne terminale. Les pertes communes ne sont comptées qu’une fois. Si une donnée manque, la HMT reste incomplète."
                )
            if d["issues"] or d["limits"]:
                st.warning(
                    verdict(d)
                    + " • Les écarts et réserves restent consultables dans le logiciel."
                )
            edition = st.radio(
                "Contenu du document",
                ["Rapport détaillé", "Fiche de synthèse"],
                horizontal=True,
                key=k("edition"),
            )
            full = edition == "Rapport détaillé"
            st.caption(
                "Synthèse, synoptique du site avec les diamètres, débits et vitesses, justification de la HMT, calculs par tronçon, isolation, raccords, accessoires, équilibrage, antennes et méthode."
                if full
                else "Résultats clés et hypothèses générales."
            )
            sections = pdf_section_choices(st, k("report_sections"), full)
            signature = (d["reference"], full, VERSION, sections)
            if state.get("current_report", (None,))[0] != signature:
                state.pop("current_report", None)
            if st.button("Générer le PDF", key=k("generate"), type="primary"):
                try:
                    with st.spinner("Préparation du rapport…"):
                        state.current_report = (signature, pdf_export(p, d, full, sections))
                except ImportError:
                    st.error("Ajouter reportlab au fichier requirements.txt pour créer le PDF.")
                except Exception as exc:
                    state.pop("current_report", None)
                    st.error("Édition impossible. " + str(exc))
            if "current_report" in state:
                indice = re.sub(r"[^a-zA-Z0-9_-]", "_", p["index"])[:16]
                st.download_button(
                    "Télécharger le rapport détaillé" if full else "Télécharger la fiche de synthèse",
                    state.current_report[1],
                    filename + ("_Rapport_" if full else "_Synthese_") + "Ind" + indice + ".pdf",
                    mime="application/pdf",
                    on_click="ignore",
                    key=k("pdf"),
                )
                st.caption(
                    "PDF prêt • étude "
                    + d["reference"]
                    + ". Toute modification de l’étude nécessite une nouvelle génération."
                )
    with info:
        a, b = st.columns(2)
        for ix, (key, label) in enumerate(
            [
                ("title", "Opération"),
                ("number", "N° affaire"),
                ("address", "Adresse"),
                ("owner", "Maîtrise d’ouvrage"),
                ("designer", "MOE ou BE"),
                ("author", "Rédacteur"),
                ("index", "Indice"),
                ("day", "Date d’étude"),
            ]
        ):
            with (a, b)[ix % 2]:
                field(p, key, label)
        field(p, "notes", "Hypothèses, sources et observations", kind="memo")
        st.subheader("Méthode et limites")
        for t in NOTES:
            st.write(t)
        st.markdown(
            "[Classes d’isolation • ATEE, tableau 4](https://atee.fr/system/files/2022-02/BAR-TH-160_FC_Isolation%20d%27un%20reseau%20hydraulique%20de%20chauffage%20ou%20ECS%20v39.pdf#page=9)  •  [Raccords • tableau 9](https://www.d-a.ch/da/download-center/catalogue/adduction-d%27eau-et-technique-du-b%C3%A2timent/syst%C3%A8me-%C3%A0-sertir-d-a-chauffage-n%C2%B02-2.pdf#page=55)"
        )
        st.markdown(
            "[Guide Cegibat](https://cegibat.grdf.fr/sites/default/files/assets/GUIDE%20bouclage-Fev%202021-FF.pdf)  •  [Notice IMI](https://cdn.tessa.imihy.eimed-project.de/608048/TA-Therm_ZERO_FR_low.pdf)  •  [Arrêté du 23 juin 1978](https://www.legifrance.gouv.fr/loda/id/LEGITEXT000006074117)"
        )

    area = state.pop("scroll_area",None)
    if area and not jump:
        scroll = st.components.v2.component("rihet_section",html="<span></span>",js=SECTION_JS)
        scroll(data=dict(area=area),key="section_"+uid())
    if jump:
        locate = st.components.v2.component(
            "rihet_navigate", html='<span aria-hidden="true"></span>', js=NAV_JS
        )
        locate(
            data=dict(anchor="note_list" if going_back else target_key, back=going_back),
            key="rihet_navigate_" + jump["token"],
        )


if __name__ == "__main__":
    main()
