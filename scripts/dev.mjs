// pnpm run dev  ->  prepara lo que falte (entorno Python, dependencias) y arranca API + interfaz.
// --network (con dev o start) -> permite abrir la interfaz compilada desde otros dispositivos de la red.
// pnpm run start -> igual, pero sirve la interfaz compilada desde la API (sin recarga en caliente).
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import net from 'node:net'
import { networkInterfaces } from 'node:os'
import path from 'node:path'
import { createInterface } from 'node:readline/promises'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const BACKEND = path.join(ROOT, 'backend')
const FRONTEND = path.join(ROOT, 'frontend')
const VENV_PY = path.join(BACKEND, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const NETWORK = process.argv.includes('--network')
// Hacia la red solo se sirve la interfaz compilada: el servidor de desarrollo expone código y herramientas.
const PROD = process.argv.includes('--prod') || NETWORK
const isWin = process.platform === 'win32'

const c = { dim: '\x1b[2m', red: '\x1b[31m', green: '\x1b[32m', yellow: '\x1b[33m', cyan: '\x1b[36m', mag: '\x1b[35m', bold: '\x1b[1m', reset: '\x1b[0m' }
const log = (msg) => console.log(`${c.bold}${c.mag}racefinder${c.reset} ${msg}`)
const fail = (msg) => { console.error(`${c.red}${c.bold}✖ ${msg}${c.reset}`); process.exit(1) }

function run(cmd, args, opts = {}) {
  // los .cmd de Windows (pnpm) necesitan shell: se pasa como una sola orden para evitar avisos de Node
  const r = path.isAbsolute(cmd)
    ? spawnSync(cmd, args, { stdio: 'inherit', ...opts })
    : spawnSync([cmd, ...args].join(' '), { stdio: 'inherit', shell: true, ...opts })
  if (r.status !== 0) fail(`Falló: ${cmd} ${args.join(' ')}`)
}
const VITE = path.join(FRONTEND, 'node_modules', 'vite', 'bin', 'vite.js')

// RapidOCR 1.4.4 no publica versiones para Python 3.13 o posterior.
const PY_CHECK = 'import sys;print(sys.version_info[:2]==(3,12), sys.executable)'
function findSystemPython() {
  const local = process.env.LOCALAPPDATA || ''
  const candidates = [
    [path.join(local, 'Programs', 'Python', 'Python312', 'python.exe'), []],
    ['py', ['-3.12']], ['python3.12', []], ['python3', []], ['python', []],
  ]
  for (const [cmd, pre] of candidates) {
    if (path.isAbsolute(cmd) && !fs.existsSync(cmd)) continue
    const r = spawnSync(cmd, [...pre, '-c', PY_CHECK], { encoding: 'utf-8', shell: false })
    if (r.status === 0 && r.stdout.startsWith('True') && !r.stdout.includes('WindowsApps')) return [cmd, pre]
  }
  return null
}

function ensurePython() {
  if (!fs.existsSync(VENV_PY)) {
    const py = findSystemPython()
    if (!py) fail('No encuentro Python 3.12 (3.13 y posteriores no sirven todavía). Instálalo con: winget install Python.Python.3.12 --scope user')
    log('Creando entorno Python (solo la primera vez)…')
    run(py[0], [...py[1], '-m', 'venv', path.join(BACKEND, '.venv')])
  }
  if (!spawnSync(VENV_PY, ['-c', PY_CHECK], { encoding: 'utf-8' }).stdout?.startsWith('True')) {
    fail('El entorno backend/.venv no funciona o no es de Python 3.12. Borra esa carpeta (no contiene fotos) y vuelve a arrancar.')
  }
  const req = path.join(BACKEND, 'requirements.txt')
  const stamp = path.join(BACKEND, '.venv', '.racefinder-req')
  const hash = createHash('sha256').update(fs.readFileSync(req)).digest('hex')
  if (!fs.existsSync(stamp) || fs.readFileSync(stamp, 'utf-8') !== hash) {
    log('Instalando dependencias de Python (solo cuando cambian)…')
    run(VENV_PY, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', req])
    fs.writeFileSync(stamp, hash)
    // pip ha vuelto a poner el onnxruntime de CPU: hay que repetir el cambio a GPU (sin volver a preguntar)
    if (fs.existsSync(GPU_STAMP) && /^[0-9a-f]{64}$/.test(fs.readFileSync(GPU_STAMP, 'utf-8'))) fs.writeFileSync(GPU_STAMP, 'reinstall')
  }
}

// GPU automática: si hay una NVIDIA, cambia el onnxruntime de CPU por el de GPU (dorsales x2 más rápidos y caras algo más).
// Solo se hace una vez y sin tocar nada fuera de backend/.venv. Desactivar con RACEFINDER_GPU=0; si falla, sigue en CPU.
const GPU_STAMP = path.join(BACKEND, '.venv', '.racefinder-gpu')
function detectGpuRequirements() {
  if (['0', 'no', 'off', 'cpu'].includes((process.env.RACEFINDER_GPU || '').toLowerCase())) return null
  const r = spawnSync('nvidia-smi', [], { encoding: 'utf-8', shell: false })
  if (r.status !== 0 || !r.stdout) return null
  const cuda = Number(/CUDA (?:UMD )?Version:\s*(\d+)/.exec(r.stdout)?.[1] || 0)
  // onnxruntime-gpu actual exige CUDA 13 (driver 580+). Con un driver antiguo, DirectML funciona en Windows sin CUDA.
  if (cuda >= 13) return { file: 'requirements-gpu.txt', name: 'NVIDIA CUDA' }
  if (isWin) return { file: 'requirements-dml.txt', name: 'DirectML (tu driver NVIDIA no llega a CUDA 13: actualízalo para ir más rápido)' }
  return null
}

// La descarga de GPU ocupa varios GB: se pregunta antes. RACEFINDER_GPU=1 la acepta sin preguntar.
async function confirmGpu(name) {
  if (!process.stdin.isTTY) return false
  const rl = createInterface({ input: process.stdin, output: process.stdout })
  const answer = await rl.question(`GPU detectada. ¿Descargar ONNX Runtime para ${name}? Puede ocupar varios GB. [s/N] `)
  rl.close()
  return /^\s*(s|sí|si|y|yes)\s*$/i.test(answer)
}

async function ensureGpu() {
  const want = detectGpuRequirements()
  if (!want) return
  const reqFile = path.join(BACKEND, want.file)
  const hash = createHash('sha256').update(fs.readFileSync(reqFile)).digest('hex')
  const prev = fs.existsSync(GPU_STAMP) ? fs.readFileSync(GPU_STAMP, 'utf-8') : ''
  if (prev === hash) return
  if (prev === `failed-${hash}` && process.env.RACEFINDER_GPU !== '1') { log(`${c.yellow}La GPU no se pudo instalar la última vez; se usa la CPU. Bórrala con: del backend\\.venv\\.racefinder-gpu para reintentar.${c.reset}`); return }
  const forced = ['1', 'si', 'sí', 'yes', 'on'].includes((process.env.RACEFINDER_GPU || '').toLowerCase())
  const consented = forced || prev === 'reinstall' || /^[0-9a-f]{64}$/.test(prev)
  if (!consented && prev === 'declined') return
  if (!consented && !(await confirmGpu(want.name))) {
    if (process.stdin.isTTY) fs.writeFileSync(GPU_STAMP, 'declined')
    log(`${c.yellow}Se usa la CPU. Para instalar la GPU más adelante, arranca con RACEFINDER_GPU=1.${c.reset}`)
    return
  }
  log(`Instalando ONNX Runtime para ${want.name}…`)
  const pip = (args) => spawnSync(VENV_PY, ['-m', 'pip', '--disable-pip-version-check', ...args], { stdio: 'inherit' }).status === 0
  pip(['uninstall', '-y', 'onnxruntime', 'onnxruntime-gpu', 'onnxruntime-directml', '-q'])
  if (pip(['install', '-q', '-r', reqFile])) {
    fs.writeFileSync(GPU_STAMP, hash)
    log(`${c.green}GPU lista.${c.reset}`)
  } else {
    log(`${c.yellow}No se pudo instalar la GPU; se continúa con la CPU (todo funciona igual, más lento).${c.reset}`)
    pip(['install', '-q', '-r', path.join(BACKEND, 'requirements.txt')])
    fs.writeFileSync(GPU_STAMP, `failed-${hash}`)
  }
}

function ensureNode() {
  if (!fs.existsSync(VITE)) {
    log('Instalando dependencias de la interfaz…')
    run('pnpm', ['install', '--frozen-lockfile'], { cwd: ROOT })
  }
}

const canListen = (port, host) => new Promise((resolve) => {
  const s = net.createServer()
  s.once('error', () => resolve(false))
  s.once('listening', () => s.close(() => resolve(true)))
  s.listen(port, host)
})

async function freePort(port, hosts = ['127.0.0.1']) {
  for (const host of hosts) {
    if (!(await canListen(port, host))) return freePort(port + 1, hosts)
  }
  return port
}

async function waitHealthy(port, child, ms = 90_000) {
  const t = Date.now()
  while (Date.now() - t < ms) {
    if (child.exitCode !== null) return false
    try { if ((await fetch(`http://127.0.0.1:${port}/api/health`)).ok) return true } catch { /* aún arrancando */ }
    await new Promise((r) => setTimeout(r, 400))
  }
  return false
}

const children = []
function start(name, color, cmd, args, opts) {
  const p = spawn(cmd, args, { ...opts, env: { ...process.env, FORCE_COLOR: '1', ...opts.env } })
  const tag = `${color}${name.padEnd(3)}${c.reset} │ `
  const pipe = (stream, out) => {
    let buf = ''
    stream.on('data', (d) => {
      buf += d.toString()
      const lines = buf.split(/\r?\n/); buf = lines.pop()
      for (const l of lines) if (l.trim()) out.write(tag + l + '\n')
    })
  }
  pipe(p.stdout, process.stdout); pipe(p.stderr, process.stderr)
  p.on('exit', (code) => {
    if (stopping || p.restarting) return
    if (name === 'api' && !PROD && apiReady) { log(`${c.red}La API se ha detenido por un error. Corrígelo y guarda: se reiniciará sola.${c.reset}`); return }
    log(`${c.red}${name} se ha detenido (código ${code}). Cerrando…${c.reset}`); stop(1)
  })
  children.push(p)
  return p
}

function killTree(p) {
  if (p.exitCode !== null) return Promise.resolve()
  return new Promise((resolve) => {
    p.once('exit', resolve)
    if (isWin) spawnSync('taskkill', ['/pid', String(p.pid), '/T', '/F'], { stdio: 'ignore' })
    else p.kill('SIGTERM')
  })
}

let stopping = false
let apiReady = false
function stop(code = 0) {
  if (stopping) return
  stopping = true
  for (const p of children) {
    if (p.exitCode !== null) continue
    if (isWin) spawnSync('taskkill', ['/pid', String(p.pid), '/T', '/F'], { stdio: 'ignore' })
    else p.kill('SIGTERM')
  }
  process.exit(code)
}
process.on('SIGINT', () => stop(0))
process.on('SIGTERM', () => stop(0))

// ---------------------------------------------------------------------------
ensurePython()
await ensureGpu()
ensureNode()

const apiPort = await freePort(Number(process.env.RACEFINDER_API_PORT_START) || 8000)
const apiEnv = { RACEFINDER_DEV: PROD ? '0' : '1', PYTHONUNBUFFERED: '1' }
if (PROD) {
  log('Compilando la interfaz…')
  run(process.execPath, [VITE, 'build'], { cwd: FRONTEND })
}
const uvicornArgs = ['-m', 'uvicorn', 'app.main:get_app', '--factory', '--host', '127.0.0.1', '--port', String(apiPort), '--log-level', 'warning']
const startApi = () => start('api', c.cyan, VENV_PY, uvicornArgs, { cwd: BACKEND, env: apiEnv })
log(`Arrancando API en http://127.0.0.1:${apiPort} …`)
let api = startApi()
if (!(await waitHealthy(apiPort, api))) fail('La API no ha arrancado. Revisa los mensajes de arriba.')
apiReady = true

// Recarga propia del backend al guardar un .py (el --reload de uvicorn se cuelga en Windows sin consola).
// La cola de análisis es persistente: tras reiniciar continúa donde iba.
if (!PROD) {
  let timer = null, busy = false
  fs.watch(path.join(BACKEND, 'app'), { recursive: true }, (_e, file) => {
    if (!file || !file.endsWith('.py')) return
    clearTimeout(timer)
    timer = setTimeout(async () => {
      if (busy || stopping) return
      busy = true
      log(`${c.dim}Cambios en ${file}: reiniciando la API…${c.reset}`)
      api.restarting = true
      await killTree(api)
      api = startApi()
      if (await waitHealthy(apiPort, api, 60_000)) log(`${c.dim}API lista${c.reset}`)
      busy = false
    }, 300)
  })
}

if (NETWORK) {
  // On Windows, a wildcard bind can succeed even if the port is taken on a specific IP.
  const hosts = isWin
    ? [...Object.values(networkInterfaces()).flat().filter(({ family }) => family === 'IPv4').map(({ address }) => address), '0.0.0.0']
    : ['0.0.0.0']
  const webPort = await freePort(4173, hosts)
  start('web', c.green, process.execPath, [VITE, 'preview', '--host', '0.0.0.0', '--port', String(webPort), '--strictPort', ...(process.env.RACEFINDER_NO_OPEN ? [] : ['--open'])], {
    cwd: FRONTEND, env: { RACEFINDER_API_PORT: String(apiPort) },
  })
  log(`${c.green}${c.bold}Abre → http://127.0.0.1:${webPort}${c.reset}  (Ctrl+C para salir)`)
  log(`${c.yellow}Modo red: sin contraseña. Cualquiera en tu red puede ver y borrar la biblioteca.${c.reset}`)
} else if (PROD) {
  log(`${c.green}${c.bold}Listo → http://127.0.0.1:${apiPort}${c.reset}  (Ctrl+C para salir)`)
  if (!process.env.RACEFINDER_NO_OPEN) {
  const opener = isWin ? ['cmd', ['/c', 'start', '', `http://127.0.0.1:${apiPort}`]] : ['xdg-open', [`http://127.0.0.1:${apiPort}`]]
  spawn(opener[0], opener[1], { stdio: 'ignore', detached: true }).unref()
  }
} else {
  const webPort = await freePort(5173)
  start('web', c.green, process.execPath, [VITE, '--host', '127.0.0.1', '--port', String(webPort), '--strictPort', ...(process.env.RACEFINDER_NO_OPEN ? [] : ['--open'])], {
    cwd: FRONTEND, env: { RACEFINDER_API_PORT: String(apiPort) },
  })
  log(`${c.green}${c.bold}Abre → http://127.0.0.1:${webPort}${c.reset}  (Ctrl+C para salir)`)
}
