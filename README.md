# StepTrace

StepTrace ricostruisce su mappa, o sulla planimetria di uno stabile, gli spostamenti di persone e veicoli in un intervallo di tempo. Ai segnaposti collega foto, video, audio e note.

Versione 1.2.0, di Giovanni Ciccarese. Licenza MIT (file `LICENSE`).

Funzioni: splash, dashboard, impostazioni, salvataggio delle storie, maschera Nuova storia / Modifica, schermata Disegna percorsi, riproduzione animata ed esportazione con player. La guida con le schermate è in `docs\Guida StepTrace.pdf`.

Nella 1.2.0: nella finestra Esporta si scelgono le pedine da mettere nella mappa e nella cronologia; lo sfondo della mappa esportata si prepara con la stessa vista web dell'editor (`ui/basemap.py`, `web/basemap.html`), quindi con gli stessi tile e la stessa connessione. All'arrivo a un segnaposto la riproduzione chiede se visualizzare le tracce o continuare; l'esportazione aggiunge la mappa dei percorsi (PNG) e la cronologia degli spostamenti (PDF e CSV).

Nella 1.1.0: versione e autore sulla schermata iniziale e nella barra di stato, pulsante Dal GPS nel modulo dello step, storia di esempio del 19 dicembre su strade vere.

## Avvio

Serve Python 3.11 o successivo su Windows.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python StepTrace.pyw
```

Per creare la storia di esempio (le stesse pedine ed eventi del prototipo) servono anche le dipendenze di sviluppo:

```
pip install -r requirements-dev.txt
python tools\crea_esempio.py
```

Il file finisce in `esempi\Esempio 12 marzo.steptrace` e si apre da Modifica.

C'è anche una storia di prova più completa, `esempi\Esempio 19 dicembre.steptrace` (si rigenera con `python tools\crea_esempio_19dic.py`): due pedoni e un'auto con tracciato GPS a Brindisi, dalle 08:00 alle 13:00 del 19/12/2026. I percorsi seguono strade vere, calcolati con il servizio di percorsi di OpenStreetMap e salvati in `tools\percorsi_19dic.txt`; persone, negozi e fatti sono inventati, con aggancio e sgancio, un tratto percorso insieme, otto segnaposti con foto, audio e video di prova, telecamere e cella orientate, note e annotazioni sulla mappa.

## Eseguibile

`build.bat` crea l'ambiente, lancia i test e produce `dist\StepTrace\StepTrace.exe` con le librerie già decompresse nella stessa cartella, come nelle altre app. Nella stessa cartella copia anche `esempi` e la guida PDF, così `dist\StepTrace` è pronta da distribuire. L'icona si rigenera con `python tools\crea_icona.py`.

## Struttura

```
StepTrace.pyw            avvio
steptrace/
  app.py                 splash, poi finestra principale centrata
  model.py               storia, pedine, step, segnaposti, allegati, tratti, annotazioni
  storage.py             file .steptrace (zip) con hash SHA-256 e controllo di integrità
  settings.py            impostazioni in %APPDATA%\StepTrace\impostazioni.json
  gps.py                 lettura tracciati GPX e CSV
  scene.py               traduce la storia nei dati che la mappa disegna
  routes.py              tratti tra gli step: stato, modifiche, semplificazione, lunghezza e velocità
  playback.py            dati della riproduzione: movimento delle pedine, agganci, incontri, timeline
  export.py              esportazione della storia con il player e avvio in modalità player
  geocode.py             ricerca di indirizzi e luoghi (OpenStreetMap Nominatim)
  web/                   mappa Leaflet (inclusa, funziona anche senza rete), editor della mappa e player
  ui/                    splash, dashboard, impostazioni, editor, finestra pedina, disegno percorsi,
                         riproduzione, finestra dei file del segnaposto
tests/                   test automatici (python -m pytest)
tools/                   icona e storia di esempio
```

## Il file .steptrace

È un archivio zip che contiene:

- `story.json` con i dati della storia
- `attachments/` con una copia di ogni allegato (foto, video, audio, tracciati, planimetrie)
- `manifest.json` con l'hash SHA-256 di ogni file

All'apertura StepTrace ricalcola gli hash e avvisa se un file manca o è stato alterato. Il salvataggio scrive prima un file temporaneo e poi sostituisce quello vecchio. Gli allegati che nessuna parte della storia usa più vengono tolti al salvataggio. Due file identici aggiunti più volte si salvano una volta sola.

## Mappa

Di base i tile arrivano da OpenStreetMap, che chiede di non scaricarne grandi quantità. Per lavorare senza rete, o spesso sulla stessa zona, in Impostazioni > Generale si può indicare una cartella di tile salvati con la struttura `{z}/{x}/{y}.png`.

Sulla planimetria le posizioni sono in metri dall'angolo in alto a sinistra dell'immagine. La scala si imposta a mano o con Calibra scala (due punti e la distanza reale). Se si ricalibra, gli step già inseriti si adattano.

## Cosa fa questa fase

- Splash di almeno 3 secondi con barra e passi di caricamento reali, poi finestra al centro dello schermo.
- Dashboard con Nuovo, Modifica, Riproduci, Impostazioni e storie recenti.
- Impostazioni: tipi di pedina (categoria, colore, icona), tipi di segnaposto con orientamento, apertura e portata predefinite, icone per la mappa caricabili (SVG o PNG), sorgente della mappa, soglie di sovrapposizione.
- Editor: titolo e periodo; sfondo mappa (con area disegnata) o planimetria; pedine con tracciato GPS facoltativo da usare come percorso; step con data e ora, posizione scelta su mappa o scritta, nota a scorrimento, aggancio e sgancio; segnaposto con posizione propria, orientamento (anche dalla mappa), più file allegati con descrizione e ordine, informazioni per il popup.
- Storyboard ordinato per ora, con il tipo di tratto verso lo step successivo (percorso, GPS, salto, aggancio).
- Controlli sulla storia: step fuori periodo, senza posizione, doppioni alla stessa ora, agganci non validi.

## Altre funzioni dell'editor e della dashboard

- Cerca: nella sezione Sfondo si scrive un indirizzo o un luogo (serve internet, servizio Nominatim di OpenStreetMap) oppure le coordinate. Se i risultati sono più di uno si sceglie da un elenco.
- Adatta agli step imposta l'area della storia intorno a tutti gli step e segnaposti.
- Nuovo step da questo prepara uno step con la stessa pedina e posizione, un minuto dopo.
- Il riquadro giallo "da controllare" sopra lo storyboard si clicca e mostra l'elenco dei problemi.
- Ctrl+S salva, Ctrl+Maiusc+S salva con nome.
- Ogni tipo di segnaposto ha i suoi file ammessi (foto, video, audio), impostabili in Impostazioni. I file di tipo diverso vengono rifiutati con un avviso.
- In Impostazioni > Generale si sceglie la cartella proposta quando si aggiungono allegati.
- Nella dashboard ogni storia recente ha i pulsanti Modifica, Riproduci, Esporta ed Elimina. Elimina chiede se togliere la storia solo dall'elenco o spostare anche il file nel Cestino di Windows; una storia aperta nell'editor non si sposta nel Cestino. Con Ctrl o Maiusc si selezionano più storie ed Elimina selezionate (o il tasto Canc) le tratta insieme. Con il tasto destro si apre la cartella.

## Disegna percorsi (fase 2)

Si apre dall'editor con il pulsante Disegna percorsi. A sinistra si sceglie la pedina e compare l'elenco dei suoi tratti, cioè i passaggi da uno step al successivo, ognuno con il suo stato e la velocità media che ne risulta. Le altre pedine restano sulla mappa ma attenuate.

- Per punti: ogni clic sulla mappa aggiunge un punto al tratto.
- Mano libera: si tiene premuto il tasto sinistro e si traccia; il tratto viene semplificato togliendo i punti superflui.
- I punti già messi si trascinano, si tolgono con doppio clic o clic destro, e un clic sulla linea ne aggiunge uno in mezzo.
- Invio conferma il percorso, Ctrl+Z toglie l'ultimo punto, Annulla modifiche torna all'ultimo percorso confermato.
- Linea retta, Salto e Dal GPS impostano il tratto con un clic. Ritocca il GPS copia i punti del tracciato, semplificati, per correggerli a mano.
- Tutti i tratti di questa pedina dal GPS imposta in un colpo l'intero percorso di un veicolo con tracciato.
- I tratti agganciati non si disegnano: la pedina segue quella a cui è agganciata.
- Se la velocità media di un tratto è alta per il tipo di pedina (oltre 15 km/h per una persona, 200 per un veicolo) la riga diventa rossa: di solito vuol dire un orario o una posizione da ricontrollare.
- Cliccando un tratto sulla mappa lo si seleziona. Se si cambia tratto con un disegno non confermato, l'app chiede se tenerlo.

## Riproduci (fase 3)

Si apre dalla dashboard (sceglie la storia e parte subito) oppure dal pulsante Riproduci dell'editor.

- La mappa occupa il centro. Segue le pedine visibili e il loro prossimo step; i pulsanti + e − cambiano lo zoom senza perdere l'inseguimento. Se trascini la mappa l'inseguimento si ferma e lo riattivi con Segui le pedine. Il pulsante con i quattro angoli mostra tutta l'area.
- In alto si sceglie se vedere tutte le pedine o una sola.
- Le pedine si muovono lungo i percorsi disegnati o lungo i punti GPS, con i loro orari reali. Nei salti restano ferme e poi compaiono allo step successivo. Una pedina agganciata sparisce dentro il veicolo, che mostra il nome di chi porta.
- Quando una pedina arriva a un segnaposto l'animazione si ferma e compare un riquadro con due pulsanti: Visualizza tracce (Invio) apre la finestra con i file, Continua riproduzione (Esc) riparte senza aprirli. Un clic su un segnaposto apre subito la finestra. Nella finestra foto, video e audio si scorrono con le frecce, si riproducono lì dentro e si possono aprire con il programma di Windows. Continua animazione riparte da dove era.
- Passando il mouse su un segnaposto con informazioni compare la scheda con il testo, i file e l'ora.
- La colonna a destra mostra gli step vicini al momento corrente, il GPS (solo su mappa e solo se una pedina visibile ha un tracciato) e le note. Le parti senza contenuto non compaiono.
- In basso c'è la timeline: densità degli eventi in 12 blocchi, una corsia per pedina con percorsi, salti, agganci, segnaposti e incontri. Un clic su qualunque punto ci porta lì. La barra spaziatrice avvia e ferma, le frecce destra e sinistra saltano allo step successivo o precedente.
- La velocità di partenza fa durare tutta la storia circa un minuto e si cambia dal menu.
- Testo e Icona aggiungono elementi sulla mappa: testo, carattere, colore, dimensione, rotazione, trascinamento. Ogni elemento è visibile sempre oppure solo negli step scelti. Si salvano con la storia.
- Gli incontri sono i momenti in cui due pedine sono più vicine della distanza impostata in Impostazioni > Generale. Aggancio e sgancio compaiono sempre.

I video si riproducono con Qt Multimedia. Se un formato non è supportato, la finestra lo dice e il file si apre con il programma predefinito.

## Esporta

Il pulsante Esporta dell'editor crea una cartella da consegnare a chi non ha StepTrace:

- la storia (.steptrace) con tutti gli allegati, comprese le modifiche non ancora salvate; il file aperto non cambia;
- StepTracePlayer.exe con la cartella _internal: è una copia di StepTrace che, trovando player.json accanto a sé, parte direttamente sulla storia in sola riproduzione, senza strumenti di modifica e senza scrivere impostazioni sul PC di chi la apre;
- storia_impostazioni.json e, se servono, la cartella icone: tipi di pedina e di segnaposto e icone usati nella storia;
- Mappa dei percorsi.png: percorsi di tutte le pedine, segnaposti numerati S1, S2..., coni, partenze e arrivi, scala e legenda, sullo sfondo della mappa impostata (o della planimetria); senza rete su fondo neutro. La disegna `report.py`.
- Cronologia degli spostamenti.pdf (mappa, riepilogo per pedina, tabella degli step) e .csv (la tabella, per Excel).
- LEGGIMI.txt e HASH_SHA256.txt con l'impronta della storia, del player, della mappa, della cronologia e di ogni allegato.

Con la casella apposita crea anche lo zip della cartella. Il player all'avvio non ricontrolla gli hash.

Il player si include solo quando l'esportazione parte dall'eseguibile: da Python la cartella contiene la storia e il resto, senza exe. Per provare la modalità player da sorgente: `python StepTrace.pyw --player "<cartella esportata>"`.

Se nelle impostazioni la mappa usa tile offline, il player esportato usa comunque OpenStreetMap online, perché la cartella dei tile resta sul PC di chi esporta.

## Primo avvio

Al primo avvio le storie della cartella `esempi` accanto al programma vengono copiate in `Documenti\StepTrace\Esempi` e compaiono tra le storie recenti, se l'elenco è vuoto. Si lavora sempre sulle copie: la cartella del programma installato dallo Store è di sola lettura. La guida PDF accanto al programma si apre dal pulsante Guida (PDF) della dashboard.

## Microsoft Store

Tutto quello che serve per la pubblicazione è nella cartella `store`:

- `identita.json`: nome del pacchetto, editore e versione. Prima di creare il pacchetto da caricare copia il nome del pacchetto da Partner Center > StepTrace > Gestione prodotto > Identità del prodotto. Editore e nome editore sono quelli dell'account.
- `AppxManifest.xml`: manifesto MSIX, con l'apertura dei file `.steptrace` con il doppio clic.
- `build_msix.ps1` (o `build_msix.bat` nella cartella principale): compila il programma, aggiunge esempi e guida e crea `dist\StepTrace_<versione>_x64.msix`. Serve il Windows SDK. Opzioni: `-FirmaDiProva` per installarlo e provarlo sul PC, `-UsaIdentitaDiProva` finché `identita.json` non è compilato, `-SaltaCompilazione` per riusare `dist\StepTrace`.
- `Assets`: immagini del pacchetto, rigenerabili con `python tools\genera_asset_store.py`.
- `scheda`: testi pronti per Partner Center (`SCHEDA_STORE.md`), schermate, poster, box art, icona e trailer.

L'informativa sulla privacy richiesta dallo Store è `PRIVACY.md`.

Il workflow `.github/workflows/build.yml` (avvio manuale o tag `v*`) esegue i test, compila, crea lo zip, crea il pacchetto MSIX, lo installa con un certificato di prova e controlla che il programma parta. Con un tag `v1.2.0` pubblica anche la release con lo zip.

Lo sfondo predefinito usa i tile di OpenStreetMap, che sono gratuiti ma con un uso moderato (https://operations.osmfoundation.org/policies/tiles/). In Impostazioni si può indicare un altro servizio di tile o una cartella di tile salvati.

