# Disegno a comandi per FreeCAD

Versione 0.8.8 per FreeCAD 26.3 su Windows a 64 bit. Le entità 2D si modificano con Draft e i solidi con Part.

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
| `RECREG` | Disegna una regione rettangolare. Clicca due angoli opposti oppure indica il primo angolo e le due misure. |
| `BOX` | Primo angolo, angolo opposto della faccia di base e profondità lungo il terzo asse. Puoi confermare ciascuna fase con il mouse o inserire le misure in mm. |
| `SPHERE` o `SFERA` | Centro e raggio, oppure `D` per il diametro. |
| `REGION` o `REG` | Seleziona i contorni chiusi, poi premi Invio. |
| `EXTRUDE` o `EXT` | Seleziona una o più regioni, conferma e digita l'altezza in millimetri. |
| `PRESSPULL` | Clicca una faccia piana. Digita la distanza con segno in mm oppure sposta il cursore e clicca per confermare. |
| `SUBTRACT` o `SU` | Seleziona la base e premi Invio. Seleziona gli oggetti da sottrarre e premi Invio. Funziona su solidi o su regioni complanari. |
| `SLICE` | Seleziona un solido e una regione piana che lo attraversa. Il taglio crea un oggetto per ogni pezzo. |
| `UNION` o `UNI` | Seleziona almeno due solidi oppure contorni chiusi o regioni sullo stesso piano, poi premi Invio. |
| `FILLET` o `F` | Seleziona due bordi di un profilo 2D oppure uno o più spigoli dello stesso solido. Al prompt del raggio digita una misura in mm, oppure premi Invio per usare quella proposta. Il valore iniziale è 1 mm. Puoi scegliere esplicitamente `FILLET2D` o `FILLETEDGE`. |
| `TRIM` o `TR` | Seleziona i contorni di taglio e premi Invio. Clicca sul tratto dell'altro oggetto da eliminare e premi Invio. |
| `MOVE` o `M` | Clicca il punto dell'oggetto da afferrare, poi la destinazione. Per spostare più oggetti insieme, selezionali con Ctrl, premi Invio e scegli il punto base. |
| `3DROTATE` | Seleziona gli oggetti e premi Invio. Scegli il punto base e l’asse di rotazione, poi indica l’angolo in gradi con il mouse o da tastiera. |
| `MIRROR` o `MI` | Seleziona gli oggetti, conferma e indica due punti dell'asse sul piano XY. Crea una copia speculare. |
| `MIRROR3D` | Seleziona gli oggetti, conferma e definisci un piano con tre punti, oppure digita `XY`, `YZ` o `ZX` per un piano passante per l'origine. |
| `MEA` o `MEASUREGEOM` | Mostra le opzioni di misura. Puoi anche digitare un'opzione insieme al comando, ad esempio `MEA D`. |
| `DWG` | Apre il selettore file. Puoi anche digitare `DWG "C:\Disegni\Piastra uno.dwg"`. |

Per i punti puoi cliccare nella vista o digitare coordinate sul piano XY, in millimetri. Usa `100,50` per un punto assoluto, `@100,0` per uno spostamento dal punto precedente e `@50<45` per una distanza con angolo in gradi. Usa il punto per i decimali. `Esc` interrompe il comando corrente. Gli eventuali segmenti già creati restano nel disegno. Invio a riga vuota ripete l'ultimo comando di disegno, modellazione o misura.

Nella barra **Griglia e snap**, **Griglia XY** mostra o nasconde la griglia per la vista attiva. In vista dall'alto puoi vederne tutta la superficie. **Snap Lock** attiva gli snap selezionati. I pulsanti successivi controllano griglia, estremità, punto medio, centro, intersezione e perpendicolare. Lo snap alla griglia richiede che la griglia sia visibile. Gli snap si applicano ai punti scelti con il mouse.

La griglia si vede sullo sfondo con linee sottili e poco contrastate. Le divisioni principali sono leggermente più marcate. I contorni disegnati restano in primo piano anche quando coincidono con una linea della griglia.

## Quote e selezione

Il cursore nella vista 3D segue gli assi del disegno. X è rosso, Y verde e Z blu. Seleziona un oggetto per mostrare le tre frecce al centro della selezione. Ogni freccia ha una linea guida del suo colore che attraversa la vista in entrambi i versi. Passa su una freccia per evidenziare la sua guida. Cliccala e la guida scelta rimane visibile mentre sposti l’anteprima. Porta il mouse nel verso desiderato e digita una distanza in millimetri, ad esempio `25`, poi premi **Invio**. Puoi anche confermare la posizione con un clic. Se un asse è visto di punta, il cerchio al centro indica uno spostamento in profondità.

Con `MOVE`, passa sull'oggetto e clicca il punto da afferrare. L'anteprima segue il mouse fino al clic di destinazione. Con **Snap Lock** attivo puoi afferrare un vertice o un punto medio e portarlo sul punto evidenziato di un altro oggetto, anche a quota Z diversa. Con un oggetto già selezionato, avvia `MOVE` e scegli prima il punto base. Per uno spostamento libero puoi indicare il verso con il mouse e digitare una distanza usando il punto per i decimali. **F8** vincola il movimento libero a un asse. **Esc** annulla l'anteprima e **Ctrl+Z** annulla uno spostamento confermato.

Se nella barra degli snap è attivo solo **Snap Lock**, `MOVE` propone vertici, punti medi e centri. Se scegli modalità specifiche nella barra, usa quelle. Il quadrato indica un vertice, il triangolo un punto medio e il cerchio un centro. Il simbolo giallo indica il punto che verrà acquisito con il clic.

Con `BOX`, clicca il primo angolo e sposta il cursore. Le due quote compaiono accanto ai lati della faccia. Se agganci due angoli con la stessa Z, la base è sul piano XY. Con la stessa Y è su XZ e con la stessa X è su YZ. Anche il primo clic su una faccia piana parallela a uno di questi piani ne suggerisce l'orientamento.

Per cambiare piano durante `BOX`, digita `xy`, `xz` o `yz` e premi **Invio**. Puoi farlo anche mentre modifichi una quota con **Tab** o mentre scegli la profondità. L'anteprima ruota attorno al primo angolo, mantenendo le misure del primo e del secondo lato nel loro ordine. Ad esempio, passando da XZ a XY il secondo lato passa da Z a Y e la profondità passa da Y a Z. Il piano scelto resta attivo per questa box finché ne scegli un altro.

Premi **Tab** per modificare la prima quota e ancora **Tab** per la seconda. Conferma la faccia con un clic o con **Invio**. Compare il campo della terza misura, lungo l'asse perpendicolare alla faccia. Digita la misura e premi **Invio**, oppure sposta il mouse e clicca. Un aggancio a un altro punto ne usa la coordinata lungo l'asse rimasto. Una misura negativa sviluppa il solido nel verso opposto. Con tre misure uguali ottieni un cubo.

Con `REC`, dopo il primo angolo premi **Tab** per aprire i campi delle quote vicino al cursore. **Maiusc+Tab** torna al campo precedente. I campi accettano misure in mm con punto o virgola decimale. Nella riga di comando usa il punto per i decimali del primo lato, perché la virgola separa anche le coordinate.

Nel menu **Selezione** accanto alla riga di comando scegli **Tutto**, **Vertici**, **Spigoli** o **Facce**. Il filtro si applica ai clic nella vista 3D. Per un raccordo 3D su più bordi, scegli **Spigoli** e tieni premuto **Ctrl** per aggiungerli.

## Regioni

Con `RECREG` disegni una faccia rettangolare pronta per `EXTRUDE` o `SLICE`. Il piano iniziale è XY. Prima del primo angolo puoi digitare `XZ` o `YZ` e premere Invio per cambiare piano. Clicca il primo angolo, anche con uno snap, poi clicca quello opposto. Puoi anche immettere le due misure con segno o premere **Tab** per modificarle nei campi vicino al cursore. Una coppia di coordinate si riferisce ai due assi del piano scelto. Con tre coordinate X,Y,Z puoi fissare anche la quota del primo angolo. Lunghezza e larghezza restano modificabili nelle proprietà della regione.

Con `REGION` seleziona rettangoli, cerchi, polilinee chiuse oppure linee e archi che si uniscono per chiudere un contorno. Usa `Ctrl` per aggiungere oggetti alla selezione e premi Invio nella vista o nella riga di comando. Ogni contorno piano produce una faccia Part separata che puoi estrudere. Gli oggetti sorgente vengono nascosti e restano disponibili nell'albero del modello. Se il contorno è aperto, si incrocia o si sovrappone al bordo di un altro, puoi correggere la selezione e riprovare.

## Solidi

Per dividere un solido, selezionalo insieme alla regione di taglio con **Ctrl**, in qualsiasi ordine, e avvia `SLICE`. Puoi anche avviare il comando per primo e confermare ciascuna selezione con **Invio**. Il taglio segue il contorno effettivo della regione, compresi eventuali fori, e deve separare il materiale. Se la regione è troppo piccola o è tangente, puoi sceglierne un'altra. Il comando crea solidi indipendenti e conserva nell'albero il solido e la regione originali, nascosti. **Ctrl+Z** annulla l'intero taglio.

Ad esempio, per dividere a metà una box da 20 × 10 × 12 mm posta all'origine, avvia `RECREG` sul piano XY, digita `-2,-2,6` come primo angolo, poi `24` e `14` come lati. Seleziona la box e la regione e digita `SLICE`. Ottieni due solidi alti 6 mm.

Con `PRESSPULL` puoi anche partire da una faccia già selezionata. Su un solido, `8` aggiunge 8 mm di materiale lungo la normale uscente della faccia e `-3` ne asporta 3 mm. Il contorno in anteprima comprende gli eventuali fori. Su una regione piana entrambi i segni creano un solido, ciascuno nel proprio verso. Il risultato è una forma statica e l’oggetto di partenza rimane nell’albero. **Esc** annulla l’anteprima e **Ctrl+Z** annulla un’operazione confermata.

Con `3DROTATE` ruoti gli oggetti interi. Premi Invio al prompt del punto base per usare il centro della selezione, oppure clicca un punto o digitane le coordinate. Scegli un anello o digita `X`, `Y` o `Z`. Gli angoli positivi seguono la regola della mano destra. Per ruotare di un quarto di giro attorno alla verticale nell’altro verso, scegli `Z` e inserisci `-90`. Con il mouse puoi trascinare un anello oppure cliccarlo, indicare un punto di riferimento e poi il punto finale. Per una rotazione libera in 3D, digita `LIBERA` o usa l’anello esterno tratteggiato.

I raccordi 2D e 3D condividono l'ultimo raggio applicato con successo. Il valore viene salvato nelle preferenze personali e riproposto anche dopo il riavvio di FreeCAD.

Con la regione già selezionata, digita `EXTRUDE`, premi Invio e inserisci l'altezza, ad esempio `12,5`. Puoi anche avviare il comando, selezionare le regioni e confermare con Invio prima di digitare l'altezza. Per una regione sul piano XY, un'altezza positiva estrude verso +Z e una negativa verso −Z. Il solido conserva la regione come base e puoi modificare la lunghezza nelle proprietà dell'estrusione.

Con `SUBTRACT` puoi scegliere il solido di partenza prima di avviare il comando. Usa `Ctrl` per aggiungere più solidi da sottrarre. Con `FILLET` puoi anche partire da spigoli già selezionati. Usa il punto o la virgola per i decimali del raggio. I solidi sorgente restano nell'albero del modello come oggetti nascosti. La sottrazione e il raccordo 3D di solidi alla radice del documento o nello stesso contenitore Part sono parametrici. La sottrazione fra contenitori diversi, la sottrazione planare, il raccordo 2D e il taglio con `TRIM` producono forme statiche.

Con **Orto (F8)** attivo, `3DROTATE` aggancia l’angolo al multiplo di **90°** più vicino, sia con il mouse sia da tastiera. Ad esempio, `70` diventa `90°` e `-135` diventa `-180°`. In modalità `LIBERA` lo scatto si applica all’angolo attorno all’asse indicato dal gesto. Puoi premere **F8** durante l’anteprima per passare dagli scatti alla rotazione continua e viceversa prima di confermare.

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

Durante `MEA` gli spigoli e le facce mantengono il proprio colore al passaggio del mouse. Nelle misure per punti, il simbolo dello snap indica dove cadrà il clic. Dopo il primo punto, il segmento di misura segue il cursore. La modalità rapida mostra in riga la misura dell’entità sotto il cursore.

Per distanza e angolo puoi digitare anche la coordinata Z. Le misure usano mm, mm², mm³ e gradi.

## Apertura DWG

Se **Griglia XY** è attiva quando apri un DWG dalla riga di comando, la nuova vista mostra il reticolo. La griglia segue zoom e spostamenti anche per disegni lontani dall'origine. Quando riduci lo zoom, le linee visibili si diradano a multipli del passo di snap.

Il comando `DWG` avvia **GNU LibreDWG 0.15** in locale, converte una copia temporanea in DXF e apre il risultato in un nuovo documento FreeCAD. Il motore di importazione DXF può mostrare le opzioni di importazione di FreeCAD. Il bottone **Apri DWG** usa lo stesso percorso.

L'add-on usa `dwg2dxf.exe` incluso quando FreeCAD non trova già un eseguibile LibreDWG configurato. Per usare lo stesso eseguibile anche con **File → Apri**, seleziona **LibreDWG** in **Preferenze → Import/Export → DWG** e indica `vendor/libredwg/dwg2dxf.exe` nella cartella dell'add-on.

Il flusso è pensato per il 2D. La conversione DXF può perdere entità, in particolare solidi DWG 3D e oggetti applicativi. Salva il risultato come `.FCStd` per continuare a lavorarci in FreeCAD.

LibreDWG è eseguito come programma separato e usa GNU libiconv 1.18. Le licenze sono in `vendor/libredwg/` e i sorgenti corrispondenti in `vendor/corresponding-source/`. [Release LibreDWG 0.15](https://github.com/LibreDWG/libredwg/releases/tag/0.15) · [Release GNU libiconv 1.18](https://lists.gnu.org/archive/html/info-gnu/2024-12/msg00004.html)
