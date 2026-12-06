
import { newLedger } from './ledger.mjs';
const open = new Promise((resolve,reject) => {
  // Keep the original database name so rebranding retains existing workspaces.
  const request = indexedDB.open('rupeeweave',1);
  request.onupgradeneeded = () => request.result.createObjectStore('workspace');
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(Error('Could not open browser storage.'));
});
export const initial = () => ({ version:0, ledger:newLedger(), sync:null, receipts:{} });
export async function load() {
  const db = await open;
  return new Promise((resolve,reject) => {
    const request = db.transaction('workspace').objectStore('workspace').get('personal');
    request.onsuccess = () => resolve({ ...initial(), ...request.result });
    request.onerror = () => reject(Error('Could not read browser storage.'));
  });
}
export async function save(next, version) {
  const db = await open;
  return new Promise((resolve,reject) => {
    const transaction = db.transaction('workspace','readwrite');
    const store = transaction.objectStore('workspace');
    const request = store.get('personal');
    let changed = false;
    request.onsuccess = () => {
      changed = (request.result?.version ?? 0) !== version;
      if (changed) transaction.abort();
      else store.put({ ...next, version:version+1 },'personal');
    };
    transaction.oncomplete = () => resolve({ ...next, version:version+1 });
    transaction.onabort = () => reject(Error(changed ? 'Another tab saved a change. Reload and try again.' : 'Could not save to browser storage.'));
  });
}
