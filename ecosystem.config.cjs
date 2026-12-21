module.exports = {
  apps: [
    {
      name: 'aps-kiosk-picamera',
      cwd: __dirname,
      script: './mjpeg_server.py',
      args: ['--motion'],
      interpreter: './.venv/bin/python',
      out_file: '/dev/null',
      error_file: '/dev/null',
      instances: 1,
      restart_delay: 2000,
    },
  ],
};
