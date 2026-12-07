# Disegno a comandi per FreeCAD

Prototipo per FreeCAD 26.3 su Windows a 64 bit. Gli oggetti creati sono modificabili con i normali strumenti Draft di FreeCAD.

## Avvio

Se l'add-on è già installato, apri FreeCAD e seleziona **Disegno a comandi** nel selettore degli ambienti di lavoro. Si aprirà la riga di comando e comparirà la barra **Griglia e snap**. Puoi riportare il cursore alla riga con `Ctrl+Maiusc+Spazio`.

Per installarlo a mano, nella console Python di FreeCAD esegui `App.getUserAppDataDir()` e copia la cartella `FreeCADCommandLine` nella sottocartella `Mod` del percorso restituito. Crea `Mod` se manca e riavvia FreeCAD. Per rimuovere l'add-on, chiudi FreeCAD e sposta la cartella `FreeCADCommandLine` fuori da `Mod`.

## Disegno e snap

| Comando | Input |
| --- | --- |
| `L` o `LINE` | Primo punto, poi uno o più punti successivi. Invio termina, `C` chiude dopo almeno due segmenti. |
| `C` o `CIRCLE` | Centro e raggio. Per immettere il diametro, digita `D` dopo il centro. |
| `REC` o `RECTANG` | Primo angolo e angolo opposto. |
| `REGION` o `REG` | Seleziona i contorni chiusi, poi premi Invio. |
| `EXTRUDE` o `EXT` | Seleziona una o più regioni, conferma e digita l'altezza in millimetri. |
| `MEA` o `MEASUREGEOM` | Mostra le opzioni di misura. Puoi anche digitare un'opzione insieme al comando, ad esempio `MEA D`. |
| `DWG` | Apre il selettore file. Puoi anche digitare `DWG "C:\Disegni\Piastra uno.dwg"`. |

Per i punti puoi cliccare nella vista o digitare coordinate sul piano XY, in millimetri. Usa `100,50` per un punto assoluto, `@100,0` per uno spostamento dal punto precedente e `@50<45` per una distanza con angolo in gradi. Usa il punto per i decimali. `Esc` interrompe il comando corrente. Gli eventuali segmenti già creati restano nel disegno. Invio a riga vuota ripete l'ultimo comando di disegno.

Nella barra **Griglia e snap**, il primo pulsante mostra o nasconde la griglia XY per la vista attiva. **Snap Lock** attiva gli snap selezionati. I pulsanti successivi controllano griglia, estremità, punto medio, centro, intersezione e perpendicolare. Lo snap alla griglia richiede che la griglia sia visibile. Gli snap si applicano ai punti scelti con il mouse.

## Regioni

Con `REGION` seleziona rettangoli, cerchi, polilinee chiuse oppure linee e archi che si uniscono per chiudere un contorno. Usa `Ctrl` per aggiungere oggetti alla selezione e premi Invio nella vista o nella riga di comando. Ogni contorno piano produce una faccia Part separata che puoi estrudere. Gli oggetti sorgente vengono nascosti e restano disponibili nell'albero del modello. Se il contorno è aperto, si incrocia o si sovrappone al bordo di un altro, puoi correggere la selezione e riprovare.

## Estrusione e orbita

Con la regione già selezionata, digita `EXTRUDE`, premi Invio e inserisci l'altezza, ad esempio `12,5`. Puoi anche avviare il comando, selezionare le regioni e confermare con Invio prima di digitare l'altezza. Per una regione sul piano XY, un'altezza positiva estrude verso +Z e una negativa verso −Z. Il solido conserva la regione come base e puoi modificare la lunghezza nelle proprietà dell'estrusione.

Nella vista 3D tieni premuto **Maiusc**, premi la rotellina come pulsante centrale e trascina il mouse per orbitare. Il centro segue la geometria in vista. Premi solo la rotellina e trascina per spostare la vista. Ruotala per lo zoom. Lasciando **Disegno a comandi**, FreeCAD ripristina lo stile di navigazione e il centro di rotazione precedenti.

## Misure

| Opzione | Uso |
| --- | --- |
| `MEA D` | Scegli due punti per ottenere la distanza e le differenze lungo X, Y e Z. |
| `MEA R` | Seleziona un cerchio o il bordo di un arco e conferma per leggere raggio e diametro. |
| `MEA A` | Scegli il vertice e un punto su ciascun lato per leggere l'angolo. |
| `MEA AR` | Seleziona facce piane o contorni chiusi e conferma per ottenere area e perimetro. |
| `MEA AR P` | Scegli almeno tre punti sul piano XY e premi Invio per misurare l'area delimitata. |
| `MEA V` | Seleziona uno o più solidi e conferma per leggere il volume. |
| `MEA Q` | Passa sopra un bordo o una faccia per leggere la misura in riga. Clic per registrarla nella cronologia. |

Per distanza e angolo puoi digitare anche la coordinata Z. Le misure usano mm, mm², mm³ e gradi. La modalità rapida misura l'entità sotto il cursore.

## Apertura DWG

Il comando `DWG` avvia **GNU LibreDWG 0.15** in locale, converte una copia temporanea in DXF e apre il risultato in un nuovo documento FreeCAD. Il motore di importazione DXF può mostrare le opzioni di importazione di FreeCAD. Il bottone **Apri DWG** usa lo stesso percorso.

L'add-on usa `dwg2dxf.exe` incluso quando FreeCAD non trova già un eseguibile LibreDWG configurato. Per usare lo stesso eseguibile anche con **File → Apri**, seleziona **LibreDWG** in **Preferenze → Import/Export → DWG** e indica `vendor/libredwg/dwg2dxf.exe` nella cartella dell'add-on.

Il flusso è pensato per il 2D. La conversione DXF può perdere entità, in particolare solidi DWG 3D e oggetti applicativi. Salva il risultato come `.FCStd` per continuare a lavorarci in FreeCAD.

LibreDWG è eseguito come programma separato e usa GNU libiconv 1.18. Le licenze sono in `vendor/libredwg/` e i sorgenti corrispondenti in `vendor/corresponding-source/`. [Release LibreDWG 0.15](https://github.com/LibreDWG/libredwg/releases/tag/0.15) · [Release GNU libiconv 1.18](https://lists.gnu.org/archive/html/info-gnu/2024-12/msg00004.html)
