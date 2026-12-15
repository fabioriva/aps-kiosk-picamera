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

Prima di aggiungere il servizio a PM2, configura l'indirizzo di ascolto MJPEG
su `127.0.0.1` e verifica il flusso in locale. Se in futuro servono dipendenze
da PyPI, crea un ambiente con
`/usr/bin/python3 -m venv --system-site-packages .venv` per riusare Picamera2
e libcamera installati da APT.
