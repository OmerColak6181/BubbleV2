"""
bubble_server.py
Bubble'i ayni Wi-Fi/ag'daki diger cihazlardan (telefon, tablet, baska PC)
kullanilabilir hale getiren kucuk bir web sunucusu.

- Bir kere acilinca port + PIN sabitlenir (~/.config/masaustu-pet.env
  icine yazilir), bir sonraki acilista AYNISI kullanilir, yeniden
  uretilmez.
- Sohbet, not alma, dosya transferi (yukleme/indirme) destekler.
- Sohbetten gelen komutlar GERCEK makinede calisir (ayni masaustu_pet.py
  ask_ai_with_tools/run_terminal_command mekanizmasi uzerinden) - yikici
  komutlar yine onay ister (yes/no butonlari sohbette gorunur).

Kullanim (masaustu_pet.py icinden):
    from bubble_server import start_server, stop_server, get_server_info

    start_server(reply_fn=generate_reply_for_session, session_cls=RemoteChatSession)
    ...
    stop_server()
"""

import os
import re
import io
import secrets
import socket
import threading

try:
    from flask import (
        Flask, request, session, redirect, url_for, send_file,
        jsonify, abort,
    )
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False

try:
    from flask_sock import Sock
    HAS_SOCK = True
except ImportError:
    HAS_SOCK = False

try:
    import qrcode
    HAS_QRCODE = True
except ImportError:
    HAS_QRCODE = False


ENV_PATH = os.path.expanduser("~/.config/masaustu-pet.env")
TRANSFER_DIR = os.path.expanduser("~/bubble-klasoru/Transferler")
AVATAR_PATH = os.path.expanduser("~/bubble-klasoru/web/bubble_avatar.png")

_server_thread = None
_flask_app = None
_sessions = {}  # {cihaz_id: RemoteChatSession}
_session_cls = None
_reply_fn = None
_accessory_list_fn = None
_accessory_toggle_fn = None


# ---------------------------------------------------------------- config --
def _read_env() -> dict:
    values = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    values[k.strip()] = v.strip()
    return values


def _write_env_keys(updates: dict):
    os.makedirs(os.path.dirname(ENV_PATH), exist_ok=True)
    values = _read_env()
    values.update(updates)
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def get_server_config():
    """Port + PIN'i getirir; yoksa BIR KERE uretip kaydeder, bir sonraki
    cagrida ayni degerleri doner (yeniden uretmez)."""
    values = _read_env()
    port = values.get("BUBBLE_SERVER_PORT", "").strip()
    pin = values.get("BUBBLE_SERVER_PIN", "").strip()
    secret = values.get("BUBBLE_SERVER_SECRET", "").strip()
    changed = {}
    if not port:
        port = "8765"
        changed["BUBBLE_SERVER_PORT"] = port
    if not pin:
        pin = f"{secrets.randbelow(10000):04d}"
        changed["BUBBLE_SERVER_PIN"] = pin
    if not secret:
        secret = secrets.token_hex(16)
        changed["BUBBLE_SERVER_SECRET"] = secret
    if changed:
        _write_env_keys(changed)
    return {"port": int(port), "pin": pin, "secret": secret}


def get_local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def get_server_info():
    cfg = get_server_config()
    ip = get_local_ip()
    url = f"http://{ip}:{cfg['port']}"
    return {"url": url, "port": cfg["port"], "pin": cfg["pin"], "running": _server_thread is not None}


def make_qr_png_bytes(url: str):
    if not HAS_QRCODE:
        return None
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- flask ---
_PAGE = """
<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bubble</title>
<style>
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; background: #eef2f7;
         margin: 0; display: flex; flex-direction: column; align-items: center; min-height: 100vh; }
  header { padding: 18px; text-align: center; }
  header img { width: 90px; height: 90px; }
  #tabs { display: flex; gap: 6px; margin-bottom: 10px; }
  #tabs button { border: none; background: #fff; padding: 8px 16px; border-radius: 20px;
                 font-weight: bold; color: #555; cursor: pointer; }
  #tabs button.active { background: #4da3ff; color: white; }
  .panel { width: 100%; max-width: 480px; flex: 1; display: none; flex-direction: column; padding: 0 12px 12px; box-sizing: border-box; }
  .panel.active { display: flex; }
  #chat { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding: 8px 0; }
  .bubble { max-width: 75%; padding: 10px 14px; border-radius: 14px; line-height: 1.35; white-space: pre-wrap; }
  .user { align-self: flex-end; background: #4da3ff; color: white; }
  .bot { align-self: flex-start; background: #fff; color: #222; }
  .confirm { display: flex; gap: 8px; align-self: flex-start; }
  .confirm button { border: none; border-radius: 8px; padding: 8px 14px; font-weight: bold; cursor: pointer; }
  .confirm .yes { background: #4da3ff; color: white; }
  .confirm .no { background: #e0e0e0; }
  #inputRow { display: flex; gap: 8px; padding-top: 8px; }
  #inputRow input { flex: 1; border: 1px solid #ddd; border-radius: 20px; padding: 10px 16px; font-size: 15px; }
  #inputRow button { border: none; background: #4da3ff; color: white; border-radius: 20px; padding: 0 18px; font-weight: bold; }
  #files { list-style: none; padding: 0; }
  #files li { background: #fff; margin-bottom: 6px; padding: 10px 14px; border-radius: 10px;
              display: flex; justify-content: space-between; align-items: center; }
  #files li a { color: #4da3ff; text-decoration: none; font-weight: bold; }
  .upload-box { background: #fff; border-radius: 10px; padding: 14px; margin-bottom: 12px; text-align: center; }
  .note { color: #888; font-size: 12px; text-align: center; padding: 8px; }
  #dressAvatarWrap { text-align: center; margin-bottom: 10px; }
  #dressAvatarWrap img { width: 120px; height: 120px; }
  .acc-item { background: #fff; border-radius: 10px; padding: 10px 14px; margin-bottom: 6px;
              display: flex; align-items: center; justify-content: space-between; }
  .acc-item.active { outline: 2px solid #4da3ff; }
  .acc-item button { border: none; border-radius: 8px; padding: 6px 12px; font-weight: bold;
                      cursor: pointer; }
  .acc-item.active button { background: #4da3ff; color: white; }
  .acc-item:not(.active) button { background: #e0e0e0; }
</style></head>
<body>
<header>
  <img src="/avatar.png" alt="Bubble" id="headerAvatar">
  <div id="tabs">
    <button class="active" data-tab="chatPanel">💬 Sohbet</button>
    <button data-tab="filesPanel">📁 Dosyalar</button>
    <button data-tab="dressPanel">👗 Giydir</button>
    <button onclick="window.location.href='/game/snake'">🐍 Yılan</button>
  </div>
</header>

<div class="panel active" id="chatPanel">
  <div id="chat"></div>
  <div id="inputRow">
    <input id="msgInput" placeholder="Bubble'a yaz..." autocomplete="off">
    <button onclick="sendMsg()">Gönder</button>
  </div>
</div>

<div class="panel" id="filesPanel">
  <div class="upload-box">
    <input type="file" id="fileInput">
    <button onclick="uploadFile()">Yükle (bilgisayara gönder)</button>
  </div>
  <ul id="files"></ul>
</div>

<div class="panel" id="dressPanel">
  <div id="dressAvatarWrap"><img id="dressAvatar" src="/avatar.png"></div>
  <div id="accList"></div>
  <div class="note">Kendi kıyafetini çizip eklemek şimdilik sadece bilgisayardaki Bubble'dan yapılabiliyor - burada sadece daha önce eklenmiş kıyafetleri giydirip çıkarabilirsin.</div>
</div>

<script>
function showTab(id) {
  document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.id === id));
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === id));
  if (id === 'filesPanel') loadFiles();
  if (id === 'dressPanel') loadAccessories();
}
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => showTab(b.dataset.tab));

function refreshAvatar() {
  const t = Date.now();
  document.getElementById('headerAvatar').src = '/avatar.png?t=' + t;
  document.getElementById('dressAvatar').src = '/avatar.png?t=' + t;
}

async function loadAccessories() {
  const r = await fetch('/api/accessories');
  const data = await r.json();
  const wrap = document.getElementById('accList');
  wrap.innerHTML = '';
  data.items.forEach(item => {
    const row = document.createElement('div');
    row.className = 'acc-item' + (item.active ? ' active' : '');
    const label = document.createElement('span');
    label.textContent = item.name + (item.custom ? ' ✏️' : '');
    const btn = document.createElement('button');
    btn.textContent = item.active ? 'Çıkar' : 'Giydir';
    btn.onclick = async () => {
      await fetch('/api/accessories/toggle', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({name: item.name}),
      });
      refreshAvatar();
      loadAccessories();
    };
    row.appendChild(label);
    row.appendChild(btn);
    wrap.appendChild(row);
  });
  if (!data.items.length) wrap.innerHTML = '<div class="note">Henüz aksesuar yok.</div>';
}


function addBubble(text, who) {
  const chat = document.getElementById('chat');
  const div = document.createElement('div');
  div.className = 'bubble ' + who;
  div.textContent = text;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

function addConfirm() {
  const chat = document.getElementById('chat');
  const row = document.createElement('div');
  row.className = 'confirm';
  const yes = document.createElement('button'); yes.className='yes'; yes.textContent='✅ Evet';
  const no = document.createElement('button'); no.className='no'; no.textContent='❌ Hayır';
  yes.onclick = () => { row.remove(); doSend('evet çalıştır'); };
  no.onclick = () => { row.remove(); doSend('hayır'); };
  row.appendChild(yes); row.appendChild(no);
  chat.appendChild(row);
  chat.scrollTop = chat.scrollHeight;
}

async function doSend(text) {
  addBubble(text, 'user');
  const r = await fetch('/api/chat', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message: text}),
  });
  const data = await r.json();
  addBubble(data.reply || '...', 'bot');
  if (data.needs_confirm) addConfirm();
}

function sendMsg() {
  const input = document.getElementById('msgInput');
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  doSend(text);
}
document.getElementById('msgInput').addEventListener('keydown', e => { if (e.key === 'Enter') sendMsg(); });

async function loadFiles() {
  const r = await fetch('/api/files');
  const data = await r.json();
  const ul = document.getElementById('files');
  ul.innerHTML = '';
  data.files.forEach(f => {
    const li = document.createElement('li');
    li.innerHTML = `<span>${f}</span><a href="/api/download/${encodeURIComponent(f)}">İndir</a>`;
    ul.appendChild(li);
  });
  if (!data.files.length) ul.innerHTML = '<div class="note">Henüz dosya yok.</div>';
}

async function uploadFile() {
  const inp = document.getElementById('fileInput');
  if (!inp.files.length) return;
  const fd = new FormData();
  fd.append('file', inp.files[0]);
  await fetch('/api/upload', { method: 'POST', body: fd });
  inp.value = '';
  loadFiles();
}

addBubble('Merhaba! Ben Bubble 👋 Bana yazabilir ya da Dosyalar sekmesinden dosya gönderip alabilirsin.', 'bot');
</script>
</body></html>
"""

_LOGIN_PAGE = """
<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Bubble - Giriş</title>
<style>
  body { font-family: sans-serif; background: #eef2f7; display: flex; align-items: center;
         justify-content: center; height: 100vh; margin: 0; }
  form { background: white; padding: 24px; border-radius: 14px; text-align: center; }
  input { font-size: 22px; letter-spacing: 6px; text-align: center; padding: 10px; width: 140px;
          border: 1px solid #ddd; border-radius: 8px; }
  button { display: block; margin: 14px auto 0; background: #4da3ff; color: white; border: none;
           padding: 10px 24px; border-radius: 20px; font-weight: bold; }
  .err { color: #e05555; margin-top: 8px; }
</style></head><body>
<form method="post">
  <div>🎈 Bubble'a bağlanmak için PIN gir</div>
  <input name="pin" inputmode="numeric" maxlength="4" autofocus>
  <button type="submit">Gir</button>
  {err}
</form>
</body></html>
"""


_SNAKE_PAGE = """
<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">
<title>Bubble - Yılan</title>
<style>
  body { margin: 0; background: #1b1f2a; color: #eee; font-family: sans-serif;
         display: flex; flex-direction: column; align-items: center; min-height: 100vh; }
  header { padding: 10px; display: flex; align-items: center; gap: 10px; }
  header a { color: #4da3ff; text-decoration: none; font-weight: bold; }
  #scores { display: flex; gap: 10px; flex-wrap: wrap; padding: 0 10px 6px; font-size: 13px; }
  .score-chip { padding: 3px 10px; border-radius: 12px; background: #2a2f3d; }
  canvas { background: #10131b; border-radius: 8px; touch-action: none; max-width: 96vw; max-height: 60vh; }
  #padWrap { display: grid; grid-template-columns: 60px 60px 60px; grid-template-rows: 60px 60px 60px;
             gap: 6px; margin-top: 14px; }
  #padWrap button { font-size: 22px; border: none; border-radius: 10px; background: #2a2f3d; color: #eee; }
  #padWrap button:active { background: #4da3ff; }
  #msg { padding: 8px; text-align: center; color: #ffb74d; min-height: 20px; }
</style></head>
<body>
<header><a href="/">⬅ Bubble</a><b>🐍 Yılan - ortak tahta</b></header>
<div id="scores"></div>
<canvas id="cv" width="440" height="440"></canvas>
<div id="msg"></div>
<div id="padWrap">
  <div></div><button id="up">↑</button><div></div>
  <button id="left">←</button><div></div><button id="right">→</button>
  <div></div><button id="down">↓</button><div></div>
</div>
<script>
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const proto = location.protocol === 'https:' ? 'wss' : 'ws';
const ws = new WebSocket(`${proto}://${location.host}/ws/snake`);
let myId = null;
let latest = null;

ws.onmessage = (ev) => {
  const data = JSON.parse(ev.data);
  if (data.type === 'welcome') { myId = data.id; render(data.state); }
  if (data.type === 'state') render(data.state);
};
ws.onclose = () => { document.getElementById('msg').textContent = 'Bağlantı kesildi - sayfayı yenile.'; };

function send(dx, dy) {
  if (ws.readyState === 1) ws.send(JSON.stringify({ type: 'dir', dx, dy }));
}

document.getElementById('up').onclick = () => send(0, -1);
document.getElementById('down').onclick = () => send(0, 1);
document.getElementById('left').onclick = () => send(-1, 0);
document.getElementById('right').onclick = () => send(1, 0);

window.addEventListener('keydown', (e) => {
  const map = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0],
                w: [0, -1], s: [0, 1], a: [-1, 0], d: [1, 0] };
  if (map[e.key]) { send(...map[e.key]); e.preventDefault(); }
});

// basit kaydırma (swipe) kontrolu - telefon icin
let touchStart = null;
cv.addEventListener('touchstart', (e) => { touchStart = e.touches[0]; });
cv.addEventListener('touchend', (e) => {
  if (!touchStart) return;
  const dx = e.changedTouches[0].clientX - touchStart.clientX;
  const dy = e.changedTouches[0].clientY - touchStart.clientY;
  if (Math.abs(dx) > Math.abs(dy)) send(dx > 0 ? 1 : -1, 0);
  else send(0, dy > 0 ? 1 : -1);
  touchStart = null;
});

function render(state) {
  latest = state;
  const cell = cv.width / state.grid;
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.fillStyle = '#ff6b6b';
  ctx.fillRect(state.food[0] * cell, state.food[1] * cell, cell, cell);
  const scoresDiv = document.getElementById('scores');
  scoresDiv.innerHTML = '';
  for (const [pid, p] of Object.entries(state.players)) {
    ctx.fillStyle = p.alive ? p.color : '#555';
    p.body.forEach(([x, y]) => ctx.fillRect(x * cell + 1, y * cell + 1, cell - 2, cell - 2));
    const chip = document.createElement('div');
    chip.className = 'score-chip';
    chip.style.borderLeft = `4px solid ${p.color}`;
    const me = pid === myId ? ' (sen)' : '';
    chip.textContent = `${p.name}${me}: ${p.score}${p.alive ? '' : ' 💀'}`;
    scoresDiv.appendChild(chip);
  }
}
</script>
</body></html>
"""


def _create_app(secret: str, pin: str):
    app = Flask(__name__)
    app.secret_key = secret
    sock = Sock(app) if HAS_SOCK else None

    @app.before_request
    def _require_pin():
        if request.path in ("/login", "/favicon.ico") or request.path.startswith("/static"):
            return None
        # Ayni bilgisayardan (Bubble'in kendi penceresi) gelen istekler icin
        # PIN sormaya gerek yok - PIN sadece agdaki DIGER cihazlar icin.
        if request.remote_addr in ("127.0.0.1", "::1"):
            return None
        if not session.get("ok"):
            return redirect(url_for("login"))
        return None

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if request.form.get("pin", "").strip() == pin:
                session["ok"] = True
                session.permanent = True
                return redirect(url_for("index"))
            return _LOGIN_PAGE.replace("{err}", '<div class="err">Yanlış PIN</div>')
        return _LOGIN_PAGE.replace("{err}", "")

    @app.route("/")
    def index():
        return _PAGE

    @app.route("/avatar.png")
    def avatar():
        if os.path.exists(AVATAR_PATH):
            return send_file(AVATAR_PATH, mimetype="image/png")
        abort(404)

    @app.route("/game/snake")
    def game_snake():
        return _SNAKE_PAGE

    if sock is not None:
        @sock.route("/ws/snake")
        def ws_snake(ws):
            import secrets as _secrets
            import json as _json
            from snake_game import game as snake_game_instance

            pid = _secrets.token_hex(4)
            name = f"Oyuncu-{pid[:4]}"
            snake_game_instance.add_player(pid, name)
            snake_game_instance.add_listener(ws)
            snake_game_instance.start()
            try:
                ws.send(_json.dumps({
                    "type": "welcome", "id": pid,
                    "state": snake_game_instance.get_state(),
                }))
                while True:
                    raw = ws.receive()
                    if raw is None:
                        break
                    try:
                        msg = _json.loads(raw)
                    except ValueError:
                        continue
                    if msg.get("type") == "dir":
                        snake_game_instance.set_direction(pid, msg.get("dx", 0), msg.get("dy", 0))
            finally:
                snake_game_instance.remove_listener(ws)
                snake_game_instance.remove_player(pid)

    def _device_id():
        did = session.get("device_id")
        if not did:
            did = secrets.token_hex(8)
            session["device_id"] = did
        return did

    @app.route("/api/chat", methods=["POST"])
    def api_chat():
        data = request.get_json(silent=True) or {}
        text = (data.get("message") or "").strip()
        if not text:
            return jsonify({"reply": ""})
        did = _device_id()
        if did not in _sessions:
            _sessions[did] = _session_cls()
        sess = _sessions[did]
        reply = _reply_fn(text, sess)
        return jsonify({"reply": reply, "needs_confirm": bool(getattr(sess, "pending_cmd", None))})

    @app.route("/api/accessories")
    def api_accessories():
        items = _accessory_list_fn() if _accessory_list_fn else []
        return jsonify({"items": items})

    @app.route("/api/accessories/toggle", methods=["POST"])
    def api_accessories_toggle():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        if not name or not _accessory_toggle_fn:
            return jsonify({"ok": False}), 400
        _accessory_toggle_fn(name)
        return jsonify({"ok": True})

    @app.route("/api/files")
    def api_files():
        os.makedirs(TRANSFER_DIR, exist_ok=True)
        names = sorted(os.listdir(TRANSFER_DIR))
        return jsonify({"files": names})

    @app.route("/api/upload", methods=["POST"])
    def api_upload():
        f = request.files.get("file")
        if not f or not f.filename:
            return jsonify({"ok": False}), 400
        os.makedirs(TRANSFER_DIR, exist_ok=True)
        safe_name = re.sub(r"[/\\]", "_", f.filename)
        f.save(os.path.join(TRANSFER_DIR, safe_name))
        return jsonify({"ok": True, "name": safe_name})

    @app.route("/api/download/<path:name>")
    def api_download(name):
        safe_name = re.sub(r"[/\\]", "_", name)
        path = os.path.join(TRANSFER_DIR, safe_name)
        if not os.path.isfile(path):
            abort(404)
        return send_file(path, as_attachment=True)

    return app


# --------------------------------------------------------------- kontrol --
def start_server(reply_fn, session_cls, accessory_list_fn=None, accessory_toggle_fn=None):
    """Sunucuyu (eğer zaten çalışmıyorsa) arka plan thread'inde başlatır.
    Port/PIN sabit (bir kere üretilip .env'e kaydedilmiş) - her seferinde
    aynısı kullanılır."""
    global _server_thread, _flask_app, _reply_fn, _session_cls
    global _accessory_list_fn, _accessory_toggle_fn
    if not HAS_FLASK:
        raise RuntimeError(
            "Flask kurulu değil. Terminalde şunu çalıştır: pip install flask"
        )
    if _server_thread is not None:
        return get_server_info()  # zaten çalışıyor

    _reply_fn = reply_fn
    _session_cls = session_cls
    _accessory_list_fn = accessory_list_fn
    _accessory_toggle_fn = accessory_toggle_fn
    cfg = get_server_config()
    _flask_app = _create_app(cfg["secret"], cfg["pin"])

    def _run():
        _flask_app.run(host="0.0.0.0", port=cfg["port"], threaded=True, use_reloader=False)

    _server_thread = threading.Thread(target=_run, daemon=True)
    _server_thread.start()
    return get_server_info()


def stop_server():
    """Not: Flask'ın geliştirme sunucusu programatik olarak temiz
    durdurulamaz (bilinen bir kısıt) - burada sadece 'kapalı' durumunu
    işaretliyoruz; gerçek kapatma için Bubble'ın kendisinin yeniden
    başlatılması gerekir. Bu yüzden tray menüsünde kapatma, kullanıcıya
    bunu açıkça söyler."""
    global _server_thread
    _server_thread = None
