
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
const root = new URL('../dist/',import.meta.url);
const types = { html:'text/html; charset=utf-8', css:'text/css', js:'text/javascript', mjs:'text/javascript', webmanifest:'application/manifest+json', png:'image/png', svg:'image/svg+xml' };
const security = {
  'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
  'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer',
};
export function preview() {
  return createServer(async (request,response) => {
    const pathname=new URL(request.url,'http://127.0.0.1').pathname;
    const file=pathname==='/'?'index.html':pathname.slice(1);
    if (pathname.startsWith('/api/')) {
      response.writeHead(503,{'Content-Type':'application/json','Cache-Control':'no-store'});
      return response.end(JSON.stringify({error:'This preview runs on-device features only.'}));
    }
    if (request.method==='GET' && /^[a-zA-Z0-9._-]+\.(html|css|js|mjs|webmanifest|png|svg)$/.test(file)) {
      try {
        const data=await readFile(new URL(file,root));
        response.writeHead(200,{...security,'Content-Type':types[file.split('.').pop()],'Cache-Control':'no-cache'});
        return response.end(data);
      } catch {}
    }
    response.writeHead(404,security);
    response.end('Page unavailable');
  });
}
if(process.argv[1] && process.argv[1].replaceAll('\\','/').endsWith('/scripts/preview.mjs')){
  preview().listen(4173,'127.0.0.1',()=>console.log('http://127.0.0.1:4173'));
}
