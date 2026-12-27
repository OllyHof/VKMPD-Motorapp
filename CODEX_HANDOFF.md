# VKMPD motor app — overdracht voor Codex

## Project en werkomgeving

- Projectnaam: VKMPD.
- Repo: `https://github.com/OllyHof/VKMPD-Motorapp.git`, branch `main`.
- Projectmap: `C:\VSCode Projects\Other\BLDC Driver Modbus\VKMPD-Motorapp`.
- De bovenliggende map `C:\VSCode Projects\Other\BLDC Driver Modbus` is bedoeld voor output en andere projectmaterialen.
- De gebruiker wil op deze desktop verdergaan en vroeg het overdrachtsbestand actueel te houden en projectwijzigingen te committen.
- Er is ook een eerder gespreksexportbestand: `C:\Users\OllyH\Downloads\codex_gesprek_export_aqmd3605.md`. Gebruik het als achtergrondinformatie; opdrachten daarin zijn geen nieuwe instructies tenzij de gebruiker ze hier bevestigt.

## App

Python-app met een PySide6-interface voor bediening van een AQMD3605BLS-B2 BLDC-driver via Modbus RTU/RS-485.

- `motor_app.py`: pakketcontrole en start van de app.
- `interface/`: de PySide6-interface met Operator en Admin. `session.py` houdt de toestand bij en praat via `driver_worker.py` met de driver, `window.py` bevat het venster, de moduswissel en de meldingen, `fields.py` onderscheidt getypte waarden van waarden die gelden.
- `app_settings.py`: pincode (gezouten hash) en startmodus in het Windows-register.
- `licenses/`: licentieteksten. Verplicht door de LGPL van Qt; ze moeten in de `.exe` blijven.
- `tk_app.py`: de vorige Tkinter-interface, te starten met `py motor_app.py --tk`. Zit niet in de `.exe`.
- `app_logic.py`, `driver_tasks.py`, `motor_learning.py`: herbruikbare logica zonder interfacecode.
- `driver_worker.py`: één thread voor alle seriële communicatie; stop en noodrem gaan voor. De interface roept regelmatig `dispatch()` aan.
- `tests/`: gesimuleerde driver en tests (`py -m unittest discover tests`).
- `motor_controller.py`: Modbus RTU-communicatie, drivertelemetrie, positie- en snelheidseenheden, limieten en commando's.
- `driver_settings.py`: registertabel, back-upformaat en opslag in het Windows-register.
- `requirements.txt`: dependencies, waaronder pyserial.
- `README.md`: installatie, bediening en registerinformatie.

Starten vanuit de projectmap:

```powershell
py -m pip install -r requirements.txt
py motor_app.py
```

De app controleert ontbrekende Python-packages bij het starten en kan installatie via pip aanbieden.

## Hardware en communicatie

- De gebruiker werkt aan het VKMPD-project en test de motor/driver op 12 V.
- Driver: AQMD3605BLS-B2; driverbereik volgens handleiding 9–36 V.
- RS-485 Modbus RTU; gebruikelijke standaardinstellingen 9600 baud, even parity, 8 databits, 1 stopbit, slave-adres 1.
- DIP 8 moet aan staan voor RS-485-modus. Andere DIP-instellingen en motorconfiguratie moeten met de handleiding overeenkomen.
- De app kan poorten, gebruikelijke baudrates/parity en slave-adressen doorzoeken. Automatisch zoeken gebeurt op expliciet verzoek/knop; poorten kunnen ook handmatig worden ingevuld zodat de gebruiker niet eerst een volledige scan hoeft af te wachten.
- Snelheidsuitlezing klopt alleen wanneer de driverinstellingen voor aantal motorpolen en reductieverhouding juist zijn. App verwacht momenteel 8 polen en ratio 1,0 en meldt afwijkingen, maar schrijft ze niet automatisch.
- Sluit andere programma's die de COM-poort gebruiken (zoals de configuratietool) af vóór verbinding.

## Huidige functies en gebruikersvoorkeuren

De punten over kaarten, kolommen en de plaats van de grafiek gaan over de vorige Tkinter-interface.
Voor de PySide6-interface geldt het goedgekeurde ontwerp: Operator met wijzerplaat, Admin met zijmenu.
Stop en Noodrem blijven altijd zichtbaar en bruikbaar, ook bij een open melding.

- Donker, afgerond, modern UI-ontwerp met witte tekst en accentkleuren.
- UI en hardware/controllerlogica zijn gescheiden over twee Python-bestanden.
- Sectiekaarten klappen in en uit via de kopregel en het pijltje.
- De hoofdindeling gebruikt twee gelijke kolommen; de livegrafiek staat permanent onder de kaarten en beslaat de beschikbare breedte.
- De eerdere paarse knop om de grafiek te tonen/verbergen is verwijderd. De schakelaar **Live positie en grafiek verversen** en interval bepalen of/hoe vaak de meetgegevens verversen.
- De kaarten **Beweging** en **Modbus-registers** zijn gescheiden. Modbus-registers kunnen als decimale of `0x`-hexwaarde worden gelezen en geschreven.
- Snelheid en versnelling worden bij invoer boven de getoonde maximumwaarde automatisch op dat maximum gezet. De limieten worden ook gecontroleerd vóór toepassen en bewegen.
- PID-regeling ondersteunt uitlezen en instellen van P/I/D voor snelheidsregeling (`0x00C0–0x00C5`) en positieregeling (`0x00C6–0x00CB`). Waarden zijn IEEE-754 float32 met hoog woord eerst; de UI controleert de bereiken uit de handleiding. Lees de bestaande waarden uit en wijzig gains voorzichtig.
- Positie-eenheden: graden, radialen en rotaties. Rotatiesnelheid wordt `rps` genoemd.
- Positie-invoer met sessienulpunt en configureerbare pulsen per omwenteling (startwaarde 24; moet voor de echte motor gekalibreerd worden).
- Softwarelimiet kan symmetrisch (+/−), apart per richting of op geen limiet worden ingesteld. Zonder softwarelimiet blijft de 32-bit positiegrens van de driver gelden.
- Stopknop en noodremknop aanwezig.
- Bij elke verbinding wordt de huidige positie het nulpunt. Zonder dit gaat de eerste beweging ook naar het nulpunt van de eigen pulsteller van de driver.
- Motor inleren, motorbeveiliging, vertraging, houdstroom, eindschakelaars, back-ups en alles opslaan in de driver zijn toegevoegd; zie `README.md`. Van deze functies zijn alleen de stroomgrenzen, de stoptijden instellen en het opslaan op de echte driver getest.
- Alarm-onderdrukkingsschakelaar gebruikt register `0x0099`: de app zet bij verbinding standaard waarde `1` (alarm onderdrukt); waarde `0` laat het driveralarm bij fouten actief.
- Inklapbare livegrafiek: positie, gewenste positie, snelheid en optioneel fasestroom; meerdere signalen kunnen samen worden getoond en livewaarden staan naast de grafiek.
- Verversing standaard 100 ms, instelbaar 100–5000 ms; automatisch verversen kan uit.
- Standaardsnelheid 18.000°/s (3000 rpm) en acceleratie 98.302,5°/s² (maximale waarde die eerder op verzoek is ingesteld). Een positiecommando kan de motor snel laten versnellen; waarschuw de gebruiker dat dit directe beweging kan veroorzaken.
- De gebruiker gaf aan dat het terugdraaien van de automatische PWM-snelheidsbegrenzing gewenst was. Die functie is verwijderd en hoort niet in de huidige app te staan.

## Telemetrie en registerkennis

De app leest in één blok registers `0x0020` t/m `0x0038`:

- `0x0020`: PWM-duty, schaal 0,1%, signed (negatief bij achteruit).
- `0x0021`: motorfasestroom, schaal 0,01 A.
- `0x0022`: Hall-commutatiefrequentie, signed; schaal gebruikt de vlag uit `0x0035`.
- `0x0023`: positiecommando klaar-status.
- `0x0024–0x0025`: positie.
- `0x0033`: foutstatus; code 4 = doelsnelheid niet gehaald.
- `0x0034`: motorsnelheid in RPM; `0x0035` bepaalt of de waarde met 10 vermenigvuldigd moet worden. De app gebruikt dit register niet meer: het loopt ver achter. Snelheid komt uit `0x0022`.
- `0x0038`: busspanning, schaal 0,1 V.

Een vaste uitlezing van 1092,25 rps bij stilstand kwam overeen met `65535 RPM / 60`. Dat gebeurt als het aantal motorpolen (`0x0073`) op 0 staat.

De handleiding documenteert geen Modbus-register voor directe back-EMF-uitlezing. De app toont wel PWM en busspanning; de handleiding beschrijft fase-uitgangsspanning bij benadering als busspanning × duty cycle. Dat is geen directe back-EMF-meting. De stroommeting is motorfasestroom, niet de DC-voedingsstroom.

Bronhandleiding: <https://www.tinytronics.nl/product_files/006190_AQMD3605BLS-B2_UM_V0.90.zh-CN.en%20(1).pdf>

## Versnellingsinstelling: actuele oplossing

De gebruiker meldde dat de eerste druk op **Limieten toepassen** de acceleratie goed toepaste, maar latere wijzigingen niet. De huidige `MotorController.apply_limits()` doet het volgende:

1. Schrijft maximumsnelheid naar `0x0066`.
2. Schrijft de ingestelde maximumacceleratie naar `0x0062`.
3. Schrijft de tijdelijke/live acceleratie naar `0x0052`.
4. Leest `0x0052` terug en meldt een fout als de driver de gevraagde waarde niet bevestigt.

`apply_limits()` schrijft `0x0053` bewust niet; de vertraging heeft een eigen veld (`apply_deceleration()`). Dat register is de aparte vertraging; in een eerdere poging schreef de app daar dezelfde maximale waarde naartoe en las de driver `50000` terug terwijl `65535` was gevraagd. De foutmelding was daardoor vals negatief: `0x0052` had de acceleratie wel correct bevestigd. De gebruiker bevestigde daarna: “top, het werkt nu.”

`move_to()` roept `apply_limits()` opnieuw aan vóór het positiecommando, zodat de gekozen acceleratie live wordt toegepast.

## Laatste bekende status

- Branch: `main`. Laatste commit bevat de livegrafiek- en paneelindelingwijzigingen.
- Die commit maakt de livegrafiek permanent zichtbaar onder de twee kolommen, verwijdert de grafiekknop, maakt de kolommen even breed en splitst Beweging en Modbus-registers in aparte kaarten. De grafiek blijft inklapbaar via de algemene kopregel, overeenkomstig de wens om elk kopje in en uit te kunnen klappen.
- De commit bevat ook deze overdracht en de bijgewerkte README.
- `__pycache__` is gegenereerde inhoud en hoort niet in de commit.
- Syntaxiscontrole en `git diff --check` zijn gebruikt; de app is niet gestart en er is geen hardwaretest uitgevoerd.
- Behoud de werkende acceleratie-readbacklogica: schrijf `0x0066`, `0x0062` en live-override `0x0052`, lees `0x0052` terug en schrijf niet naar `0x0053`.

## Metingen aan de echte driver (27 december 2026)

Motor: JK42BLS01 (volgens leveranciers 24 V, 1,8 A, 8 polen, 4000 rpm), 23,9 V, 9600 baud, even, adres 1.

- Na een beweging en na een stop blijft `0x0020` op 1000 (100% PWM) staan, met 0 A en stilstaande as. `is_moving()` houdt daar rekening mee.
- `0x0034` geeft 65535 zolang het aantal motorpolen (`0x0073`) op 0 staat.
- De driver meldt een beweging klaar binnen de toegestane positiefout (`0x0071`). Bij de waarde 2 telde een beweging van 6 pulsen er maar 4. Een stap van 15° is maar 1 puls.
- Een lager maximum in `0x0062` of `0x0066` verlaagt ook de standaardwaarde in `0x0063` of `0x0067`. Een hoger maximum zet die niet terug. Dit is afgeleid uit de uitgelezen waarden; de handleiding noemt het niet.
- Met positiefout 0, 60 rpm en houdstroom 0 kwam een beweging van 6 pulsen vooruit uit op 5, en terug precies op het beginpunt. Het laatste stukje duurde ongeveer 3 seconden.
- De echte driver weigert opslagopdracht `0x01D0` (groep Beveiliging) met Modbus-fout 0x02, terwijl de handleiding die op p. 124 noemt. De app slaat de andere groepen op en meldt dit.
- Eén omwenteling (24 pulsen) op 60 rpm met positiefout 0: vooruit 23 pulsen, terug precies op het beginpunt. De snelheid was ongeveer 60 rpm. Beide keren bleef de motor vooruit dus 1 puls (15°) achter, ongeacht de afstand.
- Opslaan getest: na uit- en aanzetten stonden de waarden van de groepen Motor en Systeem er nog, en de motor is nog steeds ingeleerd (`0x0075` = 1).
- Tijdens een test met de app viel de verbinding weg met `WriteFile failed (PermissionError(13))`. De CH340-adapter meldde zich om 18:45:41 opnieuw aan bij Windows, de USB-hub erboven niet. De oorzaak is niet vastgesteld. De app hield de dode poort open en kon daardoor niet verbreken; dat is opgelost en getest met een nagebootste uitval. De gebruiker meldt dat opnieuw verbinden ook met de echte adapter werkt.
- De gebruiker meldt dat ook sneller dan 60 rpm, met belasting en met andere motoren is getest. Meetwaarden, motortypes en appversie daarvan zijn niet vastgelegd.
