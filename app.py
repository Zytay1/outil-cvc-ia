"""HydroECS RIHET — outil de calcul et contrôle des réseaux ramifiés à retour direct.
Lancement : streamlit run app.py. Importable sans lancer l'interface.
"""

from __future__ import annotations

import base64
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

VERSION = "2.0.1"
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
SIDES = ("Aller", "Retour")
EPS = 1e-8
C = 4180 / 3600  # Wh/(l.K) pour rho = 1 000 kg/m³
G = 9.81  # kPa/mCE


class InputError(ValueError):
    """Donnée manquante, incohérente ou configuration hors domaine."""


def require(test, message):
    if not test:
        raise InputError(message)


def uid():
    return uuid.uuid4().hex[:12]


def labels(material):
    return {f"{i:g}/{o:g}": (i, o) for i, o in TUBES[material][1]}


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
    )


def valve():
    return dict(kind=MISSING, name="", source="", kv=0.0, turns="", passage=0.0, setting=55.0)


def accessory():
    return dict(id=uid(), name="Accessoire", side="Retour", kv=1.0, count=1, source="")


def terminal():
    return dict(id=uid(), name="Antenne", length=1.0, diameter=12.0, temp=50.0, toilet=True)


def segment(name, parent="", L=15.0, mat=CU):
    return dict(
        id=uid(),
        name=name,
        parent=parent,
        a=pipe(L, mat),
        r=pipe(L, mat),
        vmax=1.5,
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
        schema=2,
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
        vmax_col=0.95,
        j_col=0.0,
        pump="",
        pump_curve="",
        terminals_ok=False,
        nodes=[segment("Départ général")],
        catalog=[],
    )


def demonstration():
    p = project()
    p.update(
        title="Démonstration · trois colonnes",
        number="ESSAI",
        vmax_col=0.50,
        j_col=150.0,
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
    examples = {"nodes": segment(""), "ends": terminal(), "equipment": accessory(), "catalog": accessory()}
    ids = set()

    def check(v, model, key):
        msg = f"Structure ou valeur invalide pour « {key} »."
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
            if key not in ("notes", "pump_curve", "turns"):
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
        data["schema"] == 2 and data["mode"] in (CALC, CHECK) and data["usage"] in (HOME, OTHER),
        "Version ou mode inconnu.",
    )
    require(data["nodes"], "Étude vide.")
    for n in data["nodes"]:
        for s in ("a", "r"):
            b = n[s]
            require(
                b["mat"] in TUBES and b["size"] in [AUTO, UNSET, FREE, *labels(b["mat"])],
                "Tube incompatible avec le matériau.",
            )
        require(n["valve"]["kind"] in (MISSING, STAT, THERM, TA), "Type de vanne inconnu.")
        for a in n["equipment"]:
            require(a["side"] in SIDES, "Position d’accessoire inconnue.")
    for a in data["catalog"]:
        require(a["side"] in SIDES, "Côté inconnu.")
    return data


def decode(blob):
    require(len(blob) < 4_000_000, "Fichier trop volumineux (4 Mo maximum).")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Clé JSON dupliquée.")
        return dict(pairs)

    return validate_schema(json.loads(blob.decode("utf-8-sig"), object_pairs_hook=unique))


def hierarchy(nodes):
    N = {n["id"]: n for n in nodes}
    require(len(N) == len(nodes) > 0, "Repères internes en double ou réseau vide.")
    names = [n["name"].strip().casefold() for n in nodes]
    require(all(names) and len(set(names)) == len(names), "Utiliser un nom unique et non vide par tronçon.")
    children = {i: [] for i in N}
    roots = []
    for i, n in N.items():
        parent = n["parent"]
        if not parent:
            roots.append(i)
        else:
            require(parent in N, f"{n['name']} : parent inconnu.")
            children[parent].append(i)
    order = roots[:]
    for i in order:
        order.extend(children[i])
    require(len(order) == len(N), "Cycle détecté. Seuls les arbres à retour direct sont pris en charge.")
    paths = {}
    leaves = {}
    for i in order:
        paths[i] = paths.get(N[i]["parent"], []) + [i]
    for i in reversed(order):
        leaves[i] = [j for c in children[i] for j in leaves[c]] or [i]
    return N, children, order, paths, leaves


def speed(q, d):
    """l/h et mm vers m/s."""
    return 4 * q / (3.6 * math.pi * d * d)


def flow(v, d):
    return v * 3.6 * math.pi * d * d / 4


def u_linear(b, diam, he):
    di, de = diam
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


def curve(raw, pump=False):
    """Une paire par ligne, séparateur point-virgule. Virgule décimale acceptée."""
    pts = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            x, y = map(float, line.replace(",", ".").split(";"))
        except ValueError:
            raise InputError("Courbe illisible. Saisir une paire x;y par ligne.") from None
        require(0 <= x < 1e7 and 0 <= y < 1e7 and (pump or y > 0), "Valeur de courbe hors domaine.")
        require(
            not pts or (x > pts[-1][0] and (pump or y > pts[-1][1])),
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
    aggregates = {}
    out = {}
    warnings = []
    for i in reversed(order):
        n = N[i]
        msg = n["name"] + " — "
        apps = {k: n["fixtures"][k] + sum(aggregates[c][k] for c in ch[i]) for k in APPS}
        aggregates[i] = apps
        count = sum(apps.values())
        gross = sum(v * APPS[k][0] for k, v in apps.items())
        weight = None if apps["Bac à laver"] else sum(v * (APPS[k][1] or 0) for k, v in apps.items())
        q = n["draw"]
        manual = q > 0
        require(
            q >= 0 and n["min_a"] >= 0 and 0 < n["vmax"] <= 5,
            msg + "débit, diamètre minimal ou vitesse aller invalide.",
        )
        if not manual:
            require(p["usage"] == HOME, msg + "renseigner le débit de puisage de projet pour cet usage.")
            require(
                not any(out[c]["manual"] for c in ch[i]),
                msg + "confirmer le débit total de puisage en amont des valeurs imposées.",
            )
            if count > 5:
                q = gross * 0.8 / math.sqrt(count - 1)
            else:
                coeff = f" Coefficients cumulés : {weight:g}." if weight is not None else ""
                require(
                    count and n["min_a"] > 0,
                    msg
                    + f"{count} appareil(s)."
                    + coeff
                    + " Renseigner le Ø minimal issu de l’abaque P1-1 ou un débit de projet justifié.",
                )
                q = 0.0
                warnings.append(
                    msg + "dimensionné par Ø d’abaque saisi. Vitesse de puisage non évaluée sans débit."
                )
        if manual and count <= 5 and n["min_a"] <= 0:
            warnings.append(msg + "débit imposé. Vérifier le Ø minimal de l’aller auprès du BE.")
        if q and any(out[c]["draw"] > q + EPS for c in ch[i]):
            warnings.append(
                msg + "débit de puisage inférieur à celui d’un tronçon aval. Vérifier la simultanéité."
            )
        out[i] = dict(draw=q, count=count, weight=weight, manual=manual)
    return out, warnings


def compute(p):
    """Retourne des diagnostics, sans mutation du projet. Les écarts ne sont jamais corrigés en silence."""
    validate_schema(p)
    N, ch, order, paths, leaves = hierarchy(p["nodes"])
    leaves_ids = [i for i in order if not ch[i]]
    fixed = {i for i in leaves_ids if N[i]["q"] > 0}
    verify = p["mode"] == CHECK
    start = p["start"]
    target = p["target"]
    require(
        50 < target < start <= 90,
        "Exiger 50 °C < objectif de point froid < départ ≤ 90 °C. Objectif de calcul avec marge (§ 5).",
    )
    require(0 < p["he"] <= 200 and 0 <= p["margin"] <= 100, "Échange extérieur ou majoration invalide.")
    require(p["generator"] is None or p["generator"] >= 0, "Perte de production négative.")
    require(p["general_kv"] is None or p["general_kv"] >= 0.001, "Kv général invalide.")
    require(
        0.2 <= p["vmax_col"] < 1 and 0 <= p["j_col"] <= 5000,
        "Critères du collecteur invalides. Vitesse de 0,2 à moins de 1 m/s et perte de 0 à 5 000 Pa/m.",
    )
    require(p["common_dp"] >= 0, "Pertes communes négatives.")
    issues = []
    warnings = []
    limits = []
    if p["usage"] == OTHER:
        limits.append("Hors habitation/bureaux. Critères techniques de comparaison à confirmer au marché.")
    if not p["nodes"] or len(p["nodes"]) > 300:
        raise InputError("Prévoir entre 1 et 300 tronçons.")
    if not p["title"].strip():
        limits.append("Nom d’affaire manquant.")
    if not p["terminals_ok"]:
        limits.append("Recensement des antennes et températures de puisage à confirmer.")
    if p["generator"] is None:
        limits.append("Perte de production inconnue. HMT complète indisponible.")
    if p["general_kv"] is None:
        limits.append("Organe de réglage général du retour non documenté. HMT complète indisponible.")
    for i, n in N.items():
        name = n["name"] + " — "
        require(0 <= n["q"] <= 1e6, name + "débit de retour invalide.")
        if n["q"]:
            require(n["q"] >= 0.01, name + "débit trop faible pour cette plage de calcul.")
        if verify and not ch[i]:
            require(n["q"] > 0, name + "saisir le débit de retour en vérification.")
        if ch[i] and n["valve"]["kind"] != MISSING:
            raise InputError(
                name + "ce tronçon est devenu intermédiaire. Déplacer ou retirer sa vanne de fin de boucle."
            )
        for side in ("a", "r"):
            b = n[side]
            require(0 < b["L"] <= 10000, name + "renseigner une longueur positive par sens (≤ 10 000 m).")
            require(-50 <= b["ambient"] < target, name + "ambiance hors domaine de refroidissement.")
            require(
                0 <= b["insulation"] <= 500 and 0 < b["conductivity"] <= 2 and 0 < b["tube_k"] <= 1000,
                name + "isolant ou conductivité invalide.",
            )
            require(
                0 <= b["roughness"] <= 1 and 0 <= b["zeta"] <= 1e4,
                name + "rugosité ou coefficient singulier invalide.",
            )
            require(b["size"] != UNSET, name + "choisir à nouveau le tube après changement de matériau.")
            if verify:
                require(b["size"] != AUTO, name + "fixer les deux tubes en vérification.")
        for a in n["equipment"]:
            require(
                a["count"] >= 1 and 0.001 <= a["kv"] <= 100000 and a["name"].strip(),
                name + "accessoire sans nom, quantité ou Kv valable.",
            )
            if not a["source"].strip():
                limits.append(name + "Kv à documenter pour " + a["name"] + ".")
    draw, w = inlet_draw(p, N, ch, order)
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
                require(opts, n["name"] + " — aller hors gamme, revoir le réseau ou la série de tubes.")
            else:
                if b["size"] == FREE:
                    require(2 <= b["di"] < b["de"] <= 500, n["name"] + " — renseigner 2 ≤ Di < De ≤ 500 mm.")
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
            N[i]["name"] + (" — aller" if s == "a" else " — retour") + " hors gamme. Revoir la conception.",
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
                jlim = p["j_col"]
                excessive = (
                    jlim
                    and 1000 * friction(Q[i], diam[i, "r"][0], 1, n["r"]["roughness"], nu_water(target))[0]
                    > jlim
                )
                if (len(leaves[i]) == 1 and v > 0.50 + EPS) or (
                    len(leaves[i]) > 1 and (v > p["vmax_col"] + EPS or excessive)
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
            "Températures ou diamètres non convergés après 150 passes. Revoir les débits imposés, les pertes et les gammes."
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
            issues.append(msg + f"retour indiqué {n['q']:.2f} l/h, somme aval {Q[i]:.2f} l/h.")
        if ch[i]:
            require(abs(math.fsum(Q[c] for c in ch[i]) - Q[i]) < 0.01, msg + "bilan de débit non fermé.")
        if back[i] < target - 1e-6:
            issues.append(msg + f"point froid à {back[i]:.3f} °C, objectif {target:g} °C non atteint.")
        if diam[i, "r"][0] > diam[i, "a"][0]:
            issues.append(msg + "retour plus grand que l’aller. Revoir la conception (§ 5.4).")
        if diam[i, "a"][0] < n["min_a"]:
            issues.append(msg + "aller inférieur au diamètre minimal saisi.")
        if any(diam[i, "a"][0] < diam[c, "a"][0] for c in ch[i]):
            warnings.append(msg + "diamètre aller inférieur à celui d’un tronçon aval.")
        parts = {}
        for s, side, t0, t1 in [("a", "Aller", entry[i], end[i]), ("r", "Retour", mix[i], back[i])]:
            b = n[s]
            di, de = diam[i, s]
            prefix = msg + side + " — "
            if di < MIN_D[b["mat"]] or (b["mat"] == PER and de < 16) or (b["mat"] == CU and de < 14):
                issues.append(prefix + "diamètre inférieur au minimum pour le matériau.")
            if b["insulation"] <= 0 or u[i, s] > 0.0033 * de + 0.22 + EPS:
                issues.append(prefix + "isolation absente ou Ul supérieur au plafond du § 4.2.")
            v = speed(Q[i], di)
            vp = speed(draw[i]["draw"] * 3600, di) if s == "a" and draw[i]["draw"] else None
            if s == "a" and max(v, vp or 0) > n["vmax"] + EPS:
                issues.append(prefix + "vitesse supérieure au critère de projet.")
            if s == "r":
                if not collective and v < 0.2 - EPS:
                    issues.append(prefix + "vitesse inférieure à 0,20 m/s.")
                if not collective and v > 0.50 + EPS:
                    warnings.append(prefix + "dépassement du conseil de 0,50 m/s.")
                if collective and (v >= 1 or v > p["vmax_col"] + EPS):
                    issues.append(prefix + "collecteur au-dessus du critère de vitesse retenu.")
                if collective and v < 0.20:
                    warnings.append(
                        prefix + "faible vitesse dans le collecteur. Contrôler les conditions d’exploitation."
                    )
            lin, reynold = friction(Q[i], di, b["L"], b["roughness"], nu_water((t0 + t1) / 2))
            if s == "r" and collective and p["j_col"] and lin * 1000 / b["L"] > p["j_col"] + EPS:
                issues.append(prefix + "perte linéique supérieure au critère retenu.")
            if 2300 <= reynold < 4000:
                warnings.append(prefix + "régime de transition, incertitude sur le frottement.")
            extra = lin * p["margin"] / 100 + b["zeta"] * v**2 / 2
            devices = sum(a["count"] * kv_loss(Q[i], a["kv"]) for a in n["equipment"] if a["side"] == side)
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
        for t in n["ends"]:
            require(
                t["length"] > 0 and t["diameter"] > 0 and 0 < t["temp"] <= start, msg + "antenne invalide."
            )
            vol = math.pi * t["diameter"] ** 2 * t["length"] / 4000
            upstream = sum(math.pi * diam[k, "a"][0] ** 2 * N[k]["a"]["L"] / 4000 for k in paths[i])
            tag = msg + t["name"] + " — "
            if t["length"] > 8:
                issues.append(tag + "antenne supérieure à 8 m (§ 4.3).")
            if vol > 3 + EPS:
                issues.append(tag + "tube final supérieur à 3 l (critère de projet, art. 36 selon champ).")
            if t["temp"] > (50 if t["toilet"] else 60):
                issues.append(tag + "température de puisage supérieure au seuil retenu.")
            endings.append(dict(node=n["name"], **t, volume=vol, full=vol + upstream))
    residual = abs(loss_total - C * total * (start - final))
    require(residual <= max(1e-6, 0.001 * loss_total), "Échec du bilan énergétique.")
    if not endings and p["terminals_ok"]:
        limits.append("Aucune antenne renseignée. Vérification des puisages non effectuée.")
    if any(n[s]["zeta"] for n in N.values() for s in ("a", "r")) and p["margin"]:
        warnings.append(
            "Singularités détaillées et majoration cumulées. Vérifier l’absence de double compte."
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
        kval = 0.3 if kind == TA else v["kv"]
        if kind == MISSING:
            limits.append(msg + "organe de boucle non défini. Seule la perte réseau est disponible.")
            has_valves = False
            kval = None
        else:
            require(0.001 <= kval <= 100000, msg + "renseigner un Kv strictement positif.")
            if kind != TA and not (v["source"].strip() and v["name"].strip()):
                limits.append(msg + "référence ou source de vanne manquante.")
            if kind in (THERM, TA):
                require(0 < v["setting"] < start, msg + "consigne de vanne incompatible avec le départ.")
                if kind == TA:
                    require(35 <= v["setting"] <= 80, msg + "consigne hors plage IMI.")
                limits.append(
                    msg
                    + "thermostatique au point déclaré uniquement. Vérifier la modulation et le passage sur la notice."
                )
                if abs(back[j] - v["setting"]) > 0.5:
                    warnings.append(
                        msg
                        + "retour à la vanne éloigné de sa consigne de plus de 0,5 K. Kv effectif à vérifier."
                    )
        minimum = kv_loss(q[j], kval) if kval else 0.0
        circuits.append(
            dict(
                id=j,
                name=n["name"],
                q=q[j],
                network=network,
                minimum=minimum,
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
    for row in circuits:
        j = row["id"]
        v = N[j]["valve"]
        msg = N[j]["name"] + " — "
        if not has_valves:
            continue
        avail = base - row["network"]
        require(avail > 0, msg + "perte de réglage sous la résolution numérique.")
        row["available"] = avail
        row["kv"] = row["q"] / 1000 * math.sqrt(100 / avail)
        if v["kind"] == STAT:
            require(v["passage"] >= 0, msg + "ouverture minimale négative.")
            if (
                not v["turns"].strip()
                or v["passage"] <= 0
                or not v["source"].strip()
                or not v["name"].strip()
            ):
                limits.append(
                    msg + "tours indisponibles. Fournir courbe Kv, source et seuil de passage de 1 mm."
                )
            else:
                pts = curve(v["turns"])
                require(pts[-1][1] <= v["kv"] + EPS, msg + "courbe supérieure au Kvs.")
                turns = interp(row["kv"], [(y, x) for x, y in pts])
                if turns is None or turns < v["passage"] - EPS:
                    issues.append(msg + "réglage hors plage documentée ou passage inférieur au minimum.")
                else:
                    row["turns"] = turns
        elif avail > row["minimum"] + 0.01:
            warnings.append(
                msg + "pression excédentaire sur thermostatique. Vérifier le point de fonctionnement."
            )
    general = kv_loss(total, p["general_kv"]) if p["general_kv"] else None
    h = (
        None
        if not has_valves or general is None or p["generator"] is None
        else (base + general + p["generator"] + p["common_dp"]) / G
    )
    hp = None
    if not p["pump_curve"].strip():
        warnings.append("Courbe de pompe absente. La hauteur disponible reste à vérifier.")
    if p["pump_curve"].strip():
        hp = interp(total, curve(p["pump_curve"], True))
        if hp is None:
            issues.append("Débit demandé hors de la courbe fournie. Aucune extrapolation.")
        elif h is not None and hp + EPS < h:
            issues.append("Hauteur disponible de la pompe inférieure à la hauteur requise au débit visé.")
    if p["target"] - back[cold] > 1e-6:
        limits.append("Consigne thermique non satisfaite avec les valeurs imposées.")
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
        hpump=hp,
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
        for side in ("a", "r"):
            b = n[side]
            if b["size"] == AUTO:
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
    N = {n["id"]: n for n in p["nodes"]}
    groups = []

    def add(title, headers, rows):
        if rows:
            groups.append((title, headers.split("|"), rows))

    add(
        "Débits et températures",
        "Tronçon|Parent|Rôle|Puisage l/s|REC l/h|Entrée °C|Fin aller °C|Mélange °C|Fin REC °C",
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
    for s, side in zip(("a", "r"), SIDES):
        add(
            side + " · canalisations",
            "Tronçon|Tube|Di/De mm|Choix|m|v REC m/s|v puis. m/s|Ul W/m.K|W",
            [
                [
                    x["name"],
                    N[x["id"]][s]["mat"],
                    f"{x[s]['di']:g}/{x[s]['de']:g}",
                    "Auto" if N[x["id"]][s]["size"] == AUTO else "Imposé",
                    fmt(N[x["id"]][s]["L"]),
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
        "Tronçon|Sens|Re|Pa/m|Tubes kPa|Maj. + zêta kPa|Access. kPa|Total kPa",
        [
            [
                x["name"],
                side,
                fmt(x[s]["re"], 0),
                fmt(x[s]["lin"] * 1000 / N[x["id"]][s]["L"], 1),
                *[fmt(x[s][k], 3) for k in ("lin", "extra", "devices", "dp")],
            ]
            for x in d["rows"]
            for s, side in zip(("a", "r"), SIDES)
        ],
    )
    add(
        "Équilibrage des chemins",
        "Boucle|Organe|l/h|Réseau kPa|Vanne réf. kPa|Disponible kPa|Kv cible|Tours",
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
        "Tubes finaux",
        "Tronçon|Antenne|m|Di mm|Volume l|Cumul aller l|Puisage °C|Toilette",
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
            ]
            for x in d["terminals"]
        ],
    )
    add(
        "Hypothèses par tronçon",
        "Tronçon|Sens|Air °C|Isol. mm|Lambda isol.|Lambda tube|Rug. mm|Zêta",
        [
            [
                n["name"],
                side,
                fmt(n[s]["ambient"]),
                fmt(n[s]["insulation"]),
                fmt(n[s]["conductivity"], 4),
                fmt(n[s]["tube_k"], 3),
                fmt(n[s]["roughness"], 5),
                fmt(n[s]["zeta"]),
            ]
            for n in p["nodes"]
            for s, side in zip(("a", "r"), SIDES)
        ],
    )
    add(
        "Entrées de calcul",
        "Tronçon|Appareils locaux|Nombre aval inclus|Coeff. usage|Ø mini mm|V max m/s|Projet l/s|REC saisi l/h",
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
        "Accessoires localisés",
        "Tronçon|Sens|Référence|Qté|Kv|Perte kPa|Source",
        [
            [
                x["name"],
                a["side"],
                a["name"],
                str(a["count"]),
                fmt(a["kv"], 4),
                fmt(kv_loss(x["q"], a["kv"]) * a["count"], 3),
                a["source"] or "À vérifier",
            ]
            for x in d["rows"]
            for a in N[x["id"]]["equipment"]
        ],
    )
    add(
        "Organes et justificatifs",
        "Boucle|Modèle|Kvs ou Kv|Réglage °C|Seuil 1 mm (tr)|Source",
        [
            [
                x["name"],
                TA if v["kind"] == TA else v["name"] or v["kind"],
                fmt(0.3 if v["kind"] == TA else v["kv"] or None, 4),
                fmt(v["setting"] if v["kind"] in (TA, THERM) else None),
                fmt(v["passage"] or None if v["kind"] == STAT else None),
                "Notice IMI p. 2" if v["kind"] == TA else v["source"] or "—",
            ]
            for x in d["branches"]
            for v in [N[x["id"]]["valve"]]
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


def pdf_export(p, d):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, PageBreak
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
    red = "#B51529"
    green = "#006354"

    def plain(s):
        return (
            str(s)
            .replace("≤", "<=")
            .replace("≥", ">=")
            .replace("Δ", "Delta ")
            .replace("λ", "lambda")
            .replace("°", "°")
            .encode("cp1252", "replace")
            .decode("cp1252")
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
        canv.setFont("Helvetica-Bold", 18)
        canv.drawString(40, height - 36, "Rihet")
        canv.setFillColor(HexColor(ink))
        canv.setFont("Helvetica-Bold", 10)
        canv.drawString(108, height - 34, "PLOMBERIE SANITAIRE     /     BOUCLAGE ECS")
        canv.drawRightString(width - 40, height - 34, plain(verdict(d)).upper())
        canv.setFont("Helvetica", 8)
        canv.drawString(
            40,
            22,
            plain(
                f"HydroECS {VERSION}     /     {d['reference']}     /     Calcul sans puisage     /     Validation BE requise"
            ),
        )
        canv.drawRightString(width - 40, 22, f"Page {doc.page}")

    story = []

    def line(s, sz=10, bd=False, color=ink, gap=5):
        story.extend([para(s, sz, bd, color), Spacer(1, gap)])

    def tab(title, headers, rows):
        story.append(para(title, 12, True, green, True))
        data = [[para(x, 8.4, True, "#FFFFFF") for x in headers]]
        data += [[para(x, 8.5, j == 0) for j, x in enumerate(row)] for row in rows]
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
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.extend([t, Spacer(1, 13)])

    line(p["title"], 19, True)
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
        f"Perte de production {fmt(p['generator'])} kPa. Kv général {fmt(p['general_kv'],3)}. Perte de réglage général {fmt(d['general'])} kPa. Autres pertes communes {fmt(p['common_dp'])} kPa."
    )
    line(
        f"Pompe étudiée  {p['pump'] or 'non renseignée'}. Hauteur disponible au débit visé  {fmt(d['hpump'])} mCE. La comparaison ponctuelle ne prédit pas le débit réel."
    )
    line(
        f"Échange extérieur {fmt(p['he'])} W/(m².K). Majoration sur pertes linéaires {fmt(p['margin'])} %. Collecteur retour limité à {fmt(p['vmax_col'],3)} m/s. Critère de perte {fmt(p['j_col'])+' Pa/m' if p['j_col'] else 'désactivé'}."
    )
    if p["notes"]:
        line(p["notes"])
    line("Contrôles avant diffusion", 12, True, red)
    for k, label in [("issues", "Écart"), ("limits", "Réserve"), ("warnings", "Vigilance")]:
        for item in d[k]:
            line(label + " — " + item, 9, False, red if k == "issues" else ink, 3)
    line(
        "Les résultats sont conditionnés par les hypothèses saisies. Une valeur absente reste à documenter. Une étude avec écarts ou réserves ne doit pas servir à commander ou régler un équipement.",
        9,
        True,
    )
    story.append(PageBreak())
    # Vue de raccordement vectorielle, paginée. Un repère stable par tronçon de l'édition.
    from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String

    refs = {row["id"]: i + 1 for i, row in enumerate(d["rows"])}
    N = {n["id"]: n for n in p["nodes"]}

    def short(s, n):
        s = plain(s).replace("\n", " ")
        return s if len(s) <= n else s[: n - 3] + "..."

    for first in range(0, len(d["rows"]), 6):
        group = d["rows"][first : first + 6]
        line("Synoptique de raccordement", 16, True)
        line(
            "Chaque ligne associe un tronçon à son origine. Les repères T identifient les mêmes liaisons sur les différents feuillets. Les débits correspondent à la circulation sans puisage.",
            9,
        )
        graph = Drawing(area, 68 * len(group) + 9)

        def note(x, y, label, fs=9, color=ink, bold=False):
            graph.add(
                String(
                    x,
                    y,
                    plain(label),
                    fontName="Helvetica-Bold" if bold else "Helvetica",
                    fontSize=fs,
                    fillColor=HexColor(color),
                )
            )

        for j, r in enumerate(group):
            y = (len(group) - 1 - j) * 68 + 35
            node = N[r["id"]]
            parent = node["parent"]
            for x1, x2 in [(1, 173), (499, area - 499)]:
                graph.add(
                    Rect(x1, y - 26, x2, 54, rx=5, ry=5, strokeColor=None, fillColor=HexColor("#EDF2F5"))
                )
            note(12, y + 7, ("T%02d" % refs[parent]) if parent else "ORIGINE", 8, green, True)
            note(12, y - 10, short(r["parent"], 23), 10, ink, True)
            for sign, color, side, label in [(1, red, "a", "ECS"), (-1, green, "r", "REC")]:
                pc = HexColor(color)
                y1 = y + sign * 7
                graph.add(Line(174, y1, 499, y1, strokeColor=pc, strokeWidth=1.6))
                arrow = 489 if sign == 1 else 185
                graph.add(
                    Polygon(
                        [arrow, y1, arrow - 8 * sign, y1 - 4, arrow - 8 * sign, y1 + 4],
                        strokeColor=pc,
                        fillColor=pc,
                    )
                )
                tube = r[side]
                note(
                    193,
                    y + 13 if sign == 1 else y - 21,
                    f"{label}   Ø {tube['di']:g}/{tube['de']:g} mm    /    {fmt(node[side]['L'])} m    /    {fmt(tube['t1'])} °C en sortie",
                    9,
                    color,
                    True,
                )
            note(511, y + 12, "T%02d    " % refs[r["id"]] + short(r["name"], 31), 10, ink, True)
            note(
                511,
                y - 3,
                f"{r['role']}    /    {fmt(r['q'])} l/h    /    REC {fmt(r['r']['v'],3)} m/s",
                9,
                green,
                True,
            )
            note(
                511,
                y - 17,
                f"{len(node['equipment'])} référence(s) d'accessoires    /    {len(node['ends'])} antenne(s)",
                8,
            )
        story.append(graph)
        story.append(PageBreak())
    for group in tables(p, d):
        tab(*group)
    line("Méthode et domaine de validité", 12, True, green)
    for t in NOTES:
        line(t, 9)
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
    "Ul selon § 5.3.1 avec résistances cylindriques et conductivités en W/(m.K). Eau à 1 000 kg/m³ et 4 180 J/(kg.K). Température calculée par intégration exponentielle à Ul constant par tronçon, mélange pondéré par les débits.",
    "Initialisation au demi-écart sur la partie propre des boucles, seuil 0,20 m/s puis itérations sur le point froid. 0,50 m/s conseillé en retour de boucle. Collecteur sous 1 m/s. Les choix plus sévères sont des critères de projet.",
    "Darcy-Weisbach, viscosité approchée à la température moyenne, 64/Re sous 2 300 puis Colebrook. Les kPa incluent les majorations et accessoires renseignés. Les pertes des chemins excluent la vanne terminale, le générateur et les équipements généraux distincts.",
    "L'aller au puisage est un préchoix sur vitesse ou minimum saisi. Vérifier NF DTU 60.11 P1-1, pression disponible, simultanéité et abaque des petits groupes. Guide Cegibat, Le dimensionnement des réseaux bouclés, p. 42 à 47.",
    "Organes statiques selon données saisies. IMI TA-Therm ZERO DN 15/20, notice TA-Therm_ZERO_FR_low.pdf p. 2, Kv 0,30 au préréglage. Aucune simulation dynamique de régulateur, du mitigeur ou du générateur.",
    "Arrêté du 23 juin 1978 modifié, art. 36. Vérifier l'applicabilité aux points à risque, volumes, stockage, dispositifs anti-brûlure et températures réelles. Contrôles de projet des tubes finaux à 8 m et 3 l. Ne vaut pas attestation de conformité.",
]


def schematic(p, d):
    """Schéma de principe vectoriel. Une liaison représente l'aller et le retour associés."""
    N, ch, order, paths, leaves = hierarchy(p["nodes"])
    byid = {r["id"]: r for r in d["rows"]} if d else {}
    pos = {}
    rows = 0

    def layout(i, depth):
        nonlocal rows
        if not ch[i]:
            y = 55 + rows * 110
            rows += 1
        else:
            yy = [layout(j, depth + 1) for j in ch[i]]
            y = (yy[0] + yy[-1]) / 2
        pos[i] = (145 + depth * 265, y)
        return y

    roots = [j for j in order if not N[j]["parent"]]
    ys = [layout(j, 0) for j in roots]
    pos[""] = (-110, (ys[0] + ys[-1]) / 2)
    width = max(x for x, y in pos.values()) + 230
    height = rows * 110 + 10
    esc = html.escape

    def label(x, y, t, col="#212f3d", sz=12):
        return f'<text x="{x}" y="{y}" style="font: {sz}px sans-serif;fill:{col}">{esc(t)}</text>'

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="background:white">'
    ]
    for i in order:
        x, y = pos[i]
        a, b = pos[N[i]["parent"]]
        for off, color in [(-4, "#bf1830"), (4, "#157c89")]:
            svg.append(
                f'<path d="M {a+206} {b+off} H {x-27+off} V {y+off} H {x}" stroke="{color}" stroke-width="2" fill="none"/>'
            )
    b = pos[""][1]
    svg.append(f'<rect x="7" y="{b-24}" width="90" height="48" rx="8" fill="#222e39"/>')
    svg.append(label(17, b + 4, "Production", "#fff"))
    for i in order:
        n = N[i]
        x, y = pos[i]
        color = "#bd1630" if d and n["name"] == d["critical"] else "#bdcbd5"
        svg.append(
            f'<g><title>{esc(n["name"])}</title><rect x="{x}" y="{y-42}" width="206" height="84" rx="9" stroke="{color}" fill="#f7fafb"/>'
        )
        svg.append(label(x + 10, y - 21, n["name"][:24], sz=13))
        if i in byid:
            r = byid[i]
            middle = f"Ø int. {r['a']['di']:g} / {r['r']['di']:g} mm  ·  {fmt(r['q'],1)} l/h"
            bottom = f"REC {fmt(r['r']['t1'])} °C"
        else:
            middle = f"A {n['a']['size']}   ·   R {n['r']['size']}"
            bottom = f"Saisie REC {fmt(n['q'] or None)} l/h"
        svg.append(label(x + 10, y, middle, "#354657"))
        svg.append(label(x + 10, y + 19, bottom, "#057277"))
        nr = len(n["equipment"])
        svg.append(
            label(x + 10, y + 34, f"{nr} accessoire(s)  ·  {len(n['ends'])} antenne(s)", "#687987", 10)
        )
        svg.append("</g>")
    return "".join(svg) + "</svg>"


def diagram_image(svg):
    """Streamlit 1.68 filtre les balises SVG dans st.html. Conserver le défilement
    dans un cadre HTML et confier le tracé au lecteur d'images du navigateur.
    """
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (
        '<div style="max-height:490px;overflow:auto;background:white;border:1px solid #dfe4ea;border-radius:12px">'
        '<img alt="Synoptique ECS et retour de bouclage" style="display:block;max-width:none;width:auto;height:auto" '
        f'src="data:image/svg+xml;base64,{data}"></div>'
    )


def diagnostics(p):
    """Contrôles disponibles même avant la saisie des longueurs."""
    N, ch, order, paths, leaves = hierarchy(p["nodes"])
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
                "REC saisi l/h": n["q"] or None,
                "Somme filles l/h": subtotal,
                "Écart l/h": n["q"] - subtotal if n["q"] and subtotal else None,
                "V saisie m/s": round(speed(n["q"], di), 4) if n["q"] > 0 and di else None,
            }
        )
    return data


def main():
    import streamlit as st

    st.set_page_config(page_title="HydroECS • RIHET", page_icon="💧", layout="wide")
    st.markdown(
        """<style>
    .block-container{padding-top:2rem;padding-bottom:3rem;max-width:1640px}
    .hero{background:#202c37;color:white;padding:18px 23px;border-radius:12px;border-bottom:4px solid #c51832;display:flex;align-items:center;justify-content:space-between;gap:12px}
    .hero strong{font-size:23px;line-height:1.4}.hero small{color:#d5e0e7}
    .brand{font-weight:bold;font-size:25px;padding:2px 12px;border-radius:6px;background:white;color:#1b2835}
    [data-testid=stMetric]{padding:10px 13px;border:1px solid #91a1ac55;border-radius:10px}
    [data-testid=stMetricValue]{font-size:1.5rem}
    .stButton button[kind=primary],.stDownloadButton button[kind=primary]{background:#b5132b;border-color:#b5132b}
    </style>""",
        unsafe_allow_html=True,
    )
    state = st.session_state

    def replace(data, select=None):
        state.study = data
        state.selection = select or data["nodes"][0]["id"]
        state.generation = uid()

    if "study" not in state:
        replace(demonstration())
    if "message" in state:
        st.warning(state.pop("message"))
    p = state.study
    nodes = p["nodes"]
    prefix = state.generation + "-"

    def k(s):
        return prefix + s

    def field(obj, key, label, scope="p", options=None, kind="", step=None, help=None, show=str):
        keyw = k(scope + "-" + key)

        def save():
            value = state[keyw]
            if type(value) is float and (not math.isfinite(value) or abs(value) > 1e7):
                state[keyw] = obj[key]
                state.message = "Saisie numérique hors domaine. La valeur précédente est conservée."
                return
            if value is None and key not in ("general_kv", "generator"):
                state[keyw] = obj[key]
                state.message = "Le champ ne peut pas être vide. La valeur précédente est conservée."
                return
            if key == "mat" and value != obj[key]:
                if obj["size"] != AUTO:
                    obj["size"] = UNSET
                obj["tube_k"] = TUBES[value][0]
                for sibling in ("tube_k", "size"):
                    state.pop(k(scope + "-" + sibling), None)
            obj[key] = value

        v = obj[key]
        kw = dict(key=keyw, on_change=save, help=help)
        if options is not None:
            st.selectbox(label, options, index=options.index(v), format_func=show, **kw)
        elif type(v) is bool:
            st.checkbox(label, value=v, **kw)
        elif kind == "memo":
            st.text_area(label, value=v, max_chars=3000, **kw)
        elif isinstance(v, str):
            st.text_input(label, value=v, max_chars=300, **kw)
        elif type(v) is int:
            st.number_input(label, min_value=0, max_value=100000, step=1, value=v, **kw)
        else:
            st.number_input(
                label,
                value=float(v) if v is not None else None,
                step=step or 0.1,
                format="%.5f" if step and step < 0.01 else "%.3f",
                placeholder="À renseigner",
                **kw,
            )

    def switch():
        state.selection = state[k("node")]

    def refresh(sel=None):
        replace(p, sel or state.selection)
        st.rerun()

    def display(i):
        if not i:
            return "Production"
        return next((n["name"] + " · " + i[:4] for n in nodes if n["id"] == i), "Parent absent")

    with st.sidebar:
        st.title("HydroECS")
        st.caption("RIHET    /    Outil BE   •   " + VERSION)
        with st.expander("Ouvrir ou créer une étude"):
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
            if st.button("Remplacer l’étude ouverte", key=k("replace")):
                try:
                    if src == "Fichier JSON":
                        require(upload is not None, "Charger un fichier JSON.")
                        data = decode(upload.getvalue())
                    else:
                        data = {
                            "Étude vierge": project,
                            "Exemple 3 colonnes": demonstration,
                            "Trame Vitré à compléter": vitre,
                        }[src]()
                    replace(data)
                    st.rerun()
                except (ValueError, TypeError, OverflowError, RecursionError) as err:
                    st.error("Import impossible. " + str(err))
        field(p, "mode", "Mode", options=[CALC, CHECK])
        st.caption(
            "Vérification : fixer les tubes et les débits de fin de boucle."
            if p["mode"] == CHECK
            else "Choisir Auto ou imposer une section. Zéro laisse le débit de boucle libre."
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
            field(p, "vmax_col", "Vitesse max. collecteur REC (m/s)", step=0.05)
            field(p, "j_col", "Limite collecteur en Pa/m (0 désactive)", step=10.0)
            field(p, "he", "Échange extérieur (W/m².K)")
            field(
                p,
                "margin",
                "Majoration linéaire (%)",
                help="Appliquée aux tubes en plus des pertes détaillées. Éviter les doubles comptes.",
            )
            field(p, "terminals_ok", "Antennes recensées et températures vérifiées")
        st.subheader("Production et retour commun")
        field(
            p,
            "generator",
            "Perte production au point étudié (kPa)",
            help="Au débit réellement traversant. Saisir zéro uniquement si justifié.",
        )
        field(p, "general_kv", "Kv effectif du réglage général", step=0.01)
        field(
            p,
            "common_dp",
            "Autres pertes communes (kPa)",
            help="Hors production, vanne générale et accessoires déjà saisis.",
        )
        st.caption("Les sélections et calculs restent dans cette session. Conserver un JSON par indice.")
    esc = html.escape
    st.markdown(
        f'<div class="hero"><div><small>EAU CHAUDE SANITAIRE  /  {esc(p["mode"].upper())}</small><br><strong>{esc(p["title"])}</strong><br><small>{esc(p["number"])}   ·   Ind. {esc(p["index"])}    ·    {len(nodes)} tronçon(s)</small></div><div class="brand"><span style="color:#c4152c">R</span>ihet</div></div>',
        unsafe_allow_html=True,
    )
    st.write("")
    d = None
    try:
        d = compute(p)
    except (InputError, ArithmeticError) as err:
        st.error("Calcul suspendu. " + str(err))
    if d:
        for box, (label, val) in zip(
            st.columns(5),
            [
                ("Bouclage", fmt(d["total"], 1) + " l/h"),
                ("Point froid", fmt(d["cold"]) + " °C"),
                ("Retour général", fmt(d["return_t"]) + " °C"),
                ("Déperditions", fmt(d["watts"], 0) + " W"),
                (
                    "HMT de diagnostic" if d["issues"] else "HMT indicative",
                    fmt(d["hmt"]) + " mCE" if d["hmt"] is not None else "Incomplète",
                ),
            ],
        ):
            box.metric(label, val)
        summary = f"{verdict(d)}  ·  {len(d['issues'])} écart(s), {len(d['limits'])} réserve(s), {len(d['warnings'])} conseil(s)"
        if d["issues"]:
            st.error(summary + " — " + d["issues"][0])
        elif d["limits"]:
            st.warning(summary)
        else:
            st.info(summary)
        st.caption(
            f"Point froid au retour de {d['point']}   /   Chemin déterminant vers {d['critical']}   /   {d['iterations']} passe(s)   /   Étude {d['reference']}"
        )
        with st.expander("Écarts, réserves et conseils", expanded=bool(d["issues"])):
            for key, tag in [("issues", "Écart"), ("limits", "Réserve"), ("warnings", "Conseil")]:
                for item in d[key]:
                    st.text(tag + " • " + item)
            st.caption(
                "Avant tout réglage ou commande, lever les écarts et réserves et valider les hypothèses du projet."
            )
    filename = (
        "HydroECS_" + re.sub(r"[^a-zA-Z0-9_-]", "_", p["number"] or "etude")[:40] + "_" + fingerprint(p)
    )
    st.sidebar.download_button(
        "Sauvegarder l’étude JSON",
        encode(p),
        filename + ".json",
        "application/json",
        type="primary",
        key=k("json"),
    )
    net, plan, results, org, info = st.tabs(
        ["Tronçons", "Synoptique", "Calculs et PDF", "Pompe et catalogue", "Affaire et méthode"]
    )
    with net:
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

        if btn1.button("Ajouter en aval", key=k("child"), disabled=len(nodes) >= 300):
            new = segment(free(), i)
            nodes.append(new)
            refresh(new["id"])
        if btn2.button("Ajouter en parallèle", key=k("sibling"), disabled=len(nodes) >= 300):
            new = segment(free(), n["parent"])
            nodes.append(new)
            refresh(new["id"])
        parented = any(t["parent"] == i for t in nodes)
        desc = {i}
        for _ in range(len(nodes)):
            before = len(desc)
            desc.update(t["id"] for t in nodes if t["parent"] in desc)
            if before == len(desc):
                break
        options = [""] + [j for j in byid if j not in desc]
        if n["parent"] not in options:
            options.append(n["parent"])
        a, b, c = st.columns([1.3, 1.3, 1])
        with a:
            field(n, "name", "Nom unique", i)
        with b:
            field(n, "parent", "Raccordé en aval de", i, options=options, show=display)
        with c:
            field(
                n,
                "q",
                "REC (l/h) · 0 = libre",
                i,
                step=5.0,
                help="En fin de boucle, valeur imposée. Sur tronçon intermédiaire, valeur de contrôle comparée à la somme aval.",
            )
        if parented:
            st.caption(
                "Tronçon intermédiaire. Les débits des branches aval sont additionnés automatiquement."
            )
        for col, s, side in zip(st.columns(2), ("a", "r"), SIDES):
            b = n[s]
            scope = i + s
            with col, st.container(border=True):
                st.markdown("#### " + side)
                a1, a2 = st.columns(2)
                with a1:
                    field(b, "mat", "Matériau", scope, options=list(TUBES))
                with a2:
                    field(
                        b,
                        "size",
                        "Ø intérieur / extérieur (mm)",
                        scope,
                        options=[AUTO, FREE, *labels(b["mat"])] + ([UNSET] if b["size"] == UNSET else []),
                    )
                if b["size"] == FREE:
                    with a1:
                        field(b, "di", "Ø intérieur (mm)", scope, step=0.01)
                    with a2:
                        field(b, "de", "Ø extérieur (mm)", scope, step=0.01)
                with a1:
                    field(b, "L", "Longueur (m)", scope, step=1.0)
                with a2:
                    field(b, "ambient", "Air ambiant (°C)", scope, step=1.0)
                with a1:
                    field(b, "insulation", "Isolant (mm)", scope, step=1.0)
                with a2:
                    field(b, "conductivity", "λ isolant (W/m.K)", scope, step=0.001)
                with st.expander("Tube et pertes singulières"):
                    field(b, "tube_k", "λ tube équivalent (W/m.K)", scope, step=0.01)
                    field(
                        b,
                        "roughness",
                        "Rugosité (mm)",
                        scope,
                        step=0.001,
                        help="0,10 mm pour le scénario avec dépôts du § 5.5. Adapter au projet.",
                    )
                    field(b, "zeta", "Somme des coefficients ζ", scope)
                if d:
                    y = next(r for r in d["rows"] if r["id"] == i)[s]
                    st.caption(
                        f"Ø {y['di']:g}/{y['de']:g} mm    ·    {fmt(y['v'],3)} m/s au bouclage    ·    {fmt(y['w'],1)} W    ·    {fmt(y['dp'],3)} kPa"
                    )
        with st.expander("Puisage et appareils", expanded=not d):
            st.caption(
                "Débit de projet de toute la section, hors circulation. Pour ≤ 5 appareils, saisir le diamètre minimal lu dans l’abaque ou un débit justifié. Les quantités sont locales."
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                field(n, "draw", "Débit de projet (l/s) · 0 = auto", i, step=0.01)
            with c2:
                field(n, "min_a", "Ø int. mini d’abaque (mm)", i)
            with c3:
                field(n, "vmax", "Vitesse max. aller (m/s)", i, step=0.1)
            cols = st.columns(4)
            for j, name in enumerate(APPS):
                with cols[j % 4]:
                    field(n["fixtures"], name, name, i + "app")
            st.caption(
                f"Appareils locaux : {sum(n['fixtures'].values())}. Pour les petits groupes, voir les coefficients d’usage et l’abaque du guide p. 47."
            )
        with st.expander("Équilibrage de la boucle", expanded=not parented):
            v = n["valve"]
            scope = i + "van"
            if parented:
                st.caption(
                    "Organe terminal réservé aux fins de boucle. Utiliser les accessoires pour les équipements intermédiaires."
                )
            field(
                v,
                "kind",
                "Fonction",
                scope,
                options=(
                    [MISSING, STAT, THERM, TA] if not parented else list(dict.fromkeys([MISSING, v["kind"]]))
                ),
            )
            if v["kind"] != MISSING and not parented:
                if v["kind"] != TA:
                    a, b = st.columns([2, 1])
                    with a:
                        field(v, "name", "Référence exacte", scope)
                    with b:
                        field(
                            v,
                            "kv",
                            "Kvs ouvert" if v["kind"] == STAT else "Kv effectif à la consigne",
                            scope,
                            step=0.01,
                        )
                    field(v, "source", "Source de la caractéristique", scope)
                if v["kind"] == STAT:
                    st.caption(
                        "La courbe doit décrire la plage utile certifiée. Sans justificatif, seul le Kv cible sera calculé."
                    )
                    field(v, "turns", "Tours et Kv, une paire tours;Kv par ligne", scope, kind="memo")
                    field(v, "passage", "Ouverture minimale pour 1 mm de passage (tours)", scope, step=0.01)
                else:
                    field(v, "setting", "Consigne de la vanne (°C)", scope, step=0.5)
                    if v["kind"] == TA:
                        st.caption(
                            "IMI TA-Therm ZERO • Kv 0,30 au préréglage. Plage 35–80 °C. Modulation hors calcul."
                        )
        with st.expander(f"Accessoires du tronçon ({len(n['equipment'])})"):
            for e in n["equipment"]:
                j = e["id"]
                cols = st.columns([2, 1, 1, 1])
                with cols[0]:
                    field(e, "name", "Référence", j)
                with cols[1]:
                    field(e, "side", "Position", j, options=list(SIDES))
                with cols[2]:
                    field(e, "kv", "Kv", j, step=0.01)
                with cols[3]:
                    field(e, "count", "Quantité", j)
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
            if p["catalog"]:
                cat = {a["id"]: a for a in p["catalog"]}
                choice = st.selectbox(
                    "Catalogue", list(cat), format_func=lambda x: cat[x]["name"], key=k(i + "cat")
                )
                if st.button(
                    "Ajouter une copie au tronçon", key=k(i + "copy"), disabled=len(n["equipment"]) >= 300
                ):
                    n["equipment"].append(dict(cat[choice], id=uid()))
                    refresh()
        with st.expander(f"Antennes non bouclées ({len(n['ends'])})"):
            st.caption(
                "Tubes finaux à partir du nœud aval, contrôlés séparément. Compter leurs appareils dans le tronçon."
            )
            for t in n["ends"]:
                j = t["id"]
                cols = st.columns(4)
                for col, key, label in zip(
                    cols,
                    ("name", "length", "diameter", "temp"),
                    ("Repère", "Longueur (m)", "Ø int. (mm)", "Puisage (°C)"),
                ):
                    with col:
                        field(t, key, label, j)
                field(t, "toilet", "Local destiné à la toilette", j)
                if st.button("Retirer cette antenne", key=k(j + "del")):
                    n["ends"].remove(t)
                    refresh()
            if st.button("Ajouter une antenne", key=k(i + "end"), disabled=len(n["ends"]) >= 300):
                n["ends"].append(terminal())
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
                refresh(new["id"])
            ok = st.checkbox("Confirmer la suppression de cette ligne", key=k(i + "ok"))
            if st.button("Supprimer", key=k(i + "remove"), disabled=not ok or parented or len(nodes) == 1):
                nodes.remove(n)
                refresh(n["parent"] or nodes[0]["id"])
            if parented:
                st.caption("Réaffecter les descendants avant suppression.")

    with plan:
        st.subheader("Réseau à retour direct")
        st.caption(
            "Rouge : aller ECS. Vert : retour. Cadre rouge sur le chemin déterminant. Modifier les raccordements dans Tronçons. Défilement horizontal et vertical disponible."
        )
        try:
            drawing = schematic(p, d)
            st.html(diagram_image(drawing))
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
                    "Le JSON de vérification reprend les tubes sélectionnés et les débits calculés en fin de boucle. Enregistrez-le puis ouvrez-le depuis la barre latérale pour saisir les relevés de chantier."
                )
                st.download_button(
                    "Créer une copie de vérification JSON",
                    encode(freeze_study(p, d)),
                    filename + "_verification.json",
                    "application/json",
                    key=k("freeze"),
                )
            groups = tables(p, d)
            a, b = st.columns(2)
            try:
                payload = pdf_export(p, d)
                a.download_button(
                    "Télécharger la note PDF",
                    payload,
                    filename + ".pdf",
                    mime="application/pdf",
                    type="primary",
                    key=k("pdf"),
                )
            except ImportError:
                st.error("Ajouter reportlab au fichier requirements.txt pour créer le PDF.")
            b.download_button(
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
    with org:
        st.subheader("Courbe de pompe au réglage retenu")
        field(p, "pump", "Modèle, vitesse et source")
        field(p, "pump_curve", "Une paire par ligne, débit en l/h ; hauteur en mCE", kind="memo")
        if d and d["hpump"] is not None:
            st.info(
                f"Hauteur disponible {fmt(d['hpump'])} mCE à {fmt(d['total'])} l/h. Comparaison ponctuelle uniquement."
            )
        st.subheader("Bibliothèque d’accessoires de l’affaire")
        st.caption(
            "La pose crée une copie indépendante. Les équipements existants conservent leurs données après suppression d’une fiche."
        )
        for a in p["catalog"]:
            j = a["id"]
            with st.container(border=True):
                c1, c2, c3 = st.columns([2, 1, 1])
                with c1:
                    field(a, "name", "Désignation", j)
                with c2:
                    field(a, "kv", "Kv en service", j, step=0.01)
                with c3:
                    field(a, "side", "Côté initial", j, options=list(SIDES))
                field(a, "source", "Référence documentaire", j)
                if st.button("Retirer de la bibliothèque", key=k(j + "delcat")):
                    p["catalog"].remove(a)
                    refresh()
        if st.button("Nouvelle référence", key=k("newcat"), disabled=len(p["catalog"]) >= 300):
            p["catalog"].append(accessory())
            refresh()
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
            "[Guide Cegibat](https://cegibat.grdf.fr/sites/default/files/assets/GUIDE%20bouclage-Fev%202021-FF.pdf)  •  [Notice IMI](https://cdn.tessa.imihy.eimed-project.de/608048/TA-Therm_ZERO_FR_low.pdf)  •  [Arrêté du 23 juin 1978](https://www.legifrance.gouv.fr/loda/id/LEGITEXT000006074117)"
        )


if __name__ == "__main__":
    main()
