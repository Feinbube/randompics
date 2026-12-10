// Headless screenshot of review/lab.html.
//   node review/lab.mjs out.png "id=20250427-134006&p=-1&s=2&r=2" [x,y,w,h]
// Needs `puppeteer-core`, a Chrome (CHROME=/path/to/chrome) and the repo served on 127.0.0.1:8123:
//   python3 -m http.server 8123 --bind 127.0.0.1
import puppeteer from 'puppeteer-core'
const [out, query, clip] = process.argv.slice(2)
const chrome = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const b = await puppeteer.launch({ executablePath: chrome, headless: 'new', args: ['--ignore-gpu-blocklist', '--enable-unsafe-swiftshader'] })
const p = await b.newPage()
await p.setViewport({ width: 1200, height: 900, deviceScaleFactor: 1 })
p.on('pageerror', (e) => console.log('[pageerror]', e.message.slice(0, 300)))
await p.goto(`http://127.0.0.1:8123/review/lab.html?${query}`, { waitUntil: 'load' })
await p.waitForFunction('window.__ready || window.__err', { timeout: 60000 })
const err = await p.evaluate('window.__err')
if (err) console.log('ERR', err)
const o = { path: out }
if (clip) { const [x, y, width, height] = clip.split(',').map(Number); o.clip = { x, y, width, height } }
await p.screenshot(o)
await b.close()
