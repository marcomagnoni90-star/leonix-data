# Fonti dei dati

Questo file descrive le fonti usate dal modello `macro_global`. Non è una licenza del codice: in questo repository non c'è un file `LICENSE`, quindi la licenza del software non è stata scelta qui.

Le serie ufficiali stanno in `regime_engine/macro_global/catalog.py`. Una stampa mensile entra solo dopo il suo `lag_months`. Non si usano i vintage ALFRED. I prezzi Yahoo servono al backtest interno e non sono una licenza commerciale di dati di mercato.

## Correzione

`GL_DOLLAR` puntava a FRED `DTWEXBGS` (indice broad del dollaro della Federal Reserve, pubblico dominio del governo USA) ma la scheda lo descriveva come cambio effettivo BIS. La scheda ora dice che `DTWEXBGS` è pubblico dominio e che il file BIS resta solo il ripiego se FRED non risponde.

## Famiglie

| Famiglia | Fonte | Termini indicati nel catalogo |
| --- | --- | --- |
| Produzione, vendite, disoccupazione, CLI, CPI, tassi e M2 OCSE | OECD KEI | CC BY 4.0 |
| Payroll, CPI e PPI USA, tassi Treasury, NFCI, STLFSI4, bilancio Fed | BLS, Federal Reserve, FRED | Pubblico dominio del governo USA |
| HICP, tasso sui depositi BCE, CISS, cambi | Eurostat / BCE | Riuso libero con attribuzione |
| Dollaro broad | FRED DTWEXBGS, ripiego BIS | Pubblico dominio; il ripiego BIS è libero con attribuzione |
| Prezzi ETF | Yahoo Finance, chart API | Non è una licenza commerciale. Solo uso interno del backtest e delle schermate |

Le serie con licenza terza (VIX Cboe, ICE BofA, Case-Shiller, Michigan, PMI S&P/Caixin) sono in `EXCLUDED` e non vengono scaricate.

## Serie FRED di terzi, con copyright

Queste serie compaiono su FRED ma non sono del governo USA. Il catalogo le tiene in `EXCLUDED` e non le scarica:

| Id FRED | Titolare | Perché non entra |
| --- | --- | --- |
| VIXCLS | Cboe | Licenza Cboe |
| BAMLH0A0HYM2 e la famiglia BAML* | ICE BofA | Licenza ICE |
| CSUSHPINSA | S&P Dow Jones (Case-Shiller) | Licenza S&P |
| UMCSENT | University of Michigan | Licenza dell'università |
| PMI S&P Global / Caixin | S&P Global / Caixin | Licenza dei produttori |

Le serie FRED usate dal modello (tassi Treasury, bilancio Fed, NFCI, STLFSI4, CPI e payroll BLS, HICP Eurostat ripubblicato, dollaro broad DTWEXBGS) restano del loro editore originale. OCSE ed Eurostat, anche quando il file passa da FRED, restano CC BY 4.0 e riuso Eurostat, non pubblico dominio della Fed. In app la riga di attribuzione cita FRED, Federal Reserve Bank of St. Louis, e le altre fonti.

## File Yahoo già nel repository

Non sono stati cancellati. Sono cache di prezzi, non una licenza:

- `mobile/src/data/adjusted_closes.json`
- `mobile/src/data/catalogue.json`
- `research/behavioral/data/raw/yahoo_*.json` (ETF, settori e cambi)
