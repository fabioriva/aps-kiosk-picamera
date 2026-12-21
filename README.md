# APS Kiosk Pi Camera

## Preparazione su Raspberry Pi OS

Il servizio usa il Python di sistema (`/usr/bin/python3`) e lo stack camera
gestito da APT. Se Picamera2 è già presente sulla Pi, passa ai controlli.

```sh
sudo apt update
sudo apt install --no-install-recommends python3-picamera2
```

Esegui questi controlli con lo stesso utente che avvierà il servizio (sul
kiosk attuale, `admin`). Il primo verifica le dipendenze, il secondo deve
elencare il sensore `imx708` della Camera Module 3 e il terzo prova
l'acquisizione per due secondi senza aprire finestre o salvare immagini.

```sh
/usr/bin/python3 -c 'import libcamera, numpy, simplejpeg; from picamera2.encoders import JpegEncoder'
rpicam-hello --list-cameras
rpicam-hello --nopreview --timeout 2000
```

## Collaudo MJPEG sulla Pi

Dalla cartella del repository sulla Pi, avvia il server come utente `admin`.

```sh
/usr/bin/python3 mjpeg_server.py
```

Apri `http://127.0.0.1:8000/` in Chromium sulla Pi e verifica che
l'immagine si aggiorni. L'endpoint del flusso è
`http://127.0.0.1:8000/stream.mjpg`. Chiudi la pagina e termina il server
con `Ctrl+C` prima di passare alla configurazione PM2.

### Collaudo dal laptop

Sulla Pi, usa `hostname -I` per individuare l'IPv4 della rete a cui è
collegato il laptop. Avvia il server indicando quell'indirizzo, per esempio:

```sh
/usr/bin/python3 mjpeg_server.py --host 192.168.20.201
```

Dal laptop apri `http://192.168.20.201:8000/`, sostituendo l'IP
con quello della Pi. Il flusso è accessibile senza credenziali a chi
raggiunge quella porta.

## Avvio su Raspberry Pi con PM2

Come utente `admin`, dalla cartella di questo repository, termina prima
l'eventuale server MJPEG avviato a mano. PM2 usa il Python del venv locale.
Se `.venv` manca, crealo con accesso ai pacchetti installati da APT.

```sh
/usr/bin/python3 -m venv --system-site-packages .venv
pm2 start ecosystem.config.cjs
pm2 status aps-kiosk-picamera
```

PM2 avvia insieme lo streaming e il rilevamento del movimento con `--motion`.
Apri `http://127.0.0.1:8000/` in Chromium sulla Pi e verifica il video.
PM2 indirizza stdout e stderr del servizio camera a `/dev/null` per
evitare le scritture dei log sulla microSD. Se il processo è già registrato
in PM2, ricrealo con `pm2 delete aps-kiosk-picamera` e
`pm2 start ecosystem.config.cjs`. Dopo il collaudo esegui `pm2 save` per
includere la camera nell'avvio automatico già configurato per il kiosk.

## Collaudo standalone del movimento

Sulla Pi, ferma il servizio MJPEG prima di aprire la camera dal rilevatore.
Esegui questi comandi come utente `admin`, dalla cartella del repository:

```sh
pm2 stop aps-kiosk-picamera
/usr/bin/python3 motion_detect.py
```

Il terminale mostra la percentuale di pixel nella zona osservata che
cambiano luminosità tra due fotogrammi. `transition` segnala il passaggio tra
`idle` e `motion`. Prova un avvicinamento al touchscreen, un passaggio
laterale e un cambio di luce, poi lascia la scena ferma per qualche minuto.

Il rilevatore usa una zona centrale di 192×144 nella ripresa a 320×240.
I valori iniziali sono `--roi 64 48 192 144 --threshold 3 --quiet-seconds 3`.
Le coordinate partono dall'angolo superiore sinistro. La soglia è espressa
in percentuale e il tempo di quiete in secondi.

Termina con `Ctrl+C` e riavvia lo streaming con
`pm2 restart aps-kiosk-picamera`.

### Streaming e movimento insieme

Con il servizio PM2 della camera fermo, avvia:

```sh
/usr/bin/python3 mjpeg_server.py --motion
```

Apri l'anteprima su `http://127.0.0.1:8000/` e verifica che il video
continui mentre il terminale mostra le transizioni `motion` e `idle`.
Chiudi l'anteprima e ripeti il movimento per verificare che il rilevatore
continui a funzionare. Per la prova dal laptop puoi combinare `--motion`
e `--host`.

### Stato del movimento via HTTP

Con `aps-kiosk-picamera` attivo in PM2, interroga dalla Pi:

```sh
curl -i http://127.0.0.1:8000/motion
```

La risposta `200` contiene `state` (`idle` o `motion`) e `score`, la
percentuale di pixel variati. Durante l'avvio, con il rilevatore disattivato
o se l'ultimo campione risale a più di due secondi fa, la risposta è
`503` con `{"state":"unavailable"}`. Ripeti la richiesta durante un
movimento e dopo il ritorno alla quiete, con l'anteprima aperta e chiusa.

## Dipendenze Python aggiuntive

Se in futuro servono dipendenze da PyPI, crea un ambiente con
`/usr/bin/python3 -m venv --system-site-packages .venv` per riusare Picamera2
e libcamera installati da APT.

## Prototipo di riconoscimento facciale

Attivalo solo sulla Pi del collaudo. Usa il flusso `lores` da 320×240 già
disponibile e acquisisce al massimo tre fotogrammi per richiesta. Un solo
tentativo alla volta occupa la CPU. I file dei modelli e il registro
biometrico rimangono fuori da Git.

Se l'OpenCV di sistema non supporta YuNet 2023, usa una wheel headless nel
venv con accesso a Picamera2, libcamera e NumPy installati da APT.

```sh
sudo apt install python3-venv
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install --only-binary=:all: --no-deps opencv-python-headless==4.11.0.86

face_dir="$HOME/.local/share/aps-kiosk-face"
install -d -m 700 "$face_dir"
cd "$face_dir"
zoo=https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models
curl -fLO "$zoo/face_detection_yunet/face_detection_yunet_2023mar.onnx"
curl -fLO "$zoo/face_recognition_sface/face_recognition_sface_2021dec.onnx"
```

Col processo PM2 della camera fermo, esegui dalla repo della camera:

```sh
.venv/bin/python mjpeg_server.py --motion --face-dir "$HOME/.local/share/aps-kiosk-face"
```

PM2 usa già `./.venv/bin/python`. Per abilitare il riconoscimento facciale,
passa la directory dei modelli dalla repo della camera:

```sh
APS_FACE_DIR="$HOME/.local/share/aps-kiosk-face" pm2 restart ecosystem.config.cjs --only aps-kiosk-picamera --update-env
```

Il servizio facciale usa la camera su `127.0.0.1`.

Il registro `profiles.json` contiene i codici di prova e i vettori SFace.
Per cancellare un profilo, usa **Rimuovi profilo** nel menu tecnico del kiosk.
Il servizio aggiorna il registro su disco e in memoria subito dopo la conferma.
Per azzerare il registro, ferma il processo, rimuovi il file e riavvia.
I fotogrammi facciali non vengono salvati nel registro.
