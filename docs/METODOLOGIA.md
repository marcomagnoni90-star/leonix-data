# Metodologia

Versione: 2026-12-14

Il modello settimanale è stato fissato il 12 dicembre 2026. Da quella data un risultato successivo è periodo live. Il backtest si ferma all'11 dicembre 2026 e non è un periodo live.

## Cosa fa il modello

È un modello a regole su indicatori macro già pubblicati: crescita, inflazione, politica monetaria, liquidità e stress. Le soglie sono quelle di `regime_engine/macro_global/classify.py` e non sono state ristimate sui rendimenti. Un modello linguistico, se è attivo, scrive solo la frase a partire da quei numeri. Non classifica il regime e non prevede il mercato.

## Dati

Si usano dati rivisti con ritardo di pubblicazione. Non sono vintage ALFRED. Il peso del PIL di un anno è quello della Banca Mondiale dell'anno precedente.

## Backtest, se viene mostrato

Valuta dollaro USA. Costo 10 punti base one-way sul turnover. Liquidità a rendimento zero. Il rendimento di un venerdì usa i pesi del venerdì precedente. In-sample fino al 31 dicembre 2016. Out-of-sample dal 1 gennaio 2017. Il 60/40 preregistrato è 60% SPY e 40% AGG.

I risultati simulati sono ipotetici, calcolati a posteriori applicando le regole attuali del modello a dati storici. Non sono risultati ottenuti da investitori reali. Le performance passate, simulate o reali, non sono un indicatore affidabile dei risultati futuri.

Per chi legge in franchi o in euro, il cambio muove il risultato rispetto al dollaro. Non è una copertura.

Il confronto storico è sempre visibile, con il modello, lo SPY buy and hold, il 60/40 SPY/AGG e il mix statico a pari volatilità. La visibilità non dipende dall'esito. I criteri sul periodo live restano il metro di giudizio: almeno 12 mesi di dati dal 12 dicembre 2026 e uno Sharpe netto sopra tutti e tre i confronti.

Il backtest storico non dimostra un vantaggio rispetto a un portafoglio fisso. Fuori campione il modello non supera i confronti sullo Sharpe; il suo drawdown massimo è più contenuto. La valutazione avviene sul periodo live, dal 12 dicembre 2026.
