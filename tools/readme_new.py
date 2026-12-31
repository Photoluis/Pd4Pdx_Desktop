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
    'it': """**Novità 0.57-0.78**

- **Bande HF, MF, LF e VLF**, memoria di ogni banda, modo **FT8 · FT4 · FT2** e **voce digitale** RADE di FreeDV.
- **PLUTO+ / LibreSDR in rete**: ricezione a 10 MS/s; trasmissione spenta finché non la abiliti.
- **ROTATOR** in tre pagine: satellite, **stazione a terra** (paesaggio reale, zona di Fresnel, profilo del terreno, QRZ.com) e impostazioni con preset, Luna/Sole, vento e controllo remoto.
- **STATION CONTROL**: relè su porte seriali o su schede ESP32 / ESP8266, sequenza di TX, **transverter** e convertitori con LO e IF.
- **Satelliti**: 60 in elenco, **avvisi dei passaggi sul telefono**, stato AMSAT, livello del **proprio segnale** mentre trasmetti.
- **Radiosonde**, mappa APRS con tracce e percorsi, FSK ID e riduzione del rumore in SSTV.
- **Allineamento delle frequenze** fra gli SDR, spettro di tutta la banda ricevuta, ogni finestra su qualsiasi monitor.

> ⚠ Provati finora **senza RF** o solo in simulazione: TX del PLUTO+, relè e schede PDX STATION, transverter, FT2 e voce digitale in aria. Prima prova su carico fittizio, e raccontaci com'è andata.""",
    'de': """**Neu in 0.57-0.78**

- **HF-, MF-, LF- und VLF-Bänder**, Speicher für jedes Band, Betriebsart **FT8 · FT4 · FT2** und **digitale Sprache** (RADE von FreeDV).
- **PLUTO+ / LibreSDR im Netzwerk**: Empfang mit 10 MS/s; Senden ist aus, bis Sie es freigeben.
- **ROTATOR** mit drei Seiten: Satellit, **Bodenstation** (echte Landschaft, Fresnelzone, Geländeprofil, QRZ.com) und Einstellungen mit Presets, Mond/Sonne, Wind und Fernsteuerung.
- **STATION CONTROL**: Relais an seriellen Ports oder ESP32- / ESP8266-Boards, Sendesequenz, **Transverter** und Konverter mit LO und ZF.
- **Satelliten**: 60 in der Liste, **Überflug-Alarme aufs Telefon**, AMSAT-Status, Pegel des **eigenen Signals** beim Senden.
- **Radiosonden**, APRS-Karte mit Spuren und Wegen, FSK-ID und Rauschminderung in SSTV.
- **Frequenzabgleich** zwischen den SDR, Spektrum der ganzen empfangenen Bandbreite, jedes Fenster auf jedem Monitor.

> ⚠ Bisher **ohne HF** oder nur simuliert getestet: PLUTO+ TX, Relais und PDX-STATION-Boards, Transverter, FT2 und digitale Sprache auf Sendung. Erster Versuch an einer Dummy Load, und bitte berichten.""",
    'fr': """**Nouveautés 0.57-0.78**

- **Bandes HF, MF, LF et VLF**, mémoire de chaque bande, mode **FT8 · FT4 · FT2** et **voix numérique** RADE de FreeDV.
- **PLUTO+ / LibreSDR en réseau** : réception à 10 MS/s ; émission désactivée tant que vous ne l'autorisez pas.
- **ROTATOR** en trois pages : satellite, **station au sol** (paysage réel, zone de Fresnel, profil du terrain, QRZ.com) et réglages avec presets, Lune/Soleil, vent et commande à distance.
- **STATION CONTROL** : relais sur ports série ou cartes ESP32 / ESP8266, séquence d'émission, **transverters** et convertisseurs avec LO et FI.
- **Satellites** : 60 dans la liste, **alertes de passage sur le téléphone**, état AMSAT, niveau de **votre propre signal** pendant l'émission.
- **Radiosondes**, carte APRS avec traces et trajets, FSK ID et réduction du bruit en SSTV.
- **Alignement des fréquences** entre les SDR, spectre de toute la bande reçue, chaque fenêtre sur n'importe quel écran.

> ⚠ Essayés jusqu'ici **sans RF** ou seulement en simulation : TX du PLUTO+, relais et cartes PDX STATION, transverters, FT2 et voix numérique sur l'air. Premier essai sur charge fictive, et dites-nous le résultat.""",
    'es': """**Novedades 0.57-0.78**

- **Bandas HF, MF, LF y VLF**, memoria de cada banda, modo **FT8 · FT4 · FT2** y **voz digital** RADE de FreeDV.
- **PLUTO+ / LibreSDR en red**: recepción a 10 MS/s; transmisión apagada hasta que la habilites.
- **ROTATOR** en tres páginas: satélite, **estación en tierra** (paisaje real, zona de Fresnel, perfil del terreno, QRZ.com) y ajustes con presets, Luna/Sol, viento y control remoto.
- **STATION CONTROL**: relés en puertos serie o en placas ESP32 / ESP8266, secuencia de TX, **transverters** y conversores con LO y FI.
- **Satélites**: 60 en la lista, **avisos de los pases en el teléfono**, estado AMSAT, nivel de **tu propia señal** mientras transmites.
- **Radiosondas**, mapa APRS con trazas y rutas, FSK ID y reducción de ruido en SSTV.
- **Alineación de frecuencias** entre los SDR, espectro de toda la banda recibida, cada ventana en cualquier monitor.

> ⚠ Probados hasta ahora **sin RF** o solo en simulación: TX del PLUTO+, relés y placas PDX STATION, transverters, FT2 y voz digital en el aire. Primera prueba con carga ficticia, y cuéntanos el resultado.""",
    'pt': """**Novidades 0.57-0.78**

- **Bandas HF, MF, LF e VLF**, memória de cada banda, modo **FT8 · FT4 · FT2** e **voz digital** RADE do FreeDV.
- **PLUTO+ / LibreSDR em rede**: receção a 10 MS/s; transmissão desligada até a ativar.
- **ROTATOR** em três páginas: satélite, **estação em terra** (paisagem real, zona de Fresnel, perfil do terreno, QRZ.com) e ajustes com presets, Lua/Sol, vento e controlo remoto.
- **STATION CONTROL**: relés em portas série ou em placas ESP32 / ESP8266, sequência de TX, **transverters** e conversores com LO e FI.
- **Satélites**: 60 na lista, **avisos das passagens no telemóvel**, estado AMSAT, nível do **próprio sinal** durante a emissão.
- **Radiossondas**, mapa APRS com trajetos e percursos, FSK ID e redução de ruído em SSTV.
- **Alinhamento de frequências** entre os SDR, espectro de toda a banda recebida, cada janela em qualquer monitor.

> ⚠ Testados até agora **sem RF** ou só em simulação: TX do PLUTO+, relés e placas PDX STATION, transverters, FT2 e voz digital no ar. Primeiro teste com carga fictícia, e conte-nos o resultado.""",
    'nl': """**Nieuw in 0.57-0.78**

- **HF-, MF-, LF- en VLF-banden**, geheugen per band, mode **FT8 · FT4 · FT2** en **digitale spraak** (RADE van FreeDV).
- **PLUTO+ / LibreSDR via het netwerk**: ontvangst met 10 MS/s; zenden staat uit tot u het inschakelt.
- **ROTATOR** met drie pagina's: satelliet, **grondstation** (echt landschap, fresnelzone, terreinprofiel, QRZ.com) en instellingen met presets, maan/zon, wind en afstandsbediening.
- **STATION CONTROL**: relais op seriële poorten of ESP32- / ESP8266-borden, zendvolgorde, **transverters** en converters met LO en MF.
- **Satellieten**: 60 in de lijst, **meldingen van overgangen op de telefoon**, AMSAT-status, niveau van het **eigen signaal** tijdens het zenden.
- **Radiosondes**, APRS-kaart met sporen en paden, FSK ID en ruisonderdrukking in SSTV.
- **Frequenties gelijkzetten** tussen de SDR's, spectrum van de hele ontvangen band, elk venster op elke monitor.

> ⚠ Tot nu toe **zonder RF** of alleen gesimuleerd getest: TX van de PLUTO+, relais en PDX STATION-borden, transverters, FT2 en digitale spraak in de lucht. Eerste proef op een dummyload, en laat het ons weten.""",
    'pl': """**Nowości 0.57-0.78**

- **Pasma HF, MF, LF i VLF**, pamięć każdego pasma, emisja **FT8 · FT4 · FT2** oraz **cyfrowa fonia** RADE z FreeDV.
- **PLUTO+ / LibreSDR w sieci**: odbiór 10 MS/s; nadawanie wyłączone, dopóki go nie włączysz.
- **ROTATOR** z trzema stronami: satelita, **stacja naziemna** (prawdziwy krajobraz, strefa Fresnela, profil terenu, QRZ.com) i ustawienia z presetami, Księżycem/Słońcem, wiatrem i zdalnym sterowaniem.
- **STATION CONTROL**: przekaźniki na portach szeregowych lub płytkach ESP32 / ESP8266, sekwencja TX, **transwertery** i konwertery z LO i p.cz.
- **Satelity**: 60 na liście, **powiadomienia o przelotach w telefonie**, status AMSAT, poziom **własnego sygnału** podczas nadawania.
- **Radiosondy**, mapa APRS ze śladami i trasami, FSK ID i redukcja szumu w SSTV.
- **Zestrojenie częstotliwości** między SDR, widmo całego odbieranego pasma, każde okno na dowolnym monitorze.

> ⚠ Sprawdzone dotąd **bez RF** lub tylko w symulacji: TX PLUTO+, przekaźniki i płytki PDX STATION, transwertery, FT2 i cyfrowa fonia w eterze. Pierwsza próba na sztucznym obciążeniu, i napisz, jak poszło.""",
    'cs': """**Novinky 0.57-0.78**

- **Pásma HF, MF, LF a VLF**, paměť každého pásma, provoz **FT8 · FT4 · FT2** a **digitální hlas** RADE z FreeDV.
- **PLUTO+ / LibreSDR po síti**: příjem 10 MS/s; vysílání vypnuté, dokud ho nepovolíte.
- **ROTATOR** se třemi stránkami: družice, **pozemní stanice** (skutečná krajina, Fresnelova zóna, profil terénu, QRZ.com) a nastavení s předvolbami, Měsícem/Sluncem, větrem a dálkovým ovládáním.
- **STATION CONTROL**: relé na sériových portech nebo deskách ESP32 / ESP8266, sekvence TX, **transvertory** a konvertory s LO a MF.
- **Družice**: 60 v seznamu, **upozornění na přelety v telefonu**, stav AMSAT, úroveň **vlastního signálu** při vysílání.
- **Radiosondy**, mapa APRS se stopami a cestami, FSK ID a potlačení šumu v SSTV.
- **Sladění kmitočtů** mezi SDR, spektrum celého přijímaného pásma, každé okno na libovolném monitoru.

> ⚠ Zatím vyzkoušeno **bez RF** nebo jen v simulaci: TX PLUTO+, relé a desky PDX STATION, transvertory, FT2 a digitální hlas na pásmu. První zkoušku dělejte do umělé zátěže a dejte nám vědět.""",
    'ru': """**Новое в 0.57-0.78**

- **Диапазоны КВ, СВ, ДВ и СДВ**, память каждого диапазона, режим **FT8 · FT4 · FT2** и **цифровой голос** RADE из FreeDV.
- **PLUTO+ / LibreSDR по сети**: приём 10 MS/s; передача выключена, пока вы её не разрешите.
- **ROTATOR** из трёх страниц: спутник, **наземная станция** (реальный ландшафт, зона Френеля, профиль рельефа, QRZ.com) и настройки с пресетами, Луной/Солнцем, ветром и удалённым управлением.
- **STATION CONTROL**: реле на последовательных портах или платах ESP32 / ESP8266, последовательность TX, **трансвертеры** и конвертеры с LO и ПЧ.
- **Спутники**: 60 в списке, **оповещения о пролётах на телефон**, статус AMSAT, уровень **собственного сигнала** во время передачи.
- **Радиозонды**, карта APRS с треками и маршрутами, FSK ID и шумоподавление в SSTV.
- **Согласование частот** между SDR, спектр всей принимаемой полосы, любое окно на любом мониторе.

> ⚠ Пока проверено **без ВЧ** или только в симуляции: TX PLUTO+, реле и платы PDX STATION, трансвертеры, FT2 и цифровой голос в эфире. Первую пробу делайте на эквивалент нагрузки и расскажите нам о результате.""",
    'ja': """**0.57-0.78 の新機能**

- **HF・MF・LF・VLF バンド**、バンドごとのメモリー、**FT8 · FT4 · FT2** モード、FreeDV の RADE による**デジタル音声**。
- **ネットワーク接続の PLUTO+ / LibreSDR**：10 MS/s 受信。送信は有効にするまでオフです。
- 3 ページ構成の **ROTATOR**：衛星、**地上局**（実際の地形、フレネルゾーン、地形断面、QRZ.com）、設定（プリセット、月・太陽、風、リモート操作）。
- **STATION CONTROL**：シリアルポートや ESP32 / ESP8266 ボードのリレー、送信シーケンス、LO と IF を持つ**トランスバーター**とコンバーター。
- **衛星**：60 衛星、**スマートフォンへのパス通知**、AMSAT ステータス、送信中の**自局信号**レベル。
- **ラジオゾンデ**、軌跡と経路付きの APRS 地図、SSTV の FSK ID とノイズ低減。
- SDR 間の**周波数合わせ**、受信帯域全体のスペクトラム、どのウィンドウも任意のモニターへ。

> ⚠ 次の機能は **RF なし**またはシミュレーションでのみ確認済みです：PLUTO+ の送信、リレーと PDX STATION ボード、トランスバーター、FT2 とデジタル音声の実運用。最初はダミーロードで試し、結果をお知らせください。""",
    'zh': """**0.57-0.78 新功能**

- **HF、MF、LF、VLF 波段**，每个波段的记忆，**FT8 · FT4 · FT2** 模式，以及 FreeDV 的 RADE **数字语音**。
- **网络连接的 PLUTO+ / LibreSDR**：10 MS/s 接收；发射默认关闭，需手动启用。
- **ROTATOR** 分为三页：卫星、**地面站**（真实地貌、菲涅耳区、地形剖面、QRZ.com）和设置（预设、月亮/太阳、风、远程控制）。
- **STATION CONTROL**：串口或 ESP32 / ESP8266 板上的继电器、发射时序、带 LO 和 IF 的**变频器（transverter）**。
- **卫星**：列表 60 颗，**过境提醒发送到手机**，AMSAT 状态，发射时显示**自己信号**的电平。
- **无线电探空仪**，带轨迹和路径的 APRS 地图，SSTV 的 FSK ID 与降噪。
- 各 SDR 之间的**频率校准**，整个接收带宽的频谱，任何窗口可放到任意显示器。

> ⚠ 以下功能目前仅在**无射频**或模拟条件下测试：PLUTO+ 发射、继电器与 PDX STATION 板、变频器、FT2 与数字语音的实际空中使用。首次请接假负载测试，并告诉我们结果。""",
}
