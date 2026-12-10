# Collaudo dei comandi su AssemblyExample

**FreeCAD 26.3 · Windows 64 bit · add-on 0.8.24 · 10 dicembre 2026**

Il file distribuito da FreeCAD rappresenta il braccio di una macchina movimento terra. Contiene 13 definizioni `Part::Feature`, 13 istanze `App::Link` e 17 giunti, compreso il fissaggio. Abbiamo aperto copie del file, verificato forme e posizioni nel sistema di coordinate globale e ripetuto i casi di trasformazione dopo il ricalcolo e la riapertura. Le prove di modellazione controllano anche i riferimenti dei giunti, le definizioni dei pezzi e il codice restituito dal solver. L’hash SHA-256 dell’esempio utilizzato è `65f32e1788cdc34d76f2b3d67ada3ff9faa02b1e1f36c1fa6ef7af4b302e5939`.

## Cosa funziona

| Gruppo di prove sulla versione installata | Esito |
|---|---|
| Disegno, misure e messaggi nella riga di comando | 24 verifiche riuscite |
| Navigazione, vista e snap | 8 verifiche riuscite e 1 limite di Draft |
| Modellazione | 20 verifiche riuscite e 6 casi con limiti geometrici o topologici |
| Trasformazioni e copia indipendente | 20 verifiche riuscite, 8 movimenti bloccati correttamente e 3 casi EDIT con quote indisponibili |
| Diagnosi dei vincoli | 13 verifiche riuscite, compresi i giunti sospesi e il movimento lungo un asse libero |
| DWG e DXF | 7 verifiche riuscite |

| Prova | Risultato osservato |
|---|---|
| LINE, CIRCLE, REC, RECREG, POLYREG | Eseguiti dalla riga di comando, con verifica di lunghezza, area o coordinate. La linea parte da un vertice reale del perno. |
| BOX, CYLINDER, CONE, SPHERE, PYRAMID, WEDGE, TORUS, POLYSOLID | Tutte le primitive producono un solido valido del volume previsto. |
| MEA | Verificate distanza 3D, raggio, angolo, area di faccia e di poligono, volume e misura rapida su geometria visibile. Il perno misura 20 mm di diametro. |
| Navigazione, vista e selezione | Verificati orbita orizzontale e verticale con Maiusc e tasto centrale, pan, zoom, otto stili, griglia, F8, filtri No Filter/Vertex/Edge/Face, frecce XYZ e selezione ciclica fra quattro facce sovrapposte. |
| Snap | Estremità, punto medio e centro acquisiti sul componente Bucket in ombreggiata e X-ray. Verificati anche griglia e perpendicolare, sia automatica sia con P. |
| REGION, EXTRUDE, COPYFACE, PRESSPULL, EXPLODE, SLICE, SUBTRACT, UNION 3D | Verificati su istanze native o su profili ricavati dai componenti. L’estrusione di una corona inclinata conserva il foro. SLICE divide il perno in due pezzi da 15 707,963 mm³. |
| FILLET2D, FILLETEDGE e TRIM | Controllate la variazione di area/volume e la posizione finale. TRIM mantiene i frammenti nella corretta posizione anche su un bordo inclinato con due taglienti. |
| MOVE, 3DROTATE, SCALE, MIRROR, MIRROR3D, GROUP e UNGROUP | Confrontati istanze mobili, componenti vincolati e pezzi indipendenti. Specchio e centro di rotazione sono stati verificati anche dopo una rotazione di 30° e una traslazione dell’intero assieme. |
| EDIT | Le quote riconosciute restano editabili. Con l’altezza di un cilindro guidata da una formula, EDIT segnala Height e permette di cambiare il raggio. I solidi complessi dell’esempio espongono le proprietà disponibili nella scheda Dati. |
| EXPORTDXF, DXF, DWG | L’intero assieme esportato contiene 13 entità 3DSOLID. Alla riapertura sono validi tutti i solidi, con volumi entro una tolleranza relativa di 0,00001 e scarto massimo del baricentro di 0,000024 mm. Verificato anche il ciclo del singolo perno, incluso un DWG generato dal perno nella sua posizione d’assieme. Sei componenti con spline hanno utilizzato il traduttore AutoCAD locale. |

## Errori individuati e corretti

| Sintomo | Causa e verifica della correzione |
|---|---|
| Maiusc + rotellina genera l’eccezione `new_SbBox3f` | I tre assi e i tre piani dell’origine hanno estensioni OCC fino a ±10¹⁰⁰ mm. Il calcolo del pivot ora verifica la visibilità nella gerarchia e scarta le estensioni che Coin non può rappresentare. |
| MOVE dichiara completato uno spostamento che il solver corregge | Il workbench verifica la posa richiesta mentre la transazione è ancora aperta. Nel caso del braccio, il comando ha annullato il tentativo e ripristinato tutti i 13 componenti. Il link libero si sposta di 5 mm. |
| MIRROR e MIRROR3D producono una copia lontana dalla posizione attesa | Mancava la trasformazione del contenitore su una istanza. Confrontando i centri in coordinate globali, l’errore nella prova è sceso da 119,523 mm a meno di 10⁻⁹ mm. |
| TRIM sposta il residuo di un bordo inclinato | Open CASCADE restituisce i segmenti divisi nel sistema locale. I frammenti vengono riportati nel sistema del disegno prima di identificare il tratto cliccato. |
| Il DXF dell’assieme contiene 26 solidi | Venivano esportati sia la forma aggregata di Assembly sia le sue istanze. È verificato anche il caso in cui si selezionano insieme il contenitore e un suo membro. |
| Il DXF riaperto altera la benna | Una superficie toroidale specchiata aveva verso invertito nella scrittura ACIS. Il test confronta area, volume e baricentro; per la benna lo scarto del baricentro è sceso da 0,467 mm a circa 0,000000003 mm. |

## Quando serve una copia indipendente

- **Avvisi sui vincoli.** Provando a spostare il perno dalla riga di comando, appare «BasePin001 è fissato da “GroundedJoint”». Per il braccio vengono elencati i giunti attivi collegati. La prova verifica che un giunto soppresso scompaia dall’elenco, che i 13 componenti tornino alla posa precedente e che un’espressione su X lasci libero un movimento lungo Y. Una proprietà in sola lettura o un aggancio al supporto riceve un messaggio specifico.
- **Per mantenere la cinematica**, lavora sull’assieme nativo. Per cambiare una posa imposta il giunto oppure disattiva il vincolo responsabile dello spostamento impedito. Un risultato geometrico derivato può essere valido e rimanere fermo quando l’istanza cambia posa: nel test, dopo una rotazione di 4°, il componente originale si è spostato di 11,008 mm, il risultato di PRESSPULL di 0 mm.
- **Per modificare una sola posa**, una copia con 13 solidi indipendenti è sufficiente. La prova verifica vertici globali e volumi anche dopo il salvataggio e la riapertura. La copia contiene i pezzi disposti come nell’assieme; la cinematica e le relazioni fra istanze appartengono al file originale. Questa operazione può diventare un comando opzionale nello stesso workbench.
- **Lo snap Intersezione di Draft** ignora lo spigolo di un `App::Link` già memorizzato come riferimento. Lo stesso bordo in un `Part::Feature` restituisce l’intersezione corretta. Il limite è stato riprodotto nel calcolo dello snap nativo.
- **MOVE di un foro** funziona su `BucketLink2` per uno spostamento di 0,25 mm. Su `StickCylinderOuter` il riempimento del vecchio foro non supera il controllo sul volume, anche su un pezzo indipendente. In questo caso togliere i giunti non modifica l’esito.
- **UNION 2D ed EXTRUDE** possono conservare suddivisioni interne fra profili complanari contigui o sovrapposti. Due rettangoli sovrapposti danno l’area corretta di 360 mm², ma l’estrusione di 2 mm produce tre solidi adiacenti. Per un risultato planare a faccia singola ottenuto da profili in contenitori diversi, il percorso verificato è `COPYFACE` sulla faccia risultante, poi `EXTRUDE`. L’anello della prova produce così un solido da 402,124 mm³ con il foro aperto.

## Ripetere il collaudo

Da PowerShell, con il repository come directory corrente, eseguire:

```powershell
.\tests\assembly_qa\run.ps1
```

Il runner usa un nuovo profilo temporaneo di FreeCAD per ogni suite, scrive i report JSON nel percorso stampato e genera la copia indipendente nella sottocartella `transforms`. `-Suite navigation` esegue soltanto le prove della vista. `-FreeCAD` e `-AddonRoot` permettono di scegliere l’eseguibile e la copia dell’add-on da verificare. Le prove di scambio utilizzano i traduttori CAD installati sulla macchina.

Le prove di disegno e misura attraversano il pannello comandi. La navigazione usa eventi della vista e, per alcuni snap, i metodi del calcolo nativo. Le prove di modellazione e trasformazione invocano le operazioni dell’add-on con la selezione FreeCAD reale o con gli oggetti scelti dal test. I risultati si riferiscono a queste geometrie e a questi percorsi di input.
