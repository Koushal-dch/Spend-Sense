import {validId,validateLedger} from './ledger.mjs';

const maxFile = 256 * 1024;
const maxArchive = 8 * 1024 * 1024;
const jpeg = /^data:image\/jpeg;base64,\/9j\/[A-Za-z0-9+/]+={0,2}$/;

export function checkReceipts(receipts) {
  if (!receipts || typeof receipts !== 'object' || Array.isArray(receipts)) throw Error('Invalid receipt archive.');
  const items = Object.entries(receipts);
  let size = 0;
  for (const [id,image] of items) {
    if (!validId(id) || typeof image !== 'string' || image.length > Math.ceil(maxFile / 3) * 4 + 23 || !jpeg.test(image)) {
      throw Error('A receipt in this archive is invalid or too large.');
    }
    size += image.length;
  }
  if (items.length > 80 || size > maxArchive) throw Error('Receipt storage is full. Download a backup and remove receipts you no longer need on this device.');
  return receipts;
}

export function privateBackup(state, ledger = state.ledger) {
  return { format:'keepaside-backup', version:1, ledger, receipts:state.receipts ?? {} };
}

export function readBackup(value) {
  if (value?.format !== 'keepaside-backup') return { ledger:validateLedger(value), receipts:{} };
  if (value.version !== 1) throw Error('This backup format requires a newer Keepaside app.');
  return { ledger:validateLedger(value.ledger), receipts:checkReceipts(value.receipts) };
}

export function downloadFile(data, type, name) {
  const url = URL.createObjectURL(data instanceof Blob ? data : new Blob([data],{type}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export async function prepareReceipt(file) {
  if (!file?.size || file.size > 10 * 1024 * 1024 || !['image/jpeg','image/png','image/webp'].includes(file.type)) {
    throw Error('Choose a JPEG, PNG or WebP image smaller than 10 MB.');
  }
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode().catch(()=>{throw Error('That receipt could not be read as an image.');});
    if (!image.naturalWidth || !image.naturalHeight || image.naturalWidth * image.naturalHeight > 40_000_000) {
      throw Error('Choose a receipt image with fewer than 40 megapixels.');
    }
    const maxSide = 1400;
    const scale = Math.min(1,maxSide / Math.max(image.naturalWidth,image.naturalHeight));
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d',{alpha:false});
    if (!context) throw Error('This browser cannot prepare receipt images.');
    for (const quality of [.85,.65,.45]) {
      canvas.width = Math.max(1,Math.round(image.naturalWidth * scale * (quality === .45 ? .75 : 1)));
      canvas.height = Math.max(1,Math.round(image.naturalHeight * scale * (quality === .45 ? .75 : 1)));
      context.fillStyle = '#ffffff';
      context.fillRect(0,0,canvas.width,canvas.height);
      context.drawImage(image,0,0,canvas.width,canvas.height);
      const result = canvas.toDataURL('image/jpeg',quality);
      if (result.length <= Math.ceil(maxFile / 3) * 4 + 23 && jpeg.test(result)) return result;
    }
    throw Error('The receipt is still too large after compression. Crop it and try again.');
  } finally { URL.revokeObjectURL(url); }
}
