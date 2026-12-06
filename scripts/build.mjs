
import {cp,mkdir,readdir,readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const source = new URL('../pwa/',import.meta.url), target = new URL('../dist/',import.meta.url);
await mkdir(target,{recursive:true});
await cp(source,target,{recursive:true});
const hash=createHash('sha256');
for(const name of (await readdir(source)).sort()) hash.update(await readFile(new URL(name,source)));
const sw=new URL('sw.js',target);
await writeFile(sw,(await readFile(sw,'utf8')).replace('keepaside-shell-1','keepaside-shell-'+hash.digest('hex').slice(0,16)));
console.log('Built Keepaside in dist/');
