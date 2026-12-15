# Preregistrazione del backtest settimanale

Scritta prima di calcolare i numeri di questa divisione. Le soglie di `regime_engine/macro_global/classify.py` non si toccano.

## Campione

- Griglia: venerdì (`W-FRI`). Il rendimento datato venerdì t usa i pesi del venerdì precedente.
- In-sample: rendimenti realizzati con data minore o uguale al 31 dicembre 2016.
- Out-of-sample: rendimenti realizzati con data dal 1 gennaio 2017 in poi.
- Un rendimento del primo venerdì del 2017, anche se usa i pesi di fine 2016, è out-of-sample.

## Costi e benchmark

- Costo: 10 punti base one-way sul turnover già definito nel backtest (metà della somma dei valori assoluti dei cambi di peso). Il rendimento è al netto di quel costo. La liquidità rende zero.
- Benchmark azionario: SPY, buy and hold, senza quel costo di ribilanciamento.
- Benchmark 60/40: 60% SPY e 40% AGG, ribilanciato ogni venerdì ai pesi fissi, con gli stessi 10 punti base one-way. AGG è il mercato obbligazionario aggregato USA. Non si usa TLT: non è il 60/40 preregistrato.

## Metriche, per in-sample e out-of-sample, modello contro SPY e 60/40

Tutte sul rendimento netto dei costi, dove i costi ci sono.

- CAGR: ricchezza finale alla potenza di 1/anni, meno 1. Anni = numero di settimane / 52.
- Sharpe: media / scarto quadratico medio (ddof 1) per radice di 52. Il tasso privo di rischio è zero.
- Max drawdown: minimo di ricchezza / massimo precedente, meno 1.
- Rendimento 2012 non si usa. Rendimento 2022: prodotto di (1 + rendimento netto) sulle settimane con anno 2022, meno 1.
- Turnover annuo: media del turnover settimanale per 52.
- Costi annui: media del costo settimanale per 52.
- Cambi di regime per anno: numero di cambi del regime pubblicato diviso gli anni della finestra.

## Regola di visualizzazione, decisa dal conto

`backtest.showPerformance` è vero solo se lo Sharpe netto out-of-sample del modello è strettamente maggiore dello Sharpe netto out-of-sample del 60/40. Altrimenti è falso. Se è falso, l'app non mostra curve né metriche di performance. Se è vero, mostra solo le metriche out-of-sample, con l'avvertenza che i rendimenti passati non sono una previsione.

## Sensibilità, solo a referto

Si ricalcola la classificazione spostando le soglie numeriche di `classify.py` di +0,1 e di −0,1, tutte insieme e poi una alla volta. Le soglie, nell'ordine del codice, sono: stress recessione 1,25; crescita recessione −0,8; stress congiunto 0,3; crescita stagflazione 0; inflazione stagflazione 0,6; impulso recovery 0,45; tetto crescita recovery 0,45; tetto inflazione recovery 0,9; tetto stress recovery 1,0; impulso slowdown −0,45; pavimento crescita slowdown −0,7; inflazione reflazione 0,5; liquidità reflazione −0,2. Si riporta, sull'out-of-sample e sull'ultima lettura, il regime e il peso azionario medio e massimo. Le soglie nel codice restano quelle di partenza.

## Isteresi, solo a referto

Non entra nel modello. Variante di confronto: il regime pubblicato cambia solo dopo due settimane consecutive dello stesso regime nuovo. I pesi di ogni venerdì usano quel regime confermato e i punteggi regionali di quella settimana. Si riportano cambi per anno, turnover annuo e Sharpe out-of-sample, al netto dei costi.

## Run scartati

Ogni esecuzione va in `research/runs_log.csv`, anche se scartata. Il conto già fatto con in-sample 2006–2018, out-of-sample dal 2019 e 60/40 SPY/TLT è scartato: quella divisione e quel benchmark non sono questa preregistrazione.

## Aggiornamento del 14 dicembre 2026, dopo il calcolo

Queste righe non facevano parte del testo scritto prima dei numeri. Restano fuori dal modello.

(a) Il benchmark di questa preregistrazione è il 60/40 SPY/AGG, ribilanciato ogni venerdì con 10 punti base one-way. Prima il confronto usava un altro 60/40, SPY/TLT, sulla divisione 2006–2018 / dal 2019. Quel benchmark è scartato e sta nel registro come `pre-2019-tlt`.

(b) L'out-of-sample 2017–2026 non è cieco. La stessa divisione era già stata osservata in più run, compresa la Run 3, prima di questo conto.

(c) L'unico vero out-of-sample è il periodo live dal 12 dicembre 2026, data in cui il modello settimanale è stato fissato. Il backtest si ferma all'11 dicembre 2026.

(d) La sezione di confronto è sempre visibile: la visibilità non dipende dall'esito. I criteri sul periodo live restano il metro di giudizio, non un interruttore. Un vantaggio si può dichiarare solo con almeno 12 mesi di dati live e solo se lo Sharpe netto del modello in quel periodo sta sopra il 60/40, sopra lo SPY buy and hold e sopra il mix statico SPY/AGG di pari volatilità.

(e) La variante con conferma a due settimane è stata calcolata a posteriori. Non entra nel modello. Si può adottare solo come nuovo run preregistrato, valutato sul periodo live.
