import json
import os
from datetime import datetime, timezone
import requests


# =============================================================================
# KONFIGURACJA ŹRÓDEŁ DANYCH (100% DARMOWE FPL API — BIEŻĄCY SEZON 2026/27)
# =============================================================================

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_FIXTURES_URL = "https://fantasy.premierleague.com/api/fixtures/"
FPL_EVENT_LIVE_URL = "https://fantasy.premierleague.com/api/event/{gw}/live/"

API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
API_FOOTBALL_KEY = os.environ.get("API_FOOTBALL_KEY", "").strip()

OUTPUT_FILE = "data.json"

# Dokładne mapowanie ról w taktyce Roberto De Zerbiego dla kadry Tottenhamu
ROLE_DE_ZERBI = {
    "kinský": "BR",
    "kinsky": "BR",
    "dúbravka": "BR",
    "dubravka": "BR",
    "austin": "BR",
    "gunter": "BR",
    "porro": "BO",
    "robertson": "BO",
    "udogie": "BO",
    "van de ven": "SO",
    "van hecke": "SO",
    "adarabioyo": "SO",
    "senesi": "SO",
    "davies": "SO",
    "danso": "SO",
    "byfield": "SO",
    "gray": "DP_SP",
    "bentancur": "DP_SP",
    "tonali": "DP_SP",
    "bergvall": "DP_SP",
    "gallagher": "DP_SP",
    "fernandes": "DP_SP",
    "olusesi": "DP_SP",
    "maddison": "SPO",
    "simons": "SPO",
    "kudus": "SKR",
    "williams-barnett": "SKR",
    "williams barnett": "SKR",
    "kulusevski": "SKR",
    "sávio": "SKR",
    "savio": "SKR",
    "odobert": "SKR",
    "mudryk": "SKR",
    "moore": "SKR",
    "solanke": "N",
    "marmoush": "N",
    "tel": "N",
    "richarlison": "N",
}


# =============================================================================
# FUNKCJE POMOCNICZE
# =============================================================================

def na_int(wartosc, domyslna=0):
    if wartosc is None or wartosc == "":
        return domyslna
    try:
        return int(float(str(wartosc).replace("%", "").strip()))
    except ValueError:
        return domyslna


def na_float(wartosc, domyslna=0.0):
    if wartosc is None or wartosc == "":
        return domyslna
    try:
        return float(str(wartosc).replace("%", "").strip())
    except ValueError:
        return domyslna


def ogranicz_ocene(ocena):
    if ocena < 1.0:
        return 1.0
    if ocena > 10.0:
        return 10.0
    return round(ocena, 1)


def pobierz_json(url, naglowki=None, parametry=None):
    try:
        odpowiedz = requests.get(url, headers=naglowki, params=parametry, timeout=20)
        odpowiedz.raise_for_status()
        return odpowiedz.json()
    except requests.RequestException as blad:
        print(f"[UWAGA] Błąd pobierania {url}: {blad}")
        return None


def rozpoznaj_pozycje_de_zerbi(pelne_imie, nazwisko_skrot, element_type):
    """Rozpoznaje dokładną rolę w systemie De Zerbiego (BR, SO, BO, DP_SP, SPO, SKR, N)."""
    klucze = [pelne_imie.lower(), nazwisko_skrot.lower()]
    for wzorzec, rola in ROLE_DE_ZERBI.items():
        if any(wzorzec in k for k in klucze):
            return rola

    mapa_fpl = {1: "BR", 2: "SO", 3: "DP_SP", 4: "N"}
    return mapa_fpl.get(element_type, "DP_SP")


def przypisz_siatke_boiska(pierwsza_xi):
    """
    Układa zawodników z pierwszej XI na siatce boiska (wiersz:kolumna)
    według ich pozycji w taktyce Roberto De Zerbiego.
    """
    wiersze = {1: [], 2: [], 3: [], 4: [], 5: []}

    for gracz in pierwsza_xi:
        poz = gracz["pozycja"]
        if poz == "BR":
            wiersze[1].append(gracz)
        elif poz in ("BO", "SO"):
            wiersze[2].append(gracz)
        elif poz == "DP_SP":
            wiersze[3].append(gracz)
        elif poz in ("SKR", "SPO"):
            wiersze[4].append(gracz)
        else:
            wiersze[5].append(gracz)

    # Sortowanie linii obrony (boczni na skrajach, środkowi w środku)
    if len(wiersze[2]) >= 3:
        bo = [g for g in wiersze[2] if g["pozycja"] == "BO"]
        so = [g for g in wiersze[2] if g["pozycja"] != "BO"]
        lewy = bo[:1]
        prawy = bo[1:]
        wiersze[2] = lewy + so + prawy

    # Sortowanie linii ofensywnej (ŚPO w środku, skrzydłowi na bokach)
    if len(wiersze[4]) >= 3:
        spo = [g for g in wiersze[4] if g["pozycja"] == "SPO"]
        skr = [g for g in wiersze[4] if g["pozycja"] != "SPO"]
        wiersze[4] = skr[:1] + spo + skr[1:]

    # Usuwamy puste wiersze i przypisujemy współrzędne "wiersz:kolumna"
    numer_wiersza = 1
    uklad_liczb = []
    for nr in (1, 2, 3, 4, 5):
        grupa = wiersze[nr]
        if not grupa:
            continue
        if nr > 1:
            uklad_liczb.append(str(len(grupa)))
        for idx, gracz in enumerate(grupa, start=1):
            gracz["siatka_boiska"] = f"{numer_wiersza}:{idx}"
        numer_wiersza += 1

    formacja = "-".join(uklad_liczb) if uklad_liczb else "4-2-3-1"
    return formacja


# =============================================================================
# ALGORYTM OCEN: TAKTYKA ROBERTO DE ZERBIEGO (DANE MECZOWE FPL LIVE)
# =============================================================================

def oblicz_ocene_de_zerbi(pozycja, staty):
    """
    Oblicza ocenę meczową (1.0 - 10.0) dla konkretnej pozycji w taktyce De Zerbiego
    na podstawie potwierdzonych danych meczowych z FPL API.
    Zwraca ocenę, sumę pozytywów, sumę błędów oraz listy bez zdarzeń zerowych.
    """
    ocena = 6.0
    pozytywy = []
    bledy = []
    liczba_pozytywow = 0
    liczba_bledow = 0

    def dodaj_plus(punkty, opis, ile=1):
        nonlocal ocena, liczba_pozytywow
        if ile > 0:
            ocena += punkty
            liczba_pozytywow += ile
            pozytywy.append(opis)

    def dodaj_minus(punkty, opis, ile=1):
        nonlocal ocena, liczba_bledow
        if ile > 0:
            ocena -= punkty
            liczba_bledow += ile
            bledy.append(opis)

    minuty = na_int(staty.get("minuty"))
    gole = na_int(staty.get("gole"))
    asysty = na_int(staty.get("asysty"))
    obrony = na_int(staty.get("obrony"))
    wpuszczone_gole = na_int(staty.get("wpuszczone_gole"))
    czyste_konto = na_int(staty.get("czyste_konto"))
    zolta = na_int(staty.get("zolta_kartka"))
    czerwona = na_int(staty.get("czerwona_kartka"))
    karny_obroniony = na_int(staty.get("karny_obroniony"))
    karny_nietrafiony = na_int(staty.get("karny_nietrafiony"))
    samoboj = na_int(staty.get("samoboj"))
    odbiory = na_int(staty.get("odbiory"))
    przechwyty = na_int(staty.get("przechwyty"))
    bps = na_int(staty.get("bps"))
    xg = na_float(staty.get("xg"))
    xa = na_float(staty.get("xa"))
    xgc = na_float(staty.get("xgc"))
    creativity = na_float(staty.get("creativity"))
    threat = na_float(staty.get("threat"))

    suma_def = odbiory + przechwyty

    # --- 1. BRAMKARZ (BR) ---
    if pozycja == "BR":
        if obrony > 0:
            dodaj_plus(obrony * 0.3, f"Obrony bramkarskie: {obrony}", obrony)
        if czyste_konto > 0 and minuty >= 60:
            dodaj_plus(0.8, "Czyste konto", 1)
        if bps >= 22:
            dodaj_plus(0.45, f"Pewne wyprowadzenie i gra (BPS: {bps})", 1)
        if karny_obroniony > 0:
            dodaj_plus(karny_obroniony * 1.2, f"Obroniony rzut karny ({karny_obroniony})", karny_obroniony)

        if wpuszczone_gole > 0:
            dodaj_minus(wpuszczone_gole * 0.45, f"Wpuszczone gole: {wpuszczone_gole}", wpuszczone_gole)
        if wpuszczone_gole > 0 and (wpuszczone_gole - xgc) >= 0.7:
            dodaj_minus(0.4, f"Gole wpuszczone powyżej xGC ({xgc:.2f})", 1)
        if minuty >= 60 and bps < 10:
            dodaj_minus(0.35, f"Niska pewność interwencji (BPS: {bps})", 1)

    # --- 2. ŚRODKOWY OBROŃCA (ŚO) ---
    elif pozycja == "SO":
        if czyste_konto > 0 and minuty >= 60:
            dodaj_plus(0.7, "Czyste konto w defensywie", 1)
        if gole > 0:
            dodaj_plus(gole * 1.1, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.7, f"Asysty: {asysty}", asysty)
        if suma_def > 0:
            dodaj_plus(min(1.0, suma_def * 0.12), f"Interwencje obronne i odbiory: {suma_def}", suma_def)
        if bps >= 24:
            dodaj_plus(0.55, f"Dominacja w budowaniu akcji (BPS: {bps})", 1)
        elif bps >= 18:
            dodaj_plus(0.3, f"Solidne wyprowadzenie piłki (BPS: {bps})", 1)

        if wpuszczone_gole >= 2:
            dodaj_minus(0.45 if wpuszczone_gole == 2 else 0.8, f"Stracone gole zespołu: {wpuszczone_gole}", wpuszczone_gole)
        if minuty >= 60 and bps < 10:
            dodaj_minus(0.45, f"Niepewna gra w obronie (BPS: {bps})", 1)

    # --- 3. BOCZNY OBROŃCA (BO) ---
    elif pozycja == "BO":
        if asysty > 0:
            dodaj_plus(asysty * 0.9, f"Asysty: {asysty}", asysty)
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)
        if xa >= 0.25 or creativity >= 25:
            dodaj_plus(0.45, f"Kreacja z bocznego sektora (xA: {xa:.2f})", 1)
        if czyste_konto > 0 and minuty >= 60:
            dodaj_plus(0.55, "Czyste konto", 1)
        if suma_def > 0:
            dodaj_plus(min(0.9, suma_def * 0.12), f"Odbiory i interwencje: {suma_def}", suma_def)
        if bps >= 22:
            dodaj_plus(0.4, f"Wysoki wpływ na grę (BPS: {bps})", 1)

        if wpuszczone_gole >= 2:
            dodaj_minus(0.4, f"Stracone gole zespołu: {wpuszczone_gole}", wpuszczone_gole)
        if minuty >= 60 and bps < 10:
            dodaj_minus(0.4, f"Błędy w fazie obrony (BPS: {bps})", 1)

    # --- 4. DEFENSYWNY / ŚRODKOWY POMOCNIK (DP_SP) ---
    elif pozycja == "DP_SP":
        if gole > 0:
            dodaj_plus(gole * 0.95, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.75, f"Asysty: {asysty}", asysty)
        if creativity >= 25 or xa >= 0.2:
            dodaj_plus(0.45, f"Progresywne podania (Kreacja: {creativity:.0f})", 1)
        if suma_def > 0:
            dodaj_plus(min(0.9, suma_def * 0.12), f"Odbiory i przechwyty: {suma_def}", suma_def)
        if bps >= 22:
            dodaj_plus(0.55, f"Kontrola tempa w środku pola (BPS: {bps})", 1)
        elif bps >= 16:
            dodaj_plus(0.3, f"Stabilna gra w rozegraniu (BPS: {bps})", 1)
        if czyste_konto > 0 and minuty >= 60:
            dodaj_plus(0.25, "Zabezpieczenie środka (czyste konto)", 1)

        if minuty >= 60 and bps < 10:
            dodaj_minus(0.45, f"Niska kontrola środka pola (BPS: {bps})", 1)
        if wpuszczone_gole >= 2:
            dodaj_minus(0.25, f"Stracone gole zespołu: {wpuszczone_gole}", 1)

    # --- 5. OFENSYWNY POMOCNIK (ŚPO) ---
    elif pozycja == "SPO":
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.85, f"Asysty: {asysty}", asysty)
        if xa >= 0.25 or creativity >= 30:
            dodaj_plus(0.55, f"Kreacja między liniami (xA: {xa:.2f})", 1)
        if xg >= 0.35 or threat >= 30:
            dodaj_plus(0.35, f"Zagrożenie bramkowe (xG: {xg:.2f})", 1)
        if bps >= 22:
            dodaj_plus(0.4, f"Wysoki wpływ na ofensywę (BPS: {bps})", 1)

        if xg >= 0.5 and gole == 0:
            dodaj_minus(0.45, f"Niewykorzystane okazje (xG: {xg:.2f}, 0 goli)", 1)
        if minuty >= 60 and bps < 9:
            dodaj_minus(0.4, f"Mała efektywność w kreacji (BPS: {bps})", 1)

    # --- 6. SKRZYDŁOWY (SKR) ---
    elif pozycja == "SKR":
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.8, f"Asysty: {asysty}", asysty)
        if threat >= 35 or xg >= 0.35:
            dodaj_plus(0.45, f"Groźne wejścia z boku (xG: {xg:.2f})", 1)
        if xa >= 0.25 or creativity >= 25:
            dodaj_plus(0.4, f"Kreacja szans (xA: {xa:.2f})", 1)
        if bps >= 22:
            dodaj_plus(0.4, f"Dominacja w ofensywie (BPS: {bps})", 1)

        if xg >= 0.5 and gole == 0:
            dodaj_minus(0.45, f"Niewykorzystane szanse (xG: {xg:.2f}, 0 goli)", 1)
        if minuty >= 60 and bps < 9:
            dodaj_minus(0.4, f"Niska skuteczność w ataku (BPS: {bps})", 1)

    # --- 7. NAPASTNIK (N) ---
    elif pozycja == "N":
        if gole > 0:
            dodaj_plus(gole * 1.1, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.75, f"Asysty: {asysty}", asysty)
        if threat >= 35 or xg >= 0.4:
            dodaj_plus(0.4, f"Aktywność w polu karnym (xG: {xg:.2f})", 1)
        if creativity >= 20:
            dodaj_plus(0.35, f"Łączenie gry tyłem do bramki (Kreacja: {creativity:.0f})", 1)
        if bps >= 24:
            dodaj_plus(0.4, f"Wysoka jakość gry (BPS: {bps})", 1)

        if xg >= 0.6 and gole == 0:
            dodaj_minus(0.55, f"Zmarnowane sytuacje (xG: {xg:.2f}, 0 goli)", 1)
        if minuty >= 60 and bps < 7:
            dodaj_minus(0.4, f"Odcięty od gry (BPS: {bps})", 1)

    # --- KARY WSPÓLNE ---
    if zolta > 0:
        dodaj_minus(0.35, "Żółta kartka", zolta)
    if czerwona > 0:
        dodaj_minus(1.5, "Czerwona kartka", czerwona)
    if karny_nietrafiony > 0:
        dodaj_minus(karny_nietrafiony * 0.9, "Nietrafiony rzut karny", karny_nietrafiony)
    if samoboj > 0:
        dodaj_minus(samoboj * 1.1, "Gol samobójczy", samoboj)

    return {
        "ocena": ogranicz_ocene(ocena),
        "pozytywy_suma": liczba_pozytywow,
        "bledy_suma": liczba_bledow,
        "bilans": liczba_pozytywow - liczba_bledow,
        "pozytywy_lista": pozytywy,
        "bledy_lista": bledy,
    }


# =============================================================================
# OBLICZANIE PEŁNEJ TABELI PREMIER LEAGUE Z FPL FIXTURES
# =============================================================================

def oblicz_tabele_pl_z_fpl(teams_by_id, fixtures):
    """Oblicza dokładną tabelę 20 drużyn Premier League na podstawie zakończonych meczów FPL."""
    if not teams_by_id or not fixtures:
        return []

    staty = {
        tid: {"druzyna": nazwa, "m": 0, "w": 0, "r": 0, "p": 0, "gz": 0, "gs": 0, "bilans": 0, "pkt": 0}
        for tid, nazwa in teams_by_id.items()
    }

    for m in fixtures:
        if not (m.get("finished") or m.get("finished_provisional")):
            continue
        th = m.get("team_h")
        ta = m.get("team_a")
        gh = m.get("team_h_score")
        ga = m.get("team_a_score")
        if th not in staty or ta not in staty or gh is None or ga is None:
            continue

        staty[th]["m"] += 1
        staty[ta]["m"] += 1
        staty[th]["gz"] += gh
        staty[th]["gs"] += ga
        staty[ta]["gz"] += ga
        staty[ta]["gs"] += gh

        if gh > ga:
            staty[th]["w"] += 1
            staty[th]["pkt"] += 3
            staty[ta]["p"] += 1
        elif gh < ga:
            staty[ta]["w"] += 1
            staty[ta]["pkt"] += 3
            staty[th]["p"] += 1
        else:
            staty[th]["r"] += 1
            staty[ta]["r"] += 1
            staty[th]["pkt"] += 1
            staty[ta]["pkt"] += 1

    tabela = []
    for d in staty.values():
        d["bilans"] = d["gz"] - d["gs"]
        tabela.append(d)

    tabela.sort(key=lambda x: (x["pkt"], x["bilans"], x["gz"], x["druzyna"]), reverse=True)
    for idx, wiersz in enumerate(tabela, start=1):
        wiersz["poz"] = idx

    return tabela


# =============================================================================
# POBIERANIE DANYCH MECZOWYCH I OCEN Z FPL API (BEZ PŁATNEGO KLUCZA)
# =============================================================================

def pobierz_wszystko_z_fpl(limit_meczow=5):
    """
    Pobiera z oficjalnego FPL API:
    - kadrę Tottenhamu,
    - pełną tabelę Premier League,
    - terminarz i wyniki,
    - ostatnie 5 meczów ze składami XI, rezerwowymi i ocenami algorytmu De Zerbiego.
    """
    bootstrap = pobierz_json(FPL_BOOTSTRAP_URL)
    fixtures = pobierz_json(FPL_FIXTURES_URL)

    if not bootstrap or not fixtures:
        return [], [], [], []

    teams_by_id = {}
    spurs_id = None
    for druzyna in bootstrap.get("teams", []):
        teams_by_id[druzyna["id"]] = druzyna["name"]
        if druzyna.get("short_name") == "TOT" or "Tottenham" in druzyna.get("name", ""):
            spurs_id = druzyna["id"]

    if spurs_id is None:
        print("[UWAGA] Nie znaleziono Tottenhamu w FPL API.")
        return [], [], [], []

    # 1. Tabela Premier League
    tabela_pl = oblicz_tabele_pl_z_fpl(teams_by_id, fixtures)

    # 2. Kadra Tottenhamu (mapowana po ID z FPL)
    zawodnicy_fpl = []
    spurs_gracze_po_id = {}

    for p in bootstrap.get("elements", []):
        if p.get("team") != spurs_id:
            continue

        pelne_imie = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        skrot = p.get("web_name", pelne_imie)
        pozycja = rozpoznaj_pozycje_de_zerbi(pelne_imie, skrot, p.get("element_type"))

        spurs_gracze_po_id[p["id"]] = {
            "id": p["id"],
            "nazwa": pelne_imie,
            "skrot": skrot,
            "pozycja": pozycja,
            "numer": p.get("squad_number"),
        }

        zawodnicy_fpl.append({
            "id_fpl": p.get("id"),
            "imie_nazwisko": pelne_imie,
            "nazwisko_skrot": skrot,
            "pozycja": pozycja,
            "statystyki_sezonu": {
                "minuty": na_int(p.get("minutes")),
                "gole": na_int(p.get("goals_scored")),
                "asysty": na_int(p.get("assists")),
                "czyste_konta": na_int(p.get("clean_sheets")),
                "wpuszczone_gole": na_int(p.get("goals_conceded")),
                "obrony": na_int(p.get("saves")),
                "xg": round(na_float(p.get("expected_goals")), 2),
                "xa": round(na_float(p.get("expected_assists")), 2),
                "zolta_kartka": na_int(p.get("yellow_cards")),
                "czerwona_kartka": na_int(p.get("red_cards")),
                "bps": na_int(p.get("bps")),
            },
        })

    # 3. Terminarz i wyniki Tottenhamu
    mecze_fpl = []
    rozegrane_spurs = []

    for m in fixtures:
        if m.get("team_h") != spurs_id and m.get("team_a") != spurs_id:
            continue

        u_siebie = m.get("team_h") == spurs_id
        rywal_id = m.get("team_a") if u_siebie else m.get("team_h")

        status = "zaplanowany"
        if m.get("finished") or m.get("finished_provisional"):
            status = "zakonczony"
        elif m.get("started"):
            status = "live"

        wpis = {
            "id_fpl": m.get("id"),
            "kolejka": m.get("event"),
            "data": m.get("kickoff_time"),
            "gospodarz": teams_by_id.get(m.get("team_h"), "Nieznany"),
            "gosc": teams_by_id.get(m.get("team_a"), "Nieznany"),
            "rywal": teams_by_id.get(rywal_id, "Nieznany"),
            "u_siebie": u_siebie,
            "gole_gospodarz": m.get("team_h_score"),
            "gole_gosc": m.get("team_a_score"),
            "status": status,
        }
        mecze_fpl.append(wpis)

        if status in ("zakonczony", "live") and m.get("event"):
            rozegrane_spurs.append(wpis)

    # 4. Szczegółowe statystyki, składy i oceny dla ostatnich 5 meczów Tottenhamu
    ostatnie_mecze = sorted(rozegrane_spurs, key=lambda x: x["data"] or "", reverse=True)[:limit_meczow]
    cache_live_gw = {}
    historia_szczegolowa = []

    for mecz in ostatnie_mecze:
        gw = mecz["kolejka"]
        fixture_id = mecz["id_fpl"]

        if gw not in cache_live_gw:
            cache_live_gw[gw] = pobierz_json(FPL_EVENT_LIVE_URL.format(gw=gw))

        live_data = cache_live_gw.get(gw)
        if not live_data or not live_data.get("elements"):
            continue

        pierwsza_xi = []
        rezerwowi = []

        for elem in live_data["elements"]:
            p_id = elem.get("id")
            if p_id not in spurs_gracze_po_id:
                continue

            # Sprawdzamy, czy zawodnik brał udział w tym konkretnym meczu (ważne przy podwójnych kolejkach)
            explain = elem.get("explain", [])
            w_tym_meczu = any(ex.get("fixture") == fixture_id for ex in explain) if explain else True
            if not w_tym_meczu:
                continue

            st = elem.get("stats", {})
            minuty = na_int(st.get("minutes"))
            if minuty <= 0:
                continue

            info = spurs_gracze_po_id[p_id]
            pozycja = info["pozycja"]

            staty_meczu = {
                "minuty": minuty,
                "gole": na_int(st.get("goals_scored")),
                "asysty": na_int(st.get("assists")),
                "czyste_konto": na_int(st.get("clean_sheets")),
                "wpuszczone_gole": na_int(st.get("goals_conceded")),
                "obrony": na_int(st.get("saves")),
                "zolta_kartka": na_int(st.get("yellow_cards")),
                "czerwona_kartka": na_int(st.get("red_cards")),
                "samoboj": na_int(st.get("own_goals")),
                "karny_obroniony": na_int(st.get("penalties_saved")),
                "karny_nietrafiony": na_int(st.get("penalties_missed")),
                "odbiory": na_int(st.get("tackles")),
                "przechwyty": na_int(st.get("clearances_blocks_interceptions")),
                "bps": na_int(st.get("bps")),
                "xg": round(na_float(st.get("expected_goals")), 2),
                "xa": round(na_float(st.get("expected_assists")), 2),
                "xgc": round(na_float(st.get("expected_goals_conceded")), 2),
                "creativity": round(na_float(st.get("creativity")), 1),
                "threat": round(na_float(st.get("threat")), 1),
                "influence": round(na_float(st.get("influence")), 1),
            }

            alg = oblicz_ocene_de_zerbi(pozycja, staty_meczu)
            startowal = na_int(st.get("starts")) == 1

            rekord_gracza = {
                "id": p_id,
                "nazwa": info["nazwa"],
                "numer": info["numer"],
                "pozycja": pozycja,
                "statystyki": staty_meczu,
                "algorytm": alg,
            }

            if startowal:
                pierwsza_xi.append(rekord_gracza)
            else:
                rekord_gracza["zagral"] = True
                rekord_gracza["minuta_wejscia"] = max(1, 90 - minuty)
                rezerwowi.append(rekord_gracza)

        # Zabezpieczenie: gdyby pole starts nie było dostępne, 11 z największą liczbą minut to XI
        if not pierwsza_xi and rezerwowi:
            rezerwowi.sort(key=lambda g: g["statystyki"]["minuty"], reverse=True)
            pierwsza_xi = rezerwowi[:11]
            rezerwowi = rezerwowi[11:]

        formacja = przypisz_siatke_boiska(pierwsza_xi)

        historia_szczegolowa.append({
            "id_meczu": fixture_id,
            "data": mecz["data"],
            "gospodarz": mecz["gospodarz"],
            "gosc": mecz["gosc"],
            "gole_gospodarz": mecz["gole_gospodarz"],
            "gole_gosc": mecz["gole_gosc"],
            "formacja": formacja,
            "trener": "Roberto De Zerbi",
            "sklad_xi": pierwsza_xi,
            "rezerwowi": rezerwowi,
        })

    return zawodnicy_fpl, mecze_fpl, tabela_pl, historia_szczegolowa


def zbuduj_ranking(historia_meczow):
    """Tworzy ranking zawodników 1. drużyny na podstawie ocen oraz bilansu pozytywów i błędów."""
    agregat = {}

    for mecz in historia_meczow:
        wszyscy = mecz.get("sklad_xi", []) + [r for r in mecz.get("rezerwowi", []) if r.get("algorytm")]
        for gracz in wszyscy:
            nazwa = gracz["nazwa"]
            alg = gracz["algorytm"]

            if nazwa not in agregat:
                agregat[nazwa] = {
                    "nazwa": nazwa,
                    "pozycja": gracz["pozycja"],
                    "mecze": 0,
                    "suma_ocen": 0.0,
                    "pozytywy_suma": 0,
                    "bledy_suma": 0,
                }

            agregat[nazwa]["mecze"] += 1
            agregat[nazwa]["suma_ocen"] += alg["ocena"]
            agregat[nazwa]["pozytywy_suma"] += alg["pozytywy_suma"]
            agregat[nazwa]["bledy_suma"] += alg["bledy_suma"]

    ranking = []
    for dane in agregat.values():
        srednia = round(dane["suma_ocen"] / dane["mecze"], 2)
        ranking.append({
            "nazwa": dane["nazwa"],
            "pozycja": dane["pozycja"],
            "mecze": dane["mecze"],
            "srednia_ocena": srednia,
            "pozytywy_suma": dane["pozytywy_suma"],
            "bledy_suma": dane["bledy_suma"],
            "bilans": dane["pozytywy_suma"] - dane["bledy_suma"],
        })

    ranking.sort(key=lambda x: (x["srednia_ocena"], x["bilans"]), reverse=True)
    return ranking


# =============================================================================
# GŁÓWNY URUCHAMIACZ
# =============================================================================

def main():
    print("Start aktualizacji danych HOTSTATS (FPL API Live)...")

    zawodnicy_fpl, mecze_fpl, tabela_pl, historia_szczegolowa = pobierz_wszystko_z_fpl(limit_meczow=5)
    ranking = zbuduj_ranking(historia_szczegolowa)

    wynik = {
        "ostatnia_aktualizacja_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "autor": "Tymoteusz Pachura",
        "trener": "Roberto De Zerbi",
        "zrodla": {
            "fpl_api": bool(zawodnicy_fpl),
            "api_football": False,
        },
        "pierwsza_druzyna": {
            "tabela_pl": tabela_pl,
            "kadra_fpl": zawodnicy_fpl,
            "terminarz_i_wyniki": mecze_fpl,
            "historia_meczow_szczegolowa": historia_szczegolowa,
            "ranking_pozytywy_vs_bledy": ranking,
        },
        "akademia_u21": {
            "mecze": [],
        },
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as plik:
        json.dump(wynik, plik, ensure_ascii=False, indent=2)

    print(
        f"Gotowe! Zapisano {OUTPUT_FILE} "
        f"(FPL: {len(zawodnicy_fpl)}, tabela: {len(tabela_pl)}, mecze z ocenami: {len(historia_szczegolowa)})."
    )


if __name__ == "__main__":
    main()
