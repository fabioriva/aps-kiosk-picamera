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
l'eventuale server MJPEG avviato a mano e poi esegui:

```sh
pm2 start ecosystem.config.cjs
pm2 status aps-kiosk-picamera
```

Apri `http://127.0.0.1:8000/` in Chromium sulla Pi e verifica il video.
PM2 indirizza stdout e stderr del servizio camera a `/dev/null` per
evitare le scritture dei log sulla microSD. Se il processo è già registrato
in PM2, ricrealo con `pm2 delete aps-kiosk-picamera` e
`pm2 start ecosystem.config.cjs`. Dopo il collaudo esegui `pm2 save` per
includere la camera nell'avvio automatico già configurato per il kiosk.

## Dipendenze Python aggiuntive

Se in futuro servono dipendenze da PyPI, crea un ambiente con
`/usr/bin/python3 -m venv --system-site-packages .venv` per riusare Picamera2
e libcamera installati da APT.
