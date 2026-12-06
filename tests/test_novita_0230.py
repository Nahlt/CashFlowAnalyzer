"""Novita' della 0.23.0: indicatori in due righe con il riquadro Rendimento; composizione del portafoglio in due
barre impilate (peso sul valore di mercato e sul valore di acquisto); colore del titolo uguale in tabella, barre e
andamento; colonne Colore e Peso; selezione nei due sensi tra tabella e barre; colore e titolo fissi a sinistra e
barre di scorrimento sempre visibili. Tutti i dati sono sintetici."""
from datetime import date

import pytest

from spese import importa, mercato
from spese import portafoglio as pf
from spese.db import scrivi_impostazione
from test_novita_0200 import _mov, _prezzi

ROSSO = "#e34948"
GRIGIO = "#8a8984"
CATEGORIALI = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]


def _isin(i):
    return "IE00PESO000%d" % i


def _pos(isin, titolo, costo, valore=None, aperta=True):
    return {"isin": isin, "titolo": titolo, "costo": costo, "valore": valore, "aperta": aperta}


# --- calcolo -------------------------------------------------------------------------------------------------
def test_pesi_per_valore_e_per_costo():
    """Esempio della proposta: 19.100 € su 50.000 € di valore -> 38,2%. Un titolo senza prezzo conta al costo
    (come l'indicatore "Valore di mercato"); le chiuse non hanno peso; le percentuali sommano a 100."""
    pos = [_pos("A", "ETF A", 1500000, 1910000), _pos("B", "ETF B", 2000000, 2290000),
           _pos("C", "ETF C", 800000, None), _pos("Z", "ETF Z", 0, None, aperta=False)]
    p = pf.pesi(pos)
    assert p["A"] == pytest.approx(0.382) and p["C"] == pytest.approx(800000 / 5000000)
    assert "Z" not in p and sum(p.values()) == pytest.approx(1)
    c = pf.pesi(pos, pf.PESO_COSTO)
    assert c["A"] == pytest.approx(1500000 / 4300000) and sum(c.values()) == pytest.approx(1)
    assert pf.pesi([_pos("Z", "ETF Z", 0, None, aperta=False)]) == {}


def test_ordine_per_peso_e_gruppo_altri():
    """Aperte dalla piu' pesante (a parita' per titolo), chiuse in fondo; oltre 7 titoli il resto va in "Altri N
    titoli"; con un solo titolo in piu' il pezzo prende il suo nome."""
    pos = [_pos("Z", "ETF Z", 0, None, aperta=False)] + [_pos(_isin(i), "ETF %d" % i, 100, 100 * i) for i in range(1, 10)]
    ordinate = pf.ordina_per_peso(pos)
    assert [p["isin"] for p in ordinate] == [_isin(i) for i in range(9, 0, -1)] + ["Z"]
    pezzi = pf.composizione(ordinate)
    assert [x["nome"] for x in pezzi] == ["ETF %d" % i for i in range(9, 2, -1)] + ["Altri 2 titoli"]
    assert pezzi[-1]["altri"] and pezzi[-1]["isin"] == [_isin(2), _isin(1)] and pezzi[-1]["importo"] == 300
    assert sum(x["peso"] for x in pezzi) == pytest.approx(1)
    pezzi = pf.composizione(pf.ordina_per_peso(pos[:9]))                      # 8 aperte: l'ultima con il suo nome
    assert pezzi[-1]["nome"] == "ETF 1" and pezzi[-1]["altri"] and len(pezzi) == 8
    pari = pf.ordina_per_peso([_pos("B", "ETF B", 100, 500), _pos("A", "ETF A", 100, 500)])
    assert [p["titolo"] for p in pari] == ["ETF A", "ETF B"]


# --- pagina (AppTest) ----------------------------------------------------------------------------------------
@pytest.fixture()
def nove(conn):
    """Nove ETF da 10 quote comprate a 500 € (5.000 € ciascuno, nessuna commissione) e uno chiuso. Valore di oggi:
    ETF 1 9.000 €, ETF 2 8.000 €, ... ETF 8 2.000 €; ETF 9 senza prezzo conta al costo (5.000 €). Ordine per valore:
    1, 2, 3, 4, 5, 9 (pari con il 5, viene dopo per nome), 6 | Altri: 7, 8. Totale 49.000 €."""
    tr = importa.crea_conto(conn, "TR", "trade_republic", "conto", "personale", "TR")
    oggi = date.today().isoformat()
    scrivi_impostazione(conn, mercato.CHIAVE_ATTIVO, True)
    scrivi_impostazione(conn, mercato.CHIAVE_ULTIMO, oggi)               # niente rete nella prova
    scrivi_impostazione(conn, mercato.CHIAVE_TENTATIVO, oggi)
    for i in range(1, 10):
        _mov(conn, tr, "a%d" % i, "2025-01-%02d" % (10 + i), "acquisto_titoli", _isin(i), "10", -500000, "ETF %d" % i)
        conn.execute("INSERT INTO titoli_mercato(isin, simbolo, scelto, valuta) VALUES (?,?,1,'EUR')",
                     (_isin(i), "P%d.DE" % i))
        if i < 9:
            _prezzi(conn, _isin(i), [("2025-01-02", 500), (oggi, (10 - i) * 100)])
    _mov(conn, tr, "z1", "2025-01-05", "acquisto_titoli", "IE00PESOZZZZ", "1", -10000, "ETF Z")
    _mov(conn, tr, "z2", "2025-02-05", "vendita_titoli", "IE00PESOZZZZ", "-1", 12000, "ETF Z")
    return conn


ORDINE = ["ETF 1", "ETF 2", "ETF 3", "ETF 4", "ETF 5", "ETF 9", "ETF 6", "ETF 7", "ETF 8", "ETF Z"]


def _pagina():
    """Pagina del portafoglio con i grafici intercettati: le opzioni si leggono dallo stato della sessione e un clic
    sulla barra si simula con prova_clic (una volta sola)."""
    import streamlit as st
    from spese import analisi, db, percorsi
    from spese.tassonomia_utente import carica
    from spese.ui import grafici, pagine_analisi
    if "conn" not in st.session_state:
        st.session_state["conn"] = db.apri(percorsi.file_database(), "passphrase di prova")
        carica(st.session_state["conn"])
    st.session_state["filtri_attivi"] = analisi.Filtri("tutti", None, None)
    originale = grafici.mostra

    def mostra(opzioni, chiave, altezza=340, clic=None):
        st.session_state["prova_grafico_" + chiave] = opzioni
        if chiave == "pf_composizione" and st.session_state.get("prova_clic") is not None:
            return st.session_state.pop("prova_clic")
        return originale(opzioni, chiave, altezza, clic)
    pagine_analisi.grafici.mostra = mostra
    try:
        pagine_analisi.portafoglio()
    finally:
        pagine_analisi.grafici.mostra = originale


@pytest.fixture()
def apri(nove):
    from streamlit.testing.v1 import AppTest

    def apri(**stato):
        at = AppTest.from_function(_pagina, default_timeout=60)
        for k, v in stato.items():
            at.session_state[k] = v
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        return at
    return apri


def _barra(at):
    """Pezzi della composizione: (nome, [peso in ogni barra], colore)."""
    o = at.session_state["prova_grafico_pf_composizione"]
    return [(x["data"][0]["nome"], [d["value"] for d in x["data"]], x["itemStyle"]["color"]) for x in o["series"]]


def _accesi(at):
    """Per ogni pezzo: True se ha il suo colore pieno, False se sbiadito."""
    return [colore in CATEGORIALI + [GRIGIO] for _, _, colore in _barra(at)]


def _chiave(at):
    """Chiave della tabella delle posizioni (cambia con le righe, vedi comune.chiave_tabella)."""
    from spese.ui.comune import chiave_tabella
    return chiave_tabella("pf_posizioni", list(at.dataframe[0].value["ISIN"]))


def _scegli(at, righe):
    at.session_state[_chiave(at)] = {"selection": {"rows": righe, "columns": [], "cells": []}}
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _colore_pallino(url):
    import base64
    import re
    svg = base64.b64decode(url.split(",", 1)[1]).decode()
    m = re.search(r'fill="(#[0-9a-f]{6})"', svg)
    return m.group(1) if m else None


def test_indicatori_su_una_griglia_a_tre_colonne(apri):
    """Prima riga: Posizioni, Capitale investito, Valore di mercato. Seconda: tre riquadri con un titolo e due valori,
    Rendimento (posizioni aperte, complessivo), Proventi (realizzato, dividendi), Costi (imposte, commissioni)."""
    at = apri()
    assert [m.label for m in at.metric] == ["Posizioni", "Capitale investito", "Valore di mercato", "Posizioni aperte",
                                            "Complessivo", "Realizzato", "Dividendi", "Imposte", "Commissioni"]
    assert [m.value for m in at.markdown if m.value in ("**Rendimento**", "**Proventi**", "**Costi**")] == \
        ["**Rendimento**", "**Proventi**", "**Costi**"]


def test_imposte_e_commissioni_separate(conn):
    """Commissioni di acquisti e vendite e imposte (vendite e ritenute sui dividendi) in due valori distinti."""
    from streamlit.testing.v1 import AppTest
    tr = importa.crea_conto(conn, "TR", "trade_republic", "conto", "personale", "TR")
    conn.execute("INSERT INTO movimenti(id, conto_id, data, importo_cent, tipo, isin, nome_titolo, quantita, fee_cent, "
                 "tax_cent) VALUES ('c1', ?, '2025-01-10', -100000, 'acquisto_titoli', ?, 'ETF 1', '10', -100, 0), "
                 "('c2', ?, '2025-05-10', 60000, 'vendita_titoli', ?, 'ETF 1', '-5', -100, -2600), "
                 "('c3', ?, '2025-06-10', 2000, 'dividendo', ?, 'ETF 1', '5', 0, -520)",
                 (tr, _isin(1), tr, _isin(1), tr, _isin(1)))
    at = AppTest.from_function(_pagina, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    m = {x.label: x.value for x in at.metric}
    assert m["Imposte"].startswith("31,20") and m["Commissioni"].startswith("2,00")


def test_due_barre_valore_di_mercato_e_di_acquisto(apri):
    """Stessi pezzi e colori nelle due barre: sul valore (totale 49.000 €) e sul costo (tutti a 5.000 €, 1/9)."""
    at = apri()
    o = at.session_state["prova_grafico_pf_composizione"]
    assert o["yAxis"]["data"] == ["Valore di mercato", "Valore di acquisto"]
    barra = _barra(at)
    assert [b[0] for b in barra] == ORDINE[:7] + ["Altri 2 titoli"]
    assert [b[1][0] for b in barra] == [round(v / 49 * 100, 2) for v in (9, 8, 7, 6, 5, 5, 4)] + [round(5 / 49 * 100, 2)]
    assert [b[1][1] for b in barra] == [round(100 / 9, 2)] * 7 + [round(200 / 9, 2)]
    assert [b[2] for b in barra] == CATEGORIALI[:7] + [GRIGIO] and ROSSO not in [b[2] for b in barra]
    assert all(_accesi(at))                                                  # nessuna selezione: tutto pieno
    assert o["series"][0]["data"][0]["dettaglio"] == [["Valore di mercato", 18.4, 9000], ["Valore di acquisto", 11.1, 5000]]
    assert len({x["id"] for x in o["series"]}) == 8                          # id fissi: aggiornati, non ridisegnati
    assert not at.get("segmented_control") or not [x for x in at.get("segmented_control") if x.proto.label == "Peso"]


def test_tabella_colore_e_peso(apri):
    at = apri()
    tab = at.dataframe[0].value
    assert list(tab.columns[:4]) == ["Colore", "Titolo", "Peso", "ISIN"]
    assert list(tab["Titolo"]) == ORDINE
    assert round(tab["Peso"].iloc[0], 2) == round(9 / 49 * 100, 2) and tab["Peso"].isna().tolist()[-1]
    assert tab["Peso"].sum() == pytest.approx(100)
    # pallino del colore del pezzo, grigio per "Altri", immagine vuota per la chiusa
    assert [_colore_pallino(u) for u in tab["Colore"]] == CATEGORIALI[:7] + [GRIGIO, GRIGIO, None]
    # colore e titolo fissi a sinistra (il pallino e' un'immagine: Streamlit non la attenua); barre di scorrimento
    import json
    conf = json.loads(at.dataframe[0].proto.columns)
    assert conf["Colore"].get("pinned") and conf["Colore"]["type_config"]["type"] == "image"
    assert conf["Titolo"].get("pinned") and not conf["Peso"].get("pinned")
    assert any("st-key-scheda_pf_posizioni .dvn-scroller" in h.proto.body for h in at.get("html"))


def test_dalla_tabella_alla_barra(apri):
    """Righe scelte in tabella: il loro pezzo resta pieno, gli altri sbiadiscono; un titolo di "Altri" accende
    "Altri"; una posizione chiusa non accende nulla."""
    at = apri()
    _scegli(at, [1])
    assert _accesi(at) == [False, True] + [False] * 6
    _scegli(at, [0, 8])
    assert _accesi(at) == [True] + [False] * 6 + [True]
    _scegli(at, [9])
    assert all(_accesi(at))


def test_dalla_barra_alla_tabella(apri):
    """Un clic su un pezzo seleziona il titolo in tabella (e l'andamento); un secondo clic toglie la selezione; un
    clic su "Altri" seleziona tutti i suoi titoli."""
    at = apri()
    at.session_state["prova_clic"] = 2
    at.run()
    assert not at.exception
    assert list(at.session_state[_chiave(at)]["selection"]["rows"]) == [2]
    assert _accesi(at) == [False, False, True] + [False] * 5
    assert any("Andamento nel tempo** · ETF 3" in m.value for m in at.markdown)
    at.session_state["prova_clic"] = 2
    at.run()
    assert list(at.session_state[_chiave(at)]["selection"]["rows"]) == []
    assert all(_accesi(at))
    at.session_state["prova_clic"] = 7
    at.run()
    assert list(at.session_state[_chiave(at)]["selection"]["rows"]) == [7, 8]
    assert _accesi(at) == [False] * 7 + [True]


def test_andamento_con_il_colore_del_titolo(apri):
    """Nell'andamento un titolo ha il colore della tabella; a uno di "Altri" o a una chiusa tocca un colore libero."""
    at = apri(pf_misura="Capitale investito")                               # la chiusa non ha prezzi
    _scegli(at, [2, 7, 9])
    serie = at.session_state["prova_grafico_pf_andamento"]["series"]
    colori = {s["name"]: s["lineStyle"]["color"] for s in serie}
    assert colori["ETF 3"] == CATEGORIALI[2]
    liberi = [c for c in CATEGORIALI if c != CATEGORIALI[2]]
    assert [colori["ETF 7"], colori["ETF Z"]] == liberi[:2]


def test_senza_prezzi_una_barra_sul_valore_di_acquisto(apri, nove):
    scrivi_impostazione(nove, mercato.CHIAVE_ATTIVO, False)
    at = apri()
    assert at.session_state["prova_grafico_pf_composizione"]["yAxis"]["data"] == ["Valore di acquisto"]
    assert [b[1] for b in _barra(at)] == [[round(100 / 9, 2)]] * 7 + [[round(200 / 9, 2)]]
    assert [m.label for m in at.metric] == ["Posizioni", "Capitale investito", "Realizzato", "Dividendi", "Imposte",
                                            "Commissioni"]
    assert not any(m.value == "**Rendimento**" for m in at.markdown)
    assert any("sul valore di acquisto" in m.value for m in at.markdown)
    tab = at.dataframe[0].value
    assert tab["Peso"].iloc[0] == pytest.approx(100 / 9)


def test_una_sola_posizione_aperta_niente_barra(conn):
    from streamlit.testing.v1 import AppTest
    tr = importa.crea_conto(conn, "TR", "trade_republic", "conto", "personale", "TR")
    _mov(conn, tr, "a1", "2025-01-10", "acquisto_titoli", _isin(1), "10", -500000, "ETF 1")
    at = AppTest.from_function(_pagina, default_timeout=60)
    at.run()
    assert not at.exception
    assert "prova_grafico_pf_composizione" not in at.session_state
    assert list(at.dataframe[0].value["Peso"]) == [100]
