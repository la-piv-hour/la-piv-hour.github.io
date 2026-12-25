"""La Piv' Hour : sources officielles en plus (toutes sous licence libre, data.gouv.fr).

- Pharmacies : FINESS, ministère de la Santé (Licence Ouverte) — toutes les pharmacies d'officine de métropole.
- Défibrillateurs : Géo'DAE, base nationale (Licence Ouverte) — remplace les défibrillateurs OpenStreetMap.
- Toilettes : sanisettes de la Ville de Paris (ODbL).
- Événements : agendas officiels de Nantes Métropole (Licence Ouverte), Ville de Paris « Que faire à Paris » (ODbL),
  Orléans Métropole, Bordeaux Métropole, Office du Tourisme Métropolitain Nice Côte d'Azur (Licence Ouverte).
Aucune donnée personnelle n'est reprise (ni nom de particulier, ni téléphone, ni e-mail, ni image).
"""
import csv, datetime, io, json, math, re, urllib.request, urllib.parse

UA = {'User-Agent': 'la-piv-hour (site personnel non commercial ; https://la-piv-hour.github.io/)'}
FINESS_DS = 'https://www.data.gouv.fr/api/1/datasets/finess-extraction-du-fichier-des-etablissements/'
GEODAE_DS = 'https://www.data.gouv.fr/api/1/datasets/geodae-base-nationale-des-defibrillateurs/'


def lire(url, timeout=300):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def txt(s, n):
    s = re.sub(r'<[^>]+>', ' ', str(s or ''))
    s = re.sub(r'[\w.+-]+@[\w-]+\.[\w.-]+', '', s)
    s = re.sub(r'(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= n else s[:n - 1].rsplit(' ', 1)[0] + '…'


def ressource(ds, test):
    d = json.loads(lire(ds, 60))
    if d.get('license') not in ('fr-lo', 'lov2', 'odc-odbl'):
        raise ValueError('licence inattendue ' + str(d.get('license')))
    for r in d['resources']:
        if test(r):
            return r['url']
    raise ValueError('ressource introuvable')


def lambert93(x, y):
    """RGF93 / Lambert-93 (EPSG:2154) -> WGS84 (algorithme IGN)."""
    n, c, xs, ys, e, l0 = 0.7256077650532670, 11754255.426096, 700000.0, 12655612.049876, 0.08181919104281579, math.radians(3)
    dx, dy = x - xs, ys - y
    r = math.hypot(dx, dy)
    g = math.atan2(dx, dy)
    lon = l0 + g / n
    lat_iso = -math.log(abs(r / c)) / n
    phi = 2 * math.atan(math.exp(lat_iso)) - math.pi / 2
    for _ in range(12):
        phi = 2 * math.atan(((1 + e * math.sin(phi)) / (1 - e * math.sin(phi))) ** (e / 2) * math.exp(lat_iso)) - math.pi / 2
    return math.degrees(phi), math.degrees(lon)


def pharmacies_finess():
    url = ressource(FINESS_DS, lambda r: 'géolocalisés' in r['title'].lower() or 'geolocalis' in r['title'].lower())
    lignes = lire(url, 600).decode('latin-1' if False else 'utf-8', 'replace').splitlines()
    pharma, geo = {}, {}
    for l in csv.reader(lignes, delimiter=';'):
        if not l:
            continue
        if l[0] == 'structureet' and len(l) > 19 and l[18] == '620':
            rue = ' '.join(x for x in (l[7], l[8], l[9]) if x).strip()
            ville = re.sub(r'^\d{5}\s*', '', l[15]).replace(' CEDEX', '').strip().title()
            pharma[l[1]] = {'n': txt((l[4] or l[3]).title(), 80), 'a': txt(rue.title() + (', ' + ville if ville else ''), 120)}
        elif l[0] == 'geolocalisation' and len(l) > 4 and 'EPSG:2154' in l[4]:
            try:
                geo[l[1]] = lambert93(float(l[2]), float(l[3]))
            except ValueError:
                pass
    out = []
    for k, p in pharma.items():
        if k in geo:
            la, lo = geo[k]
            if 41 < la < 52 and -6 < lo < 10:
                out.append(dict(p, t='pharmacy', la=round(la, 5), lo=round(lo, 5), s='finess'))
    return out


def defib_geodae():
    url = ressource(GEODAE_DS, lambda r: r.get('format') == 'csv')
    out = []
    for r in csv.DictReader(io.StringIO(lire(url, 600).decode('utf-8', 'replace')), delimiter=';'):
        if r.get('c_etat') != 'Actif' or r.get('c_doublon') == 't' or r.get('c_etat_fonct') not in ('En fonctionnement', ''):
            continue
        try:
            la, lo = float(r['c_lat_coor1']), float(r['c_long_coor1'])
        except (ValueError, KeyError):
            continue
        if not (-90 < la < 90 and -180 < lo < 180) or (la == 0 and lo == 0):
            continue
        rue = ' '.join(x for x in (r.get('c_adr_num', '').strip(), r.get('c_adr_voie', '').strip()) if x)
        ou = ' · '.join(x for x in (r.get('c_acc_complt', '').strip(), ('étage ' + r['c_acc_etg']) if r.get('c_acc_etg') not in (None, '', '0') else '') if x)
        x = {'t': 'defib', 'la': round(la, 5), 'lo': round(lo, 5), 's': 'geodae',
             'a': txt(rue + (', ' + r['c_com_nom'].title() if r.get('c_com_nom') else ''), 120)}
        if ou: x['ou'] = txt(ou, 140)
        if r.get('c_acc') == 'Intérieur': x['ind'] = 'yes'
        h = (r.get('c_dispo_horaires') or '').strip()
        if h and h != 'Mo-Su off': x['h'] = txt(h, 160)
        out.append(x)
    return out


def ods(base, dataset, where):
    """Export JSON d'un portail Opendatasoft (Paris, Nantes, Orléans)."""
    u = base + '/api/explore/v2.1/catalog/datasets/' + dataset + '/exports/json?' + urllib.parse.urlencode({'where': where})
    return json.loads(lire(u, 300))


def toilettes_paris():
    out = []
    for r in ods('https://opendata.paris.fr', 'sanisettesparis', 'statut="En service"'):
        g = r.get('geo_point_2d') or {}
        if g.get('lat') is None:
            continue
        x = {'t': 'toilets', 'la': round(g['lat'], 5), 'lo': round(g['lon'], 5), 'n': 'Sanisette', 'fee': 'no', 's': 'paris',
             'a': txt((r.get('adresse') or '').title() + ', Paris', 120)}
        if (r.get('horaire') or '').startswith('24'): x['h'] = '24/7'
        if r.get('acces_pmr') == 'Oui': x['wc'] = 'yes'
        out.append(x)
    return out


# ---------- événements des agendas officiels ----------
def type_ev(texte):
    t = texte.lower()
    for ty, mots in (('banda', r'\b(banda|pe[ñn]a|fanfare|f[ée]ria)\b'), ('concert', r'concert|musique|chorale|r[ée]cital|op[ée]ra|jazz|rock|dj'),
                     ('festival', r'festival'), ('marche', r'march[ée]|brocante|vide[- ]grenier|braderie|foire'),
                     ('expo', r'expo'), ('spectacle', r'spectacle|th[ée][âa]tre|danse|cirque|cin[ée]ma|projection|humour|conte|illusion|magi|one[- ]man|stand[- ]up|ballet|com[ée]die|show'),
                     ('fete', r'f[eê]te|bal\b|carnaval|soir[ée]e|animation|guinguette|karaok')):
        if re.search(mots, t):
            return ty
    return 'sortie'


def occurrences(debuts_fins, auj, fin, expo):
    occ = set()
    for a, b in debuts_fins:
        try:
            a, b = datetime.date.fromisoformat(str(a)[:10]), datetime.date.fromisoformat(str(b or a)[:10])
        except ValueError:
            continue
        if b < a: a, b = b, a
        if b < auj or a > fin or (b - a).days > (120 if expo else 31):
            continue
        occ.add((max(a, auj).isoformat(), b.isoformat()))
    return sorted(occ)[:8]


def ev(titre, desc, types, debuts_fins, la, lo, ville, adresse, lien, source, uid, auj, fin):
    titre = txt(titre, 120)
    if not titre or la is None or lo is None or re.search(r'\bannul|\breport', titre, re.I):
        return None
    ty = type_ev(' '.join(types) + ' ' + titre)
    o = occurrences(debuts_fins, auj, fin, ty == 'expo')
    if not o:
        return None
    u = lien if re.match(r'^https://[^\s"\'<>]+$', lien or '') else ''
    return {'t': titre, 'ty': ty, 'o': o, 'la': round(float(la), 5), 'lo': round(float(lo), 5), 'v': txt(ville, 60), 'a': txt(adresse, 100),
            'ds': txt(desc, 220), 'u': u[:300], 's': source, 'id': str(uid)[:40]}


def evenements_villes(auj, fin):
    out, a = [], auj.isoformat()
    try:   # Nantes Métropole (une ligne par date)
        par = {}
        for r in ods('https://data.nantesmetropole.fr', '244400404_agenda-evenements-nantes-metropole_v2', 'date>="%s" and annule="non" and reporte="non"' % a):
            g = r.get('location_latlong') or {}
            k = r.get('id_manif')
            if k not in par:
                par[k] = dict(r, _dates=[])
            par[k]['_dates'].append((r.get('date'), r.get('date')))
        for k, r in par.items():
            g = r.get('location_latlong') or {}
            x = ev(r.get('nom'), r.get('description_evt'), r.get('types_libelles') or [], r['_dates'], g.get('lat'), g.get('lon'), r.get('ville'),
                   ', '.join(x for x in (r.get('lieu'), r.get('adresse')) if x), r.get('lien_agenda'), 'Nantes Métropole', 'nt' + str(k), auj, fin)
            if x: out.append(x)
        print('Nantes :', len(par))
    except Exception as e:
        print('Nantes indisponible', e)
    try:   # Ville de Paris
        n = 0
        for r in ods('https://opendata.paris.fr', 'que-faire-a-paris-', 'date_end>="%s"' % a):
            g = r.get('lat_lon') or {}
            occ = [o.split('_') for o in (r.get('occurrences') or '').split(';') if '_' in o] or [(r.get('date_start'), r.get('date_end'))]
            x = ev(r.get('title'), r.get('lead_text'), [r.get('qfap_tags') or '', r.get('universe_tags') or ''], occ, g.get('lat'), g.get('lon'),
                   r.get('address_city') or 'Paris', ', '.join(x for x in (r.get('address_name'), r.get('address_street')) if x), r.get('url'),
                   'Ville de Paris (ODbL)', 'pa' + str(r.get('id')), auj, fin)
            if x: out.append(x); n += 1
        print('Paris :', n)
    except Exception as e:
        print('Paris indisponible', e)
    try:   # Office du Tourisme Métropolitain Nice Côte d'Azur (format Apidae)
        url = ressource('https://www.data.gouv.fr/api/1/datasets/liste-des-evenements-publics-recenses-par-loffice-du-tourisme-metropolitain-nice-cote-dazur/',
                        lambda r: (r.get('format') or '').lower() == 'json')
        n = 0
        for o in json.loads(lire(url, 300)).get('objetsTouristiques', []):
            loc = o.get('localisation') or {}
            c = ((loc.get('geolocalisation') or {}).get('geoJson') or {}).get('coordinates') or [None, None]
            ad = loc.get('adresse') or {}
            per = [(p.get('dateDebut'), p.get('dateFin')) for p in (o.get('ouverture') or {}).get('periodesOuvertures') or []]
            web = next((m.get('coordonnees', {}).get('fr') for m in (o.get('informations') or {}).get('moyensCommunication') or []
                        if 'site web' in ((m.get('type') or {}).get('libelleFr') or '').lower()), '')
            pr = o.get('presentation') or {}
            x = ev((o.get('nom') or {}).get('libelleFr'), ((pr.get('descriptifCourt') or {}).get('libelleFr')), [], per, c[1], c[0],
                   (ad.get('commune') or {}).get('nom'), ', '.join(v for v in (ad.get('nomDuLieu'), ad.get('adresse1')) if v), web,
                   'Office de Tourisme Nice Côte d’Azur', 'nc' + str(o.get('id')), auj, fin)
            if x: out.append(x); n += 1
        print('Nice Côte d\'Azur :', n)
    except Exception as e:
        print('Nice Côte d\'Azur indisponible', e)
    # agendas des métropoles au format OpenAgenda (publiés par les collectivités elles-mêmes)
    for base, ds, nom, pre in (('https://data.orleans-metropole.fr', 'agenda-orleans-metropole', 'Orléans Métropole', 'or'),
                               ('https://datahub.bordeaux-metropole.fr', 'met_agenda', 'Bordeaux Métropole', 'bx')):
        try:
            n = 0
            for r in ods(base, ds, 'lastdate_end>="%s" and firstdate_begin<="%s"' % (a, fin.isoformat())):
                st = r.get('status')
                st = (json.loads(st) if isinstance(st, str) and st.startswith('{') else st) or {}
                lib = ((st.get('label') or {}).get('fr') or '') if isinstance(st, dict) else str(st)
                if re.search(r'annul|report|d[ée]plac', lib, re.I):
                    continue
                g = r.get('location_coordinates') or {}
                try:
                    tm = [(x['begin'], x['end']) for x in (json.loads(r['timings']) if isinstance(r.get('timings'), str) else r.get('timings') or [])]
                except Exception:
                    tm = []
                tm = tm or [(r.get('firstdate_begin'), r.get('lastdate_end'))]
                kw = r.get('keywords_fr') or ''
                x = ev(r.get('title_fr'), r.get('description_fr'), [kw if isinstance(kw, str) else ' '.join(kw)], tm, g.get('lat'), g.get('lon'),
                       r.get('location_city'), ', '.join(v for v in (r.get('location_name'), r.get('location_address')) if v),
                       r.get('canonicalurl') or ('https://openagenda.com/agendas/%s/events/%s' % (r.get('originagenda_uid'), r.get('slug')) if r.get('slug') else ''),
                       nom, pre + str(r.get('uid')), auj, fin)
                if x: out.append(x); n += 1
            print(nom, ':', n)
        except Exception as e:
            print(nom, 'indisponible', e)
    return out
