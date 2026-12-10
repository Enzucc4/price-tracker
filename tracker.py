import json
import os
import random
import re
import time
import requests
from playwright.sync_api import sync_playwright

# Legge i dati dalle variabili segrete di GitHub (o usa i tuoi valori in locale)
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

FILE_PRODOTTI = "prodotti.json"
FILE_STORICO = "ultimi_prezzi.json"


def invia_telegram(messaggio):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": messaggio,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    risposta = requests.post(url, data=payload, timeout=10)
    risposta.raise_for_status()


def pulisci_prezzo(testo_prezzo):
    """Estrae solo il primo prezzo valido (es. '231,13 € 0,23 €/GB' -> 231.13)."""
    match = re.search(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+(?:[.,]\d{1,2})?", testo_prezzo)
    if not match:
        raise ValueError(f"Nessun prezzo trovato in: {testo_prezzo}")
    testo = match.group(0)
    if "," in testo and "." in testo:
        testo = testo.replace(".", "").replace(",", ".")
    elif "," in testo:
        testo = testo.replace(",", ".")
    return float(testo)


def carica_json(percorso, default):
    if os.path.exists(percorso):
        with open(percorso, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def salva_json(percorso, dati):
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)

def chiudi_cookie(page):
    """Prova a cliccare eventuali pulsanti di accettazione cookie."""
    testi_bottoni = ["Accetta tutto", "Accetta e continua", "Accetta", "Accetto"]
    for frame in page.frames:
        for testo in testi_bottoni:
            try:
                bottone = frame.get_by_role("button", name=re.compile(testo, re.IGNORECASE)).first
                if bottone.is_visible(timeout=500):
                    bottone.click()
                    time.sleep(1)
                    return
            except Exception:
                continue

def controlla_prezzi():
    prodotti = carica_json(FILE_PRODOTTI, [])
    ultimi_prezzi = carica_json(FILE_STORICO, {})

    if not prodotti:
        print("Nessun prodotto trovato in prodotti.json")
        return

    with sync_playwright() as p:
        # headless=True apre il browser in background senza finestre
        browser = p.chromium.launch(
            headless=True,
            channel="chrome",
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
            locale="it-IT"
        )
        page = context.new_page()

        for prodotto in prodotti:
            nome = prodotto["nome"]
            cat = prodotto.get("categoria", "PRODOTTO")
            url = prodotto["url"]
            selettore = prodotto["selettore_css"]
            target = prodotto["prezzo_target"]

            try:
                print(f"[{cat}] Controllo {nome}...")
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                time.sleep(2)
                chiudi_cookie(page)

                # Legge il prezzo appena è presente nel codice della pagina
                elemento = page.locator(selettore).first
                elemento.wait_for(state="attached", timeout=10000)

                prezzo_attuale = pulisci_prezzo(elemento.text_content())
                # Aspetta che il prezzo compaia sulla pagina (max 10 secondi)
                elemento = page.locator(selettore).first
                elemento.wait_for(state="visible", timeout=10000)

                prezzo_attuale = pulisci_prezzo(elemento.inner_text())
                vecchio_prezzo = ultimi_prezzi.get(nome)

                print(f" -> Trovato: {prezzo_attuale:.2f} € (Target: {target:.2f} €)")

                # Avvisa se è sotto target E (è la prima volta oppure è sceso ancora)
                if prezzo_attuale <= target and (vecchio_prezzo is None or prezzo_attuale < vecchio_prezzo):
                    extra = f"\n⬇️ Calo precedente: da {vecchio_prezzo:.2f} €" if vecchio_prezzo else ""
                    msg = (
                        f"🔥 <b>OFFERTA {cat}!</b>\n\n"
                        f"📦 <b>{nome}</b>\n"
                        f"💰 Prezzo più basso: <b>{prezzo_attuale:.2f} €</b>\n"
                        f"🎯 Tuo target: {target:.2f} €{extra}\n\n"
                        f"🔗 <a href='{url}'>Vedi offerta</a>"
                    )
                    invia_telegram(msg)
                    print(" -> Notifica Telegram inviata!")

                # Aggiorna lo storico con l'ultimo prezzo rilevato
                ultimi_prezzi[nome] = prezzo_attuale

            except Exception as e:
                print(f"[ERRORE] {nome}: {e}")

            # Pausa casuale tra 3 e 7 secondi per evitare blocchi anti-bot
            time.sleep(random.uniform(3, 7))

        browser.close()

    salva_json(FILE_STORICO, ultimi_prezzi)


if __name__ == "__main__":
    controlla_prezzi()
