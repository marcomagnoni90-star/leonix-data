# Macro Copilot

Copilota per l'asset allocation macro. Scarica prezzi e serie di liquidità, costruisce segnali, classifica il regime di mercato e propone un'allocazione target. Include backtest, diagnostica di portafoglio, script di collegamento a Interactive Brokers e una web app Streamlit.

Il motore di regime non è stato riscritto in questo repository: la pipeline di calcolo è stata solo raccolta in un unico punto, così app e backtest eseguono gli stessi passi.

## Struttura

| Percorso | Ruolo |
|---|---|
| `app.py`, `main.py` | Entrata da riga di comando. Stampa regime, commento e allocazione. |
| `copilot_engine/pipeline.py` | Caricamento dati e stato di mercato condivisi (segnali, regime, score, allocazione). |
| `copilot_engine/macro_copilot.py` | Testo del commento per il cliente. |
| `config/settings.py` | Universo, date, mappe IBKR, lettura delle variabili d'ambiente. |
| `config/macro_bucket_sources.py` | Universi dei bucket macro usati dal portfolio builder. |
| `data_engine/` | Prezzi Yahoo, serie FRED, cache CSV, security master. |
| `signal_engine/` | Momentum, trend, volatilità, segnali di liquidità. |
| `regime_engine/` | Regime a regole, crash detector, probabilità, stato chiamato HMM, fusione. |
| `asset_engine/` | Score dei titoli e allocazione target. |
| `backtests/` | Backtest a data singola, multi-data e valutazione walk-forward (`evaluate_strategy`). |
| `behavioral_engine/` | Dataset mensile per il confronto con un'allocazione ex post. |
| `portfolio_engine/` | Lettura portafogli, mapping macro, diagnostica, builder. |
| `execution_engine/` | Pesi target, blotter e controlli. Non invia ordini al mercato. |
| `scenario_engine/` | Scenari di shock semplici sui pesi. |
| `dashboard/` | Dashboard Streamlit alternativa, a una sola pagina. |
| `web_app/` | Web app multipagina (`Home.py` e `pages/`). |
| `tests/` | Test di import e di funzioni pure, senza rete. |

`data/` e `inputs/` sono cache e file generati (prezzi, portafogli IBKR, security master). `outputs/` raccoglie CSV di backtest e report. Non vanno versionati.

## Setup

Python 3.10 o successivo.

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

In `.env` inserisci `FRED_API_KEY` se vuoi aggiornare le serie riviste da FRED per la decisione di oggi. Senza chiave il programma legge `data/fred/<SERIES>_latest.csv` e, se manca, `data/macro_liquidity.csv`. I prezzi arrivano da Yahoo Finance tramite `yfinance`: senza rete serve una cache già presente in `data/`.

Per il backtest storico servono i vintage, non la chiave. Scompatta l'archivio dei dati FRED in modo che i CSV finiscano in `data/fred/` (cartella gitignored):

```bash
mkdir -p data
tar -xzf fred_data.tar.gz -C data
```

Ogni serie ha `<SERIES>_latest.csv` (valori rivisti) e, per le serie mensili e settimanali, `<SERIES>_first_release.csv` con `date`, `first_release_date` e il primo rilascio. Il backtest usa solo il primo rilascio, e solo da `first_release_date`. Le serie giornaliere senza vintage (DGS, T10YIE, spread ICE) entrano il giorno lavorativo successivo. `BAMLH0A0HYM2` e `BAMLC0A0CM` su FRED partono dal novembre 2023: prima di quella data il backtest usa un proxy di prezzo, il rendimento logaritmico a 63 sedute di TLT meno HYG (o LQD), centrato su un livello OAS tipico.

Le dipendenze `ib_insync` e `ib_async` servono solo agli script che aprono una sessione TWS o IB Gateway. Il resto del progetto si importa anche senza.

## Come si esegue

Dalla root del repository.

Modello sul campione più recente:

```bash
python app.py
python main.py
```

I due comandi fanno lo stesso giro, con il commento e l'allocazione stampati in console. Per la diagnostica dei regimi storici (più lenta) si chiama `run_macro_copilot(..., debug=True, run_diagnostics=True)` da un interprete.

Backtest su una data, con rendimento a 20 sedute:

```bash
python -m backtests.single_date_backtest --date 2020-03-16 --forward-days 20
```

Backtest su più date. Il risultato va in `outputs/multi_date_backtest_results.csv`:

```bash
python -m backtests.multi_date_backtest --dates 2018-12-31 2020-03-16 2022-06-30
```

Report compatto da quel CSV, o ricalcolo diretto:

```bash
python -m backtests.regime_20d_snapshot_report --dates 2020-03-16 2022-06-30
```

Valutazione multi-periodo della strategia contro SPY e un 60/40. Scrive CSV e grafici in `outputs/evaluation/` (cartella gitignored):

```bash
python -m backtests.evaluate_strategy
```

Il comando ribilancia a fine mese e, per il modello, esegue al close successivo. Se la mappa illustrativa taglia l'azionario di più di 5 punti, il libro simulato adotta la nuova mappa per intero; se lo aumenta, chiude tre quarti della distanza; altrimenti chiude metà. Sotto il 10% di turnover one-way non si tratta. Il regime pubblicato è quello osservabile (VIX, drawdown, trend dell'S&P 500, variazione del Treasury a 10 anni). La mappa è per classi di attivo ed è unica. Il costo di default è 10 basis point one-way. Le serie macro arrivano dalla cache in `data/fred/`, dati rivisti con ritardo di pubblicazione. Senza quei file la valutazione gira comunque, ma senza liquidità, inflazione e NFCI.

`--cost-bps` cambia il costo. `--no-leakage` salta il confronto con la versione precedente, che standardizzava l'HMM sull'intero campione e faceva bfill delle feature.

Prototipo per un investitore, in italiano. Non chiede chiavi e non manda ordini. Legge i prezzi in `data/` e i vintage FRED in `data/fred/`.

```bash
streamlit run web_app/Home.py
```

Su Windows, estratta la cartella, un doppio clic su `AVVIA_APP.bat` controlla Python 3.11, crea `.venv` alla prima esecuzione e apre il browser. I passi a mano, con il virtualenv attivo, sono gli stessi:

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run web_app\Home.py
```

All'apertura compare l'avviso didattico: si entra solo con «Ho letto e compreso». Non c'è un profilo di rischio e non ci sono indicazioni di acquisto o di vendita. Le schermate sono Situazione macro, Allocazione illustrativa, Laboratorio, Simulazione storica, Metodologia e Chi siamo. Senza i CSV in `data/` la home si ferma con un messaggio. Il pulsante di aggiornamento scarica i prezzi da Yahoo; la liquidità ufficiale si aggiorna solo se `FRED_API_KEY` è nel `.env`.

Il prototipo per telefono sta in `mobile/` (Capacitor, stessa interfaccia per Android e, più avanti, iOS). Come compilarlo e cosa manca per gli store è in `mobile/README.md`.

Il builder del security master, se serve ancora per gli universi IBKR:

```bash
python -m data_engine.ibkr_macro_universe_builder --no-ibkr
```

Dashboard alternativa, una pagina sola, non fa parte del prototipo:

```bash
streamlit run dashboard/dashboard_app.py
```

Test:

```bash
pytest
```

I test non scaricano dati e non aprono socket verso IBKR.

## Interactive Brokers

`execution_engine/broker_ibkr.py` è uno stub: `connect()` restituisce sempre vero e non parla con TWS. `order_executor.py` marca gli ordini come `dry_run_only`. Gli script che usano davvero l'API sono:

- `python -m portfolio_engine.download_ibkr_portfolio` (`ib_async`, client id di default 7)
- `python -m portfolio_engine.ibkr_contract_mapper` (`ib_insync`, client id di default 11)
- `python -m data_engine.ibkr_macro_universe_builder --validate-ibkr` (`ib_insync`, client id di default 21)

Host, porta e client id si sovrascrivono con le variabili in `.env.example`. I default restano quelli originali di ogni script.

## Note sul modello

Il modulo `regime_engine/hmm_regime.py` non stima un Hidden Markov Model. È un classificatore deterministico con smoothing e gate di tail risk. `n_states` e `random_state` non addestrano nulla: per questo `hmmlearn`, `scikit-learn` e `scipy` non sono più tra le dipendenze. Il flag `plot_heatmap` di `run_macro_copilot` è conservato nell'output ma non disegna il grafico (`dashboard/regime_heatmap.py` resta disponibile a parte).
