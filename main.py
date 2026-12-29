import json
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

def cek_iso(folder, iso):
    with open(iso, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        if pvd[1:6] != b"CD001":
            raise ValueError("Header ISO rusak")
        def angka(r, at):
            return struct.unpack_from("<I", r, at)[0]
        def periksa(path, lba, size):
            f.seek(lba * 2048)
            data = f.read(size)
            isi, pos = {}, 0
            while pos < len(data):
                n = data[pos]
                if not n:
                    pos = (pos // 2048 + 1) * 2048
                    continue
                r = data[pos:pos + n]
                pos += n
                nama = r[33:33 + r[32]]
                if nama not in (b"\0", b"\1"):
                    isi[nama.decode("ascii")] = (angka(r, 2), angka(r, 10), r[25] & 2)
            if set(isi) != set(os.listdir(path)):
                raise ValueError("Daftar file berbeda di " + path)
            for nama, (l, sz, map_) in isi.items():
                asli = os.path.join(path, nama)
                if map_:
                    periksa(asli, l, sz)
                    continue
                if os.path.getsize(asli) != sz:
                    raise ValueError("Ukuran berbeda: " + nama)
                f.seek(l * 2048)
                sisa = sz
                with open(asli, "rb") as a:
                    while sisa:
                        x = a.read(min(sisa, 1 << 20))
                        if not x or f.read(len(x)) != x:
                            raise ValueError("Isi berbeda: " + nama)
                        sisa -= len(x)
        periksa(folder, angka(pvd, 158), angka(pvd, 166))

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
        selesai.set()
        job["cek"] = True
        cek_iso(folder, tmp)
        os.replace(tmp, out)
        job["pesan"] = "ISO selesai dibuat:\n" + out
    except Exception as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        job["pesan"] = "Gagal:\n" + str(e)
    finally:
        selesai.set()
        job["jalan"] = False

def info_game(p):
    g = {"judul": os.path.basename(p), "id": "ID tidak ada", "byte": 0}
    try:
        with open(os.path.join(p, "PSP_GAME", "PARAM.SFO"), "rb") as f:
            d = f.read(65536)
        magic, _, kunci, data, n = struct.unpack_from("<4sIIII", d)
        if magic == b"\0PSF":
            for i in range(n):
                k, _, panjang, _, off = struct.unpack_from("<HHIII", d, 20 + 16 * i)
                nama = d[kunci + k:d.index(b"\0", kunci + k)]
                if nama in (b"TITLE", b"DISC_ID"):
                    v = d[data + off:data + off + panjang].split(b"\0")[0]
                    v = " ".join(v.decode("utf-8", "replace").split())
                    if v:
                        g["judul" if nama == b"TITLE" else "id"] = v
    except (OSError, ValueError, struct.error):
        pass
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                g["byte"] += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return g

def ukuran(b):
    return f"{b / 1024**3:.2f} GB" if b >= 1024**3 else f"{b / 1024**2:.0f} MB"

from kivy.app import App
from kivy.core.window import Window
from kivy.uix.textinput import TextInput
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.utils import escape_markup
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView

def teks(isi, **kw):
    l = Label(text=isi, halign="left", valign="middle", **kw)
    l.bind(size=lambda w, v: setattr(w, "text_size", (v[0] - dp(16), None)))
    return l

KARTU = (.11, .13, .17, 1)
ABU = (.18, .21, .27, 1)
BIRU = (.23, .45, .95, 1)
HIJAU = (.10, .68, .42, 1)
PILIH = (.10, .24, .22, 1)

class Tombol(Button):
    def __init__(self, warna=ABU, **kw):
        kw.setdefault("font_size", sp(15))
        super().__init__(background_normal="", background_down="",
                         background_color=(0, 0, 0, 0), **kw)
        self.warna, self.centang = warna, None
        self.bind(pos=self.gambar, size=self.gambar, state=self.gambar)

    def gambar(self, *_):
        redup = .75 if self.state == "down" else 1
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*[c * redup for c in self.warna[:3]], 1)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
        self.canvas.after.clear()
        if self.centang is None:
            return
        s = dp(22)
        x = self.x + self.width - s - dp(16)
        y = self.y + (self.height - s) / 2
        with self.canvas.after:
            if self.centang:
                Color(*HIJAU)
                RoundedRectangle(pos=(x, y), size=(s, s), radius=[dp(6)])
                Color(1, 1, 1, 1)
                Line(points=[x + s * .22, y + s * .52, x + s * .43, y + s * .31,
                             x + s * .78, y + s * .70], width=dp(1.6))
            else:
                Color(.55, .60, .70, 1)
                Line(rounded_rectangle=(x, y, s, s, dp(6)), width=dp(1.2))

def tombol(isi, aksi, warna=ABU, **kw):
    b = Tombol(text=isi, warna=warna, **kw)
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
        self.tujuan = DST
        try:
            with open(os.path.join(self.user_data_dir, "setelan.json")) as f:
                d = json.load(f)
            if os.path.isdir(d.get("folder", "")):
                self.now = d["folder"]
            if os.path.isdir(d.get("tujuan", "")):
                self.tujuan = d["tujuan"]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.pilih_tujuan = False
        self.terpilih = {}
        Window.clearcolor = (.055, .065, .09, 1)
        akar = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        akar.add_widget(teks("[b]Folder to ISO[/b]", markup=True, font_size=sp(20),
                             size_hint_y=None, height=dp(36)))
        atas = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        atas.add_widget(tombol("Kembali", self.kembali))
        atas.add_widget(tombol("Memori HP", lambda: self.buka(BASE)))
        atas.add_widget(tombol("SD Card", self.sd))
        akar.add_widget(atas)
        self.lokasi = teks("", size_hint_y=None, height=dp(28), font_size=sp(12),
                           color=(.55, .6, .7, 1), shorten=True, shorten_from="left")
        akar.add_widget(self.lokasi)
        self.gulir = ScrollView(do_scroll_x=False, scroll_distance=dp(12))
        self.daftar = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.daftar.bind(minimum_height=self.daftar.setter("height"))
        self.gulir.add_widget(self.daftar)
        akar.add_widget(self.gulir)
        self.status = teks("", size_hint_y=None, height=dp(52), font_size=sp(13),
                           color=(.7, .74, .82, 1))
        akar.add_widget(self.status)
        bawah = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        self.btn_tujuan = tombol("Ubah tujuan", self.ubah_tujuan)
        self.btn_buat = tombol("Buat ISO (0)", self.buat, HIJAU)
        bawah.add_widget(self.btn_tujuan)
        bawah.add_widget(self.btn_buat)
        akar.add_widget(bawah)
        self.segarkan()
        Clock.schedule_once(lambda dt: self.buka(self.now), 0)
        return akar

    def simpan(self):
        try:
            with open(os.path.join(self.user_data_dir, "setelan.json"), "w") as f:
                json.dump({"folder": self.now, "tujuan": self.tujuan}, f)
        except OSError:
            pass

    def segarkan(self):
        if self.pilih_tujuan:
            self.btn_tujuan.text = "Batal"
            self.btn_buat.text = "Simpan di sini"
            self.status.text = "Buka folder tujuan, lalu tekan Simpan di sini"
        else:
            self.btn_tujuan.text = "Ubah tujuan"
            self.btn_buat.text = f"Buat ISO ({len(self.terpilih)})"
            self.status.text = "Ketuk game untuk memilih.\nSimpan ke: " + self.tujuan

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
            self.daftar.add_widget(self.baris(os.path.join(p, n), n))
        self.gulir.scroll_y = 1

    def baris(self, x, n):
        label, warna, tinggi, centang = escape_markup(n), KARTU, dp(52), None
        if not self.pilih_tujuan and adalah_game(x):
            g = info_game(x)
            centang = x in self.terpilih
            label = (f"[b]{escape_markup(g['judul'])}[/b]\n[size={int(sp(12))}]"
                     f"[color=8c96aa]{escape_markup(g['id'])}  •  {ukuran(g['byte'])}[/color][/size]")
            warna = PILIH if centang else KARTU
            tinggi = dp(72)
        b = tombol(label, lambda: self.pilih(x), warna, markup=True,
                   size_hint_y=None, height=tinggi, halign="left", valign="middle")
        b.centang = centang
        kanan = dp(16) if centang is None else dp(52)
        b.padding = (dp(16), dp(4), kanan, dp(4))
        if centang is None:
            b.shorten = True
            b.shorten_from = "right"
        b.bind(size=lambda w, v: setattr(w, "text_size", v))
        return b

    def pilih(self, p):
        if job["jalan"]:
            dialog("Tunggu", "Masih membuat ISO")
        elif not self.pilih_tujuan and adalah_game(p):
            if p in self.terpilih:
                del self.terpilih[p]
            else:
                self.terpilih[p] = info_game(p)
            posisi = self.gulir.scroll_y
            self.buka(self.now)
            self.gulir.scroll_y = posisi
            self.segarkan()
        else:
            self.buka(p)

    def kembali(self):
        if self.now not in [BASE] + cari_sd():
            self.buka(os.path.dirname(self.now))

    def sd(self):
        kartu = cari_sd()
        if kartu:
            self.buka(kartu[0])
        else:
            dialog("SD Card", "SD card tidak terdeteksi")

    def ubah_tujuan(self):
        if job["jalan"]:
            return
        self.pilih_tujuan = not self.pilih_tujuan
        self.segarkan()
        self.buka(self.now)

    def buat(self):
        if job["jalan"]:
            return
        if self.pilih_tujuan:
            if not os.access(self.now, os.W_OK):
                dialog("Tidak bisa", "Folder ini tidak bisa ditulisi")
                return
            self.tujuan = self.now
            self.simpan()
            self.ubah_tujuan()
        elif not self.terpilih:
            dialog("Belum ada", "Ketuk dulu game yang mau di-convert")
        elif len(self.terpilih) == 1:
            p, g = next(iter(self.terpilih.items()))
            dialog_nama(rapikan(g["judul"]) or os.path.basename(p),
                        lambda nama: self.mulai([(p, nama)]))
        else:
            antre, dipakai = [], set()
            for p, g in self.terpilih.items():
                nama = rapikan(g["judul"]) or os.path.basename(p)
                dasar, k = nama, 2
                while nama.lower() in dipakai:
                    nama, k = f"{dasar} ({k})", k + 1
                dipakai.add(nama.lower())
                antre.append((p, nama))
            dialog("Buat ISO?", f"{len(antre)} game akan di-convert satu per satu, "
                   "nama ISO mengikuti judul game.", lambda: self.mulai(antre))

    def mulai(self, antre):
        global DST
        perlu = sum(self.terpilih[p]["byte"] for p, _ in antre) + 20 * 1024 * 1024
        try:
            os.makedirs(self.tujuan, exist_ok=True)
            kosong = shutil.disk_usage(self.tujuan).free
        except OSError as e:
            dialog("Tujuan bermasalah", str(e))
            return
        if kosong < perlu:
            dialog("Ruang tidak cukup",
                   f"Perlu sekitar {ukuran(perlu)}, tersisa {ukuran(kosong)}.")
            return
        DST = self.tujuan
        self.antre, self.total, self.hasil = list(antre), len(antre), []
        self.lanjut()
        Clock.schedule_interval(self.cek, 0.5)

    def lanjut(self):
        job.update(jalan=True, persen=0, pesan="", cek=False)
        threading.Thread(target=kerja, args=self.antre.pop(0)).start()

    def cek(self, dt):
        if job["jalan"]:
            ke = self.total - len(self.antre)
            tahap = "memeriksa hasil..." if job.get("cek") else f"{job['persen']}%"
            self.status.text = (f"Game {ke} dari {self.total}: {tahap}\n"
                                "Jangan ditutup")
            return True
        self.hasil.append(job["pesan"])
        if self.antre:
            self.lanjut()
            return True
        self.terpilih = {}
        self.segarkan()
        self.buka(self.now)
        dialog("Selesai", "\n".join(self.hasil))
        return False

    def on_pause(self):
        self.simpan()
        return True

    def on_stop(self):
        self.simpan()

PspApp().run()
