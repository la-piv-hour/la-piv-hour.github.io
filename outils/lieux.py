"""La Piv' Hour : bars, pubs, boîtes et salles de France (OpenStreetMap, ODbL) + festivals (ministère de la Culture, Licence Ouverte).

Appelé par evenements.py. Écrit data/osm/<lat>_<lon>.json, data/fest/<lat>_<lon>.json et leurs meta.json.
- OpenStreetMap n'est interrogé qu'une fois par semaine (politesse envers le service Overpass) ;
  entre-temps, ou si Overpass est en panne, on reprend les fichiers déjà publiés.
"""
import csv, datetime, io, json, math, os, re, time, urllib.request, urllib.parse

SITE = 'https://la-piv-hour.github.io/'
UA = {'User-Agent': 'la-piv-hour (site personnel non commercial ; https://la-piv-hour.github.io/)'}
OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter', 'https://overpass.kumi.systems/api/interpreter']
FEST_CSV = 'https://static.data.gouv.fr/resources/liste-des-festivals-en-france/20250827-132958/festivals-global-festivals-pl.csv'


def lire(url, timeout=120, data=None):
    req = urllib.request.Request(url, headers=UA, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def case(la, lo):
    return '%d_%d' % (math.floor(la), math.floor(lo))


def lien(u):
    u = re.sub(r'^https?://', '', str(u or '').strip(), flags=re.I)
    return 'https://' + u if re.match(r'^[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}(/[^\s"\'<>]*)?$', u, re.I) else ''


def txt(s, n):
    return re.sub(r'\s+', ' ', str(s or '')).strip()[:n]


def ecrire(dest, dossier, cases, meta):
    d = os.path.join(dest, 'data', dossier)
    os.makedirs(d, exist_ok=True)
    for k, L in cases.items():
        with open(os.path.join(d, k + '.json'), 'w', encoding='utf-8') as f:
            json.dump(L, f, ensure_ascii=False, separators=(',', ':'))
    meta = dict(meta, cases=sorted(cases), n=sum(len(L) for L in cases.values()))
    with open(os.path.join(d, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False)
    return meta['n']


def precedent(dossier):
    """Les fichiers déjà en ligne (pour garder les données si la source est en panne)."""
    try:
        meta = json.loads(lire(SITE + 'data/%s/meta.json' % dossier, 60))
        cases = {k: json.loads(lire(SITE + 'data/%s/%s.json' % (dossier, k), 60)) for k in meta['cases']}
        return meta, cases
    except Exception as e:
        print('pas de version précédente pour', dossier, e)
        return None, None


def adresses(points):
    """Adresse la plus proche (Base Adresse Nationale / Géoplateforme IGN, Licence Ouverte) pour une liste de (lat, lon)."""
    res = [None] * len(points)
    for i in range(0, len(points), 4000):
        lot = points[i:i + 4000]
        corps = 'lat,lon\n' + '\n'.join('%s,%s' % p for p in lot)
        b = '----pivhour' + str(i)
        data = ('--%s\r\nContent-Disposition: form-data; name="data"; filename="points.csv"\r\nContent-Type: text/csv\r\n\r\n%s\r\n'
                '--%s\r\nContent-Disposition: form-data; name="indexes"\r\n\r\naddress\r\n--%s--\r\n' % (b, corps, b, b)).encode()
        try:
            req = urllib.request.Request('https://data.geopf.fr/geocodage/reverse/csv', data=data,
                                         headers=dict(UA, **{'Content-Type': 'multipart/form-data; boundary=' + b}))
            with urllib.request.urlopen(req, timeout=300) as r:
                rows = list(csv.DictReader(io.StringIO(r.read().decode('utf-8'))))
            for k, row in enumerate(rows[:len(lot)]):
                if row.get('result_name'):
                    d = float(row.get('result_distance') or 0)
                    res[i + k] = ('près du ' if d > 40 else '') + row['result_name'] + (', ' + row['result_city'] if row.get('result_city') else '')
        except Exception as e:
            print('adresses BAN, lot', i, e)
    return res


def bars(dest, auj):
    meta, cases = precedent('osm')
    if meta and cases and meta.get('v') == 2 and (auj - datetime.date.fromisoformat(meta['maj'])).days < 7:
        print('bars OpenStreetMap : on garde la version du', meta['maj'])
        return ecrire(dest, 'osm', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')})
    q = ('[out:json][timeout:600][maxsize:1073741824];area["ISO3166-1"="FR"][admin_level=2]->.fr;'
         '(nwr["amenity"~"^(bar|pub|nightclub|music_venue|karaoke_box)$"]["name"](area.fr);'
         'nwr["karaoke"="yes"]["name"](area.fr);nwr["sport"="karting"](area.fr););out center tags;')
    j = None
    for u in OVERPASS:
        try:
            j = json.loads(lire(u, 700, urllib.parse.urlencode({'data': q}).encode()))
            if len(j.get('elements', [])) < 10000:
                raise ValueError('réponse incomplète')
            break
        except Exception as e:
            print('Overpass', u, e)
            j = None
    if not j:
        if cases:
            print('Overpass indisponible : on garde la version du', meta['maj'])
            return ecrire(dest, 'osm', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')})
        print('Overpass indisponible et pas de version précédente : l\'appli utilisera le serveur')
        return 0
    out = {}
    for e in j['elements']:
        t = e.get('tags', {})
        la = e.get('lat', (e.get('center') or {}).get('lat'))
        lo = e.get('lon', (e.get('center') or {}).get('lon'))
        a = t.get('amenity')
        # 25/12/2026 : karaokés (amenity=karaoke_box, karaoke=yes) et kartings (sport=karting)
        kart = t.get('sport') == 'karting' and a not in ('bar', 'pub', 'nightclub', 'music_venue', 'karaoke_box')
        if kart and (t.get('highway') in ('footway', 'path', 'construction') or 'construction' in (t.get('landuse'), t.get('leisure'))):
            continue
        if la is None or lo is None or not (t.get('name') or kart):
            continue
        rue = ' '.join(x for x in (t.get('addr:housenumber'), t.get('addr:street')) if x)
        ty = ('karting' if kart else 'boite' if a == 'nightclub' else 'salle' if a == 'music_venue' else 'bar' if a in ('bar', 'pub')
              else 'karaoke')
        x = {'n': txt(t.get('name') or 'Piste de karting', 80), 't': ty, 'la': round(la, 5), 'lo': round(lo, 5)}
        if kart: x['_r'] = (0 if t.get('leisure') == 'sports_centre' else 1 if t.get('name') else 2)
        if t.get('karaoke') == 'yes' and ty in ('bar', 'boite'): x['ka'] = 1
        if t.get('opening_hours'): x['h'] = txt(t['opening_hours'], 160)
        if t.get('happy_hours'): x['hh'] = txt(t['happy_hours'], 120)
        ad = txt(rue + (', ' + t['addr:city'] if t.get('addr:city') else ''), 120)
        if ad: x['a'] = ad
        w = lien(t.get('website') or t.get('contact:website'))
        if w: x['w'] = w[:300]
        out.setdefault(case(la, lo), []).append(x)
    # kartings : un seul point par circuit (le centre nommé d'abord, les pistes sans nom ensuite)
    nk = 0
    for k, L in out.items():
        garde = []
        for x in sorted([x for x in L if x['t'] == 'karting'], key=lambda x: x['_r']):
            if not any(abs(x['la'] - g['la']) < 0.004 and abs(x['lo'] - g['lo']) < 0.006 for g in garde):
                garde.append(x)
        for x in garde: x.pop('_r')
        nk += len(garde)
        out[k] = [x for x in L if x['t'] != 'karting'] + garde
    print('karaokés :', sum(1 for L in out.values() for x in L if x['t'] == 'karaoke' or x.get('ka')), '· kartings :', nk)
    sans = [x for L in out.values() for x in L if 'a' not in x]
    for x, ad in zip(sans, adresses([(x['la'], x['lo']) for x in sans])):
        if ad: x['a'] = txt(ad, 120)
    return ecrire(dest, 'osm', out, {'maj': auj.isoformat(), 'v': 2, 'source': '© contributeurs OpenStreetMap, ODbL 1.0'})


def festivals(dest, auj):
    try:
        brut = lire(FEST_CSV, 120).decode('utf-8').lstrip('﻿')
    except Exception as e:
        print('festivals indisponibles', e)
        meta, cases = precedent('fest')
        return ecrire(dest, 'fest', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')}) if cases else 0
    r = csv.reader(io.StringIO(brut), delimiter=';')
    h = [c.lstrip('﻿').strip() for c in next(r)]
    c = {n: h.index(n) for n in ('Nom du festival', 'Commune principale de déroulement', 'Géocodage xy', 'Période principale de déroulement du festival',
                                 'Discipline dominante', 'Sous-catégorie musique', 'Sous-catégorie spectacle vivant', 'Site internet du festival')}
    out = {}
    for x in r:
        if len(x) < len(h) or x[c['Discipline dominante']].strip() not in ('Musique', 'Spectacle vivant', 'Pluridisciplinaire'):
            continue
        try:
            la, lo = [float(s) for s in x[c['Géocodage xy']].split(',')]
        except ValueError:
            continue
        nom = txt(x[c['Nom du festival']], 120)
        genre = txt(x[c['Sous-catégorie musique']] or x[c['Sous-catégorie spectacle vivant']] or x[c['Discipline dominante']], 120)
        out.setdefault(case(la, lo), []).append({'n': nom, 'v': txt(x[c['Commune principale de déroulement']], 60), 'la': round(la, 5), 'lo': round(lo, 5),
            'p': txt(x[c['Période principale de déroulement du festival']], 80), 'g': genre, 'w': lien(x[c['Site internet du festival']])[:300],
            'b': bool(re.search(r'banda|pe[ñn]a|feria|fanfare', nom + ' ' + genre, re.I))})
    return ecrire(dest, 'fest', out, {'maj': auj.isoformat(), 'source': 'Ministère de la Culture, data.gouv.fr, Licence Ouverte 2.0'})


# ---------- kit de soirée : services utiles (OpenStreetMap, ODbL), rafraîchis chaque semaine ----------
KIT_Q = {
    'pharmacy': 'nwr["amenity"="pharmacy"](area.fr);',
    'urgences': 'nwr["amenity"="hospital"]["emergency"="yes"](area.fr);',
    'police': 'nwr["amenity"="police"](area.fr);',
    'taxi': 'nwr["amenity"="taxi"](area.fr);',
    'gare': 'nwr["railway"="station"]["station"!="subway"](area.fr);',
    'toilets': 'nwr["amenity"="toilets"](area.fr);',
    'atm': 'nwr["amenity"="atm"](area.fr);',
    'drinking_water': 'nwr["amenity"="drinking_water"](area.fr);',
    'defib': 'nwr["emergency"="defibrillator"](area.fr);',
}


def kit_objet(ty, e):
    t = e.get('tags', {})
    la = e.get('lat', (e.get('center') or {}).get('lat'))
    lo = e.get('lon', (e.get('center') or {}).get('lon'))
    if la is None or lo is None:
        return None
    if ty == 'toilets' and t.get('access') in ('private', 'no', 'customers'):
        return None
    x = {'t': ty, 'la': round(la, 5), 'lo': round(lo, 5)}
    for cle, src, n in (('n', 'name', 80), ('h', 'opening_hours', 160), ('fee', 'fee', 10), ('wc', 'wheelchair', 10), ('ind', 'indoor', 10)):
        if t.get(src):
            x[cle] = txt(t[src], n)
    if ty == 'urgences' and 'h' not in x:
        x['h'] = '24/7'
    if ty == 'atm' and (t.get('operator') or t.get('brand')):
        x['op'] = txt(t.get('operator') or t.get('brand'), 60)
    if ty == 'defib' and (t.get('defibrillator:location') or t.get('description')):
        x['ou'] = txt(t.get('defibrillator:location') or t.get('description'), 140)
    return x


def kit(dest, auj):
    meta, cases = precedent('kit')
    if meta and cases and not meta.get('manque') and (auj - datetime.date.fromisoformat(meta['maj'])).days < 7:
        print('kit de soirée : on garde la version du', meta['maj'])
        return ecrire(dest, 'kit', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')})
    out, rate = {}, []
    recent = meta and cases and (auj - datetime.date.fromisoformat(meta['maj'])).days < 7
    a_chercher = list(meta['manque']) if recent else list(KIT_Q)   # version récente : on ne redemande que ce qui manque
    if recent:
        for L in cases.values():
            for x in L:
                if x['t'] not in a_chercher:
                    out.setdefault(case(x['la'], x['lo']), []).append(x)
    for ty in a_chercher:
        q = KIT_Q[ty]
        req = '[out:json][timeout:600][maxsize:1073741824];area["ISO3166-1"="FR"][admin_level=2]->.fr;(' + q + ');out center tags;'
        j = None
        for u in OVERPASS:
            try:
                j = json.loads(lire(u, 700, urllib.parse.urlencode({'data': req}).encode()))
                if not j.get('elements'):
                    raise ValueError('vide')
                break
            except Exception as e:
                print('Overpass', ty, u, e)
                j = None
        if not j:
            rate.append(ty)
            continue
        for e in j['elements']:
            x = kit_objet(ty, e)
            if x:
                out.setdefault(case(x['la'], x['lo']), []).append(x)
        time.sleep(5)
    if rate and cases:
        # types non obtenus : on reprend ceux de la version précédente
        anciens = set(rate) - set(meta.get('manque') or [])
        for L in cases.values():
            for x in L:
                if x['t'] in anciens:
                    out.setdefault(case(x['la'], x['lo']), []).append(x)
        rate = [r for r in rate if r not in anciens]
    if len(rate) == len(a_chercher) and not recent:
        if cases:
            return ecrire(dest, 'kit', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')})
        print('kit : Overpass indisponible, l\'appli cherchera en direct')
        return 0
    # « manque » non vide : nouvel essai la nuit suivante ; l'appli cherche ces types en direct
    return ecrire(dest, 'kit', out, {'maj': meta['maj'] if recent else auj.isoformat(), 'manque': rate, 'source': '© contributeurs OpenStreetMap, ODbL 1.0'})


# ---------- sources officielles ajoutées au kit (chaque nuit) ----------
def _proche(x, L, m):
    for y in L:
        if abs(x['la'] - y['la']) < 0.002 and abs(x['lo'] - y['lo']) < 0.003 and \
           math.hypot((x['la'] - y['la']) * 111000, (x['lo'] - y['lo']) * 111000 * math.cos(math.radians(x['la']))) < m:
            return True
    return False


def kit_officiel(dest):
    import sources
    d = os.path.join(dest, 'data', 'kit')
    meta = {'maj': datetime.date.today().isoformat(), 'manque': list(KIT_Q), 'source': '© contributeurs OpenStreetMap, ODbL 1.0'}
    cases = {}
    if os.path.exists(os.path.join(d, 'meta.json')):
        meta = json.load(open(os.path.join(d, 'meta.json'), encoding='utf-8'))
        for k in meta['cases']:
            cases[k] = json.load(open(os.path.join(d, k + '.json'), encoding='utf-8'))
    # on retire ce qui venait des sources officielles la nuit d'avant (remplacé par la version du jour)
    for k in cases:
        cases[k] = [x for x in cases[k] if x.get('s') not in ('finess', 'geodae', 'paris')]
    sources_ok = []
    try:
        dae = sources.defib_geodae()
        for k in cases:   # Géo'DAE, base officielle, remplace les défibrillateurs OpenStreetMap
            cases[k] = [x for x in cases[k] if x['t'] != 'defib']
        for x in dae:
            cases.setdefault(case(x['la'], x['lo']), []).append(x)
        sources_ok.append('defib')
        print('Géo\'DAE :', len(dae))
    except Exception as e:
        print('Géo\'DAE indisponible', e)
    for nom, f, ty, m in (('FINESS', sources.pharmacies_finess, 'pharmacy', 80), ('sanisettes Paris', sources.toilettes_paris, 'toilets', 30)):
        try:
            L, n = f(), 0
            for x in L:
                k = case(x['la'], x['lo'])
                if not _proche(x, [y for y in cases.get(k, []) if y['t'] == ty], m):
                    cases.setdefault(k, []).append(x); n += 1
            sources_ok.append(ty)
            print(nom, ':', len(L), 'dont', n, 'ajoutés')
        except Exception as e:
            print(nom, 'indisponible', e)
    meta['manque'] = [t for t in (meta.get('manque') or []) if t not in sources_ok]
    return ecrire(dest, 'kit', cases, {k: v for k, v in meta.items() if k not in ('cases', 'n')})
