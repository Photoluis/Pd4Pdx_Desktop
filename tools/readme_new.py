"""New Year greeting and news of the 11 translated READMEs (make_readmes.py)."""

GREET = {
    'it': '**Buon anno 2027 a tutti i radioamatori e alle loro famiglie!** 73 de IZ7PDX',
    'de': '**Ein gutes neues Jahr 2027 allen Funkamateuren und ihren Familien!** 73 de IZ7PDX',
    'fr': '**Bonne année 2027 à tous les radioamateurs et à leurs familles !** 73 de IZ7PDX',
    'es': '**¡Feliz año 2027 a todos los radioaficionados y a sus familias!** 73 de IZ7PDX',
    'pt': '**Feliz ano de 2027 a todos os radioamadores e às suas famílias!** 73 de IZ7PDX',
    'nl': '**Gelukkig nieuwjaar 2027 aan alle zendamateurs en hun families!** 73 de IZ7PDX',
    'pl': '**Szczęśliwego Nowego Roku 2027 wszystkim krótkofalowcom i ich rodzinom!** 73 de IZ7PDX',
    'cs': '**Šťastný nový rok 2027 všem radioamatérům a jejich rodinám!** 73 de IZ7PDX',
    'ru': '**С Новым 2027 годом всех радиолюбителей и их близких!** 73 de IZ7PDX',
    'ja': '**2027年、すべてのアマチュア無線家とご家族の皆様、明けましておめでとうございます！** 73 de IZ7PDX',
    'zh': '**祝全体业余无线电爱好者及家人 2027 年新年快乐！** 73 de IZ7PDX',
}

NEW = {
    'it': """**Novità 0.79-0.81**

- **STATION**: schema a blocchi animato dall'SDR all'antenna, con potenze, EIRP, guadagno e avvisi; 13 esempi pronti e modelli tuoi. Relè coassiali A-B-C-D e **strumenti di misura** (wattmetri, rosmetri, Bird 43, carichi fittizi, analizzatore di spettro con sonde).
- **STATION CONTROL**: commutatori d'antenna con comandi seriali, **antenna di ogni banda**, relè bistabili, schema dei collegamenti di ogni relè.
- **Moto del rotore** (velocità, verso, allarmi) anche nelle impostazioni del ROTATOR.
- **Schermate** anche con i menu aperti: F12 finestra, F10 menu, F9 tutti i monitor, Maiusc+F12 ogni finestra. HF / VHF+ è ora Maiusc+F9.

> ⚠ Potenze, livelli e SWR dello schema sono **stime dai dati dei blocchi**, non misure. Transverter e sensori di potenza non ancora provati su apparati veri.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novità 0.57-0.78**

- **Bande HF, MF, LF e VLF**, memoria di ogni banda, modo **FT8 · FT4 · FT2** e **voce digitale** RADE di FreeDV.
- **PLUTO+ / LibreSDR in rete**: ricezione a 10 MS/s; trasmissione spenta finché non la abiliti.
- **ROTATOR** in tre pagine: satellite, **stazione a terra** (paesaggio reale, zona di Fresnel, profilo del terreno, QRZ.com) e impostazioni con preset, Luna/Sole, vento e controllo remoto.
- **STATION CONTROL**: relè su porte seriali o su schede ESP32 / ESP8266, sequenza di TX, **transverter** e convertitori con LO e IF.
- **Satelliti**: 60 in elenco, **avvisi dei passaggi sul telefono**, stato AMSAT, livello del **proprio segnale** mentre trasmetti.
- **Radiosonde**, mappa APRS con tracce e percorsi, FSK ID e riduzione del rumore in SSTV.
- **Allineamento delle frequenze** fra gli SDR, spettro di tutta la banda ricevuta, ogni finestra su qualsiasi monitor.

> ⚠ Provati finora **senza RF** o solo in simulazione: TX del PLUTO+, relè e schede PDX STATION, transverter, FT2 e voce digitale in aria. Prima prova su carico fittizio, e raccontaci com'è andata.""",
    'de': """**Neu in 0.79-0.81**

- **STATION**: animiertes Blockschaltbild vom SDR bis zur Antenne mit Leistung, EIRP, Gewinn und Warnungen; 13 fertige Beispiele und eigene Modelle. Koaxrelais A-B-C-D und **Messgeräte** (Wattmeter, SWR-Meter, Bird 43, Dummy Loads, Spektrumanalysator mit Sonden).
- **STATION CONTROL**: Antennenumschalter mit seriellen Befehlen, **Antenne für jedes Band**, bistabile Relais, Anschlussplan für jedes Relais.
- **Rotorbewegung** (Geschwindigkeit, Richtung, Alarme) auch in den ROTATOR-Einstellungen.
- **Screenshots** auch mit offenen Menüs: F12 Fenster, F10 Menü, F9 alle Monitore, Umschalt+F12 jedes Fenster. HF / VHF+ liegt jetzt auf Umschalt+F9.

> ⚠ Leistungen, Pegel und SWR im Schaltbild sind **Schätzungen aus den Blockdaten**, keine Messungen. Transverter und Leistungssensoren noch nicht an echten Geräten getestet.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Neu in 0.57-0.78**

- **HF-, MF-, LF- und VLF-Bänder**, Speicher für jedes Band, Betriebsart **FT8 · FT4 · FT2** und **digitale Sprache** (RADE von FreeDV).
- **PLUTO+ / LibreSDR im Netzwerk**: Empfang mit 10 MS/s; Senden ist aus, bis Sie es freigeben.
- **ROTATOR** mit drei Seiten: Satellit, **Bodenstation** (echte Landschaft, Fresnelzone, Geländeprofil, QRZ.com) und Einstellungen mit Presets, Mond/Sonne, Wind und Fernsteuerung.
- **STATION CONTROL**: Relais an seriellen Ports oder ESP32- / ESP8266-Boards, Sendesequenz, **Transverter** und Konverter mit LO und ZF.
- **Satelliten**: 60 in der Liste, **Überflug-Alarme aufs Telefon**, AMSAT-Status, Pegel des **eigenen Signals** beim Senden.
- **Radiosonden**, APRS-Karte mit Spuren und Wegen, FSK-ID und Rauschminderung in SSTV.
- **Frequenzabgleich** zwischen den SDR, Spektrum der ganzen empfangenen Bandbreite, jedes Fenster auf jedem Monitor.

> ⚠ Bisher **ohne HF** oder nur simuliert getestet: PLUTO+ TX, Relais und PDX-STATION-Boards, Transverter, FT2 und digitale Sprache auf Sendung. Erster Versuch an einer Dummy Load, und bitte berichten.""",
    'fr': """**Nouveautés 0.79-0.81**

- **STATION**: schéma-bloc animé du SDR à l'antenne, avec puissances, PIRE, gain et avertissements ; 13 exemples prêts et vos propres modèles. Relais coaxiaux A-B-C-D et **instruments de mesure** (wattmètres, ROS-mètres, Bird 43, charges fictives, analyseur de spectre avec sondes).
- **STATION CONTROL**: commutateurs d'antenne à commandes série, **antenne de chaque bande**, relais bistables, schéma de câblage de chaque relais.
- **Mouvement du rotor** (vitesse, sens, alarmes) aussi dans les réglages du ROTATOR.
- **Captures d'écran** même avec les menus ouverts : F12 fenêtre, F10 menu, F9 tous les écrans, Maj+F12 chaque fenêtre. HF / VHF+ est maintenant Maj+F9.

> ⚠ Puissances, niveaux et ROS du schéma sont des **estimations d'après les données des blocs**, pas des mesures. Transverters et capteurs de puissance pas encore essayés sur du matériel réel.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Nouveautés 0.57-0.78**

- **Bandes HF, MF, LF et VLF**, mémoire de chaque bande, mode **FT8 · FT4 · FT2** et **voix numérique** RADE de FreeDV.
- **PLUTO+ / LibreSDR en réseau** : réception à 10 MS/s ; émission désactivée tant que vous ne l'autorisez pas.
- **ROTATOR** en trois pages : satellite, **station au sol** (paysage réel, zone de Fresnel, profil du terrain, QRZ.com) et réglages avec presets, Lune/Soleil, vent et commande à distance.
- **STATION CONTROL** : relais sur ports série ou cartes ESP32 / ESP8266, séquence d'émission, **transverters** et convertisseurs avec LO et FI.
- **Satellites** : 60 dans la liste, **alertes de passage sur le téléphone**, état AMSAT, niveau de **votre propre signal** pendant l'émission.
- **Radiosondes**, carte APRS avec traces et trajets, FSK ID et réduction du bruit en SSTV.
- **Alignement des fréquences** entre les SDR, spectre de toute la bande reçue, chaque fenêtre sur n'importe quel écran.

> ⚠ Essayés jusqu'ici **sans RF** ou seulement en simulation : TX du PLUTO+, relais et cartes PDX STATION, transverters, FT2 et voix numérique sur l'air. Premier essai sur charge fictive, et dites-nous le résultat.""",
    'es': """**Novedades 0.79-0.81**

- **STATION**: esquema de bloques animado del SDR a la antena, con potencias, PIRE, ganancia y avisos; 13 ejemplos listos y modelos propios. Relés coaxiales A-B-C-D e **instrumentos de medida** (vatímetros, medidores de ROE, Bird 43, cargas ficticias, analizador de espectro con sondas).
- **STATION CONTROL**: conmutadores de antena con comandos serie, **antena de cada banda**, relés biestables, esquema de conexiones de cada relé.
- **Movimiento del rotor** (velocidad, sentido, alarmas) también en los ajustes del ROTATOR.
- **Capturas** también con los menús abiertos: F12 ventana, F10 menú, F9 todos los monitores, Mayús+F12 cada ventana. HF / VHF+ es ahora Mayús+F9.

> ⚠ Potencias, niveles y ROE del esquema son **estimaciones a partir de los datos de los bloques**, no medidas. Transverters y sensores de potencia aún no probados con equipos reales.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novedades 0.57-0.78**

- **Bandas HF, MF, LF y VLF**, memoria de cada banda, modo **FT8 · FT4 · FT2** y **voz digital** RADE de FreeDV.
- **PLUTO+ / LibreSDR en red**: recepción a 10 MS/s; transmisión apagada hasta que la habilites.
- **ROTATOR** en tres páginas: satélite, **estación en tierra** (paisaje real, zona de Fresnel, perfil del terreno, QRZ.com) y ajustes con presets, Luna/Sol, viento y control remoto.
- **STATION CONTROL**: relés en puertos serie o en placas ESP32 / ESP8266, secuencia de TX, **transverters** y conversores con LO y FI.
- **Satélites**: 60 en la lista, **avisos de los pases en el teléfono**, estado AMSAT, nivel de **tu propia señal** mientras transmites.
- **Radiosondas**, mapa APRS con trazas y rutas, FSK ID y reducción de ruido en SSTV.
- **Alineación de frecuencias** entre los SDR, espectro de toda la banda recibida, cada ventana en cualquier monitor.

> ⚠ Probados hasta ahora **sin RF** o solo en simulación: TX del PLUTO+, relés y placas PDX STATION, transverters, FT2 y voz digital en el aire. Primera prueba con carga ficticia, y cuéntanos el resultado.""",
    'pt': """**Novidades 0.79-0.81**

- **STATION**: esquema de blocos animado do SDR à antena, com potências, EIRP, ganho e avisos; 13 exemplos prontos e modelos próprios. Relés coaxiais A-B-C-D e **instrumentos de medida** (wattímetros, medidores de ROE, Bird 43, cargas fictícias, analisador de espectro com sondas).
- **STATION CONTROL**: comutadores de antena com comandos série, **antena de cada banda**, relés biestáveis, esquema de ligações de cada relé.
- **Movimento do rotor** (velocidade, sentido, alarmes) também nas definições do ROTATOR.
- **Capturas de ecrã** também com os menus abertos: F12 janela, F10 menu, F9 todos os monitores, Shift+F12 cada janela. HF / VHF+ é agora Shift+F9.

> ⚠ Potências, níveis e ROE do esquema são **estimativas a partir dos dados dos blocos**, não medidas. Transverters e sensores de potência ainda não testados em equipamento real.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novidades 0.57-0.78**

- **Bandas HF, MF, LF e VLF**, memória de cada banda, modo **FT8 · FT4 · FT2** e **voz digital** RADE do FreeDV.
- **PLUTO+ / LibreSDR em rede**: receção a 10 MS/s; transmissão desligada até a ativar.
- **ROTATOR** em três páginas: satélite, **estação em terra** (paisagem real, zona de Fresnel, perfil do terreno, QRZ.com) e ajustes com presets, Lua/Sol, vento e controlo remoto.
- **STATION CONTROL**: relés em portas série ou em placas ESP32 / ESP8266, sequência de TX, **transverters** e conversores com LO e FI.
- **Satélites**: 60 na lista, **avisos das passagens no telemóvel**, estado AMSAT, nível do **próprio sinal** durante a emissão.
- **Radiossondas**, mapa APRS com trajetos e percursos, FSK ID e redução de ruído em SSTV.
- **Alinhamento de frequências** entre os SDR, espectro de toda a banda recebida, cada janela em qualquer monitor.

> ⚠ Testados até agora **sem RF** ou só em simulação: TX do PLUTO+, relés e placas PDX STATION, transverters, FT2 e voz digital no ar. Primeiro teste com carga fictícia, e conte-nos o resultado.""",
    'nl': """**Nieuw in 0.79-0.81**

- **STATION**: geanimeerd blokschema van de SDR tot de antenne, met vermogens, EIRP, versterking en waarschuwingen; 13 kant-en-klare voorbeelden en eigen modellen. Coaxrelais A-B-C-D en **meetinstrumenten** (wattmeters, SWR-meters, Bird 43, dummyloads, spectrumanalyser met probes).
- **STATION CONTROL**: antenneschakelaars met seriële commando's, **antenne per band**, bistabiele relais, aansluitschema van elk relais.
- **Rotorbeweging** (snelheid, richting, alarmen) ook in de ROTATOR-instellingen.
- **Schermafbeeldingen** ook met open menu's: F12 venster, F10 menu, F9 alle monitoren, Shift+F12 elk venster. HF / VHF+ is nu Shift+F9.

> ⚠ Vermogens, niveaus en SWR in het schema zijn **schattingen uit de gegevens van de blokken**, geen metingen. Transverters en vermogenssensoren nog niet op echte apparatuur getest.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Nieuw in 0.57-0.78**

- **HF-, MF-, LF- en VLF-banden**, geheugen per band, mode **FT8 · FT4 · FT2** en **digitale spraak** (RADE van FreeDV).
- **PLUTO+ / LibreSDR via het netwerk**: ontvangst met 10 MS/s; zenden staat uit tot u het inschakelt.
- **ROTATOR** met drie pagina's: satelliet, **grondstation** (echt landschap, fresnelzone, terreinprofiel, QRZ.com) en instellingen met presets, maan/zon, wind en afstandsbediening.
- **STATION CONTROL**: relais op seriële poorten of ESP32- / ESP8266-borden, zendvolgorde, **transverters** en converters met LO en MF.
- **Satellieten**: 60 in de lijst, **meldingen van overgangen op de telefoon**, AMSAT-status, niveau van het **eigen signaal** tijdens het zenden.
- **Radiosondes**, APRS-kaart met sporen en paden, FSK ID en ruisonderdrukking in SSTV.
- **Frequenties gelijkzetten** tussen de SDR's, spectrum van de hele ontvangen band, elk venster op elke monitor.

> ⚠ Tot nu toe **zonder RF** of alleen gesimuleerd getest: TX van de PLUTO+, relais en PDX STATION-borden, transverters, FT2 en digitale spraak in de lucht. Eerste proef op een dummyload, en laat het ons weten.""",
    'pl': """**Nowości 0.79-0.81**

- **STATION**: animowany schemat blokowy od SDR do anteny z mocami, EIRP, wzmocnieniem i ostrzeżeniami; 13 gotowych przykładów i własne modele. Przekaźniki koncentryczne A-B-C-D i **przyrządy pomiarowe** (watomierze, mierniki SWR, Bird 43, sztuczne obciążenia, analizator widma z sondami).
- **STATION CONTROL**: przełączniki antenowe z komendami szeregowymi, **antena dla każdego pasma**, przekaźniki bistabilne, schemat połączeń każdego przekaźnika.
- **Ruch rotora** (prędkość, kierunek, alarmy) także w ustawieniach ROTATOR.
- **Zrzuty ekranu** także z otwartymi menu: F12 okno, F10 menu, F9 wszystkie monitory, Shift+F12 każde okno. HF / VHF+ to teraz Shift+F9.

> ⚠ Moce, poziomy i SWR na schemacie to **szacunki z danych bloków**, a nie pomiary. Transwertery i czujniki mocy nie były jeszcze sprawdzone na prawdziwym sprzęcie.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Nowości 0.57-0.78**

- **Pasma HF, MF, LF i VLF**, pamięć każdego pasma, emisja **FT8 · FT4 · FT2** oraz **cyfrowa fonia** RADE z FreeDV.
- **PLUTO+ / LibreSDR w sieci**: odbiór 10 MS/s; nadawanie wyłączone, dopóki go nie włączysz.
- **ROTATOR** z trzema stronami: satelita, **stacja naziemna** (prawdziwy krajobraz, strefa Fresnela, profil terenu, QRZ.com) i ustawienia z presetami, Księżycem/Słońcem, wiatrem i zdalnym sterowaniem.
- **STATION CONTROL**: przekaźniki na portach szeregowych lub płytkach ESP32 / ESP8266, sekwencja TX, **transwertery** i konwertery z LO i p.cz.
- **Satelity**: 60 na liście, **powiadomienia o przelotach w telefonie**, status AMSAT, poziom **własnego sygnału** podczas nadawania.
- **Radiosondy**, mapa APRS ze śladami i trasami, FSK ID i redukcja szumu w SSTV.
- **Zestrojenie częstotliwości** między SDR, widmo całego odbieranego pasma, każde okno na dowolnym monitorze.

> ⚠ Sprawdzone dotąd **bez RF** lub tylko w symulacji: TX PLUTO+, przekaźniki i płytki PDX STATION, transwertery, FT2 i cyfrowa fonia w eterze. Pierwsza próba na sztucznym obciążeniu, i napisz, jak poszło.""",
    'cs': """**Novinky 0.79-0.81**

- **STATION**: animované blokové schéma od SDR k anténě s výkony, EIRP, ziskem a varováními; 13 hotových příkladů a vlastní modely. Koaxiální relé A-B-C-D a **měřicí přístroje** (wattmetry, měřiče PSV, Bird 43, umělé zátěže, spektrální analyzátor se sondami).
- **STATION CONTROL**: anténní přepínače se sériovými příkazy, **anténa pro každé pásmo**, bistabilní relé, schéma zapojení každého relé.
- **Pohyb rotátoru** (rychlost, směr, alarmy) také v nastavení ROTATOR.
- **Snímky obrazovky** i s otevřenými nabídkami: F12 okno, F10 nabídka, F9 všechny monitory, Shift+F12 každé okno. HF / VHF+ je nyní Shift+F9.

> ⚠ Výkony, úrovně a PSV ve schématu jsou **odhady z údajů bloků**, ne měření. Transvertory a snímače výkonu zatím nebyly vyzkoušeny na skutečných zařízeních.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novinky 0.57-0.78**

- **Pásma HF, MF, LF a VLF**, paměť každého pásma, provoz **FT8 · FT4 · FT2** a **digitální hlas** RADE z FreeDV.
- **PLUTO+ / LibreSDR po síti**: příjem 10 MS/s; vysílání vypnuté, dokud ho nepovolíte.
- **ROTATOR** se třemi stránkami: družice, **pozemní stanice** (skutečná krajina, Fresnelova zóna, profil terénu, QRZ.com) a nastavení s předvolbami, Měsícem/Sluncem, větrem a dálkovým ovládáním.
- **STATION CONTROL**: relé na sériových portech nebo deskách ESP32 / ESP8266, sekvence TX, **transvertory** a konvertory s LO a MF.
- **Družice**: 60 v seznamu, **upozornění na přelety v telefonu**, stav AMSAT, úroveň **vlastního signálu** při vysílání.
- **Radiosondy**, mapa APRS se stopami a cestami, FSK ID a potlačení šumu v SSTV.
- **Sladění kmitočtů** mezi SDR, spektrum celého přijímaného pásma, každé okno na libovolném monitoru.

> ⚠ Zatím vyzkoušeno **bez RF** nebo jen v simulaci: TX PLUTO+, relé a desky PDX STATION, transvertory, FT2 a digitální hlas na pásmu. První zkoušku dělejte do umělé zátěže a dejte nám vědět.""",
    'ru': """**Новое в 0.79-0.81**

- **STATION**: анимированная блок-схема от SDR до антенны с мощностями, ЭИИМ, усилением и предупреждениями; 13 готовых примеров и свои модели. Коаксиальные реле A-B-C-D и **измерительные приборы** (ваттметры, КСВ-метры, Bird 43, эквиваленты нагрузки, анализатор спектра с пробниками).
- **STATION CONTROL**: антенные коммутаторы с командами по последовательному порту, **антенна для каждого диапазона**, бистабильные реле, схема подключения каждого реле.
- **Движение ротатора** (скорость, направление, тревоги) также в настройках ROTATOR.
- **Снимки экрана** и при открытых меню: F12 окно, F10 меню, F9 все мониторы, Shift+F12 каждое окно. HF / VHF+ теперь Shift+F9.

> ⚠ Мощности, уровни и КСВ на схеме — **оценки по данным блоков**, а не измерения. Трансвертеры и датчики мощности ещё не проверены на реальной аппаратуре.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Новое в 0.57-0.78**

- **Диапазоны КВ, СВ, ДВ и СДВ**, память каждого диапазона, режим **FT8 · FT4 · FT2** и **цифровой голос** RADE из FreeDV.
- **PLUTO+ / LibreSDR по сети**: приём 10 MS/s; передача выключена, пока вы её не разрешите.
- **ROTATOR** из трёх страниц: спутник, **наземная станция** (реальный ландшафт, зона Френеля, профиль рельефа, QRZ.com) и настройки с пресетами, Луной/Солнцем, ветром и удалённым управлением.
- **STATION CONTROL**: реле на последовательных портах или платах ESP32 / ESP8266, последовательность TX, **трансвертеры** и конвертеры с LO и ПЧ.
- **Спутники**: 60 в списке, **оповещения о пролётах на телефон**, статус AMSAT, уровень **собственного сигнала** во время передачи.
- **Радиозонды**, карта APRS с треками и маршрутами, FSK ID и шумоподавление в SSTV.
- **Согласование частот** между SDR, спектр всей принимаемой полосы, любое окно на любом мониторе.

> ⚠ Пока проверено **без ВЧ** или только в симуляции: TX PLUTO+, реле и платы PDX STATION, трансвертеры, FT2 и цифровой голос в эфире. Первую пробу делайте на эквивалент нагрузки и расскажите нам о результате.""",
    'ja': """**0.79-0.81 の新機能**

- **STATION**: SDR からアンテナまでの動くブロック図。電力、EIRP、利得、警告を表示。13 種類の例と自作モデル。4 端子同軸リレー A-B-C-D と **測定器**（電力計、SWR 計、Bird 43、ダミーロード、スペクトラムアナライザとプローブ）。
- **STATION CONTROL**: シリアルコマンド式アンテナ切替器、**バンドごとのアンテナ**、ラッチングリレー、各リレーの配線図。
- **ローテーターの動き**（速度、方向、アラーム）を ROTATOR の設定ページにも表示。
- メニューを開いたままの**スクリーンショット**: F12 ウィンドウ、F10 メニュー、F9 全モニター、Shift+F12 全ウィンドウ。HF / VHF+ は Shift+F9 に変更。

> ⚠ ブロック図の電力、レベル、SWR は**ブロックのデータからの推定値**で、測定値ではありません。トランスバーターと電力センサーは実機では未確認です。

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**0.57-0.78 の新機能**

- **HF・MF・LF・VLF バンド**、バンドごとのメモリー、**FT8 · FT4 · FT2** モード、FreeDV の RADE による**デジタル音声**。
- **ネットワーク接続の PLUTO+ / LibreSDR**：10 MS/s 受信。送信は有効にするまでオフです。
- 3 ページ構成の **ROTATOR**：衛星、**地上局**（実際の地形、フレネルゾーン、地形断面、QRZ.com）、設定（プリセット、月・太陽、風、リモート操作）。
- **STATION CONTROL**：シリアルポートや ESP32 / ESP8266 ボードのリレー、送信シーケンス、LO と IF を持つ**トランスバーター**とコンバーター。
- **衛星**：60 衛星、**スマートフォンへのパス通知**、AMSAT ステータス、送信中の**自局信号**レベル。
- **ラジオゾンデ**、軌跡と経路付きの APRS 地図、SSTV の FSK ID とノイズ低減。
- SDR 間の**周波数合わせ**、受信帯域全体のスペクトラム、どのウィンドウも任意のモニターへ。

> ⚠ 次の機能は **RF なし**またはシミュレーションでのみ確認済みです：PLUTO+ の送信、リレーと PDX STATION ボード、トランスバーター、FT2 とデジタル音声の実運用。最初はダミーロードで試し、結果をお知らせください。""",
    'zh': """**0.79-0.81 新功能**

- **STATION**: 从 SDR 到天线的动画框图，显示功率、EIRP、增益和警告；13 个现成示例，可保存自己的模型。四端口同轴继电器 A-B-C-D 和**测量仪器**（功率计、驻波表、Bird 43、假负载、带探头的频谱分析仪）。
- **STATION CONTROL**: 串口命令天线切换器、**每个波段的天线**、双稳态继电器、每个继电器的接线图。
- **旋转器运动**（速度、方向、报警）也显示在 ROTATOR 设置页。
- 菜单打开时也能**截图**：F12 窗口，F10 菜单，F9 所有显示器，Shift+F12 每个窗口。HF / VHF+ 现为 Shift+F9。

> ⚠ 框图中的功率、电平和驻波比是**根据模块数据的估算**，不是测量值。变频器和功率传感器尚未在真实设备上测试。

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**0.57-0.78 新功能**

- **HF、MF、LF、VLF 波段**，每个波段的记忆，**FT8 · FT4 · FT2** 模式，以及 FreeDV 的 RADE **数字语音**。
- **网络连接的 PLUTO+ / LibreSDR**：10 MS/s 接收；发射默认关闭，需手动启用。
- **ROTATOR** 分为三页：卫星、**地面站**（真实地貌、菲涅耳区、地形剖面、QRZ.com）和设置（预设、月亮/太阳、风、远程控制）。
- **STATION CONTROL**：串口或 ESP32 / ESP8266 板上的继电器、发射时序、带 LO 和 IF 的**变频器（transverter）**。
- **卫星**：列表 60 颗，**过境提醒发送到手机**，AMSAT 状态，发射时显示**自己信号**的电平。
- **无线电探空仪**，带轨迹和路径的 APRS 地图，SSTV 的 FSK ID 与降噪。
- 各 SDR 之间的**频率校准**，整个接收带宽的频谱，任何窗口可放到任意显示器。

> ⚠ 以下功能目前仅在**无射频**或模拟条件下测试：PLUTO+ 发射、继电器与 PDX STATION 板、变频器、FT2 与数字语音的实际空中使用。首次请接假负载测试，并告诉我们结果。""",
}
