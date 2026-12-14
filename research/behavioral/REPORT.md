# Pilastro di finanza comportamentale

Ricerca separata dal modello macro, da `research/news_sentiment` e da `research/news_daily`. Non entra nell'app, nell'APK, nella PWA né nel workflow. Non è una raccomandazione. Il pannello macro usato per il confronto è una copia congelata del motore al commit `266b337`: lo studio non lo importa e non lo modifica.

La domanda è se un pilastro mensile di euforia e paura, globale e per regione, anticipa il rendimento, la volatilità o i mesi di stress, e se aggiunge qualcosa al macro. La risposta è no. Fuori campione il pilastro non alza l'R² rispetto a momentum e volatilità passata, e come sesto pilastro del macro non sposta il portafoglio. In gran parte ripete crescita e stress, che sono già nel modello.

## Le due letture, fissate prima del test

Il segno è definito in `study.py` prima di qualsiasi numero del 2019–2026. Un valore alto è euforia e propensione al rischio. Un valore basso è paura.

- Lettura trend: l'euforia continua. Il segnale lungo è il pilastro positivo. Lo stress dovrebbe ridursi quando il pilastro sale.
- Lettura contrarian: l'euforia estrema è un rischio e la paura estrema è un'opportunità. Il segnale lungo è il pilastro negativo.

Non si sceglie la lettura dopo aver visto il fuori campione. Si pubblicano entrambe. La regressione può anche stimare il peso del pilastro, ma solo sul 2006–2018, e quel peso resta congelato. Con la penalità scelta in quel campione il peso stimato è praticamente zero su quasi tutti i mercati.

La regola didattica di portafoglio è altrettanto fissa: quota azionaria `0,60 + 0,30 × segnale`, con il segnale tagliato fra −1 e +1. Il resto è cash a rendimento zero. Il costo è 10 punti base one-way, la stessa convenzione del macro.

## Come è costruito

Ogni variabile diventa uno score come nel macro: z-score su 10 anni (120 mesi, minimo 60), z-score della variazione a 6 mesi, media dei due, tetto ±3. Il segno è quello della tabella sotto, così un numero positivo è sempre euforia.

| Blocco | Variabili | Segno verso l'euforia |
| --- | --- | --- |
| Reazione | momentum a 12 e a 3 mesi, escluso l'ultimo mese; rendimento dell'ultimo mese; distanza dal massimo a 52 settimane | tutti positivi: un mercato forte e vicino ai massimi è euforia |
| Perdite e disposizione | drawdown a 3 anni; prezzo contro la media a 200 giorni; rapporto fra volatilità dei giorni negativi e dei giorni positivi; skew a 63 giorni | drawdown e media positivi; il rapporto di volatilità entra col segno meno; lo skew positivo entra col segno più |
| Gregge | dispersione dei rendimenti mensili fra ETF paese e fra gli SPDR settoriali; quota di quegli ETF sopra la media a 200 giorni; volume del mese rispetto alla mediana dei 12 mesi precedenti, col segno del rendimento; correlazione media a 63 giorni | ampiezza e dispersione positive; volume firmato positivo; correlazione col segno meno, perché la correlazione alta è la paura che si muove insieme |
| Fuga | oro meno l'azione a 12 mesi; TLT meno l'azione a 12 mesi; forza di yen e franco a 3 mesi meno un paniere di real, peso, rand, rupia e won; correlazione a 63 giorni fra l'azione e TLT | i tre rapporti di fuga entrano col segno meno; la correlazione azioni-obbligazioni entra col segno più |
| Sondaggi | ESI e fiducia dei consumatori della Commissione per l'area euro; CCI e BCI OCSE per USA, area euro, Regno Unito, Svizzera, Giappone, Cina; media di Brasile, India, Messico, Indonesia, Turchia e Sudafrica per gli emergenti | positivi: un sondaggio alto è ottimismo |

Il tetto di un terzo sulle variabili di prezzo è lo stesso del macro. I sondaggi sono la parte non di prezzo. Le variabili di prezzo sono più di un terzo del conteggio, quindi il pilastro vale due terzi il sondaggio e un terzo la media dei prezzi. Se un mese non ha il sondaggio, resta un terzo della parte di prezzo e il resto non viene inventato.

Regioni e prezzi: USA `SPY`, Eurozona `EZU`, Regno Unito `EWU`, Svizzera `EWL`, Giappone `EWJ`, Cina `FXI`, emergenti `EEM`. Il globale usa `ACWI`. Prima della quotazione di ACWI, le feature globali di prezzo usano la media equiponderata degli ETF regionali; il rendimento-target di ACWI no, parte quando l'indice c'è. Gregge e settori sono misurati sul paniere di ETF paese e sui nove SPDR (`XLK`, `XLF`, `XLE`, `XLV`, `XLI`, `XLY`, `XLP`, `XLU`, `XLB`).

Dati rivisti con ritardo di pubblicazione. Il dato di prezzo del mese t prevede il mese t+1. Il sondaggio del mese di riferimento t è spostato di un mese: diventa usabile da t+1, e quindi entra nel rendimento di t+2. Per il rendimento a 3 mesi, un segnale entra nel campione 2006–2018 solo se tutta la finestra finisce entro dicembre 2018, e nel 2019–2026 solo se parte da gennaio 2019. I mesi a cavallo si buttano. Novembre 2026 non è chiuso: l'ultimo mese usato è ottobre.

## Fonti e licenze

| Fonte | Uso | Licenza letta | Commerciale |
| --- | --- | --- | --- |
| Yahoo chart, prezzi e volumi degli ETF e dei cambi | solo questa ricerca | non è una licenza di rivendita. Va segnalato: non è utilizzabile commercialmente | No. Sì per la ricerca |
| DG ECFIN, file `main_indicators_sa_nace2` di ottobre 2026, foglio mensile, serie `EA.ESI` e `EA.CONS` | ESI e fiducia dei consumatori dell'area euro, fino a ottobre 2026 | pubblicati per il download sul sito della Commissione. Eurostat, che ridistribuisce le stesse indagini, scrive che il riuso commerciale e non commerciale è autorizzato se si cita la fonte, in base alla decisione della Commissione del 12 dicembre 2011 | Sì, con attribuzione a Commissione europea, DG ECFIN, Business and Consumer Surveys |
| OCSE, dataflow `DSD_STES@DF_CLI` 4.1, misure `CCICP` e `BCICP`, indice aggiustato in ampiezza, base 100 | fiducia di consumatori e imprese | la pagina dei termini ha risposto 403. L'uso commerciale non è verificato | Non affermato. Solo questa ricerca |
| Università del Michigan, sentiment dei consumatori | non usato | il CSV pubblico di FRED non ha risposto. La serie è dell'università e non entra nel pilastro | Escluso |

Non ci sono futures. I cambi sono le quotazioni Yahoo `JPY=X`, `CHF=X` e le cinque valute emergenti, con lo stesso avviso di licenza.

## Potere predittivo, 2019–ottobre 2026

Benchmark: momentum a 12 mesi escluso l'ultimo mese, e volatilità realizzata dell'anno precedente. Poi lo stesso benchmark più il pilastro. Pesi ridge scelti su blocchi dentro il 2006–2018. Hit = segno previsto uguale al segno realizzato.

ACWI, mese successivo e tre mesi successivi:

| | R² benchmark | R² con pilastro | Hit benchmark | Hit con pilastro |
| --- | --- | --- | --- | --- |
| 1 mese | 0,012 | 0,002 | 62% | 66% |
| 3 mesi | 0,035 | 0,007 | 71% | 73% |

L'R² scende. L'hit sale di pochi punti e non basta: l'ampiezza prevista peggiora. Il coefficiente del pilastro, dopo la penalità, è zero fino al terzo decimale. Sulla volatilità del mese dopo il benchmark ha già R² 0,87, perché la volatilità persiste; il pilastro aggiunge un punto di R². Non è un risultato di sentiment.

Sui regionali l'R² a un mese peggiora ovunque tranne un +0,007 sulla Cina, dove entrambi i modelli restano sotto zero. Il danno più netto è sugli emergenti, −0,14 di R², e sulla Svizzera, −0,07. Il peso stimato nel 2006–2018 era positivo e piccolo: la lettura trend, l'unica che il campione di stima aveva lasciato passare, non regge dopo.

Mesi con rendimento sotto −5%. Usare il pilastro da solo come punteggio, lettura trend (la paura precede lo stress), dà AUC 0,61 su ACWI, 0,62 sugli USA e 0,67 sul Regno Unito. La lettura contrarian è il complemento, circa 0,39, 0,38 e 0,33. È un'associazione debole, e non sopravvive nel modello che ha già momentum e volatilità: lì l'AUC su ACWI passa da 0,35 a 0,54 e il Brier resta 0,07. Su Eurozona, Cina ed emergenti l'AUC del pilastro da solo è fra 0,48 e 0,55. Non classifica i mesi di stress.

I quintili, con soglie del 2006–2018, non sono una scala. Nel 2019–2026 il rendimento medio del mese dopo di ACWI è +1,4% nel quintile più pauroso (26 mesi), +0,7% e +0,4% nei due centrali, +4,6% nel quarto (4 mesi) e +1,2% nel più euforico (7 mesi). Il quarto quintile è quattro mesi: la barra alta del grafico non è un effetto. Nel 2006–2018 il quintile più euforico aveva il mese dopo migliore e il 77% di mesi positivi. Quella regolarità non si ripete.

## Backtest didattico

Cash a zero, 10 bp. Il macro originale riproduce il fuori campione già noto: dal 2019, CAGR 8,0%, volatilità 8,8%, massimo drawdown −17,0%, Sharpe 0,91.

| Libro | Campione | CAGR | Volatilità | Max drawdown | Sharpe |
| --- | --- | --- | --- | --- | --- |
| Macro originale | 2006–2018 | 6,5% | 8,5% | −18,8% | 0,79 |
| Macro originale | 2019–2026 | 8,0% | 8,8% | −17,0% | 0,91 |
| Macro + pilastro, trend o contrarian | 2019–2026 | 8,0% | 8,8% | −17,0% | 0,92 |
| Solo comportamentale, trend | 2006–2018 | 5,1% | 8,3% | −24,3% | 0,64 |
| Solo comportamentale, trend | 2019–2026 | 7,7% | 7,9% | −11,3% | 0,98 |
| Solo comportamentale, contrarian | 2006–2018 | 3,0% | 12,2% | −50,4% | 0,30 |
| Solo comportamentale, contrarian | 2019–2026 | 9,1% | 11,3% | −20,6% | 0,83 |
| ACWI | 2019–2026 | 14,0% | 15,6% | −25,7% | 0,92 |
| SPY | 2019–2026 | 16,9% | 16,3% | −23,9% | 1,04 |
| 60/40 SPY/TLT | 2019–2026 | 9,4% | 12,5% | −26,2% | 0,78 |

Aggiungere il pilastro al macro con peso 0,10, e ridistribuire gli altri pesi della salute in proporzione, non cambia il libro. Lo Sharpe si muove di 0,00. Il regime nominale non usa questo pilastro: crescita e inflazione restano gli assi, e il pilastro entra solo nel tilt regionale, che per costruzione può spostare al massimo il 15% del blocco azionario. Con questo disegno un sesto pilastro di euforia non ha dove agire. Non ho allargato il tilt dopo averlo visto.

La regola sola, in versione trend, ha uno Sharpe fuori campione di 0,98 contro 0,92 di ACWI perché tiene molta più cassa: la volatilità è la metà e il CAGR è 7,7% contro 14%. Nel 2006–2018 la stessa regola aveva Sharpe 0,64, sotto il 60/40 a 0,89. La versione contrarian nel campione di stima perde il 50% e fuori campione non batte ACWI né il macro. Nessuna delle due letture è una strategia.

## Ridondanza

Correlazione mensile del pilastro globale con i pilastri del macro.

| | Crescita | Stress | Liquidità |
| --- | --- | --- | --- |
| 2006–2018 | +0,63 | −0,64 | −0,42 |
| 2019–2026 | +0,76 | −0,72 | +0,03 |

Il pilastro sale quando la crescita del macro è alta e lo stress è basso. È un'altra lettura dello stesso stato dei prezzi e dei sondaggi che si muovono con quel stato, non un'informazione lasciata fuori dal modello. La liquidità, dopo il 2019, non c'entra.

## Lettura al 20 novembre 2026

L'ultimo mese chiuso è ottobre 2026. I prezzi sono quelli del 31 ottobre. Per il ritardo di pubblicazione, il segnale di ottobre contiene i sondaggi di settembre. I sondaggi di ottobre risultano già nel file della Commissione e dell'OCSE, e entreranno nel mese di novembre, che non è chiuso e non è nel backtest.

| | Pilastro di ottobre |
| --- | --- |
| Globale | −0,12 |
| USA | −0,12 |
| Eurozona | −0,21 |
| Regno Unito | +0,40 |
| Svizzera | +0,18 |
| Giappone | +0,31 |
| Cina | −0,29 |
| Emergenti | −0,17 |

Niente di estremo: il globale è vicino allo zero, un filo di paura. Il Regno Unito e il Giappone sono l'unico ottimismo sopra +0,3. I contributi più larghi del globale, già col loro segno: correlazione media fra i paesi insolitamente bassa (+2,3, nel codice è meno paura), ultimo mese debole (−1,3), volume firmato negativo (−0,9), oro che non sta battendo le azioni (+0,9), ampiezza dei paesi sotto la media a 200 giorni (−0,9). Il sondaggio aggregato dentro quel segnale vale −0,18.

## Cosa non funziona

Il pilastro non prevede il mese dopo meglio di momentum e volatilità. Non distingue in modo utile i mesi sotto −5% una volta che quei due controlli ci sono. Non modifica il macro. Assomiglia alla crescita e all'opposto dello stress. Le due letture, trend e contrarian, erano scritte prima del fuori campione e nessuna delle due produce un portafoglio che batta ACWI o il macro sul periodo su cui doveva essere giudicata.

## Come rieseguire

```bash
python3 research/behavioral/fetch_inputs.py
python3 research/behavioral/snapshot_macro.py   # solo per rigenerare la copia del pannello
python3 research/behavioral/study.py
```

`snapshot_macro.py` è l'unico file che legge il motore di produzione, e si limita a scrivere un CSV. `study.py` legge quel CSV e la copia delle regole in `macro_copy.py`.

Figure: `figures/pillar_globale.png`, `figures/quintili_acwi.png`, `figures/backtest_oos.png`.
