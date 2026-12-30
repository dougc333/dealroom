import { useEffect, useRef, useState } from 'react'

const SVG = 'http://www.w3.org/2000/svg', HEAD = 86, STYLES = ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-linecap', 'opacity', 'font-size', 'font-weight', 'font-family', 'text-anchor']
type State = 'idle' | 'on' | 'paused' | 'done'

const chart = () => document.querySelector<SVGSVGElement>('.tree svg')
const size = (s: SVGSVGElement) => { const v = s.viewBox.baseVal; return v && v.width ? [v.width, v.height] : [s.width.baseVal.value, s.height.baseVal.value] }

/** The diagram as an image. The page's colors are written into it, because a picture has no style sheet. */
async function draw(svg: SVGSVGElement, dots: boolean) {
  const copy = svg.cloneNode(true) as SVGSVGElement, a = [svg, ...svg.querySelectorAll('*')], b = [copy, ...copy.querySelectorAll('*')], [w, h] = size(svg)
  a.forEach((e, i) => { const c = getComputedStyle(e), t = (b[i] as SVGElement).style; if (t) { STYLES.forEach(k => t.setProperty(k, c.getPropertyValue(k))); t.outline = 'none' } })
  if (!dots) copy.querySelector('.dots')?.replaceChildren()
  copy.setAttribute('xmlns', SVG); copy.setAttribute('width', String(w)); copy.setAttribute('height', String(h)); copy.style.minWidth = ''
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(copy)], { type: 'image/svg+xml' })), img = new Image()
  try { img.src = url; await img.decode(); return img } finally { URL.revokeObjectURL(url) }
}

function paper(ctx: CanvasRenderingContext2D, w: number, h: number, title: string, note: string) {
  const c = getComputedStyle(document.querySelector('.tree')!), t = getComputedStyle(document.body); ctx.fillStyle = c.backgroundColor; ctx.fillRect(0, 0, w, h + HEAD)
  ctx.fillStyle = t.color; ctx.font = `800 28px ${t.fontFamily}`; ctx.fillText(title, 28, 42, w - 56); ctx.font = `400 16px ${t.fontFamily}`; ctx.fillText(note, 28, 70, w - 56)
}

function download(blob: Blob, name: string) { const a = document.createElement('a'), url = URL.createObjectURL(blob); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 20000) }
const cell = (x: unknown) => { let s = x === null || x === undefined ? '' : String(x); if (/^[=+@\-\t]/.test(s) && !/^-?[\d.]+$/.test(s)) s = '\u2019' + s; return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s }

/** name: for the file. note: the settings, written into the picture. rows: the numbers, the first row holds the headings. replay: starts from the beginning, for the video. */
export function Save({ name, title, note, rows, replay, state }: { name: string; title: string; note: string; rows: () => unknown[][]; replay: () => void; state: State }) {
  const [busy, setBusy] = useState(false), [say, setSay] = useState(''), now = useRef(state), stop = useRef(false), gone = useRef(false), menu = useRef<HTMLDetailsElement>(null); now.current = state
  useEffect(() => { gone.current = false; return () => { gone.current = true } }, [])
  const file = (end: string) => `${name}-${new Date().toLocaleDateString('sv')}.${end}`, close = () => { if (menu.current) menu.current.open = false }
  const picture = async () => {
    close(); const svg = chart(); if (!svg) return
    const [w, h] = size(svg), k = Math.min(2, 8000 / Math.max(w, h + HEAD)), c = document.createElement('canvas'); c.width = w * k; c.height = (h + HEAD) * k
    const ctx = c.getContext('2d')!; ctx.scale(k, k); paper(ctx, w, h, title, note); ctx.drawImage(await draw(svg, true), 0, HEAD, w, h)
    c.toBlob(x => { if (x) { download(x, file('png')); setSay('Saved the picture to your Downloads folder.') } }, 'image/png')
  }
  const numbers = () => { close(); download(new Blob(['\ufeff' + rows().map(r => r.map(cell).join(',')).join('\n')], { type: 'text/csv' }), file('csv')); setSay('Saved the numbers to your Downloads folder. The file opens in Excel or Numbers.') }
  const video = async () => {
    close(); const svg = chart(), kind = ['video/mp4;codecs=avc1.42E01E', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'].find(t => window.MediaRecorder?.isTypeSupported(t))
    if (!svg || !kind) { setSay('This browser can’t record video. Save the picture instead.'); return }
    const [w, h] = size(svg), k = Math.min(1, 1600 / Math.max(w, h + HEAD)), c = document.createElement('canvas'), even = (x: number) => 2 * Math.round(x / 2); c.width = even(w * k); c.height = even((h + HEAD) * k)
    const ctx = c.getContext('2d')!; ctx.scale(k, k); stop.current = false; setBusy(true); setSay('')
    let back = await draw(svg, false), drawing = false, last = 0, began = false, ended = 0; const parts: Blob[] = [], ink = new Map<string, string>()
    const paint = (color: string) => { if (!ink.has(color)) { const e = document.createElement('i'); e.style.color = color; document.body.append(e); ink.set(color, getComputedStyle(e).color); e.remove() } return ink.get(color)! }
    const frame = () => { paper(ctx, w, h, title, note); ctx.drawImage(back, 0, HEAD, w, h); svg.querySelectorAll<SVGCircleElement>('.dots circle').forEach(o => { if (o.style.opacity === '0') return; ctx.fillStyle = paint(o.style.fill); ctx.beginPath(); ctx.arc(o.cx.baseVal.value, o.cy.baseVal.value + HEAD, 4.2, 0, 7); ctx.fill() }) }
    frame(); const rec = new MediaRecorder(c.captureStream(30), { mimeType: kind, videoBitsPerSecond: 6e6 }); rec.ondataavailable = e => { if (e.data.size) parts.push(e.data) }
    rec.onstop = () => { if (gone.current) return; setBusy(false); if (now.current === 'on' && stop.current) setSay('Saved what was recorded so far.'); else setSay('Saved the video to your Downloads folder.'); download(new Blob(parts, { type: kind }), file(kind.includes('mp4') ? 'mp4' : 'webm')) }
    rec.start(500); replay()
    const loop = (t: number) => {
      if (gone.current) { if (rec.state !== 'inactive') rec.stop(); return }
      const s = now.current; if (s === 'on') began = true
      if (s === 'paused' && rec.state === 'recording') rec.pause(); else if (s !== 'paused' && rec.state === 'paused') rec.resume()
      if (t - last > 250 && !drawing) { last = t; drawing = true; draw(svg, false).then(x => { back = x }).catch(() => {}).finally(() => { drawing = false }) }
      frame(); if (began && s === 'done' && !ended) ended = t
      if (stop.current || (ended && t - ended > 1500)) rec.stop(); else requestAnimationFrame(loop)
    }
    requestAnimationFrame(loop)
  }
  if (busy) return <><button className="solid" onClick={() => { stop.current = true }}>Recording. Stop and save</button><span className="soft" role="status">Keep this tab open until it’s done.</span></>
  return <><details className="save" ref={menu}><summary>Save</summary><div><button onClick={picture}>Picture (PNG)</button><button onClick={video}>Video of the animation</button><button onClick={numbers}>Numbers (CSV)</button></div></details>{say && <span className="soft" role="status">{say}</span>}</>
}
