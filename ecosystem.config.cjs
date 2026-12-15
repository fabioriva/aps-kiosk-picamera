module.exports = {
  apps: [
    {
      name: 'aps-kiosk-picamera',
      cwd: __dirname,
      script: './mjpeg_server.py',
      interpreter: '/usr/bin/python3',
      instances: 1,
      restart_delay: 2000,
    },
  ],
};
