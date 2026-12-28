import os, re, struct, shutil, threading

BASE = "/storage/emulated/0"
DST = BASE + "/Download"
S = 2048
sec = lambda n: (n + S - 1) // S
both32 = lambda n: struct.pack("<I", n) + struct.pack(">I", n)
both16 = lambda n: struct.pack("<H", n) + struct.pack(">H", n)

class Node:
    def __init__(self, path, name, parent=None):
        self.path, self.name = path, name
        self.parent = parent or self
        self.isdir = os.path.isdir(path)
        self.lba = 0
        self.size = 0 if self.isdir else os.path.getsize(path)
        self.kids = []
        if self.isdir:
            for n in sorted(os.listdir(path), key=str.upper):
                self.kids.append(Node(os.path.join(path, n), n.encode("ascii"), self))

def record(n, name):
    length = 33 + len(name) + (1 - len(name) % 2)
    r = (bytes([length, 0]) + both32(n.lba) + both32(n.size) + bytes(7)
         + bytes([2 if n.isdir else 0, 0, 0]) + both16(1) + bytes([len(name)]) + name)
    return r.ljust(length, b"\0")

def directory(d):
    data = bytearray()
    items = [(d, b"\0"), (d.parent, b"\1")] + [(k, k.name) for k in d.kids]
    for n, name in items:
        r = record(n, name)
        if len(data) % S + len(r) > S:
            data += bytes(S - len(data) % S)
        data += r
    return bytes(data) + bytes(-len(data) % S)

def buat_iso(folder, out):
    root = Node(folder, b"\0")
    dirs = [root]
    for d in dirs:
        dirs += [k for k in d.kids if k.isdir]
    files = [k for d in dirs for k in d.kids if not k.isdir]
    num = {d: i + 1 for i, d in enumerate(dirs)}

    def path_table(e):
        t = b""
        for d in dirs:
            t += (bytes([len(d.name), 0]) + struct.pack(e + "IH", d.lba, num[d.parent])
                  + d.name + bytes(len(d.name) % 2))
        return t

    pt_size = len(path_table("<"))
    lpt = 18
    mpt = lpt + sec(pt_size)
    pos = mpt + sec(pt_size)
    for d in dirs:
        d.size = len(directory(d))
        d.lba = pos
        pos += sec(d.size)
    for f in files:
        f.lba = pos
        pos += sec(f.size)

    pvd = bytearray(S)
    def put(at, b): pvd[at:at + len(b)] = b
    put(0, b"\1CD001\1")
    put(8, b"PSP GAME".ljust(32))
    put(40, b"PSPGAME".ljust(32))
    put(80, both32(pos))
    put(120, both16(1))
    put(124, both16(1))
    put(128, both16(S))
    put(132, both32(pt_size))
    put(140, struct.pack("<I", lpt))
    put(148, struct.pack(">I", mpt))
    put(156, record(root, b"\0"))
    put(190, b" " * 623)
    for at in (813, 830, 847, 864):
        put(at, b"0" * 16)
    put(881, b"\1")

    with open(out, "wb") as o:
        o.write(bytes(16 * S) + pvd + b"\xffCD001\1".ljust(S, b"\0"))
        for e, at in (("<", lpt), (">", mpt)):
            o.seek(at * S)
            o.write(path_table(e))
        for d in dirs:
            o.seek(d.lba * S)
            o.write(directory(d))
        for f in files:
            o.seek(f.lba * S)
            with open(f.path, "rb") as i:
                shutil.copyfileobj(i, o)
        o.truncate(pos * S)

def cari_sd():
    ids = set()
    pola = re.compile(r"/(?:storage|mnt/media_rw)/([0-9A-Fa-f]{4}-[0-9A-Fa-f]{4})")
    try:
        with open("/proc/mounts") as f:
            ids.update(pola.findall(f.read()))
    except OSError:
        pass
    try:
        ids.update(n for n in os.listdir("/storage") if pola.fullmatch("/storage/" + n))
    except OSError:
        pass
    return ["/storage/" + i for i in sorted(ids)]

job = {"jalan": False, "persen": 0, "pesan": ""}

def adalah_game(p):
    return os.path.isdir(os.path.join(p, "PSP_GAME"))

def rapikan(nama):
    nama = re.sub(r'[\\/:*?"<>|]', "_", nama).strip()
    if nama.lower().endswith(".iso"):
        nama = nama[:-4]
    return nama.strip(" .")

def kerja(folder, nama):
    out = os.path.join(DST, nama + ".iso")
    tmp = out + ".tmp"
    selesai = threading.Event()
    try:
        if os.path.exists(out):
            job["pesan"] = "ISO sudah ada:\n" + out
            return
        total = sum(os.path.getsize(os.path.join(r, f))
                    for r, _, fs in os.walk(folder) for f in fs) or 1
        def pantau():
            while not selesai.wait(0.5):
                try:
                    job["persen"] = min(99, os.path.getsize(tmp) * 100 // total)
                except OSError:
                    pass
        threading.Thread(target=pantau, daemon=True).start()
        os.makedirs(DST, exist_ok=True)
        buat_iso(folder, tmp)
        os.replace(tmp, out)
        job["pesan"] = "ISO selesai dibuat:\n" + out
    except Exception as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        job["pesan"] = "Gagal:\n" + str(e)
    finally:
        selesai.set()
        job["jalan"] = False

from kivy.app import App
from kivy.core.window import Window
from kivy.uix.textinput import TextInput
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView

def teks(isi, **kw):
    l = Label(text=isi, halign="left", valign="middle", **kw)
    l.bind(size=lambda w, v: setattr(w, "text_size", (v[0] - dp(16), None)))
    return l

def tombol(isi, aksi, warna=(.2, .29, .37, 1), **kw):
    b = Button(text=isi, background_normal="", background_color=warna, **kw)
    b.bind(on_release=lambda *_: aksi())
    return b

def dialog(judul, pesan, ya=None):
    isi = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
    isi.add_widget(teks(pesan))
    baris = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
    isi.add_widget(baris)
    p = Popup(title=judul, content=isi, size_hint=(.9, .45), auto_dismiss=False)
    def lanjut():
        p.dismiss()
        ya()
    if ya:
        baris.add_widget(tombol("Batal", p.dismiss))
        baris.add_widget(tombol("Ya", lanjut))
    else:
        baris.add_widget(tombol("OK", p.dismiss))
    p.open()

def dialog_nama(awal, lanjut):
    isi = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
    isi.add_widget(teks("Nama file ISO:", size_hint_y=None, height=dp(32)))
    kolom = TextInput(text=awal, multiline=False, size_hint_y=None, height=dp(48))
    isi.add_widget(kolom)
    baris = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
    isi.add_widget(baris)
    p = Popup(title="Buat ISO?", content=isi, size_hint=(.9, None), height=dp(240),
              pos_hint={"center_x": .5, "top": .9}, auto_dismiss=False)
    def ya():
        nama = rapikan(kolom.text)
        if nama:
            p.dismiss()
            lanjut(nama)
    baris.add_widget(tombol("Batal", p.dismiss))
    baris.add_widget(tombol("Ya", ya))
    p.open()

def sdk():
    from kivy.utils import platform
    if platform != "android":
        return 0
    from jnius import autoclass
    return autoclass("android.os.Build$VERSION").SDK_INT

def punya_izin():
    v = sdk()
    if not v:
        return True
    if v >= 30:
        from jnius import autoclass
        return autoclass("android.os.Environment").isExternalStorageManager()
    from android.permissions import check_permission, Permission
    return check_permission(Permission.WRITE_EXTERNAL_STORAGE)

def buka_pengaturan():
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    S = autoclass("android.provider.Settings")
    act = autoclass("org.kivy.android.PythonActivity").mActivity
    paket = Uri.parse("package:" + act.getPackageName())
    if sdk() >= 30:
        coba = [Intent(S.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, paket),
                Intent(S.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)]
    else:
        coba = []
    coba.append(Intent(S.ACTION_APPLICATION_DETAILS_SETTINGS, paket))
    for i in coba:
        try:
            act.startActivity(i)
            return
        except Exception:
            pass

def minta_izin():
    if sdk() >= 30:
        buka_pengaturan()
    else:
        from android.permissions import request_permissions, Permission
        request_permissions([Permission.READ_EXTERNAL_STORAGE,
                             Permission.WRITE_EXTERNAL_STORAGE])

class PspApp(App):
    popup_izin = None

    def on_resume(self):
        self.buka(self.now)

    def tanya_izin(self):
        if self.popup_izin:
            return
        isi = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        isi.add_widget(teks("Aplikasi perlu izin untuk membaca folder game.\n\n"
                            "Tekan tombol di bawah, aktifkan izinnya, lalu kembali ke sini."))
        p = Popup(title="Izin penyimpanan belum aktif", content=isi,
                  size_hint=(.9, .55), auto_dismiss=False)
        isi.add_widget(tombol("Izinkan", minta_izin, size_hint_y=None, height=dp(52)))
        if sdk() < 30:
            isi.add_widget(tombol("Buka Pengaturan", buka_pengaturan,
                                  size_hint_y=None, height=dp(52)))
        isi.add_widget(tombol("Sudah diizinkan", lambda: self.buka(self.now),
                              size_hint_y=None, height=dp(52)))
        self.popup_izin = p
        p.open()

    def build(self):
        Window.softinput_mode = "below_target"
        self.now = BASE
        akar = BoxLayout(orientation="vertical")
        atas = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(4))
        atas.add_widget(tombol("Kembali", self.kembali))
        atas.add_widget(tombol("Memori HP", lambda: self.buka(BASE)))
        atas.add_widget(tombol("SD Card", self.sd))
        akar.add_widget(atas)
        self.lokasi = teks("", size_hint_y=None, height=dp(48))
        akar.add_widget(self.lokasi)
        self.gulir = ScrollView(do_scroll_x=False, scroll_distance=dp(12))
        self.daftar = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.daftar.bind(minimum_height=self.daftar.setter("height"))
        self.gulir.add_widget(self.daftar)
        akar.add_widget(self.gulir)
        self.status = teks("Ketuk folder bertanda [GAME]", size_hint_y=None, height=dp(90))
        akar.add_widget(self.status)
        # dibuka setelah layar utama terpasang, supaya pop-up berada di atasnya
        Clock.schedule_once(lambda dt: self.buka(BASE), 0)
        return akar

    def buka(self, p):
        self.now = p
        self.lokasi.text = p
        self.daftar.clear_widgets()
        if not punya_izin():
            self.tanya_izin()
            return
        if self.popup_izin:
            self.popup_izin.dismiss()
            self.popup_izin = None
        try:
            isi = sorted((n for n in os.listdir(p) if not n.startswith(".")
                          and os.path.isdir(os.path.join(p, n))), key=str.lower)
        except OSError as e:
            isi = []
            dialog("Tidak bisa dibuka", str(e))
        for n in isi:
            x = os.path.join(p, n)
            game = adalah_game(x)
            b = tombol(("[GAME]  " if game else "") + n, lambda x=x: self.pilih(x),
                       (.12, .35, .16, 1) if game else (.15, .16, .17, 1),
                       size_hint_y=None, height=dp(56), halign="left", valign="middle",
                       shorten=True)
            b.bind(size=lambda w, v: setattr(w, "text_size", (v[0] - dp(24), v[1])))
            self.daftar.add_widget(b)
        self.gulir.scroll_y = 1

    def kembali(self):
        if self.now not in [BASE] + cari_sd():
            self.buka(os.path.dirname(self.now))

    def sd(self):
        kartu = cari_sd()
        if kartu:
            self.buka(kartu[0])
        else:
            dialog("SD Card", "SD card tidak terdeteksi")

    def pilih(self, p):
        if not adalah_game(p):
            self.buka(p)
        elif job["jalan"]:
            dialog("Tunggu", "Masih membuat ISO")
        else:
            dialog_nama(os.path.basename(p), lambda nama: self.mulai(p, nama))

    def mulai(self, p, nama):
        job.update(jalan=True, persen=0, pesan="")
        threading.Thread(target=kerja, args=(p, nama)).start()
        Clock.schedule_interval(self.cek, 0.5)

    def cek(self, dt):
        if job["jalan"]:
            self.status.text = f"Membuat ISO... {job['persen']}% (jangan ditutup)"
            return True
        self.status.text = job["pesan"]
        dialog("Status", job["pesan"])
        return False

    def on_pause(self):
        return True

PspApp().run()
