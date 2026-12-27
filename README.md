# VKMPD · motorbediening voor AQMD3605BLS-B2

Met deze app bedien je een AQMD3605BLS-B2-driver vanaf een Windows-pc, via een
USB-RS485-adapter. De app kan:

- de motor naar een positie laten bewegen, stoppen en de noodrem geven;
- positie, snelheid, stroom en driverstatus live tonen, ook in een grafiek;
- snelheid, versnelling, vertraging, PID, houdstroom en eindschakelaars instellen;
- de motor beveiligen met stroomgrenzen en stoptijden;
- een nieuwe motor inleren;
- alle instellingen in de driver opslaan en back-ups maken en terugzetten;
- losse Modbus-registers lezen en schrijven.

De interface heeft twee modi. **Operator** is voor het bedienen van de motor, **Admin** heeft ook alle
instellingen.

## Installeren en starten

1. Installeer Python 3.10 of nieuwer.
2. Open PowerShell in deze map.
3. Voer uit:

   ```powershell
   py -m pip install -r requirements.txt
   py motor_app.py
   ```

Bij het starten controleert de app zelf de pakketten uit `requirements.txt`. Ontbreekt
er een pakket, dan vraagt de app of pip het wil installeren met dezelfde Python-versie.
Daarvoor is een internetverbinding nodig. Als je installatie weigert, toont de app het
commando om de pakketten later handmatig te installeren.

De vorige interface (Tkinter) zit nog in de projectmap. Je start haar met `py motor_app.py --tk`.

De handleiding voor gebruikers staat in `docs/handleiding.html` en als pdf bij de release.

## Projectbestanden

- `motor_app.py` controleert de pakketten en start de app.
- `interface/` bevat het scherm in PySide6. `session.py` verbindt het scherm met de driver, elke pagina
  heeft een eigen bestand en `style.py` bevat alle kleuren.
- `app_settings.py` bewaart de pincode, de startmodus en de positielimiet in het Windows-register.
- `docs/` bevat de handleiding en de schermafbeeldingen.
- `licenses/` bevat de licenties van Qt, Python en pySerial.
- `tk_app.py` bevat de vorige interface.
- `app_logic.py` bevat berekeningen, invoercontrole en statusteksten.
- `driver_tasks.py` bevat complete taken, zoals verbinden en een back-up terugzetten.
- `motor_learning.py` bevat de stappen van het inleren.
- `driver_worker.py` stuurt alle berichten naar de driver vanuit een eigen thread.
- `motor_controller.py` bevat Modbus-communicatie, positieomrekening en de bewegingslimieten.
- `driver_settings.py` bevat de lijst met driverinstellingen en de opslag van back-ups.
- `requirements.txt` bevat de externe Python-pakketten.
- `tests/` bevat de gesimuleerde driver en de automatische tests.
- `motor_app.spec` en `build_windows.ps1` maken de `.exe`.
- `CODEX_HANDOFF.md` bevat achtergrond voor wie aan de code verder werkt.

## Operator en Admin

Bovenin wissel je tussen **Operator** en **Admin**. **Stop** en **Noodrem** staan in beide modi altijd
in beeld en blijven werken als er een melding of vraag openstaat.

- Admin vraagt een pincode van vier cijfers. De eerste keer kies je die zelf. Op de pagina **Verbinding**
  kun je de pincode wijzigen of uitzetten, en kiezen of de app in Operator start.
- In Operator zoekt **Verbinden** zelf de driver op alle COM-poorten.
- In Operator zie je de as op een grote wijzerplaat. Je beweegt met stappen van 15° of 90°, naar een
  positie of terug naar nul. Druk je op een stap terwijl de motor nog beweegt, dan telt die bij het
  doel op. Raakt de motor geblokkeerd, dan legt het scherm uit wat je moet doen. Operator werkt
  altijd in graden en kan het nulpunt niet veranderen.
- In Admin staan op de pagina **Bedienen** de grafiek, de bediening en alle meetwaarden. De grafiek werkt
  als een oscilloscoop: elk signaal heeft een eigen schaal, die boven de grafiek staat. Klik op zo'n
  vak om de lijn te verbergen. Met **Korter** en **Langer** kies je 2 seconden tot 5 minuten, met **Beeld
  vastzetten** kun je rustig kijken terwijl het meten doorgaat.
- Op **Instellingen** staan snelheid, versnelling, PID, nulpunt, positielimiet, houdstroom en
  eindschakelaars. Op **Motorbeveiliging** staan de stroomgrenzen en stoptijden. Een gewijzigd vak krijgt
  een blauwe rand met de oude waarde eronder. Een wijziging werkt pas na **Toepassen**, ook de positielimiet
  en de pulsen per omwenteling. **Lees uit driver** haalt je wijzigingen op die pagina weg.
- **Alles opslaan in driver** bewaart wat nu in de driver geldt, ook na uitschakelen.
- Op **Motor inleren** vink je eerst drie controles aan. **Stop** en **Noodrem** sturen tijdens
  het inleren een stopcommando, maar het is niet zeker dat de driver het inleren dan afbreekt. Houd
  daarom de voedingsschakelaar binnen handbereik. Na een stop blijft de app de status van de driver zelf
  tonen (`0x00E2`). Tot de driver meldt dat hij klaar is, zijn bewegen en een nieuw nulpunt geblokkeerd.
- Op **Back-ups** maak, exporteer, importeer en verwijder je back-ups. **Terugzetten…** toont eerst een
  tabel met alle waarden die veranderen.
- In Admin kies je op de pagina **Verbinding** zelf de poort, en lees of schrijf je registers.
  **Verbreken** kan alleen als de motor stilstaat, omdat je hem daarna niet meer kunt stoppen.

### Pincode vergeten

De pincode en de startmodus staan in het Windows-register, onder
`HKEY_CURRENT_USER\Software\VKMPD\Motorbediening`. De pincode is niet als leesbare tekst opgeslagen,
alleen als gezouten hash. Ben je hem vergeten, verwijder dan de waarde `AdminPin`. De app vraagt daarna om
een nieuwe:

```powershell
Remove-ItemProperty HKCU:\Software\VKMPD\Motorbediening -Name AdminPin
```

De pincode voorkomt dat iemand per ongeluk instellingen verandert. Het is geen sterke beveiliging: wie
op hetzelfde Windows-account werkt, kan hem op deze manier ook verwijderen.

## Bediening

Onder **Modbus-registers** op de pagina **Verbinding** lees of schrijf je een register. Vul een
registeradres en een 16-bit waarde in als decimaal getal of als hexwaarde met `0x`
(bijvoorbeeld `0x0040` en `0x0000`). Met **Lees** lees je het register uit, met **Verstuur** schrijf je
het. Schrijven kan de motor direct laten bewegen of driverinstellingen veranderen; controleer adres en
waarde in de driverhandleiding.

Op **Instellingen** staat **Alarm bij driverfout onderdrukken** voor register `0x0099`. Bij elke
verbinding schrijft de app waarde `1` (alarm onderdrukt). Zet het vinkje uit om waarde `0` te schrijven
en het alarm bij een driverfout actief te laten.

Een snelheid of versnelling boven het getoonde maximum zet de app bij het verlaten van het vak terug
naar het maximum.

Onder **PID-regeling** kies je de snelheidsregeling, de positieregeling of het vasthouden. De app
controleert de bereiken uit de handleiding: snelheids-P 0,001–1, positie-P 0,1–100 en I/D 0,001–1.
PID-waarden beïnvloeden de stabiliteit en beweging; wijzig ze stapsgewijs.

De app scant de aanwezige COM-poorten, probeert per poort de baudrate en zoekt daarna
het slave-adres. Bij een match verbindt de app automatisch. De scan leest alleen
registers en stuurt geen bewegingscommando's. Hij probeert 9600 baud met even en geen
parity, plus 19200 en 115200 baud, met 8 databits en 1 stopbit. Als er geen apparaat
wordt gevonden, controleer de A/B-bedrading, voeding, driverinstelling en slave-ID.
Sluit het meegeleverde configuratieprogramma en andere seriële monitoren eerst af:
Windows laat normaal maar één programma tegelijk dezelfde COM-poort openen.

Valt de USB-adapter tijdens een verbinding weg, dan probeert de app de poort vanzelf opnieuw te openen.
Er wordt dan geen beweging hervat, en je moet het nulpunt opnieuw instellen. Lukt het niet binnen een paar
seconden, dan staat in Operator de knop **Opnieuw verbinden**; in Admin gebruik je **Verbreken** en **Verbinden**.

Als je de COM-poort al weet, vul die dan direct in en kies baudrate, parity en
slave-adres. Klik op **Verbinden** op de pagina **Verbinding** om de volledige scan over te slaan. **Driver
zoeken** doorzoekt alle COM-poorten en verbindt zodra de driver is gevonden. Met **Annuleren** stop je
het zoeken. Tijdens een verbinding is **Driver zoeken** verborgen, omdat zoeken de verbinding verbreekt.

## Driver instellen

- Zet DIP-schakelaar 8 op **ON** voor RS485/Modbus-besturing.
- DIP 1–7 bepalen het slave-adres (1–128); de app probeert deze adressen.
- De driver gebruikt standaard 9600 baud, even parity en 1 stopbit. Baudrate is
  instelbaar in de driver en de scan probeert ook hogere gangbare snelheden.
- Stel de driver en motorstroom in volgens hun handleidingen. De motor is nominaal
  4,8 A; verander stroomlimieten alleen als je weet wat de motor en voeding aankunnen.

## Motor inleren

Een nieuwe motor moet één keer worden ingeleerd, en opnieuw na het omwisselen van motor- of
Hall-draden. Koppel de motor los van de belasting, zorg dat de as vrij kan draaien en
controleer de nominale stroom (register `0x006A`). Vink op **Motor inleren** deze drie punten aan en
klik op **Start inleren**. De app schrijft `0x00E1` = 1, volgt de voortgang via `0x00E2` en `0x00E3`
en controleert daarna register `0x0075`. Andere opdrachten zijn zolang geblokkeerd.

De handleiding vermeldt niet of het resultaat een herstart overleeft en of een stopcommando
het inleren afbreekt. Controleer na een herstart of er nog **Ingeleerd** staat, en houd de
voedingsschakelaar bij de hand.

## Motorbeveiliging, remmen en vasthouden

Bij **Motorbeveiliging** stel je de nominale, maximale en remstroom in (`0x006A`–`0x006C`),
de stoptijd bij blokkering (`0x008E`) en de stoptijd bij verbindingsverlies (`0x0095`). Boven
de 4,8 A van de motor vraagt de app om bevestiging. Met een stoptijd bij verbindingsverlies
stopt de driver de motor als er geen berichten meer komen, bijvoorbeeld door een losse kabel
of een vastgelopen pc. De app blijft daarvoor vaak genoeg berichten sturen, ook als live
verversen uit staat. Reageert het venster van de app zelf 2 seconden niet meer, dan stoppen die
berichten, omdat de stopknop dan ook niet werkt.

Op **Instellingen** stel je de vertraging in (`0x0053` nu, `0x0065` als standaard en zo nodig het
maximum `0x0064`), de houdstroom (`0x0078`) en de werking van de eindschakelaars (`0x0080`).
De houdstroom moet volgens de handleiding lager zijn dan de helft van de nominale stroom; de
app bewaakt dat. Test eindschakelaars eerst met de hand: op **Bedienen** zie je of SQ1 en
SQ2 hoog of laag zijn. De PID-waarden voor het vasthouden (`0x00BA`–`0x00BF`) staan bij
**PID-regeling**, onder **Positie vasthouden**.

**Toepassen** werkt direct, maar geldt tot de driver opnieuw start.

## Instellingen opslaan in de driver

**Alles opslaan in driver** bewaart de huidige motor-, systeem-, PID- en
beveiligingsinstellingen blijvend. Dit gebeurt alleen als je erop klikt en de motor stilstaat.
Een beweging overschrijft de maximale snelheid en versnelling en kan de standaardwaarden verlagen (`0x0062`,
`0x0063`, `0x0066` en `0x0067`). Daarom zet de app die eerst terug: de maximums die je het
laatst hebt toegepast, of anders de waarden die bij het verbinden in de driver stonden. Een standaardwaarde
wordt nooit hoger dan het maximum. Je ziet de maximums in de vraag vooraf. Ook een back-up bevat deze
waarden en niet die van de laatste beweging.
Weigert de driver een groep, dan slaat de app de andere groepen wel op en meldt welke groep ontbreekt.
De geteste AQMD3605BLS-B2 weigert de groep Beveiliging (`0x01D0`), ook al staat die in de handleiding.

## Back-up van driverinstellingen

**Back-up maken** leest de instellingen uit de driver en bewaart ze in het Windows-register
van je eigen account (`HKEY_CURRENT_USER\Software\VKMPD\Motorbediening\Backups`). Er komen dus
geen losse bestanden bij en de back-ups blijven bestaan als je een nieuwe `.exe` gebruikt.
Met **Exporteren…** en **Importeren…** neem je een back-up mee naar een andere pc.

**Terugzetten…** toont eerst wat er verandert. Na je akkoord schrijft de app alleen de
verschillen, leest ze terug en slaat ze blijvend op in de driver. De motor moet stilstaan.
Baudrate, pariteit en de blokkering van instellen via RS485 (`0x0094`) staan wel in de back-up,
maar worden nooit teruggezet, omdat je daarmee de verbinding kunt verliezen. Het slave-adres
stel je in met de DIP-schakelaars. De ingeleerde motorgegevens en de ijkwaarden van de
driver (`0x010A`–`0x010D`) zitten niet in de back-up.

Bij het verbinden zet de app het alarm uit, dus een back-up bevat meestal
**Alarm onderdrukt** = 1.

## Stoppen

**Stop** stuurt een normale stop. **Noodrem** stuurt het noodremcommando van de driver
(register `0x0040` = 1); de maximale remstroom staat in register `0x006C`. Beide werken via
de RS485-verbinding en vervangen dus geen echte noodstop die de voeding uitschakelt.

Beide gaan voor op al het andere: wachtende opdrachten vervallen en een lopende taak stopt
vóór het volgende bericht. De app wacht dus hooguit op één lopend bericht, of tijdens het
verbinden op het afronden daarvan. Antwoordt de driver niet, dan probeert de app het tot drie
keer. Het venster blijft intussen reageren.

## Positie-eenheid en nulpunt

De driver levert de positie als pulstelling. Het aantal pulsen per omwenteling kan
afhangen van de motorconfiguratie. De app start met 24 als aannemelijke waarde voor
een 8-polige motor; kalibreer die waarde door de as precies één omwenteling te draaien
en de positiepulsverandering te meten. Daarna rekent de app pulsen om naar graden,
radialen of rotaties. **Stel dit in voordat je positiecommando's gebruikt.**

De motor beweegt alleen in hele pulsen: bij 24 pulsen per omwenteling zijn dat stappen van
15°. De app rondt een doel af op de dichtstbijzijnde puls en meldt dat. Is een beweging
kleiner dan één stap, dan geeft de app een waarschuwing en verstuurt niets.

Bij elke verbinding wordt de huidige aspositie automatisch nul. Zo gaat de eerste
beweging nooit naar het nulpunt van de eigen pulsteller van de driver. Met **Maak huidige
positie nul** kies je zelf een ander nulpunt. De app schrijft geen nulpunt naar de driver.
Antwoordt de driver een tijd niet, dan kan hij opnieuw zijn gestart en klopt het nulpunt
niet meer. De app blokkeert bewegingen dan tot je het nulpunt opnieuw instelt. Dit wordt
alleen gemerkt zolang live verversen aan staat. In Operator staat dat altijd aan.
Gebruik externe eindschakelaars of mechanische begrenzing waar nodig.

Na verbinden ververst de app de positie standaard elke 100 ms. Je kunt automatisch
verversen uitzetten of de interval instellen tussen 100 en 5000 ms. De keus tussen
graden, radialen en rotaties rekent doelpositie, snelheid en versnelling automatisch om.
De grafiek kan positie, doel, snelheid en stroom tonen. Rotatiesnelheid wordt aangeduid als rps.

De pagina **Bedienen** toont ook of de laatste beweging klaar is (0x0023), of de motor door een
blokkering is gestopt (0x0032), de drivertemperatuur (0x0037) en de niveaus van de
eindschakelaaringangen SQ1 en SQ2 (0x002C en 0x002D). De driver meldt een blokkering
alleen als er een stoptijd bij blokkering is ingesteld (0x008E).

**Bedienen** toont ook actuele motorsnelheid, motorfasestroom en driverstatus.
Snelheid komt uit de Hall-commutatiefrequentie (register 0x0022, met de schaalvlag uit 0x0035) en
8 motorpolen; het snelheidsregister 0x0034 van de driver loopt daarvoor te ver achter. Stroom komt uit
register 0x0021 (0,01 A per stap); foutstatus komt uit 0x0033. Daarnaast toont de app
busspanning (0x0038) en PWM-duty (0x0020, negatief bij achteruit). Er is geen afzonderlijk
back-EMF-register beschreven in de driverhandleiding. De app verwacht 8 motorpolen (0x0073) en
overbrengingsratio 1,0 (0x0074) en toont een melding als de driver iets anders heeft; de app
verandert ze niet automatisch.
De app onthoudt de positielimiet die je het laatst hebt toegepast, ook **Geen limiet**, en gebruikt die weer
bij de volgende start. In Operator staat de grens boven het vak voor de positie. Snelheid en versnelling
onthoudt de app niet.

De softwarematige positielimiet kan symmetrisch (±), apart voor de positieve en
negatieve richting, of op **Geen limiet** worden gezet. Bij de twee limietmodi geldt
de grens vanaf het sessienulpunt en moet het doel binnen de ingestelde grens vallen.
Bij **Geen limiet** controleert de app alleen nog het 32-bit positie-register van de
driver. Gebruik fysieke eindschakelaars of mechanische begrenzing.

De snelheids- en versnellingsvelden zijn de maximumwaarden voor de gesloten-lus
positie-/snelheidsregeling. Snelheid is begrensd op de nominale 3000 rpm van deze
motor. De app start op 18.000°/s (3000 rpm) en 98.302,5°/s²; dat is het maximum van
het acceleratieregister. Een doelcommando past deze waarden ook meteen toe. De motor
is gespecificeerd op 36 V; bij 12 V kan de voeding de werkelijke topsnelheid beperken.
Gebruik fysieke eindschakelaars of mechanische begrenzing waar nodig. Een
positiecommando kan de motor direct laten bewegen; houd de as vrij.

De app gebruikt registeradressen uit de [AQMD3605BLS-B2-handleiding](https://www.tinytronics.nl/product_files/006190_AQMD3605BLS-B2_UM_V0.90.zh-CN.en%20(1).pdf).

## Testen zonder motor

De map `tests` bevat een gesimuleerde driver. Voer alle tests uit met:

```powershell
py -m unittest discover tests
```

Zo start je de app zelf met de gesimuleerde driver; kies daar poort `SIMULATIE`:

```powershell
py tests/run_simulated_app.py
```

De simulatie bewaart back-ups en de pincode apart van de echte app. Met `--tk` start je de vorige
interface.

Op echte motoren zijn getest: verbinden en uitlezen, bewegen op 60 rpm en sneller, draaien met belasting,
Stop en Noodrem, instellingen opslaan en opnieuw verbinden met de echte USB-adapter. Er is getest met een
JK42BLS01 en met andere motoren. Nog niet op een echte motor getest: motor inleren vanuit de app, houdstroom,
eindschakelaars, stoppen bij verbindingsverlies of blokkering en een back-up terugzetten.

De simulatie volgt de handleiding. Hoe de echte driver zich gedraagt waar de handleiding niets
over zegt, kun je er niet mee controleren.

## Windows-app delen als .exe

Je kunt de app als één los `.exe`-bestand delen zonder dat ontvangers Python hoeven te installeren.

1. Op de buildcomputer: open PowerShell in de projectmap en voer `.\build_windows.ps1` uit. De eerste build kan PyInstaller installeren en heeft dan internet nodig.
2. Deel `dist\Modbus-DriverApp.exe`. Dit ene bestand bevat alles wat nodig is; ontvangers hoeven niets uit te pakken of te installeren. Het bestand is ongeveer 28 MB. Het starten duurt iets langer, omdat de app zichzelf eerst uitpakt in een tijdelijke map.
3. Sluit de USB-RS485-adapter aan en kies de juiste COM-poort. De build zelf vereist geen aangesloten driver.

Ontvangers hebben geen Python-installatie nodig. Ze hebben wel Windows, een werkende USB-RS485-adapter/driver en toegang tot de juiste COM-poort nodig. De PyInstaller-build wordt per Windows-computerarchitectuur gemaakt; bouw voor Windows op Windows.

Windows SmartScreen kan een waarschuwing tonen omdat de app niet digitaal is ondertekend en weinig reputatie heeft. Antivirussoftware kan nieuwe, zelfgemaakte uitvoerbare bestanden ook extra controleren of soms ten onrechte blokkeren. Deel de build alleen via een vertrouwd kanaal; ondertekening met een code-signingcertificaat kan waarschuwingen verminderen.

## Licentie van Qt

De interface gebruikt Qt en Qt for Python (PySide6), onder de GNU Lesser General Public License versie 3
(LGPLv3). De app gebruikt ze ongewijzigd. De melding en alle licentieteksten staan in `licenses/`, zitten in
de `.exe` en zijn in de app te lezen: Admin, **Verbinding**, **Licenties van Qt en andere onderdelen**.

Deel je de `.exe`, houd je dan hieraan:

- Laat de licenties in de app zitten.
- Geef de broncode van deze app aan ontvangers die erom vragen. Zij moeten de app met een eigen versie van
  Qt kunnen gebruiken. In één `.exe` kunnen ze Qt niet los vervangen, dus daarvoor starten ze de app vanuit
  de broncode of maken ze een nieuwe build.
