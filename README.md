# Disegno a comandi per FreeCAD

Versione 0.8.24 per FreeCAD 26.3 su Windows a 64 bit.

**[Scarica lo ZIP installabile per Windows a 64 bit](https://raw.githubusercontent.com/carusogiuseppecom/freecad-command-line/refs/heads/main/dist/FreeCADCommandLine-0.8.24-win64.zip)**

## Installazione su Windows

1. In FreeCAD 26.3 apri la **Console Python** ed esegui `App.getUserAppDataDir()` per trovare la cartella del tuo profilo. Chiudi FreeCAD.
2. Estrai lo ZIP. Copia la cartella **FreeCADCommandLine** estratta nella sottocartella **Mod** del profilo. Se `Mod` manca, creala. In un’installazione standard puoi incollare `%APPDATA%\FreeCAD\v26-3\Mod` nella barra di Esplora file.
3. Controlla che il file di avvio si trovi direttamente in `Mod\FreeCADCommandLine\InitGui.py`. Per aggiornare una versione precedente, sposta la vecchia cartella fuori da `Mod` prima di copiare quella nuova.
4. Riavvia FreeCAD e scegli **Disegno a comandi** nel selettore degli ambienti di lavoro. Compariranno la riga di comando e la barra **Griglia e snap**.

**Prova rapida.** In un nuovo documento, digita `BOX`, poi `0,0,0`, `10`, `20` e `30`, premendo **Invio** dopo ogni voce. Otterrai un solido di 10 × 20 × 30 mm. Puoi riportare il focus alla riga di comando con `Ctrl+Maiusc+Spazio`.

Lo ZIP include il convertitore DWG di LibreDWG. Alcuni solidi complessi richiedono anche i traduttori di un’installazione locale di AutoCAD per lo scambio DWG/DXF. Per disinstallare l’add-on, chiudi FreeCAD e sposta `FreeCADCommandLine` fuori da `Mod`.

## Lavorare su un assieme

Puoi disegnare, misurare e selezionare facce direttamente sui componenti collegati. Se un giunto impedisce la traslazione o la rotazione richiesta, il comando segnala il blocco e conserva la posa. Per cambiare la posa cinematica usa il giunto nell’ambiente Assembly. Per muovere il componente liberamente puoi disattivare il vincolo che lo controlla. Se una quota è definita da un’espressione, `EDIT` indica la proprietà interessata.

Su un’istanza, una modifica come `PRESSPULL` può creare un solido indipendente nella posa corrente. I giunti dell’assieme continuano a riferirsi al componente originale. Per lavorare su un modello statico puoi modificare una copia dei pezzi nelle loro posizioni globali; per conservare il movimento del meccanismo modifica la definizione del componente e verifica i riferimenti dei giunti.

## Stili della vista 3D

Nell'ambiente **Disegno a comandi**, il pulsante in alto a sinistra nella vista 3D mostra lo stile corrente. Scegli **X-ray** per vedere la geometria interna attraverso le facce esterne, **Wireframe** per vedere gli spigoli o **Shaded** per vedere le superfici ombreggiate. **Shaded con spigoli** mostra insieme superfici e bordi. Per tornare allo stile assegnato a ciascun oggetto, scegli **Standard**.

Le viste aperte dello stesso documento condividono lo stile. Puoi usare stili diversi in due documenti aperti contemporaneamente.

In **X-ray**, durante un comando di disegno o di spostamento, attiva **Snap Lock** e scegli gli agganci nella barra **Griglia e snap**. Puoi agganciare anche la geometria visibile attraverso una faccia trasparente. Il simbolo giallo indica il punto acquisito. Per uno snap perpendicolare indica prima il punto di partenza. Per lo snap alla griglia rendi visibile la griglia XY.

## Disegno e snap

| Comando | Input |
| --- | --- |
| `L` o `LINE` | Clicca i punti o inserisci coordinate XYZ. Per una lunghezza precisa, indica la direzione col mouse e digita i mm. `U` toglie l’ultimo segmento, `C` chiude dopo almeno due segmenti e Invio termina. |
| `C` o `CIRCLE` | Scegli il centro, anche con uno snap. Digita il diametro (predefinito), scegli `R` per il raggio oppure clicca un punto della circonferenza. Puoi cambiare piano prima o dopo il centro. |
| `REC` o `RECTANG` | Primo angolo, lato X e lato Y. Puoi anche cliccare l'angolo opposto. |
| `RECREG` | Disegna una regione rettangolare. Clicca due angoli opposti oppure indica il primo angolo e le due misure. |
| `POLYREG` | Clicca i vertici della regione nell’ordine desiderato. Digita `C` e premi Invio per chiudere il contorno e creare la faccia. |
| `BOX` | Primo angolo, angolo opposto della faccia di base e profondità lungo il terzo asse. Puoi confermare ciascuna fase con il mouse o inserire le misure in mm. |
| `CYLINDER` o `CILINDRO` | Centro della base, raggio (o `D` per il diametro), altezza. Prima di confermare il raggio, digita `XY`, `XZ` o `YZ` per scegliere il piano della base. |
| `CONE` o `CONO` | Centro, raggio di base e altezza. Al prompt dell’altezza scegli `T` per impostare il raggio superiore di un tronco di cono. |
| `SPHERE` o `SFERA` | Centro e raggio, oppure `D` per il diametro. |
| `PYRAMID` o `PIRAMIDE` | Centro, raggio fino a un vertice della base e altezza. La base iniziale è quadrata. Con `L` scegli da 3 a 32 lati. |
| `WEDGE` o `CUNEO` | Primo angolo e angolo opposto della base (oppure i due lati), poi altezza. |
| `TORUS` o `TORO` | Centro, raggio della circonferenza centrale e raggio del tubo. |
| `POLYSOLID` | Disegna una parete lungo una spezzata. `H` imposta l’altezza, `W` la larghezza e `J` l’allineamento. Invio crea il solido, `C` chiude il percorso. |
| `REGION` o `REG` | Seleziona i contorni chiusi, poi premi Invio. |
| `EXTRUDE` o `EXT` | Seleziona una o più regioni e conferma con Invio. Muovi il mouse per vedere l’estrusione e clicca per crearla, oppure digita l’altezza in mm e premi Invio. |
| `EDIT` | Seleziona un oggetto e premi **EDIT** nella barra **Modifica geometria**, oppure digita `EDIT` e clicca l’oggetto. Modifica le quote in mm e conferma con **Invio**. Per gli oggetti senza quote riconosciute il comando apre la scheda **Dati** di FreeCAD. |
| `PRESSPULL` | Clicca una faccia piana. Digita la distanza con segno in mm oppure clicca, anche con uno snap. |
| `SUBTRACT` o `SU` | Seleziona la base e premi Invio. Seleziona gli oggetti da sottrarre e premi Invio. Funziona su solidi o su regioni complanari. |
| `SLICE` | Seleziona un solido e digita `XY`, `XZ` o `YZ` per posizionare un piano di taglio. Puoi anche usare una regione piana. |
| `COPYFACE` | Seleziona una o più facce. Premi Invio al prompt del punto base per copiarle sul posto, oppure indica punto base e destinazione. |
| `EXPLODE` o `X` | Scompone gli oggetti selezionati in elementi indipendenti. Un solido produce facce, una regione o una spezzata produce bordi, un composto produce i suoi componenti diretti. |
| `UNION` o `UNI` | Seleziona almeno due solidi oppure contorni chiusi o regioni sullo stesso piano, poi premi Invio. |
| `FILLET` o `F` | Seleziona due bordi di un profilo 2D oppure uno o più spigoli dello stesso solido. Al prompt del raggio digita una misura in mm, oppure premi Invio per usare quella proposta. Il valore iniziale è 1 mm. Puoi scegliere esplicitamente `FILLET2D` o `FILLETEDGE`. |
| `TRIM` o `TR` | Seleziona i contorni di taglio e premi Invio. Clicca sul tratto dell'altro oggetto da eliminare e premi Invio. |
| `MOVE` o `M` | Clicca il punto dell'oggetto da afferrare, poi la destinazione. Per spostare più pezzi, selezionali con Alt+clic o Ctrl+clic, premi Invio e indica punto base e destinazione. |
| `GROUP` | Seleziona almeno due oggetti con Alt+clic o Ctrl+clic e digita `GROUP`. Se avvii prima il comando, premi Invio dopo aver scelto gli oggetti. |
| `UNGROUP` | Seleziona un membro o il gruppo nell’albero e digita `UNGROUP`. Gli oggetti tornano selezionabili singolarmente. |
| `SCALE` o `SC` | Seleziona un oggetto, indica il punto base e digita il fattore di scala. Puoi anche spostare il mouse e cliccare per confermare l’anteprima. |
| `3DROTATE` | Seleziona gli oggetti e premi Invio. Scegli il punto base e l’asse di rotazione, poi indica l’angolo in gradi con il mouse o da tastiera. |
| `MIRROR` o `MI` | Seleziona gli oggetti, conferma e indica due punti dell'asse sul piano XY. Crea una copia speculare. |
| `MIRROR3D` | Seleziona gli oggetti, conferma e definisci un piano con tre punti, oppure digita `XY`, `YZ` o `ZX` per un piano passante per l'origine. |
| `MEA` o `MEASUREGEOM` | Mostra le opzioni di misura. Puoi anche digitare un'opzione insieme al comando, ad esempio `MEA D`. |
| `DWG`, `DXF` | Apre un disegno con geometrie 2D e solidi 3D. Puoi digitare anche il percorso, per esempio `DWG "C:\Disegni\Piastra uno.dwg"`. |
| `EXPORTDXF`, `DXFOUT` | Salva la selezione o l’intero disegno come DXF modificabile in AutoCAD. Accetta anche un percorso tra virgolette. |

Per i punti puoi cliccare nella vista o digitare coordinate sul piano XY, in millimetri. Usa `100,50` per un punto assoluto, `@100,0` per uno spostamento dal punto precedente e `@50<45` per una distanza con angolo in gradi. Usa il punto per i decimali. `Esc` interrompe il comando corrente. Gli eventuali segmenti già creati restano nel disegno. Invio a riga vuota ripete l'ultimo comando di disegno, modellazione o misura.

Nella barra **Griglia e snap**, **Griglia XY** mostra o nasconde la griglia per la vista attiva. In vista dall'alto puoi vederne tutta la superficie. **Snap Lock** attiva gli snap selezionati. I pulsanti successivi controllano griglia, estremità, punto medio, centro, intersezione e perpendicolare. Lo snap alla griglia richiede che la griglia sia visibile. Gli snap si applicano ai punti scelti con il mouse.

Con `LINE` ogni segmento è un oggetto modificabile. Per tracciare un segmento lungo 25 mm, clicca il punto iniziale, sposta il cursore nel verso desiderato, digita `25` e premi **Invio**. Con **F8** puoi seguire uno degli assi. Puoi anche unire direttamente due snap a quote Z diverse.

Con **Orto** spento, dopo il primo punto compaiono **Lunghezza** in mm e **Angolo** in gradi rispetto a +X, in senso antiorario nel piano XY. **Tab** passa da un campo all’altro. Digita una o entrambe le quote e premi **Invio** nel campo per confermare il segmento. I campi vuoti seguono il puntatore. Quando digiti l’angolo, il segmento si sviluppa alla quota Z del punto iniziale. Per esempio, con lunghezza `25` e angolo `330` la linea va verso destra e in basso nella vista dall’alto.

Per portare un segmento esistente a 25 mm, selezionalo, avvia `EDIT` e scrivi `25` in **Lunghezza**. Il primo estremo resta fermo e il secondo si sposta lungo la direzione originale, anche per una linea inclinata in 3D. Su un cilindro puoi scegliere **Raggio** o **Diametro** e modificare anche **Altezza** nella stessa finestra. **Tab** passa al campo successivo, **Esc** annulla e **Ctrl+Z** ripristina le quote dopo la conferma.

Se usi una maniglia gialla di Draft per spostare un estremo, clicca un campo delle coordinate o raggiungilo con **Tab**. Mentre scrivi puoi muovere il mouse senza cambiare i valori. Premi **Invio** per posizionare l’estremo. Per riprendere col mouse, fai un clic nella vista e un secondo clic nel punto di destinazione. Le quote della maniglia seguono le modalità di coordinate e spostamento di Draft.

Con `CIRCLE`, dopo il centro, `20` crea un diametro di 20 mm. Per un raggio di 6,25 mm digita `R`, premi Invio e inserisci `6,25`. Con il mouse il cerchio passa sempre per il punto indicato sul piano del disegno. La riga di comando mostra la misura durante l’anteprima.

Il piano iniziale del cerchio è XY. Digita `XY`, `XZ` o `YZ` (sono ammessi anche `YX`, `ZX`, `ZY`) per scegliere un piano parallelo passante per il centro. Per un piano obliquo, digita `T` e indica tre punti non allineati, oppure digita `F` e clicca l’interno di una faccia piana. Puoi anche preselezionare la faccia prima di avviare `CIRCLE`. Se il centro scelto in precedenza è fuori dal piano definito con `T` o `F`, il comando ti chiede il nuovo centro.

La griglia si vede sullo sfondo con linee sottili e poco contrastate. Le divisioni principali sono leggermente più marcate. I contorni disegnati restano in primo piano anche quando coincidono con una linea della griglia.

## Quote e selezione

### Filtro di selezione

Apri la freccia del pulsante **Filtro di selezione** nella barra **Riga di comando**. In **No Filter**, la modalità iniziale, un clic su un vertice, uno spigolo o una faccia seleziona ed evidenzia l’intero oggetto. Con **Vertex**, **Edge** o **Face** selezioni rispettivamente un vertice, uno spigolo o una faccia. L’icona del pulsante mostra il filtro attivo.

In **Disegno a comandi** è visibile il selettore dell’addon. Il selettore nativo di FreeCAD torna disponibile quando passi a un altro workbench.

Durante la selezione, un clic sinistro sullo sfondo vuoto della vista 3D deseleziona tutti gli oggetti o sottoelementi selezionati nel disegno attivo. Durante un comando che richiede un punto, il clic continua a indicare quel punto.

Le frecce cartesiane hanno priorità sulla geometria visibile sotto il cursore. Puoi prendere lo stelo, la punta o la lettera dell’asse, anche sopra un’altra faccia. La linea guida che attraversa la vista lascia liberi i clic per indicare la destinazione.

Per cambiare il punto base, clicca il quadratino al centro delle frecce e poi un punto della selezione. Con **Snap Lock** puoi agganciare un estremo, un punto medio o un centro. Il pezzo resta fermo e le frecce partono dal nuovo riferimento finché mantieni la selezione. Premi **Esc** durante la scelta per conservare il riferimento precedente.

Con **Snap Lock** attivo puoi usare gli snap anche mentre sposti l’intero oggetto con una freccia. Puoi prendere un riferimento sulla sua posizione di partenza o su un altro pezzo. Lo spostamento usa la coordinata dello snap lungo l’asse scelto.

Con **`SELECTIONCYCLING = 2`** (impostazione iniziale), un clic di selezione che incontra più candidati apre un elenco vicino al cursore. **No Filter** elenca gli oggetti, mentre **Face**, **Edge** e **Vertex** distinguono anche gli elementi dello stesso pezzo. Passa su una voce per evidenziarla e clicca per selezionarla. Puoi anche usare **↑/↓** e **Invio**. **Esc** chiude l’elenco e conserva la selezione, **Nessuno** la svuota. Digita **`SELECTIONCYCLING = 0`** per tornare alla selezione diretta. La preferenza si conserva al riavvio.

Per raccordare due spigoli di un pezzo, scegli **Edge**, clicca il primo e aggiungi il secondo con **Ctrl+clic** o **Alt+clic**, poi avvia `FILLET`. I comandi che chiedono esplicitamente una faccia o uno spigolo possono acquisirli anche in **No Filter**.

### Spostare uno spigolo

Con il filtro **Edge**, seleziona uno spigolo diritto. Clicca o trascina il quadratino sullo spigolo per spostarne i due estremi, anche se è inclinato o collegato a raccordi circolari. Con **Orto** attivo (**F8**) lo spostamento dal quadratino è perpendicolare allo spigolo. Con **Orto** spento segui liberamente il puntatore. Le frecce disponibili permettono di scegliere un asse. Puoi confermare con uno snap oppure indicare il verso e digitare la distanza.

Sollevando uno spigolo superiore di una scatola, la faccia si inclina e il bordo opposto resta fermo. Se la deformazione rende una faccia poligonale non piana, la faccia viene suddivisa per seguire i nuovi bordi. Se lo spigolo raggiunge il bordo opposto e la faccia si annulla, il comando la rimuove quando le facce rimanenti formano un solido chiuso.

### Spostare una faccia, un foro o una cava

Con il filtro **Face**, seleziona le facce e premi **Canc** oppure scegli **Modifica → Elimina facce**. Per eliminare un foro, seleziona la parete cilindrica interna. Il comando richiude il foro quando può ricostruire un solido valido. Puoi usare **Alt+clic** per selezionare più facce o più fori e **Ctrl+Z** per annullare.

Scegli **Face** e clicca una faccia del solido, anche in X-ray. Le frecce **X/Y/Z** appaiono al centro della selezione. Trascina una freccia e rilasciala per confermare. Per una misura precisa, clicca la freccia, indica il verso con il mouse, digita la distanza in millimetri e premi **Invio**. Puoi anche avviare prima `MOVE` e scegliere la faccia durante il comando. **Esc** annulla l’anteprima e **Ctrl+Z** annulla la modifica confermata.

- **Foro** — clicca la parete cilindrica interna e scegli una direzione nel piano di apertura. Il foro cambia posizione mantenendo diametro e profondità.
- **Parete piana** — spostala lungo la normale per estendere o accorciare il pezzo. Sulla parete terminale di una cava questo cambia la lunghezza della cava.
- **Cava intera** — aggiungi le sue pareti laterali con **Alt+clic** o **Ctrl+clic**, scegli una freccia nel piano di apertura e indica lo spostamento. L’ingombro della cava rimane uguale.

Con **Snap Lock** attivo, `MOVE` mostra gli agganci anche con il filtro **Face**, in vista ombreggiata e in X-ray. Passa sul punto desiderato: il simbolo diventa giallo e accanto al cursore compare **Centro**, **Punto medio** o **Estremità**. Puoi usare gli spigoli dello stesso pezzo e quelli di altri oggetti. Se attivi singole modalità nella barra degli snap, vedrai gli agganci corrispondenti.

Per allineare un foro a una cava lungo X, seleziona la parete cilindrica, clicca la freccia **X**, passa sullo spigolo della cava e clicca quando appare **Punto medio**. Funziona anche trascinando la freccia fino allo snap. Il centro del foro assume la coordinata X del punto agganciato. Per un movimento libero, avvia `MOVE`, passa sulla parete del foro, clicca **Centro** come punto base e poi lo snap di destinazione. Se il riferimento è più alto o più basso, il foro si sposta nel piano di apertura e conserva la profondità.

La traslazione del foro o della cava richiede un’apertura a sezione costante su una faccia piana. Sono supportate aperture passanti e cieche con fondo piano. Se la nuova posizione attraversa il bordo del pezzo o intercetta un’altra apertura, il comando segnala il problema. I solidi semplici importati vengono modificati sullo stesso oggetto. Per primitive parametriche e Body viene creato un risultato di modifica diretta e l’oggetto precedente resta nel documento.

### Gruppi di oggetti

Nella barra **Gruppi**, il pulsante **ACTIVE/DEACTIVATE GROUP** decide cosa seleziona un clic. Quando è premuto, cliccando uno dei pezzi selezioni i membri visibili e selezionabili del suo gruppo. Puoi così spostarli insieme con `MOVE` o con una freccia degli assi. Quando il pulsante è spento puoi scegliere e spostare un solo pezzo. Gli altri mantengono la loro posizione e il gruppo rimane disponibile. Puoi cambiare la stessa impostazione dalla riga di comando con `GROUP ON` o `GROUP OFF`.

Ad esempio, seleziona tre segmenti con **Alt+clic**, esegui `GROUP`, poi clicca un segmento e la freccia **Z** per alzarli insieme. Per aggiungere un quarto segmento, selezionalo insieme a un membro e ripeti `GROUP`. Se gli oggetti provengono da due gruppi, il comando li riunisce. `UNGROUP` scioglie il gruppo anche quando la selezione per gruppi è spenta. I gruppi si salvano nel file **FCStd** e il pulsante ricorda la tua preferenza anche al riavvio.

I filtri **Vertex**, **Edge** e **Face** permettono di selezionare un singolo elemento anche quando la selezione per gruppi è attiva.

### Spostamento

Il cursore nella vista 3D segue gli assi del disegno. X è rosso, Y verde e Z blu. Seleziona un oggetto per mostrare le tre frecce al centro della selezione. Ogni freccia ha una linea guida del suo colore che attraversa la vista in entrambi i versi. Passa su una freccia per evidenziare la sua guida. Cliccala e la guida scelta rimane visibile mentre sposti l’anteprima. Porta il mouse nel verso desiderato e digita una distanza in millimetri, ad esempio `25`, poi premi **Invio**. Puoi anche confermare la posizione con un clic. Se un asse è visto di punta, il cerchio al centro indica uno spostamento in profondità.

Con `MOVE`, passa sull'oggetto e clicca il punto da afferrare. L'anteprima segue il mouse fino al clic di destinazione. Con **Snap Lock** attivo puoi afferrare un vertice o un punto medio e portarlo sul punto evidenziato di un altro oggetto, anche a quota Z diversa. Con un oggetto già selezionato, avvia `MOVE` e scegli prima il punto base. Per uno spostamento libero puoi indicare il verso con il mouse e digitare una distanza usando il punto per i decimali. **F8** vincola il movimento libero a un asse. **Esc** annulla l'anteprima e **Ctrl+Z** annulla uno spostamento confermato.

Per sollevare insieme più segmenti, selezionali e clicca la freccia **Z**. Indica il verso, digita la distanza in millimetri e premi **Invio**. I segmenti ricevono la stessa traslazione. Le lunghezze e i punti di contatto si conservano anche con **Annulla** e **Ripristina**.

Se nella barra degli snap è attivo solo **Snap Lock**, `MOVE` propone vertici, punti medi e centri. Se scegli modalità specifiche nella barra, usa quelle. Il quadrato indica un vertice, il triangolo un punto medio e il cerchio un centro. Il simbolo giallo indica il punto che verrà acquisito con il clic.

### Perpendicolare con MOVE e LINE

Dopo aver scelto il punto base di `MOVE` o il primo punto di `LINE`, passa sul **punto medio** dello spigolo senza cliccare. Allontana il cursore nella direzione perpendicolare. Quando il segmento di anteprima diventa **giallo**, clicca per confermare oppure digita la distanza in millimetri e premi Invio. Se allontani il cursore dalla guida, riprendi il movimento libero. Per l’acquisizione automatica attiva **Snap Lock** e **Punto medio**, oppure lascia attivo solo **Snap Lock**.

Per vincolare la direzione anche con gli snap spenti, premi **P** e clicca la linea o lo spigolo di riferimento. La guida passa per il punto base. Ad esempio, per spostare un cilindro di 15 mm, afferrane il centro, scegli lo spigolo con **P**, indica da quale lato spostarlo e digita `15`. Una distanza negativa inverte il verso. Puoi premere di nuovo **P** per cambiare spigolo. Con `LINE` il vincolo vale per il segmento corrente.

Su uno spigolo condiviso tra facce piane, il comando privilegia una faccia che contiene il punto base entro il suo contorno. In caso di ambiguità preferisce una faccia parallela a XY se visibile di scorcio o dall’alto, poi la faccia più rivolta verso la vista. Puoi così spostare lateralmente un cilindro tenendolo per il centro superiore, anche quando lo spigolo della piastra è a una quota diversa. Su un arco prende la perpendicolare alla tangente nel punto acquisito.

Con `SCALE` seleziona un oggetto e clicca il punto che deve restare fermo. Puoi usare gli snap, ad esempio un vertice, oppure digitare le coordinate. Inserisci `0.5` per dimezzare tutte le dimensioni o `2` per raddoppiarle. Per decidere a vista, muovi il mouse e clicca quando il contorno in anteprima raggiunge la misura desiderata. Il fattore mostrato è il rapporto fra la distanza dal punto base e la distanza di riferimento indicata nella riga di comando.

Per impostare la scala con due lunghezze, dopo il punto base digita `R` e premi **Invio**. Clicca il punto che definisce la misura iniziale, poi il punto che indica la nuova distanza dal punto base. Ad esempio, con un riferimento a 20 mm e una destinazione a 30 mm ottieni un fattore di 1.5. **Esc** annulla l’anteprima e **Ctrl+Z** annulla la scala confermata.

Il risultato è una funzione Part di scala uniforme. L’oggetto originale rimane nell’albero come base nascosta. Per scalare ancora rispetto a un punto preciso, seleziona il risultato e ripeti `SCALE`. Se modifichi direttamente `UniformScale` nel pannello Dati, FreeCAD applica la variazione rispetto all’origine della funzione.

Con `BOX`, clicca il primo angolo e sposta il cursore. Le due quote compaiono accanto ai lati della faccia. Se agganci due angoli con la stessa Z, la base è sul piano XY. Con la stessa Y è su XZ e con la stessa X è su YZ. Anche il primo clic su una faccia piana parallela a uno di questi piani ne suggerisce l'orientamento.

Per cambiare piano durante `BOX`, digita `xy`, `xz` o `yz` e premi **Invio**. Puoi farlo anche mentre modifichi una quota con **Tab** o mentre scegli la profondità. L'anteprima ruota attorno al primo angolo, mantenendo le misure del primo e del secondo lato nel loro ordine. Ad esempio, passando da XZ a XY il secondo lato passa da Z a Y e la profondità passa da Y a Z. Il piano scelto resta attivo per questa box finché ne scegli un altro.

Premi **Tab** per modificare la prima quota e ancora **Tab** per la seconda. Conferma la faccia con un clic o con **Invio**. Compare il campo della terza misura, lungo l'asse perpendicolare alla faccia. Digita la misura e premi **Invio**, oppure sposta il mouse e clicca. Un aggancio a un altro punto ne usa la coordinata lungo l'asse rimasto. Una misura negativa sviluppa il solido nel verso opposto. Con tre misure uguali ottieni un cubo.

Con `REC`, dopo il primo angolo premi **Tab** per aprire i campi delle quote vicino al cursore. **Maiusc+Tab** torna al campo precedente. I campi accettano misure in mm con punto o virgola decimale. Nella riga di comando usa il punto per i decimali del primo lato, perché la virgola separa anche le coordinate.

Nell’ambiente **Disegno a comandi**, tieni premuto **Alt** e clicca gli oggetti da aggiungere alla selezione nella vista 3D o nell’albero del modello. Ripeti **Alt+clic** sullo stesso elemento per toglierlo. Puoi usare anche **Ctrl+clic**. Se avvii prima `MOVE`, tieni premuto Alt fin dal primo clic, componi il gruppo e premi **Invio**. Scegli poi il punto base e la destinazione comuni.

## Regioni

Con `POLYREG` puoi disegnare una faccia di forma libera, anche concava. Scegli il piano XY, XZ o YZ prima del primo vertice (il piano iniziale è XY). Il primo punto fissa la quota del piano. Clicca almeno tre vertici o immetti le coordinate come per `RECREG`. Digita `C` e premi **Invio** per collegare l’ultimo vertice al primo. Puoi estrudere la faccia con `EXTRUDE` oppure usarla per tagliare un solido con `SLICE`. Con `U` togli l’ultimo vertice e puoi correggere anche un contorno incrociato. **Esc** abbandona il profilo in corso.

Con `RECREG` disegni una faccia rettangolare pronta per `EXTRUDE` o `SLICE`. Il piano iniziale è XY. Prima del primo angolo puoi digitare `XZ` o `YZ` e premere Invio per cambiare piano. Clicca il primo angolo, anche con uno snap, poi clicca quello opposto. Puoi anche immettere le due misure con segno o premere **Tab** per modificarle nei campi vicino al cursore. Una coppia di coordinate si riferisce ai due assi del piano scelto. Con tre coordinate X,Y,Z puoi fissare anche la quota del primo angolo. Lunghezza e larghezza restano modificabili nelle proprietà della regione.

Con `REGION` seleziona rettangoli, cerchi, polilinee chiuse oppure linee e archi che si uniscono per chiudere un contorno. Usa `Ctrl` per aggiungere oggetti alla selezione e premi Invio nella vista o nella riga di comando. Ogni contorno piano produce una faccia Part separata che puoi estrudere. Gli oggetti sorgente vengono nascosti e restano disponibili nell'albero del modello. Se il contorno è aperto, si incrocia o si sovrappone al bordo di un altro, puoi correggere la selezione e riprovare.

## Solidi

Il menu a tendina **Primitive solide** nella barra **Profili e solidi** raccoglie BOX, CYLINDER, CONE, SPHERE, PYRAMID, WEDGE, TORUS e POLYSOLID. La base del cilindro passa per il centro scelto ed è parallela a XY per impostazione iniziale. Puoi cambiare piano con `XY`, `XZ` o `YZ` (anche `YX`, `ZX` o `ZY`) e Invio. L’altezza si sviluppa lungo l’asse rimanente. Un valore negativo inverte il verso. Per cono, piramide e cuneo la base è parallela a XY e un’altezza negativa sviluppa il solido verso −Z. Per una parete con `POLYSOLID`, imposta ad esempio `W 4` e `H 20`, clicca i vertici in ordine e premi Invio per ottenere un unico solido.

Con `COPYFACE`, una faccia piana diventa una regione indipendente pronta per `EXTRUDE` o `SLICE`. Una faccia curva diventa una superficie con la sua curvatura. Le copie conservano orientamento, contorni e fori. Puoi traslarle anche digitando uno spostamento come `@0,0,10`. Le facce originali rimangono nel pezzo.

Con `EXPLODE` puoi passare, per esempio, da una box a sei facce distinte, quindi selezionare una di quelle facce ed eseguire di nuovo il comando per ottenerne i quattro bordi. Ogni esecuzione conserva nell’albero la sorgente nascosta. **Ctrl+Z** annulla l’operazione.

Per dividere un solido, selezionalo insieme alla regione di taglio con **Ctrl**, in qualsiasi ordine, e avvia `SLICE`. Puoi anche avviare il comando per primo e confermare ciascuna selezione con **Invio**. Il taglio segue il contorno effettivo della regione, compresi eventuali fori, e deve separare il materiale. Se la regione è troppo piccola o è tangente, puoi sceglierne un'altra. Il comando crea solidi indipendenti e conserva nell'albero il solido e la regione originali, nascosti. **Ctrl+Z** annulla l'intero taglio.

Per il taglio con un piano infinito, seleziona il solido, avvia `SLICE` e digita `XY`, `XZ` o `YZ` (anche `YX`, `ZX` o `ZY`). Puoi scegliere il piano anche prima del solido con `SLICE XZ`, poi selezionare il solido e premere **Invio**. L’anteprima segue il cursore. Attiva **Snap Lock** e clicca un punto sul solido o su un altro pezzo per impostare la quota. Puoi anche digitare direttamente la quota lungo l’asse perpendicolare, per esempio `55` per un piano XZ a Y = 55 mm. Il piano divide il solido e l’anteprima scompare al termine.

Ad esempio, per dividere a metà una box da 20 × 10 × 12 mm posta all'origine, avvia `RECREG` sul piano XY, digita `-2,-2,6` come primo angolo, poi `24` e `14` come lati. Seleziona la box e la regione e digita `SLICE`. Ottieni due solidi alti 6 mm.

Con `PRESSPULL` puoi anche partire da una faccia già selezionata. Su un solido, `8` aggiunge 8 mm di materiale lungo la normale uscente della faccia e `-3` ne asporta 3 mm. Il contorno in anteprima comprende gli eventuali fori. Su una regione piana entrambi i segni creano un solido, ciascuno nel proprio verso. Il risultato è una forma statica e l’oggetto di partenza rimane nell’albero. **Esc** annulla l’anteprima e **Ctrl+Z** annulla un’operazione confermata.

Con **Snap Lock** attivo puoi allineare la faccia a un punto dello stesso pezzo o di un altro oggetto, anche in X-ray. Il contorno in anteprima e la distanza mostrata seguono lo snap lungo la normale alla faccia. Ad esempio, agganciando un vertice di un altro pezzo mentre sposti una faccia orizzontale, la faccia raggiunge la quota Z del vertice.

Con `3DROTATE` ruoti gli oggetti interi. Premi Invio al prompt del punto base per usare il centro della selezione, oppure clicca un punto o digitane le coordinate. Scegli un anello o digita `X`, `Y` o `Z`. Gli angoli positivi seguono la regola della mano destra. Per ruotare di un quarto di giro attorno alla verticale nell’altro verso, scegli `Z` e inserisci `-90`. Con il mouse puoi trascinare un anello oppure cliccarlo, indicare un punto di riferimento e poi il punto finale. Per una rotazione libera in 3D, digita `LIBERA` o usa l’anello esterno tratteggiato.

I raccordi 2D e 3D condividono l'ultimo raggio applicato con successo. Il valore viene salvato nelle preferenze personali e riproposto anche dopo il riavvio di FreeCAD.

Con le regioni già selezionate, avvia `EXTRUDE` per passare direttamente all’altezza. Muovi il mouse nella vista per vedere l’anteprima del solido, compresi gli eventuali fori. Ogni regione si estrude lungo la propria normale. Per una regione orizzontale, un’altezza positiva va verso +Z e una negativa verso −Z. In vista dall’alto, muovi il mouse verso l’alto o il basso per regolare la quota.

Puoi confermare l’anteprima con un clic o digitare subito l’altezza nella riga di comando, che mantiene il focus. Ad esempio, digita `-7,5` e premi **Invio** per estrudere di 7,5 mm nel verso opposto. Mentre scrivi, l’anteprima segue il valore digitato. Cancella il valore per tornare al mouse. **Esc** annulla l’anteprima. Dopo la conferma il solido conserva la regione come base e puoi modificarne la lunghezza nelle proprietà dell’estrusione.

Con `SUBTRACT` puoi scegliere il solido di partenza prima di avviare il comando. Usa `Ctrl` per aggiungere più solidi da sottrarre. Con `FILLET` puoi anche partire da spigoli già selezionati. Usa il punto o la virgola per i decimali del raggio. I solidi sorgente restano nell'albero del modello come oggetti nascosti. La sottrazione e il raccordo 3D di solidi alla radice del documento o nello stesso contenitore Part sono parametrici. La sottrazione fra contenitori diversi, la sottrazione planare, il raccordo 2D e il taglio con `TRIM` producono forme statiche.

Con **Orto (F8)** attivo, `3DROTATE` aggancia l’angolo al multiplo di **90°** più vicino, sia con il mouse sia da tastiera. Ad esempio, `70` diventa `90°` e `-135` diventa `-180°`. In modalità `LIBERA` lo scatto si applica all’angolo attorno all’asse indicato dal gesto. Puoi premere **F8** durante l’anteprima per passare dagli scatti alla rotazione continua e viceversa prima di confermare.

## Orbita

Nella vista 3D tieni premuto **Maiusc** e trascina con il pulsante centrale della rotellina. Il trascinamento orizzontale gira attorno all'asse Z del disegno. Quello verticale inclina la vista attorno all'asse orizzontale dello schermo. L’orbita usa il centro dell’oggetto sotto il puntatore all’inizio del trascinamento. Sullo sfondo o sulla griglia, il centro segue la selezione o, a selezione vuota, la geometria visibile.

Con lo stile di navigazione **CAD**, trascina con il pulsante centrale per il pan e gira la rotellina per lo zoom. Puoi usarli anche mentre scegli i punti di un disegno.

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

## Esportazione DXF per AutoCAD

Per esportare **tutto il modello**, deseleziona gli oggetti e digita `EXPORTDXF`. Per esportarne **solo alcuni**, selezionali prima del comando. Scegli il percorso e premi **Salva**. Puoi anche usare il pulsante **Esporta DXF modificabile 2D + 3D** nel workbench o, per una selezione, il filtro omonimo in **File → Esporta**.

Il file è un DXF AutoCAD 2010 in millimetri. I solidi del modello diventano entità `3DSOLID` modificabili con i comandi solidi di AutoCAD. Le regioni planari supportate rimangono regioni, le linee e le curve restano entità di disegno. I layer mantengono i nomi e lo stato acceso/spento. Conserva il file `.FCStd` per ritrovare parametri, vincoli e cronologia delle operazioni in FreeCAD.

L’esportatore integrato gestisce i solidi analitici supportati, tra cui scatole e cilindri, anche senza AutoCAD. Per solidi con superfici o bordi più complessi può usare il traduttore STEP e Core Console di un’installazione locale di AutoCAD per Windows. Il destinatario apre direttamente il DXF. Se manca il traduttore richiesto o una geometria non è supportata, il comando segnala l’errore e conserva il file di destinazione precedente.

## Apertura e importazione DWG e DXF

Se **Griglia XY** è attiva quando apri un DWG dalla riga di comando, la nuova vista mostra il reticolo. La griglia segue zoom e spostamenti anche per disegni lontani dall'origine. Quando riduci lo zoom, le linee visibili si diradano a multipli del passo di snap.

Per aprire un disegno usa il pulsante **Apri DWG/DXF** oppure digita `DWG` o `DXF`. Da **File → Apri** scegli il filtro **Disegno a comandi DWG/DXF 2D + 3D**. Lo stesso filtro in **File → Importa** aggiunge la geometria al documento corrente. Salva il risultato come `.FCStd` per continuare a lavorarci.

Per i DWG, LibreDWG converte una copia temporanea in DXF. Il lettore usa il convertitore LibreDWG configurato nelle preferenze DWG oppure quello incluso. Per i DXF legge direttamente il disegno, in formato testo o binario. Il motore DXF di FreeCAD importa la geometria 2D. Il lettore ACIS incluso ricostruisce le entità `3DSOLID` come solidi Part separati, comprese le istanze di blocchi con le loro trasformazioni.

Alcuni DWG complessi producono un DXF con le voci dei solidi ma privo dei dati geometrici corrispondenti. L’add-on verifica i dati 3D del modello prima di aprirlo. Se LibreDWG li ha omessi e sul PC Windows è installato AutoCAD con Core Console, l’add-on ripete la conversione in locale su una copia temporanea, con un profilo isolato. Se Core Console non è disponibile, puoi esportare il DWG originale come **DXF 2013 o successivo** con un CAD che conservi i solidi e aprire il DXF risultante. Per i disegni grandi, FreeCAD mostra l’avanzamento della ricostruzione delle entità 3D.

Il lettore 3D supporta corpi chiusi descritti con dati SAT o SAB. Se riconosce un’entità ACIS che non può ricostruire, segnala il tipo e l’identificativo dell’entità e interrompe l’importazione. Tra i casi esclusi ci sono superfici ACIS aperte, entità `REGION` e alcune geometrie definite da formule. Gli oggetti specializzati delle applicazioni CAD e i riferimenti esterni dipendono dai dati presenti nel file. [Sorgenti e licenze del lettore ACIS](cad_command_line/_inventorloader/NOTICE.md)

LibreDWG è eseguito come programma separato e usa GNU libiconv 1.18. Le licenze sono in `vendor/libredwg/` e i sorgenti corrispondenti in `vendor/corresponding-source/`. [Release LibreDWG 0.15](https://github.com/LibreDWG/libredwg/releases/tag/0.15) · [Release GNU libiconv 1.18](https://lists.gnu.org/archive/html/info-gnu/2024-12/msg00004.html)
