// Runs inside uptimekuma; no credentials in args, files or logs.
const fs = require('fs');
const {io} = require('socket.io-client');
const {login, monitor, resume} = JSON.parse(fs.readFileSync(0, 'utf8'));
const socket = io('http://127.0.0.1:3001', {reconnection:false});
const timer = setTimeout(() => process.exit(1), 25000);
socket.once('connect', () => socket.emit('login', login, auth => {
  if (!auth.ok) process.exit(2);
  if (resume) {
    socket.emit('resumeMonitor', resume, result => {
      if (!result.ok) process.exit(3);
      clearTimeout(timer); socket.close();
    });
    return;
  }
  socket.emit('add', monitor, result => {
    if (!result.ok || !Number.isInteger(result.monitorID)) process.exit(3);
    console.log(result.monitorID); clearTimeout(timer); socket.close();
  });
}));
