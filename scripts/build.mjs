
import {cp,mkdir,readdir,readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {deflateSync} from 'node:zlib';
const source = new URL('../pwa/',import.meta.url), target = new URL('../dist/',import.meta.url);
await mkdir(target,{recursive:true});
await cp(source,target,{recursive:true});
function chunk(name,data) {
  const type=Buffer.from(name), body=Buffer.concat([type,data]);
  let crc=0xffffffff;
  for(const value of body){
    crc^=value;
    for(let bit=0;bit<8;bit++) crc=(crc>>>1)^(0xedb88320 & -(crc&1));
  }
  const size=Buffer.alloc(4), checksum=Buffer.alloc(4);
  size.writeUInt32BE(data.length);
  checksum.writeUInt32BE((crc^0xffffffff)>>>0);
  return Buffer.concat([size,body,checksum]);
}
for(const n of [192,512]){
  const raw=Buffer.alloc(n*(n*3+1));
  const header=Buffer.alloc(13);
  header.writeUInt32BE(n,0);header.writeUInt32BE(n,4);header[8]=8;header[9]=2;
  for(let y=0;y<n;y++) for(let x=0;x<n;x++){
    const px=x/n, py=y/n, line=0.5+0.11*Math.sin((px-0.5)*11);
    const upper=px>.24 && px<.76 && Math.abs(py-line)<.043;
    const lower=px>.24 && px<.76 && Math.abs(py-(1-line))<.043;
    const color=upper?[215,244,170]:lower?[87,164,131]:[16,41,33];
    raw.set(color,y*(n*3+1)+1+x*3);
  }
  await writeFile(new URL('icon-'+n+'.png',target),Buffer.concat([
    Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',header),chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0)),
  ]));
}
const hash=createHash('sha256');
for(const name of (await readdir(source)).sort()) hash.update(await readFile(new URL(name,source)));
const sw=new URL('sw.js',target);
await writeFile(sw,(await readFile(sw,'utf8')).replace('rupeeweave-shell-1','rupeeweave-shell-'+hash.digest('hex').slice(0,16)));
console.log('Built RupeeWeave in dist/');
