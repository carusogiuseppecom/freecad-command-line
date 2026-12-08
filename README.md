# Disegno a comandi per FreeCAD

Versione 0.8.3 per FreeCAD 26.3 su Windows a 64 bit. Le entità 2D si modificano con Draft e i solidi con Part.

## Avvio

Se l'add-on è già installato, apri FreeCAD e seleziona **Disegno a comandi** nel selettore degli ambienti di lavoro. Si aprirà la riga di comando e comparirà la barra **Griglia e snap**. Puoi riportare il cursore alla riga con `Ctrl+Maiusc+Spazio`.

Per installarlo a mano, nella console Python di FreeCAD esegui `App.getUserAppDataDir()` e copia la cartella `FreeCADCommandLine` nella sottocartella `Mod` del percorso restituito. Crea `Mod` se manca e riavvia FreeCAD. Per rimuovere l'add-on, chiudi FreeCAD e sposta la cartella `FreeCADCommandLine` fuori da `Mod`.

## Stili della vista 3D

Nell'ambiente **Disegno a comandi**, il pulsante in alto a sinistra nella vista 3D mostra lo stile corrente. Scegli **X-ray** per vedere la geometria interna attraverso le facce esterne, **Wireframe** per vedere gli spigoli o **Shaded** per vedere le superfici ombreggiate. **Shaded con spigoli** mostra insieme superfici e bordi. Per tornare allo stile assegnato a ciascun oggetto, scegli **Standard**.

Le viste aperte dello stesso documento condividono lo stile. Puoi usare stili diversi in due documenti aperti contemporaneamente.

In **X-ray**, durante un comando di disegno o di spostamento, attiva **Snap Lock** e scegli gli agganci nella barra **Griglia e snap**. Puoi agganciare anche la geometria visibile attraverso una faccia trasparente. Il simbolo giallo indica il punto acquisito. Per uno snap perpendicolare indica prima il punto di partenza. Per lo snap alla griglia rendi visibile la griglia XY.

## Disegno e snap

| Comando | Input |
| --- | --- |
| `L` o `LINE` | Primo punto, poi uno o più punti successivi. Invio termina, `C` chiude dopo almeno due segmenti. |
| `C` o `CIRCLE` | Centro e raggio. Per immettere il diametro, digita `D` dopo il centro. |
| `REC` o `RECTANG` | Primo angolo, lato X e lato Y. Puoi anche cliccare l'angolo opposto. |
| `BOX` | Primo angolo, angolo opposto della faccia di base e profondità lungo il terzo asse. Puoi confermare ciascuna fase con il mouse o inserire le misure in mm. |
| `SPHERE` o `SFERA` | Centro e raggio, oppure `D` per il diametro. |
| `REGION` o `REG` | Seleziona i contorni chiusi, poi premi Invio. |
| `EXTRUDE` o `EXT` | Seleziona una o più regioni, conferma e digita l'altezza in millimetri. |
| `SUBTRACT` o `SU` | Seleziona la base e premi Invio. Seleziona gli oggetti da sottrarre e premi Invio. Funziona su solidi o su regioni complanari. |
| `UNION` o `UNI` | Seleziona almeno due solidi oppure contorni chiusi o regioni sullo stesso piano, poi premi Invio. |
| `FILLET` o `F` | Seleziona due bordi di un profilo 2D oppure uno o più spigoli dello stesso solido. Al prompt del raggio digita una misura in mm, oppure premi Invio per usare quella proposta. Il valore iniziale è 1 mm. Puoi scegliere esplicitamente `FILLET2D` o `FILLETEDGE`. |
| `TRIM` o `TR` | Seleziona i contorni di taglio e premi Invio. Clicca sul tratto dell'altro oggetto da eliminare e premi Invio. |
| `MOVE` o `M` | Clicca il punto dell'oggetto da afferrare, poi la destinazione. Per spostare più oggetti insieme, selezionali con Ctrl, premi Invio e scegli il punto base. |
| `MIRROR` o `MI` | Seleziona gli oggetti, conferma e indica due punti dell'asse sul piano XY. Crea una copia speculare. |
| `MIRROR3D` | Seleziona gli oggetti, conferma e definisci un piano con tre punti, oppure digita `XY`, `YZ` o `ZX` per un piano passante per l'origine. |
| `MEA` o `MEASUREGEOM` | Mostra le opzioni di misura. Puoi anche digitare un'opzione insieme al comando, ad esempio `MEA D`. |
| `DWG` | Apre il selettore file. Puoi anche digitare `DWG "C:\Disegni\Piastra uno.dwg"`. |

Per i punti puoi cliccare nella vista o digitare coordinate sul piano XY, in millimetri. Usa `100,50` per un punto assoluto, `@100,0` per uno spostamento dal punto precedente e `@50<45` per una distanza con angolo in gradi. Usa il punto per i decimali. `Esc` interrompe il comando corrente. Gli eventuali segmenti già creati restano nel disegno. Invio a riga vuota ripete l'ultimo comando di disegno, modellazione o misura.

Nella barra **Griglia e snap**, **Griglia XY** mostra o nasconde la griglia per la vista attiva. In vista dall'alto puoi vederne tutta la superficie. **Snap Lock** attiva gli snap selezionati. I pulsanti successivi controllano griglia, estremità, punto medio, centro, intersezione e perpendicolare. Lo snap alla griglia richiede che la griglia sia visibile. Gli snap si applicano ai punti scelti con il mouse.

La griglia si vede sullo sfondo con linee sottili e poco contrastate. Le divisioni principali sono leggermente più marcate. I contorni disegnati restano in primo piano anche quando coincidono con una linea della griglia.

## Quote e selezione

Il cursore nella vista 3D segue gli assi del disegno. X è rosso, Y verde e Z blu. Seleziona un oggetto per mostrare le frecce al centro della selezione. Clicca una freccia, porta il mouse nel verso desiderato e digita una distanza in millimetri, ad esempio `25`, poi premi **Invio**. Puoi anche confermare la posizione con un clic. Se un asse è visto di punta, il suo comando appare come un piccolo cerchio al centro.

Con `MOVE`, passa sull'oggetto e clicca il punto da afferrare. L'anteprima segue il mouse fino al clic di destinazione. Con **Snap Lock** attivo puoi afferrare un vertice o un punto medio e portarlo sul punto evidenziato di un altro oggetto, anche a quota Z diversa. Con un oggetto già selezionato, avvia `MOVE` e scegli prima il punto base. Per uno spostamento libero puoi indicare il verso con il mouse e digitare una distanza usando il punto per i decimali. **F8** vincola il movimento libero a un asse. **Esc** annulla l'anteprima e **Ctrl+Z** annulla uno spostamento confermato.

Se nella barra degli snap è attivo solo **Snap Lock**, `MOVE` propone vertici, punti medi e centri. Se scegli modalità specifiche nella barra, usa quelle. Il quadrato indica un vertice, il triangolo un punto medio e il cerchio un centro. Il simbolo giallo indica il punto che verrà acquisito con il clic.

Con `BOX`, clicca il primo angolo e sposta il cursore. Le due quote compaiono accanto ai lati della faccia. Se agganci due angoli con la stessa Z, la base è sul piano XY. Con la stessa Y è su XZ e con la stessa X è su YZ. Anche il primo clic su una faccia piana parallela a uno di questi piani ne suggerisce l'orientamento.

Per cambiare piano durante `BOX`, digita `xy`, `xz` o `yz` e premi **Invio**. Puoi farlo anche mentre modifichi una quota con **Tab** o mentre scegli la profondità. L'anteprima ruota attorno al primo angolo, mantenendo le misure del primo e del secondo lato nel loro ordine. Ad esempio, passando da XZ a XY il secondo lato passa da Z a Y e la profondità passa da Y a Z. Il piano scelto resta attivo per questa box finché ne scegli un altro.

Premi **Tab** per modificare la prima quota e ancora **Tab** per la seconda. Conferma la faccia con un clic o con **Invio**. Compare il campo della terza misura, lungo l'asse perpendicolare alla faccia. Digita la misura e premi **Invio**, oppure sposta il mouse e clicca. Un aggancio a un altro punto ne usa la coordinata lungo l'asse rimasto. Una misura negativa sviluppa il solido nel verso opposto. Con tre misure uguali ottieni un cubo.

Con `REC`, dopo il primo angolo premi **Tab** per aprire i campi delle quote vicino al cursore. **Maiusc+Tab** torna al campo precedente. I campi accettano misure in mm con punto o virgola decimale. Nella riga di comando usa il punto per i decimali del primo lato, perché la virgola separa anche le coordinate.

Nel menu **Selezione** accanto alla riga di comando scegli **Tutto**, **Vertici**, **Spigoli** o **Facce**. Il filtro si applica ai clic nella vista 3D. Per un raccordo 3D su più bordi, scegli **Spigoli** e tieni premuto **Ctrl** per aggiungerli.

## Regioni

Con `REGION` seleziona rettangoli, cerchi, polilinee chiuse oppure linee e archi che si uniscono per chiudere un contorno. Usa `Ctrl` per aggiungere oggetti alla selezione e premi Invio nella vista o nella riga di comando. Ogni contorno piano produce una faccia Part separata che puoi estrudere. Gli oggetti sorgente vengono nascosti e restano disponibili nell'albero del modello. Se il contorno è aperto, si incrocia o si sovrappone al bordo di un altro, puoi correggere la selezione e riprovare.

## Solidi

I raccordi 2D e 3D condividono l'ultimo raggio applicato con successo. Il valore viene salvato nelle preferenze personali e riproposto anche dopo il riavvio di FreeCAD.

Con la regione già selezionata, digita `EXTRUDE`, premi Invio e inserisci l'altezza, ad esempio `12,5`. Puoi anche avviare il comando, selezionare le regioni e confermare con Invio prima di digitare l'altezza. Per una regione sul piano XY, un'altezza positiva estrude verso +Z e una negativa verso −Z. Il solido conserva la regione come base e puoi modificare la lunghezza nelle proprietà dell'estrusione.

Con `SUBTRACT` puoi scegliere il solido di partenza prima di avviare il comando. Usa `Ctrl` per aggiungere più solidi da sottrarre. Con `FILLET` puoi anche partire da spigoli già selezionati. Usa il punto o la virgola per i decimali del raggio. I solidi sorgente restano nell'albero del modello come oggetti nascosti. La sottrazione e il raccordo 3D di solidi alla radice del documento o nello stesso contenitore Part sono parametrici. La sottrazione fra contenitori diversi, la sottrazione planare, il raccordo 2D e il taglio con `TRIM` producono forme statiche.

## Orbita

Nella vista 3D tieni premuto **Maiusc** e trascina con il pulsante centrale della rotellina. Il trascinamento orizzontale gira attorno all'asse Z del disegno. Quello verticale inclina la vista attorno all'asse orizzontale dello schermo. Il centro dell'orbita segue la selezione o, a selezione vuota, la geometria visibile.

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

Se **Griglia XY** è attiva quando apri un DWG dalla riga di comando, la nuova vista mostra il reticolo. La griglia segue zoom e spostamenti anche per disegni lontani dall'origine. Quando riduci lo zoom, le linee visibili si diradano a multipli del passo di snap.

Il comando `DWG` avvia **GNU LibreDWG 0.15** in locale, converte una copia temporanea in DXF e apre il risultato in un nuovo documento FreeCAD. Il motore di importazione DXF può mostrare le opzioni di importazione di FreeCAD. Il bottone **Apri DWG** usa lo stesso percorso.

L'add-on usa `dwg2dxf.exe` incluso quando FreeCAD non trova già un eseguibile LibreDWG configurato. Per usare lo stesso eseguibile anche con **File → Apri**, seleziona **LibreDWG** in **Preferenze → Import/Export → DWG** e indica `vendor/libredwg/dwg2dxf.exe` nella cartella dell'add-on.

Il flusso è pensato per il 2D. La conversione DXF può perdere entità, in particolare solidi DWG 3D e oggetti applicativi. Salva il risultato come `.FCStd` per continuare a lavorarci in FreeCAD.

LibreDWG è eseguito come programma separato e usa GNU libiconv 1.18. Le licenze sono in `vendor/libredwg/` e i sorgenti corrispondenti in `vendor/corresponding-source/`. [Release LibreDWG 0.15](https://github.com/LibreDWG/libredwg/releases/tag/0.15) · [Release GNU libiconv 1.18](https://lists.gnu.org/archive/html/info-gnu/2024-12/msg00004.html)
