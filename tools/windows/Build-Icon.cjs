// Export the same SVG to 32-bit Windows DIBs. NSIS also consumes the small frames.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const web = path.resolve(__dirname, '../../web');
const sizes = [16,20,24,32,40,48,64,96,128,256];

async function build() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const svg = fs.readFileSync(path.join(web, 'logo.svg'), 'base64');
    const directory = Buffer.alloc(6 + sizes.length * 16);
    directory.writeUInt16LE(1, 2);
    directory.writeUInt16LE(sizes.length, 4);
    const frames = [];
    let offset = directory.length;
    for (const [i, size] of sizes.entries()) {
      const rgba = await page.evaluate(async ({svg,size}) => {
        const image = new Image();
        // Optically reinforce the hairline at taskbar sizes.
        const source = size > 32 ? svg : btoa(atob(svg)
          .replace('stroke-width="46"', 'stroke-width="60"')
          .replace('stroke-width="14"', 'stroke-width="28"')
          .replaceAll('stroke-width="32"', 'stroke-width="36"'));
        image.src = 'data:image/svg+xml;base64,' + source;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = size;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(image, 0, 0, size, size);
        return Array.from(ctx.getImageData(0,0,size,size).data);
      }, {svg,size});
      const stride = Math.ceil(size / 32) * 4;
      const frame = Buffer.alloc(40 + rgba.length + stride * size);
      frame.writeUInt32LE(40);
      frame.writeUInt32LE(size, 4);
      frame.writeUInt32LE(2 * size, 8);
      frame.writeUInt16LE(1, 12);
      frame.writeUInt16LE(32, 14);
      for (let y=0; y<size; y++) for (let x=0; x<size; x++) {
        const src = ((size-1-y)*size+x)*4;
        const dest = 40 + (y*size+x)*4;
        const [r,g,b,a] = rgba.slice(src,src+4);
        frame.set([b,g,r,a], dest);
        if (!a) frame[40+rgba.length+y*stride+(x>>3)] |= 128 >> (x%8);
      }
      const entry = 6 + 16*i;
      directory[entry] = directory[entry+1] = size % 256;
      directory.writeUInt16LE(1, entry+4);
      directory.writeUInt16LE(32, entry+6);
      directory.writeUInt32LE(frame.length, entry+8);
      directory.writeUInt32LE(offset, entry+12);
      frames.push(frame);
      offset += frame.length;
    }
    const output = path.join(web, 'thermometer-red.ico');
    const bytes = Buffer.concat([directory,...frames]);
    if (process.argv.includes('--check')) {
      if (!bytes.equals(fs.readFileSync(output))) throw Error('Rebuild thermometer-red.ico from logo.svg');
    } else fs.writeFileSync(output, bytes);
  } finally { await browser.close(); }
}
build().catch(error => { console.error(error); process.exitCode = 1; });
