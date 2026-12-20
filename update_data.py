import json
import os
from datetime import datetime, timezone
import requests


# =============================================================================
# KONFIGURACJA ŹRÓDEŁ DANYCH (100% DARMOWE API, BEZ ZDJĘĆ PIŁKARZY)
# =============================================================================

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_FIXTURES_URL = "https://fantasy.premierleague.com/api/fixtures/"

API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
API_FOOTBALL_KEY = os.environ.get("API_FOOTBALL_KEY", "").strip()

SPURS_API_FOOTBALL_ID = 47
PREMIER_LEAGUE_ID = 39
OUTPUT_FILE = "data.json"


# =============================================================================
# FUNKCJE POMOCNICZE
# =============================================================================

def obecny_sezon():
    """Zwraca rok rozpoczęcia bieżącego sezonu (np. 2026 dla 2026/27)."""
    teraz = datetime.now(timezone.utc)
    if teraz.month >= 7:
        return teraz.year
    return teraz.year - 1


def na_int(wartosc, domyslna=0):
    """Bezpiecznie zamienia wartość z API (np. None, '85%') na liczbę całkowitą."""
    if wartosc is None or wartosc == "":
        return domyslna
    tekst = str(wartosc).replace("%", "").strip()
    try:
        return int(float(tekst))
    except ValueError:
        return domyslna


def na_float(wartosc, domyslna=0.0):
    """Bezpiecznie zamienia wartość z API na liczbę zmiennoprzecinkową."""
    if wartosc is None or wartosc == "":
        return domyslna
    tekst = str(wartosc).replace("%", "").strip()
    try:
        return float(tekst)
    except ValueError:
        return domyslna


def ogranicz_ocene(ocena):
    """Pilnuje, aby ocena zawsze mieściła się w przedziale 1.0 - 10.0."""
    if ocena < 1.0:
        return 1.0
    if ocena > 10.0:
        return 10.0
    return round(ocena, 1)


def pobierz_json(url, naglowki=None, parametry=None):
    """Wykonuje bezpieczne zapytanie HTTP GET z obsługą błędów."""
    try:
        odpowiedz = requests.get(url, headers=naglowki, params=parametry, timeout=20)
        odpowiedz.raise_for_status()
        return odpowiedz.json()
    except requests.RequestException as blad:
        print(f"[UWAGA] Błąd pobierania {url}: {blad}")
        return None


def mapuj_pozycje_fpl(element_type):
    """Mapuje podstawową pozycję z FPL na kod naszego algorytmu."""
    mapa = {
        1: "BR",
        2: "SO",
        3: "DP_SP",
        4: "N",
    }
    return mapa.get(element_type, "DP_SP")


def mapuj_pozycje_z_boiska(pozycja_api, siatka_grid):
    """
    Rozpoznaje dokładną rolę w taktyce Roberto De Zerbiego
    na podstawie pozycji z API-Football oraz współrzędnej grid (np. '2:1', '4:3').
    """
    if pozycja_api == "G":
        return "BR"

    wiersz = 0
    kolumna = 0
    if siatka_grid and ":" in str(siatka_grid):
        czesci = str(siatka_grid).split(":")
        wiersz = na_int(czesci[0])
        kolumna = na_int(czesci[1])

    if pozycja_api == "D":
        if kolumna in (1, 4, 5):
            return "BO"
        return "SO"

    if pozycja_api == "M":
        if wiersz >= 4:
            if kolumna in (1, 3, 4):
                return "SKR"
            return "SPO"
        return "DP_SP"

    if pozycja_api == "F":
        if kolumna in (1, 3) and wiersz <= 4:
            return "SKR"
        return "N"

    return "DP_SP"


# =============================================================================
# ALGORYTM OCEN: TAKTYKA ROBERTO DE ZERBIEGO
# =============================================================================

def oblicz_ocene_de_zerbi(pozycja, staty):
    """
    Oblicza ocenę meczową (1.0 - 10.0) dla konkretnej pozycji w taktyce De Zerbiego.
    Zwraca ocenę, sumę pozytywów, sumę błędów oraz ich opisową listę (bez zdarzeń zerowych).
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
    strzaly_celne = na_int(staty.get("strzaly_celne"))
    podania = na_int(staty.get("podania"))
    celnosc_podan = na_int(staty.get("celnosc_podan"))
    kluczowe_podania = na_int(staty.get("kluczowe_podania"))
    odbiory = na_int(staty.get("odbiory"))
    przechwyty = na_int(staty.get("przechwyty"))
    wygrane_pojedynki = na_int(staty.get("wygrane_pojedynki"))
    wszystkie_pojedynki = na_int(staty.get("wszystkie_pojedynki"))
    przegrane_pojedynki = max(0, wszystkie_pojedynki - wygrane_pojedynki)
    dryblingi_udane = na_int(staty.get("dryblingi_udane"))
    dryblingi_proby = na_int(staty.get("dryblingi_proby"))
    dryblingi_nieudane = max(0, dryblingi_proby - dryblingi_udane)
    miniecia_w_obronie = na_int(staty.get("miniecia_w_obronie"))
    faule = na_int(staty.get("faule"))
    zolta = na_int(staty.get("zolta_kartka"))
    czerwona = na_int(staty.get("czerwona_kartka"))
    obrony = na_int(staty.get("obrony"))
    wpuszczone_gole = na_int(staty.get("wpuszczone_gole"))
    karny_obroniony = na_int(staty.get("karny_obroniony"))
    karny_nietrafiony = na_int(staty.get("karny_nietrafiony"))
    karny_sprokurowany = na_int(staty.get("karny_sprokurowany"))
    samoboj = na_int(staty.get("samoboj"))

    # --- 1. BRAMKARZ (BR) ---
    if pozycja == "BR":
        if obrony > 0:
            dodaj_plus(obrony * 0.35, f"Obrony: {obrony}", obrony)
        if wpuszczone_gole == 0 and minuty >= 60:
            dodaj_plus(0.7, "Czyste konto", 1)
        if celnosc_podan >= 80 and podania >= 15:
            dodaj_plus(0.5, f"Wyprowadzenie piłki: {celnosc_podan}% celnych podań", 1)
        if karny_obroniony > 0:
            dodaj_plus(karny_obroniony * 1.2, f"Obroniony rzut karny ({karny_obroniony})", karny_obroniony)

        if wpuszczone_gole > 0:
            dodaj_minus(wpuszczone_gole * 0.45, f"Wpuszczone gole: {wpuszczone_gole}", wpuszczone_gole)
        if podania >= 15 and celnosc_podan < 65:
            dodaj_minus(0.4, f"Słabe wyprowadzenie: {celnosc_podan}% celnych podań", 1)

    # --- 2. ŚRODKOWY OBROŃCA (ŚO) ---
    elif pozycja == "SO":
        if celnosc_podan >= 88 and podania >= 35:
            dodaj_plus(0.6, f"Budowanie akcji: {podania} podań ({celnosc_podan}%)", 1)
        if odbiory + przechwyty > 0:
            suma_def = odbiory + przechwyty
            dodaj_plus(suma_def * 0.2, f"Odbiory i przechwyty: {suma_def}", suma_def)
        if wygrane_pojedynki >= 4:
            dodaj_plus(0.4, f"Wygrane pojedynki: {wygrane_pojedynki}/{wszystkie_pojedynki}", wygrane_pojedynki)
        if gole > 0:
            dodaj_plus(gole * 1.1, f"Gole: {gole}", gole)

        if podania >= 25 and celnosc_podan < 78:
            dodaj_minus(0.45, f"Niepewne wyprowadzenie: {celnosc_podan}% podań", 1)
        if przegrane_pojedynki >= 4:
            dodaj_minus(0.35, f"Przegrane pojedynki: {przegrane_pojedynki}", przegrane_pojedynki)
        if miniecia_w_obronie > 0:
            dodaj_minus(miniecia_w_obronie * 0.3, f"Minięty w dryblingu: {miniecia_w_obronie}", miniecia_w_obronie)

    # --- 3. BOCZNY OBROŃCA (BO) ---
    elif pozycja == "BO":
        if asysty > 0:
            dodaj_plus(asysty * 0.9, f"Asysty: {asysty}", asysty)
        if kluczowe_podania > 0:
            dodaj_plus(kluczowe_podania * 0.3, f"Kluczowe podania: {kluczowe_podania}", kluczowe_podania)
        if odbiory + przechwyty > 0:
            suma_def = odbiory + przechwyty
            dodaj_plus(suma_def * 0.2, f"Odbiory i przechwyty: {suma_def}", suma_def)
        if dryblingi_udane > 0:
            dodaj_plus(dryblingi_udane * 0.2, f"Udane dryblingi: {dryblingi_udane}", dryblingi_udane)
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)

        if miniecia_w_obronie > 0:
            dodaj_minus(miniecia_w_obronie * 0.35, f"Minięty w dryblingu: {miniecia_w_obronie}", miniecia_w_obronie)
        if dryblingi_nieudane >= 2:
            dodaj_minus(dryblingi_nieudane * 0.15, f"Nieudane dryblingi: {dryblingi_nieudane}", dryblingi_nieudane)

    # --- 4. DEFENSYWNY / ŚRODKOWY POMOCNIK (DP_SP) ---
    elif pozycja == "DP_SP":
        if celnosc_podan >= 86 and podania >= 35:
            dodaj_plus(0.7, f"Kontrola tempa: {podania} podań ({celnosc_podan}%)", 1)
        if dryblingi_udane > 0:
            dodaj_plus(dryblingi_udane * 0.25, f"Wyjścia spod pressingu: {dryblingi_udane}", dryblingi_udane)
        if odbiory + przechwyty > 0:
            suma_def = odbiory + przechwyty
            dodaj_plus(suma_def * 0.2, f"Odbiory i przechwyty: {suma_def}", suma_def)
        if kluczowe_podania > 0:
            dodaj_plus(kluczowe_podania * 0.25, f"Kluczowe podania: {kluczowe_podania}", kluczowe_podania)
        if gole > 0:
            dodaj_plus(gole * 0.9, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.7, f"Asysty: {asysty}", asysty)

        if podania >= 25 and celnosc_podan < 75:
            dodaj_minus(0.5, f"Niska celność w środku pola: {celnosc_podan}%", 1)
        if przegrane_pojedynki >= 5:
            dodaj_minus(0.4, f"Przegrane pojedynki: {przegrane_pojedynki}", przegrane_pojedynki)
        if miniecia_w_obronie >= 2:
            dodaj_minus(miniecia_w_obronie * 0.25, f"Minięty w środku: {miniecia_w_obronie}", miniecia_w_obronie)

    # --- 5. OFENSYWNY POMOCNIK (ŚPO) ---
    elif pozycja == "SPO":
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.85, f"Asysty: {asysty}", asysty)
        if kluczowe_podania > 0:
            dodaj_plus(kluczowe_podania * 0.35, f"Kluczowe podania: {kluczowe_podania}", kluczowe_podania)
        if dryblingi_udane > 0:
            dodaj_plus(dryblingi_udane * 0.25, f"Udane dryblingi: {dryblingi_udane}", dryblingi_udane)

        if dryblingi_nieudane >= 2:
            dodaj_minus(dryblingi_nieudane * 0.2, f"Nieudane dryblingi: {dryblingi_nieudane}", dryblingi_nieudane)
        if przegrane_pojedynki >= 5:
            dodaj_minus(0.3, f"Przegrane pojedynki: {przegrane_pojedynki}", przegrane_pojedynki)

    # --- 6. SKRZYDŁOWY (SKR) ---
    elif pozycja == "SKR":
        if gole > 0:
            dodaj_plus(gole * 1.0, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.8, f"Asysty: {asysty}", asysty)
        if dryblingi_udane > 0:
            dodaj_plus(dryblingi_udane * 0.3, f"Wygrane pojedynki 1v1: {dryblingi_udane}", dryblingi_udane)
        if kluczowe_podania > 0:
            dodaj_plus(kluczowe_podania * 0.25, f"Kluczowe podania: {kluczowe_podania}", kluczowe_podania)
        if strzaly_celne > 0:
            dodaj_plus(strzaly_celne * 0.2, f"Celne strzały: {strzaly_celne}", strzaly_celne)

        if dryblingi_nieudane >= 3:
            dodaj_minus(dryblingi_nieudane * 0.2, f"Nieudane dryblingi: {dryblingi_nieudane}", dryblingi_nieudane)

    # --- 7. NAPASTNIK (N) ---
    elif pozycja == "N":
        if gole > 0:
            dodaj_plus(gole * 1.1, f"Gole: {gole}", gole)
        if asysty > 0:
            dodaj_plus(asysty * 0.7, f"Asysty: {asysty}", asysty)
        if strzaly_celne > 0:
            dodaj_plus(strzaly_celne * 0.25, f"Celne strzały: {strzaly_celne}", strzaly_celne)
        if kluczowe_podania > 0:
            dodaj_plus(kluczowe_podania * 0.25, f"Kluczowe podania: {kluczowe_podania}", kluczowe_podania)
        if wygrane_pojedynki >= 4:
            dodaj_plus(0.3, f"Wygrane pojedynki: {wygrane_pojedynki}", wygrane_pojedynki)

        if przegrane_pojedynki >= 6:
            dodaj_minus(0.35, f"Przegrane pojedynki: {przegrane_pojedynki}", przegrane_pojedynki)

    # --- KARY WSPÓLNE ---
    if faule >= 3:
        dodaj_minus(0.3, f"Faule: {faule}", faule)
    if zolta > 0:
        dodaj_minus(0.35, "Żółta kartka", zolta)
    if czerwona > 0:
        dodaj_minus(1.5, "Czerwona kartka", czerwona)
    if karny_sprokurowany > 0:
        dodaj_minus(karny_sprokurowany * 1.0, "Sprokurowany rzut karny", karny_sprokurowany)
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
# POBIERANIE DANYCH: FPL API (DARMOWE, BEZ KLUCZA)
# =============================================================================

def pobierz_dane_fpl():
    """Pobiera kadrę, statystyki sezonu i terminarz Tottenhamu z FPL API (bez zdjęć)."""
    bootstrap = pobierz_json(FPL_BOOTSTRAP_URL)
    fixtures = pobierz_json(FPL_FIXTURES_URL)

    if not bootstrap:
        return [], []

    teams_by_id = {}
    spurs_id = None
    for druzyna in bootstrap.get("teams", []):
        teams_by_id[druzyna["id"]] = druzyna["name"]
        if druzyna.get("short_name") == "TOT" or "Tottenham" in druzyna.get("name", ""):
            spurs_id = druzyna["id"]

    if spurs_id is None:
        print("[UWAGA] Nie znaleziono Tottenhamu w FPL API.")
        return [], []

    zawodnicy = []
    for p in bootstrap.get("elements", []):
        if p.get("team") != spurs_id:
            continue

        pelne_imie = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        pozycja = mapuj_pozycje_fpl(p.get("element_type"))

        zawodnicy.append({
            "id_fpl": p.get("id"),
            "imie_nazwisko": pelne_imie,
            "nazwisko_skrot": p.get("web_name", pelne_imie),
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
                "samoboj": na_int(p.get("own_goals")),
                "karny_obroniony": na_int(p.get("penalties_saved")),
                "karny_nietrafiony": na_int(p.get("penalties_missed")),
                "bps": na_int(p.get("bps")),
            },
        })

    mecze_fpl = []
    if fixtures:
        for m in fixtures:
            if m.get("team_h") != spurs_id and m.get("team_a") != spurs_id:
                continue

            u_siebie = m.get("team_h") == spurs_id
            rywal_id = m.get("team_a") if u_siebie else m.get("team_h")

            status = "zaplanowany"
            if m.get("finished"):
                status = "zakonczony"
            elif m.get("started"):
                status = "live"

            mecze_fpl.append({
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
            })

    return zawodnicy, mecze_fpl


# =============================================================================
# POBIERANIE DANYCH: API-FOOTBALL (TABELA, SKŁADY, REZERWOWI, U21)
# =============================================================================

def pobierz_tabele_pl_api_football():
    """Pobiera aktualną pełną tabelę Premier League z API-Football."""
    if not API_FOOTBALL_KEY:
        return []

    naglowki = {"x-apisports-key": API_FOOTBALL_KEY}
    sezon = obecny_sezon()
    resp = pobierz_json(
        f"{API_FOOTBALL_BASE}/standings",
        naglowki=naglowki,
        parametry={"league": PREMIER_LEAGUE_ID, "season": sezon},
    )

    if not resp or not resp.get("response"):
        return []

    try:
        tabela_raw = resp["response"][0]["league"]["standings"][0]
    except (IndexError, KeyError, TypeError):
        return []

    tabela = []
    for wiersz in tabela_raw:
        all_stats = wiersz.get("all", {})
        goals = all_stats.get("goals", {})
        tabela.append({
            "poz": na_int(wiersz.get("rank")),
            "druzyna": wiersz.get("team", {}).get("name", "Nieznana"),
            "m": na_int(all_stats.get("played")),
            "w": na_int(all_stats.get("win")),
            "r": na_int(all_stats.get("draw")),
            "p": na_int(all_stats.get("lose")),
            "gz": na_int(goals.get("for")),
            "gs": na_int(goals.get("against")),
            "bilans": na_int(wiersz.get("goalsDiff")),
            "pkt": na_int(wiersz.get("points")),
        })
    return tabela


def pobierz_szczegoly_meczow_api_football(limit_meczow=5):
    """
    Pobiera ostatnie mecze Tottenhamu: pierwszą XI, ławkę rezerwowych (z ocenami
    dla tych, którzy weszli na boisko) oraz szczegółowe statystyki do algorytmu.
    """
    if not API_FOOTBALL_KEY:
        print("[INFO] Brak klucza API_FOOTBALL_KEY — pomijam szczegółowe składy meczowe.")
        return []

    naglowki = {"x-apisports-key": API_FOOTBALL_KEY}
    sezon = obecny_sezon()

    dane_meczow = pobierz_json(
        f"{API_FOOTBALL_BASE}/fixtures",
        naglowki=naglowki,
        parametry={
            "team": SPURS_API_FOOTBALL_ID,
            "league": PREMIER_LEAGUE_ID,
            "season": sezon,
            "last": limit_meczow,
        },
    )

    if not dane_meczow or not dane_meczow.get("response"):
        return []

    historia_meczow = []

    for mecz in dane_meczow["response"]:
        fixture_id = mecz["fixture"]["id"]
        sklady_resp = pobierz_json(
            f"{API_FOOTBALL_BASE}/fixtures/lineups",
            naglowki=naglowki,
            parametry={"fixture": fixture_id, "team": SPURS_API_FOOTBALL_ID},
        )
        staty_resp = pobierz_json(
            f"{API_FOOTBALL_BASE}/fixtures/players",
            naglowki=naglowki,
            parametry={"fixture": fixture_id, "team": SPURS_API_FOOTBALL_ID},
        )

        # Słownik statystyk po ID piłkarza (bez zdjęć)
        staty_po_id = {}
        if staty_resp and staty_resp.get("response"):
            for gracz_blok in staty_resp["response"][0].get("players", []):
                p_info = gracz_blok.get("player", {})
                p_stat = gracz_blok.get("statistics", [{}])[0]
                staty_po_id[p_info.get("id")] = {
                    "minuty": na_int(p_stat.get("games", {}).get("minutes")),
                    "gole": na_int(p_stat.get("goals", {}).get("total")),
                    "asysty": na_int(p_stat.get("goals", {}).get("assists")),
                    "wpuszczone_gole": na_int(p_stat.get("goals", {}).get("conceded")),
                    "obrony": na_int(p_stat.get("goals", {}).get("saves")),
                    "strzaly_celne": na_int(p_stat.get("shots", {}).get("on")),
                    "podania": na_int(p_stat.get("passes", {}).get("total")),
                    "celnosc_podan": na_int(p_stat.get("passes", {}).get("accuracy")),
                    "kluczowe_podania": na_int(p_stat.get("passes", {}).get("key")),
                    "odbiory": na_int(p_stat.get("tackles", {}).get("total")),
                    "przechwyty": na_int(p_stat.get("tackles", {}).get("interceptions")),
                    "wszystkie_pojedynki": na_int(p_stat.get("duels", {}).get("total")),
                    "wygrane_pojedynki": na_int(p_stat.get("duels", {}).get("won")),
                    "dryblingi_proby": na_int(p_stat.get("dribbles", {}).get("attempts")),
                    "dryblingi_udane": na_int(p_stat.get("dribbles", {}).get("success")),
                    "miniecia_w_obronie": na_int(p_stat.get("dribbles", {}).get("past")),
                    "faule": na_int(p_stat.get("fouls", {}).get("committed")),
                    "zolta_kartka": na_int(p_stat.get("cards", {}).get("yellow")),
                    "czerwona_kartka": na_int(p_stat.get("cards", {}).get("red")),
                    "karny_obroniony": na_int(p_stat.get("penalty", {}).get("saved")),
                    "karny_nietrafiony": na_int(p_stat.get("penalty", {}).get("missed")),
                    "karny_sprokurowany": na_int(p_stat.get("penalty", {}).get("commited")),
                }

        formacja = None
        trener = "Roberto De Zerbi"
        pierwsza_xi = []
        rezerwowi = []

        if sklady_resp and sklady_resp.get("response"):
            linia = sklady_resp["response"][0]
            formacja = linia.get("formation")
            if linia.get("coach", {}).get("name"):
                trener = linia["coach"]["name"]

            # Pierwsza XI
            for element in linia.get("startXI", []):
                gracz = element.get("player", {})
                p_id = gracz.get("id")
                nazwa = gracz.get("name", "")
                pozycja = mapuj_pozycje_z_boiska(gracz.get("pos"), gracz.get("grid"))
                staty_gracza = staty_po_id.get(p_id, {})
                ocena_algorytmu = oblicz_ocene_de_zerbi(pozycja, staty_gracza)

                pierwsza_xi.append({
                    "id": p_id,
                    "nazwa": nazwa,
                    "numer": gracz.get("number"),
                    "pozycja": pozycja,
                    "siatka_boiska": gracz.get("grid"),
                    "statystyki": staty_gracza,
                    "algorytm": ocena_algorytmu,
                })

            # Rezerwowi (z oceną dla tych, którzy weszli na boisko)
            for element in linia.get("substitutes", []):
                gracz = element.get("player", {})
                p_id = gracz.get("id")
                nazwa = gracz.get("name", "")
                pozycja = mapuj_pozycje_z_boiska(gracz.get("pos"), None)
                staty_gracza = staty_po_id.get(p_id)
                minuty = na_int(staty_gracza.get("minuty")) if staty_gracza else 0
                zagral = minuty > 0

                rezerwowi.append({
                    "id": p_id,
                    "nazwa": nazwa,
                    "numer": gracz.get("number"),
                    "pozycja": pozycja,
                    "zagral": zagral,
                    "minuta_wejscia": max(1, 90 - minuty) if zagral else None,
                    "statystyki": staty_gracza if zagral else None,
                    "algorytm": oblicz_ocene_de_zerbi(pozycja, staty_gracza) if zagral else None,
                })

        historia_meczow.append({
            "id_meczu": fixture_id,
            "data": mecz["fixture"]["date"],
            "gospodarz": mecz["teams"]["home"]["name"],
            "gosc": mecz["teams"]["away"]["name"],
            "gole_gospodarz": mecz["goals"]["home"],
            "gole_gosc": mecz["goals"]["away"],
            "formacja": formacja,
            "trener": trener,
            "sklad_xi": pierwsza_xi,
            "rezerwowi": rezerwowi,
        })

    return historia_meczow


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
# AKADEMIA U21 (BEZ OCEN — TYLKO STATYSTYKI MECZOWE)
# =============================================================================

def pobierz_u21_api_football():
    """Pobiera ostatnie mecze Tottenham U21 (Premier League 2) bez algorytmu ocen."""
    if not API_FOOTBALL_KEY:
        return []

    naglowki = {"x-apisports-key": API_FOOTBALL_KEY}
    sezon = obecny_sezon()

    szukaj = pobierz_json(
        f"{API_FOOTBALL_BASE}/teams",
        naglowki=naglowki,
        parametry={"search": "Tottenham U21"},
    )
    if not szukaj or not szukaj.get("response"):
        return []

    u21_id = szukaj["response"][0]["team"]["id"]

    mecze_resp = pobierz_json(
        f"{API_FOOTBALL_BASE}/fixtures",
        naglowki=naglowki,
        parametry={"team": u21_id, "season": sezon, "last": 5},
    )
    if not mecze_resp or not mecze_resp.get("response"):
        return []

    wynik_u21 = []
    for mecz in mecze_resp["response"]:
        fixture_id = mecz["fixture"]["id"]
        staty_resp = pobierz_json(
            f"{API_FOOTBALL_BASE}/fixtures/players",
            naglowki=naglowki,
            parametry={"fixture": fixture_id, "team": u21_id},
        )

        zawodnicy_meczu = []
        if staty_resp and staty_resp.get("response"):
            for blok in staty_resp["response"][0].get("players", []):
                p_info = blok.get("player", {})
                p_stat = blok.get("statistics", [{}])[0]
                zawodnicy_meczu.append({
                    "nazwa": p_info.get("name"),
                    "pozycja": p_stat.get("games", {}).get("position") or "Brak danych",
                    "minuty": na_int(p_stat.get("games", {}).get("minutes")),
                    "gole": na_int(p_stat.get("goals", {}).get("total")),
                    "asysty": na_int(p_stat.get("goals", {}).get("assists")),
                    "zolta_kartka": na_int(p_stat.get("cards", {}).get("yellow")),
                    "czerwona_kartka": na_int(p_stat.get("cards", {}).get("red")),
                })

        wynik_u21.append({
            "id_meczu": fixture_id,
            "data": mecz["fixture"]["date"],
            "rozgrywki": mecz["league"]["name"],
            "gospodarz": mecz["teams"]["home"]["name"],
            "gosc": mecz["teams"]["away"]["name"],
            "gole_gospodarz": mecz["goals"]["home"],
            "gole_gosc": mecz["goals"]["away"],
            "zawodnicy": zawodnicy_meczu,
        })

    return wynik_u21


# =============================================================================
# GŁÓWNY URUCHAMIACZ
# =============================================================================

def main():
    print("Start aktualizacji danych HOTSTATS...")

    zawodnicy_fpl, mecze_fpl = pobierz_dane_fpl()
    tabela_pl = pobierz_tabele_pl_api_football()
    historia_szczegolowa = pobierz_szczegoly_meczow_api_football(limit_meczow=5)
    ranking = zbuduj_ranking(historia_szczegolowa)
    mecze_u21 = pobierz_u21_api_football()

    wynik = {
        "ostatnia_aktualizacja_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "autor": "Tymoteusz Pachura",
        "trener": "Roberto De Zerbi",
        "zrodla": {
            "fpl_api": bool(zawodnicy_fpl),
            "api_football": bool(API_FOOTBALL_KEY),
        },
        "pierwsza_druzyna": {
            "tabela_pl": tabela_pl,
            "kadra_fpl": zawodnicy_fpl,
            "terminarz_i_wyniki": mecze_fpl,
            "historia_meczow_szczegolowa": historia_szczegolowa,
            "ranking_pozytywy_vs_bledy": ranking,
        },
        "akademia_u21": {
            "mecze": mecze_u21,
        },
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as plik:
        json.dump(wynik, plik, ensure_ascii=False, indent=2)

    print(
        f"Gotowe! Zapisano {OUTPUT_FILE} "
        f"(FPL: {len(zawodnicy_fpl)}, tabela: {len(tabela_pl)}, mecze: {len(historia_szczegolowa)})."
    )


if __name__ == "__main__":
    main()