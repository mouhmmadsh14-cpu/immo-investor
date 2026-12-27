import base64
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from types import SimpleNamespace

import pytest

import monitor as m

ALLE = list(m.PRUEFUNGEN)
CFG = {"bestaetigungen": 2, "ntfy_url": "", "aktiv_von": "08:00", "aktiv_bis": "23:00",
       "intervall_sekunden": 300, "morgenkontrolle_um": "09:30", "adresse": "127.0.0.1", "port": 0}


def b(status, schwere=0):
    return {"status": status, "schwere": schwere, "hinweis": "", "bereiche": []}


@pytest.fixture
def waechter(tmp_path):
    w = m.Waechter(0, {"name": "K1", "url": "x", "pruefungen": ["boden"], "besonderheiten": "", "ausblenden": []}, CFG, m.Speicher(tmp_path), None)
    w.meldungen = []
    w.melde = lambda titel, text: w.meldungen.append(titel)
    return w


def test_wert():
    assert m.sauberkeitswert({p: b("ok") for p in ALLE}) == 100
    assert m.sauberkeitswert({p: b("verstoss", 3) for p in ALLE}) == 0
    assert m.sauberkeitswert({p: b("nicht_beurteilbar") for p in ALLE}) is None
    assert m.sauberkeitswert({"boden": b("verstoss", 3), "arbeitsflaeche": b("ok"), "maske": b("nicht_beurteilbar")}) == 50


def test_bereinige_fehlend_doppelt_und_ungueltige_box():
    a = m.Analyse.model_validate({"befunde": [
        {"pruefung": "boden", "status": "ok", "schwere": 0, "hinweis": "", "bereiche": []},
        {"pruefung": "boden", "status": "verstoss", "schwere": 0, "hinweis": "wischen",
         "bereiche": [{"x1": 5, "y1": 5, "x2": 1, "y2": 9}, {"x1": 1, "y1": 1, "x2": 9, "y2": 9}]}]})
    r = m.bereinige(a, ["boden", "maske"])
    assert r["boden"]["status"] == "verstoss" and r["boden"]["schwere"] == 1 and len(r["boden"]["bereiche"]) == 1
    assert r["maske"]["status"] == "nicht_beurteilbar"


def test_warnung_erst_nach_bestaetigung_und_nur_einmal(waechter):
    def schritt(s): waechter.verarbeite(b"\xff\xd8", {"boden": b(s, 2 if s == "verstoss" else 0)})
    schritt("verstoss"); schritt("ok"); schritt("verstoss")
    assert waechter.meldungen == []
    schritt("nicht_beurteilbar"); schritt("verstoss"); schritt("verstoss")
    assert waechter.meldungen == ["Boden schmutzig"]
    schritt("ok")
    neu = m.Waechter(0, {"name": "K1", "url": "x", "pruefungen": ["boden"], "besonderheiten": "", "ausblenden": []}, CFG, waechter.speicher, None)
    assert "boden" in neu.offen  # Neustart meldet nicht doppelt
    schritt("ok")
    assert waechter.meldungen[-1] == "Erledigt: Boden sauber" and not waechter.offen


def test_stoerung_wird_einmal_gemeldet(waechter, monkeypatch):
    def kaputt(*_): raise m.KameraFehler("weg")
    monkeypatch.setattr(m, "hole_bild", kaputt)
    for _ in range(5): waechter.durchlauf()
    assert waechter.meldungen == ["Überwachung gestört"]


def test_zeiten():
    um = lambda h: datetime(2026, 1, 1, h)
    assert m.ist_aktiv(CFG, um(12)) and not m.ist_aktiv(CFG, um(23))
    nacht = {"aktiv_von": "18:00", "aktiv_bis": "02:00"}
    assert m.ist_aktiv(nacht, um(1)) and not m.ist_aktiv(nacht, um(12))


def test_bild_und_zugangsdaten(tmp_path):
    datei = tmp_path / "k.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1920x1080", "-frames:v", "1", datei], check=True)
    assert m.hole_bild(str(datei)).startswith(b"\xff\xd8")
    with pytest.raises(m.KameraFehler) as e:
        m.hole_bild("rtsp://chef:geheim@127.0.0.1:1/x")
    assert "geheim" not in str(e.value)
    assert "ge@heim" not in m.ohne_zugangsdaten("rtsp://chef:ge@heim@10.0.0.1/x")


def test_analyse_lehnt_unfertige_antwort_ab():
    antwort = SimpleNamespace(stop_reason="refusal", parsed_output=None)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=lambda **_: antwort)))
    with pytest.raises(m.AnalyseFehler):
        m.analysiere(client, b"x", ALLE)


def test_loeschfristen(tmp_path):
    s = m.Speicher(tmp_path)
    s.schreibe_bild("ereignis1.jpg", b"a"); s.schreibe_bild("ereignis2.jpg", b"b")
    alt = time.time() - 73 * 3600
    os.utime(s.bilder / "ereignis1.jpg", (alt, alt))
    s.raeume_auf(72, 90)
    assert [d.name for d in s.bilder.iterdir()] == ["ereignis2.jpg"]


def test_server(waechter):
    for _ in range(2): waechter.verarbeite(b"\xff\xd8", {"boden": b("verstoss", 3)})
    server = m.baue_server(CFG, waechter.speicher, [waechter], "geheimgeheim")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    basis = f"http://127.0.0.1:{server.server_port}"

    def ruf(pfad, methode="GET", pw="geheimgeheim", **kopf):
        kopf["Authorization"] = "Basic " + base64.b64encode(f"kueche:{pw}".encode()).decode()
        try:
            with urllib.request.urlopen(urllib.request.Request(basis + pfad, method=methode, headers=kopf)) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    assert ruf("/api/status", pw="falsch")[0] == 401
    assert ruf("/bild/../kueche.db")[0] == 404
    assert ruf("/bild/ereignis1.jpg")[0] == 200
    assert ruf("/api/ereignis/1/falsch", "POST")[0] == 404
    assert ruf("/api/ereignis/1/falsch", "POST", **{"X-Kueche": "1"})[0] == 204
    daten = json.loads(ruf("/api/status")[1])
    assert daten["kameras"][0]["wert"] == 0 and daten["ereignisse"][0]["bewertung"] == "falsch"
    server.shutdown()


def test_ausgeblendeter_bereich_ist_schwarz(tmp_path):
    datei = tmp_path / "weiss.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:size=400x200", "-frames:v", "1", datei], check=True)
    jpeg = m.hole_bild(str(datei), [[0.5, 0, 0.5, 1]])
    roh = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         input=jpeg, capture_output=True, check=True).stdout
    zeile = roh[100 * 400:101 * 400]
    assert zeile[100] > 240 and zeile[300] < 25


def test_beispielconfig_ist_gueltig():
    assert len(m.lade_config(m.ORDNER / "config.example.json")["kameras"]) == 4


def test_morgenkontrolle(waechter):
    texte = []
    waechter.melde = lambda titel, text: texte.append((titel, text))
    dreckig = dict(b("verstoss", 3), hinweis="Wischen.")
    for _ in range(2): waechter.verarbeite(b"\xff\xd8", {"boden": dreckig})
    texte.clear()
    waechter.verarbeite(b"\xff\xd8", {"boden": b("ok")}, kontrolle=True)
    assert texte == [("Morgenkontrolle 100 %", "Alles sauber.")] and not waechter.offen
    waechter.verarbeite(b"\xff\xd8", {"boden": dreckig}, kontrolle=True)
    assert texte[1] == ("Morgenkontrolle 0 %", "- Boden schmutzig: Wischen.") and "boden" in waechter.offen


def test_kontrolle_faellig():
    cfg, um = {"morgenkontrolle_um": "09:30"}, lambda h, mi: datetime(2026, 1, 1, h, mi)
    assert [m.kontrolle_faellig(cfg, um(*t)) for t in [(9, 29), (9, 30), (9, 59), (10, 0)]] == [False, True, True, False]
    assert not m.kontrolle_faellig({"morgenkontrolle_um": ""}, um(9, 30))
