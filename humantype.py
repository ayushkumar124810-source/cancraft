#!/usr/bin/env python3
"""
HumanType v2 — VS Code extension ke saath real editor typing.
Usage: python3 humantype.py
"""

import os, sys, json, time, random, signal, socket
import urllib.request, urllib.parse

# ─── CONFIG ──────────────────────────────────────────────────────
PORT          = 7799
HOST          = '127.0.0.1'
PROGRESS_FILE = '.humantype_progress.json'

SPEED_PRESETS = {
    '1': 180, '2': 100, '3': 60, '4': 30, '5': 15
}
TYPO_PRESETS = {
    '0': 0.0, '1': 0.04, '2': 0.08, '3': 0.14
}

SKIP_DIRS = {
    'node_modules','.git','dist','build','out','.next',
    '__pycache__','.cache','coverage','.nyc_output','vendor',
    '.venv','venv','env','.env','target','bin','obj',
}
SKIP_EXTS = {
    '.png','.jpg','.jpeg','.gif','.svg','.ico',
    '.woff','.woff2','.ttf','.eot','.otf',
    '.mp4','.mp3','.wav','.ogg',
    '.zip','.tar','.gz','.rar','.7z',
    '.lock','.map','.DS_Store','.pyc','.pyo',
    '.exe','.dll','.so','.dylib',
    '.pdf','.doc','.docx','.xls','.xlsx',
}
MAX_FILE_SIZE = 150 * 1024

# ─── COLORS ──────────────────────────────────────────────────────
class C:
    RESET  = '\033[0m';  BOLD   = '\033[1m';  DIM    = '\033[2m'
    RED    = '\033[91m'; GREEN  = '\033[92m'; YELLOW = '\033[93m'
    BLUE   = '\033[94m'; PURPLE = '\033[95m'; CYAN   = '\033[96m'
    WHITE  = '\033[97m'

def p(text, *codes):
    print(''.join(codes) + text + C.RESET)

def banner():
    print(C.PURPLE + C.BOLD + """
  ██╗  ██╗██╗   ██╗███╗   ███╗ █████╗ ███╗   ██╗████████╗██╗   ██╗██████╗ ███████╗
  ██║  ██║██║   ██║████╗ ████║██╔══██╗████╗  ██║╚══██╔══╝╚██╗ ██╔╝██╔══██╗██╔════╝
  ███████║██║   ██║██╔████╔██║███████║██╔██╗ ██║   ██║    ╚████╔╝ ██████╔╝█████╗
  ██╔══██║██║   ██║██║╚██╔╝██║██╔══██║██║╚██╗██║   ██║     ╚██╔╝  ██╔═══╝ ██╔══╝
  ██║  ██║╚██████╔╝██║ ╚═╝ ██║██║  ██║██║ ╚████║   ██║      ██║   ██║     ███████╗
  ╚═╝  ╚═╝ ╚═════╝ ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝   ╚═╝      ╚═╝   ╚═╝     ╚══════╝
""" + C.RESET)
    p('  VS Code editor mein real human-like typing — ek file at a time\n', C.DIM)

# ─── SOCKET CLIENT ───────────────────────────────────────────────

class VSCodeClient:
    def __init__(self):
        self.sock   = None
        self.buffer = ''

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((HOST, PORT))
        self.sock.settimeout(2.0)
        p(f'  ✓ VS Code extension se connect ho gaya!', C.GREEN, C.BOLD)

    def send(self, obj):
        msg = json.dumps(obj) + '\n'
        self.sock.sendall(msg.encode())

    def recv(self, timeout=10):
        """Receive next JSON message."""
        self.sock.settimeout(timeout)
        end = time.time() + timeout
        while time.time() < end:
            try:
                chunk = self.sock.recv(4096).decode()
                if chunk:
                    self.buffer += chunk
                    if '\n' in self.buffer:
                        line, self.buffer = self.buffer.split('\n', 1)
                        return json.loads(line)
            except socket.timeout:
                continue
            except Exception:
                break
        return None

    def ping(self):
        self.send({'action': 'ping'})
        resp = self.recv(5)
        return resp and resp.get('action') == 'pong'

    def type_file(self, filepath, content, config, on_progress=None):
        """Send type_content command and wait for completion."""
        self.send({
            'action' : 'type_content',
            'path'   : filepath,
            'content': content,
            'config' : config,
        })

        total = len(content)
        while True:
            msg = self.recv(timeout=300)
            if not msg:
                p('  ✗ Extension ne respond nahi kiya', C.RED)
                return False

            if msg['action'] == 'progress':
                if on_progress:
                    on_progress(msg['charsTyped'], msg['total'], msg['wpm'])

            elif msg['action'] == 'typing_done':
                return True

            elif msg['action'] == 'stopped':
                return False

            elif msg['action'] == 'error':
                p(f'  ✗ Extension error: {msg.get("message")}', C.RED)
                return False

    def stop(self):
        try:
            self.send({'action': 'stop'})
        except: pass

    def close(self):
        try: self.sock.close()
        except: pass


# ─── GITHUB ──────────────────────────────────────────────────────

def parse_github_url(url):
    url = url.strip().rstrip('/')
    if 'github.com' in url:
        parts = url.split('github.com/')[-1].split('/')
    else:
        parts = url.split('/')
    parts = [p for p in parts if p and p not in ('tree','blob')]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return None, None

def github_api(path, token=None):
    url = f'https://api.github.com{path}'
    req = urllib.request.Request(url)
    req.add_header('Accept', 'application/vnd.github.v3+json')
    req.add_header('User-Agent', 'HumanType/2.0')
    if token:
        req.add_header('Authorization', f'token {token}')
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

def fetch_raw(url, token=None):
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'HumanType/2.0')
    if token:
        req.add_header('Authorization', f'token {token}')
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode('utf-8', errors='replace')

def get_all_files(owner, repo, token=None):
    p(f'\n  📡 Repo fetch ho raha hai: {owner}/{repo}', C.CYAN)
    info   = github_api(f'/repos/{owner}/{repo}', token)
    branch = info.get('default_branch', 'main')
    p(f'  🌿 Branch: {branch}', C.DIM)

    tree = github_api(f'/repos/{owner}/{repo}/git/trees/{branch}?recursive=1', token)
    files, skipped = [], []

    for item in tree.get('tree', []):
        if item['type'] != 'blob': continue
        path_  = item['path']
        size   = item.get('size', 0)
        parts  = path_.split('/')
        if any(d in SKIP_DIRS for d in parts[:-1]):
            skipped.append(path_); continue
        _, ext = os.path.splitext(path_)
        if ext.lower() in SKIP_EXTS:
            skipped.append(path_); continue
        if size > MAX_FILE_SIZE:
            skipped.append(f'{path_} (too large)'); continue
        files.append({
            'path': path_, 'size': size,
            'url': f'https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path_}'
        })

    files = smart_sort(files)
    p(f'  ✓ {len(files)} files milein type karne ke liye', C.GREEN)
    p(f'  ○ {len(skipped)} files skip honge', C.DIM)
    return files

def smart_sort(files):
    priority_names = {
        'package.json','readme.md','readme','.env.example',
        'tsconfig.json','webpack.config.js','vite.config.js',
        'dockerfile','docker-compose.yml','.gitignore',
    }
    def key(f):
        name  = os.path.basename(f['path']).lower()
        path_ = f['path'].lower()
        if name in priority_names:    return (0, path_)
        if 'test' in path_ or 'spec' in path_: return (3, path_)
        depth = path_.count('/')
        return (1 + min(depth, 1), path_)
    return sorted(files, key=key)

# ─── PROGRESS ────────────────────────────────────────────────────

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE) as f:
            return json.load(f)
    return None

def save_progress(data):
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(data, f, indent=2)

def clear_progress():
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

# ─── INPUT HELPERS ───────────────────────────────────────────────

def ask(prompt, default=None, options=None):
    if default is not None:
        prompt = f'  {prompt} [{C.CYAN}{default}{C.RESET}]: '
    else:
        prompt = f'  {prompt}: '
    while True:
        try:
            val = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print(); sys.exit(0)
        if not val and default is not None: return str(default)
        if not val:
            print(C.YELLOW + '    ↑ Zaroori hai.' + C.RESET); continue
        if options and val not in options:
            print(C.YELLOW + f'    ↑ Sirf {"/".join(options)} daalo.' + C.RESET); continue
        return val

# ─── SIGNAL ──────────────────────────────────────────────────────

_client  = None
_session = {}

def handle_interrupt(sig, frame):
    print(C.YELLOW + C.BOLD + '\n\n  ⏸  Ctrl+C — Paused!' + C.RESET)
    if _client:
        try: _client.stop()
        except: pass
    if _session:
        save_progress(_session)
        p(f'  💾 Progress save hua: {PROGRESS_FILE}', C.GREEN)
        p(f'  ▶  Resume: python3 humantype.py', C.CYAN)
        done  = sum(1 for f in _session.get('files',[]) if f.get('done'))
        total = len(_session.get('files',[]))
        p(f'  📊 {done}/{total} files complete\n', C.DIM)
    sys.exit(0)

signal.signal(signal.SIGINT, handle_interrupt)

# ─── MAIN ────────────────────────────────────────────────────────

def main():
    global _client, _session
    banner()

    # ── Connect to VS Code extension ─────────────────────────
    p('  🔌 VS Code extension se connect ho raha hoon...', C.CYAN)
    client = VSCodeClient()
    try:
        client.connect()
        if not client.ping():
            raise Exception('Ping failed')
    except Exception as e:
        p('\n  ✗ VS Code extension nahi mili!', C.RED, C.BOLD)
        p('  Extension install karo aur VS Code reload karo.', C.YELLOW)
        p('  Steps neeche dekho README mein.\n', C.DIM)
        sys.exit(1)

    _client = client

    # ── Resume check ─────────────────────────────────────────
    prev   = load_progress()
    resume = False

    if prev:
        p('\n  🔄 Pichli session mili!', C.YELLOW, C.BOLD)
        done  = sum(1 for f in prev.get('files',[]) if f.get('done'))
        total = len(prev.get('files',[]))
        p(f'     Repo: {prev.get("repo_url","?")}', C.DIM)
        p(f'     Progress: {done}/{total} files done', C.DIM)
        choice = ask('Resume karo? (y/n)', default='y', options=['y','n'])
        if choice == 'y':
            resume = True
        else:
            clear_progress(); prev = None

    # ── Setup ────────────────────────────────────────────────
    if resume and prev:
        repo_url = prev['repo_url']
        token    = prev.get('token')
        files    = prev['files']
        p(f'\n  ✓ Resuming: {repo_url}', C.GREEN)
    else:
        p('\n  📦 GitHub Repo', C.CYAN, C.BOLD)
        p('  ' + '─'*40, C.DIM)
        repo_url = ask('GitHub repo URL')
        p('\n  🔑 GitHub Token (optional)', C.DIM)
        token = ask('Token (Enter skip karo)', default='') or None

        owner, repo = parse_github_url(repo_url)
        if not owner:
            p('\n  ✗ URL sahi nahi. Format: https://github.com/owner/repo', C.RED)
            sys.exit(1)

        try:
            raw = get_all_files(owner, repo, token)
        except Exception as e:
            p(f'\n  ✗ Error: {e}', C.RED)
            sys.exit(1)

        files = [{'path': f['path'], 'url': f['url'], 'done': False}
                 for f in raw]

        p(f'\n  📋 Files preview ({len(files)} total):', C.CYAN)
        for i, f in enumerate(files[:12]):
            p(f'     {i+1:3}. {f["path"]}', C.DIM)
        if len(files) > 12:
            p(f'     ... aur {len(files)-12} files', C.DIM)

    # Config
    p('\n  ⚙  Typing Config', C.CYAN, C.BOLD)
    p('  ' + '─'*40, C.DIM)
    p('\n  Speed:', C.WHITE)
    p('    1=Very Slow  2=Slow  3=Medium  4=Fast  5=Very Fast', C.DIM)
    speed = ask('Speed (1-5)', default='3', options=['1','2','3','4','5'])

    p('\n  Typo Rate:', C.WHITE)
    p('    0=None  1=Low(4%)  2=Medium(8%)  3=High(14%)', C.DIM)
    typo = ask('Typo rate (0-3)', default='2', options=['0','1','2','3'])

    p('\n  AntiSlop (y/n):', C.WHITE)
    nat   = ask('Natural pauses', default='y')
    bk    = ask('Backspace corrections', default='y')
    think = ask('Thinking pauses', default='y')
    varr  = ask('Variable rhythm', default='y')

    config = {
        'baseMs'          : SPEED_PRESETS[speed],
        'typoRate'        : TYPO_PRESETS[typo],
        'naturalPauses'   : nat.lower()   == 'y',
        'backspace'       : bk.lower()    == 'y',
        'thinkingPauses'  : think.lower() == 'y',
        'variableRhythm'  : varr.lower()  == 'y',
    }

    # ── Save session ─────────────────────────────────────────
    _session = {
        'repo_url': repo_url,
        'token'   : token,
        'config'  : config,
        'files'   : files,
    }
    save_progress(_session)

    # ── Start typing ─────────────────────────────────────────
    p('\n  🚀 Typing start!', C.GREEN, C.BOLD)
    p('  Ctrl+C = pause/stop — progress save hoga\n', C.DIM)
    p('  ' + '═'*60, C.DIM)

    total_files = len(files)
    done_files  = 0

    for idx, finfo in enumerate(files):
        if finfo.get('done'):
            done_files += 1
            continue

        filepath = finfo['path']
        url      = finfo['url']

        p(f'\n  ━━━ File {idx+1}/{total_files} ━━━', C.PURPLE, C.BOLD)
        p(f'  📄 {filepath}', C.WHITE, C.BOLD)

        # Fetch content
        try:
            print(C.DIM + '  ⬇  GitHub se fetch ho raha hai...' + C.RESET, end='\r')
            content = fetch_raw(url, token)
            p(f'  ✓  {len(content)} chars fetched          ', C.GREEN)
        except Exception as e:
            p(f'  ✗  Fetch failed: {e} — skip', C.RED)
            finfo['done'] = True
            save_progress(_session)
            continue

        # Progress callback
        def on_progress(chars, total, wpm):
            pct     = chars / total * 100 if total else 0
            eta_s   = int((total - chars) * config['baseMs'] / 1000)
            eta_str = f'{eta_s//60}m {eta_s%60}s'
            bar_w   = 28
            filled  = int(bar_w * chars / total) if total else 0
            bar     = '█' * filled + '░' * (bar_w - filled)
            sys.stdout.write(
                C.CYAN + f'\r  [{bar}] {pct:.1f}% | WPM:{wpm} | ETA:{eta_str}   ' + C.RESET
            )
            sys.stdout.flush()
            # Save progress periodically
            finfo['chars_done'] = chars
            if chars % 200 == 0:
                save_progress(_session)

        # Type via extension
        ok = client.type_file(filepath, content, config, on_progress)
        print()

        if not ok:
            p('\n  ⏸  Stopped by user.', C.YELLOW)
            save_progress(_session)
            sys.exit(0)

        finfo['done'] = True
        done_files += 1
        save_progress(_session)
        p(f'\n  ✓ Done! ({done_files}/{total_files} files)', C.GREEN, C.BOLD)

        # Natural break between files
        if idx < total_files - 1:
            brk = random.uniform(1.5, 4.0)
            p(f'  ☕ Next file se pehle {brk:.1f}s break...', C.DIM)
            time.sleep(brk)

    # ── All done ─────────────────────────────────────────────
    p('\n\n  ' + '═'*60, C.GREEN)
    p('  🎉 SARI FILES TYPE HO GAYI! Project complete!', C.GREEN, C.BOLD)
    p(f'  📁 {total_files} files | {repo_url}', C.DIM)
    p('  ' + '═'*60 + '\n', C.GREEN)
    clear_progress()
    client.close()

if __name__ == '__main__':
    main()
