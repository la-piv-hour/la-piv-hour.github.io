#!/usr/bin/env python3
"""La Piv' Hour : prépare le site + les événements à venir (DATAtourisme, Licence Ouverte 2.0).

Usage : python outils/evenements.py <dossier_de_sortie> [fichier_fma.csv_local]
- copie les fichiers du site dans le dossier de sortie ;
- télécharge l'export quotidien officiel des événements DATAtourisme (data.gouv.fr, sans clé) ;
- garde les 60 prochains jours, sans données personnelles (ni téléphone, ni e-mail, ni image) ;
- écrit data/ev/<lat>_<lon>.json (cases de 1 degré) + data/ev/meta.json.
"""
import csv, datetime, io, json, math, os, re, shutil, sys, urllib.request, zoneinfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lieux

DATASET = 'https://www.data.gouv.fr/api/1/datasets/datatourisme-la-plateforme-nationale-des-donnees-touristiques/'
JOURS = 60
UA = {'User-Agent': 'la-piv-hour (site personnel non commercial ; https://la-piv-hour.github.io/)'}

ONTO = 'https://www.datatourisme.fr/ontology/core#'
EXCLUS = {'BusinessEvent', 'Traineeship', 'Practice', 'Accommodation', 'RentalAccommodation', 'Product', 'TrainingWorkshop'}
TYPES = [  # (type La Piv' Hour, catégories DATAtourisme) — le premier qui correspond gagne
    ('concert', {'Concert', 'Opera', 'Recital', 'MusicEvent'}),
    ('festival', {'Festival'}),
    ('fete', {'TraditionalCelebration', 'LocalAnimation', 'SocialEvent', 'Carnival', 'Parade', 'FairOrShow', 'Commemoration', 'ReligiousEvent'}),
    ('marche', {'Market', 'SaleEvent', 'BricABrac', 'GarageSale'}),
    ('expo', {'Exhibition', 'VisualArtsEvent', 'ArtExhibition'}),
    ('spectacle', {'ShowEvent', 'TheaterEvent', 'Cinema', 'ScreeningEvent', 'DanceEvent', 'CircusEvent', 'Theater'}),
    ('sortie', {'SportsEvent', 'SportsCompetition', 'Rambling', 'ChildrensEvent', 'Visit', 'Conference', 'Reading', 'Game', 'OpenDay', 'CulturalEvent', 'EntertainmentAndEvent'}),
]
BANDA = re.compile(r'\b(banda|bandas|pe[ñn]a|pe[ñn]as|fanfare|f[ée]ria|ferias|txaranga|charanga)\b', re.I)
ANNULE = re.compile(r'\bannul[ée]e?s?\b|\breport[ée]e?s?\b', re.I)
PAS_BANDA = re.compile(r'cin[ée]ma|s[ée]ance|film|projection|conte|lecture|atelier|loto|photo', re.I)
EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
TEL = re.compile(r'(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}')
URL_OK = re.compile(r'^https://[^\s"\'<>|#]+$')


def propre(s, n):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    s = EMAIL.sub('', TEL.sub('', s))
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= n else s[:n - 1].rsplit(' ', 1)[0] + '…'


def dernier_csv():
    with urllib.request.urlopen(urllib.request.Request(DATASET, headers=UA), timeout=60) as r:
        d = json.load(r)
    if d.get('license') not in ('fr-lo', 'lov2'):
        raise SystemExit('Licence inattendue : ' + str(d.get('license')))
    for res in d['resources']:
        if res['title'] == 'datatourisme-fma.csv':
            return res['url']
    raise SystemExit('Export des événements introuvable')


def copie_site(dest):
    src = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns('.git', '.github', 'outils', '_site', '*.py'))


def main():
    dest = sys.argv[1]
    copie_site(dest)
    if len(sys.argv) > 2:
        flux = open(sys.argv[2], encoding='utf-8', newline='')
    else:
        url = dernier_csv()
        r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300)
        flux = io.TextIOWrapper(r, encoding='utf-8', newline='')
    csv.field_size_limit(10 ** 8)
    auj = datetime.datetime.now(zoneinfo.ZoneInfo('Europe/Paris')).date()
    fin = auj + datetime.timedelta(days=JOURS)
    cases, n, vus = {}, 0, set()
    for row in csv.DictReader(flux):
        cats = {c.split('#', 1)[1] for c in row['Categories_de_POI'].split('|') if c.startswith(ONTO)}
        if not cats or cats & EXCLUS and not cats & {'Concert', 'Festival', 'TraditionalCelebration', 'Exhibition', 'ShowEvent'}:
            continue
        try:
            la, lo = float(row['Latitude']), float(row['Longitude'])
        except ValueError:
            continue
        if not (-90 < la < 90 and -180 < lo < 180) or (la == 0 and lo == 0):
            continue
        titre = propre(row['Nom_du_POI'], 120)
        if not titre:
            continue
        ty = next((t for t, s in TYPES if cats & s), None)
        if not ty:
            continue
        expo = ty == 'expo'
        occ = set()
        for p in row['Periodes_regroupees'].split('|'):
            if '<->' not in p:
                continue
            a, b = p.split('<->', 1)
            try:
                a, b = datetime.date.fromisoformat(a[:10]), datetime.date.fromisoformat(b[:10])
            except ValueError:
                continue
            if b < a:
                a, b = b, a
            if b < auj or a > fin or (b - a).days > (120 if expo else 31):
                continue
            occ.add((max(a, auj).isoformat(), b.isoformat()))
        if not occ:
            continue
        desc = propre(row['Description'], 220)
        if ANNULE.search(titre):
            continue
        if ty not in ('concert', 'spectacle') and BANDA.search(titre) and not PAS_BANDA.search(titre):
            ty = 'banda'
        lien = ''
        for c in row['Contacts_du_POI'].split('|'):
            for u in c.split('#'):
                u = u.strip()
                if URL_OK.match(u):
                    lien = u
                    break
            if lien:
                break
        cp, _, commune = row['Code_postal_et_commune'].partition('#')
        cle = (titre.lower(), round(la, 3), round(lo, 3))
        if cle in vus:
            continue
        vus.add(cle)
        ev = {'t': titre, 'ty': ty, 'o': sorted(occ)[:8], 'la': round(la, 5), 'lo': round(lo, 5),
              'v': propre(commune, 60), 'a': propre(row['Adresse_postale'], 100), 'ds': desc,
              'u': lien[:300], 's': propre(row['Createur_de_la_donnee'], 60),
              'id': row['URI_ID_du_POI'].rsplit('/', 1)[-1][:40]}
        cases.setdefault('%d_%d' % (math.floor(la), math.floor(lo)), []).append(ev)
        n += 1
    # agendas officiels des villes (Nantes, Paris, Orléans), sans doublon avec DATAtourisme
    import sources
    nv = 0
    for ev in sources.evenements_villes(auj, fin):
        cle = (ev['t'].lower(), round(ev['la'], 3), round(ev['lo'], 3))
        if cle in vus:
            continue
        vus.add(cle)
        cases.setdefault('%d_%d' % (math.floor(ev['la']), math.floor(ev['lo'])), []).append(ev)
        n += 1; nv += 1
    print(nv, 'événements des agendas officiels des villes')
    os.makedirs(os.path.join(dest, 'data', 'ev'), exist_ok=True)
    for k, L in cases.items():
        L.sort(key=lambda e: e['o'][0])
        with open(os.path.join(dest, 'data', 'ev', k + '.json'), 'w', encoding='utf-8') as f:
            json.dump(L, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(dest, 'data', 'ev', 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump({'maj': auj.isoformat(), 'n': n, 'cases': sorted(cases), 'jours': JOURS,
                   'source': 'DATAtourisme (ADN Tourisme et offices de tourisme), Licence Ouverte 2.0'}, f, ensure_ascii=False)
    print(n, 'événements dans', len(cases), 'cases')
    print(lieux.festivals(dest, auj), 'festivals')
    print(lieux.bars(dest, auj), 'bars, pubs, boîtes et salles OpenStreetMap')
    print(lieux.kit(dest, auj), 'adresses du kit de soirée')
    print(lieux.kit_officiel(dest), 'adresses du kit avec les sources officielles')
    if n < 1000:
        raise SystemExit('Trop peu d\'événements : on garde la version publiée.')


if __name__ == '__main__':
    main()
