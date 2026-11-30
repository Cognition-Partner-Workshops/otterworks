'use strict';

const { createRequire } = require('node:module');
const { resolve } = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');
const requireCollab = createRequire(resolve(__dirname, '../../services/collab-service/package.json'));
const { io } = requireCollab('socket.io-client');
const Y = requireCollab('yjs');

const url = process.argv[2];
const token = process.env.ONCALL_ACCESS_TOKEN;
const target = new URL(url);
if (target.protocol !== 'http:' || target.hostname !== '127.0.0.1' || !token) {
  throw new Error('A loopback port-forward and a fixture-user token are required');
}

function event(socket, name) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      socket.off(name, done);
      reject(new Error(`Timed out waiting for ${name}`));
    }, 6000);
    const done = (data) => {
      clearTimeout(timer);
      resolve(data);
    };
    socket.once(name, done);
  });
}

async function join(socket, documentId) {
  const received = event(socket, 'sync-document');
  socket.emit('join-document', { documentId });
  return Buffer.from((await received).state, 'base64');
}

async function main() {
  const options = { auth: { token }, reconnection: false, autoConnect: false, transports: ['websocket'] };
  const editor = io(url, options);
  const viewer = io(url, options);
  try {
    const connected = Promise.all([event(editor, 'connect'), event(viewer, 'connect')]);
    editor.connect();
    viewer.connect();
    await connected;
    for (let i = 0; i < 320; i += 1) {
      const suffix = String(i % 16).padStart(12, '0');
      const documentId = `e91398ab-c231-4042-a80d-${suffix}`;
      const doc = new Y.Doc();
      Y.applyUpdate(doc, await join(editor, documentId));
      const initial = Y.encodeStateVector(doc);
      const text = doc.getText('content');
      doc.transact(() => {
        text.delete(0, text.length);
        text.insert(0, `Revision ${i}: ` + 'Release note and review feedback. '.repeat(13000));
      });
      await join(viewer, documentId);
      const updateReceived = event(viewer, 'document-update');
      editor.emit('document-update', {
        documentId,
        update: Buffer.from(Y.encodeStateAsUpdate(doc, initial)).toString('base64'),
      });
      await updateReceived;
      const snapshot = await join(viewer, documentId);
      const synced = new Y.Doc();
      Y.applyUpdate(synced, snapshot);
      if (!synced.getText('content').toString().startsWith(`Revision ${i}: `)) {
        throw new Error('Viewer did not receive the edited revision');
      }
      synced.destroy();
      doc.destroy();
      if ((i + 1) % 20 === 0) console.log(`Reconnected after ${i + 1} edited revisions`);
      await sleep(250);
    }
  } finally {
    editor.close();
    viewer.close();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
