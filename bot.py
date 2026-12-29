# ━━━━━━━━━━━━━━━ ♔ MAİNA ETKİNLİK BOTU ♔ ━━━━━━━━━━━━━━━
# ━━━━━━━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━━━━━━
import asyncio
import collections
import hashlib
import html
import json
import math
import os
import random
import re
import shlex
import sqlite3
import time
import traceback
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from discord.ext import commands, tasks

import ayarlar
from ayarlar import BARAJ, EKIPLER, GOREVLER, PUAN_DAVET_SS, PUAN_KATILIM, UST_ROLLER
from ayarlar import PREFIX as P

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                  VERİTABANI
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

baglanti = sqlite3.connect(os.path.join(ayarlar.KLASOR, "maina.db"))
baglanti.row_factory = sqlite3.Row
degisen = set()

baglanti.executescript("""
CREATE TABLE IF NOT EXISTS ayar(
    sunucu INTEGER PRIMARY KEY, sorumlu_rol INTEGER, yardimci_rol INTEGER, uye_rol INTEGER,
    rapor_kanal INTEGER, onay_kanal INTEGER, log_kanal INTEGER, hatirlatma_kanal INTEGER,
    hafta INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS deger(sunucu INTEGER, anahtar TEXT, deger TEXT, PRIMARY KEY(sunucu, anahtar));
CREATE TABLE IF NOT EXISTS davet_kanali(sunucu INTEGER, kanal INTEGER, PRIMARY KEY(sunucu, kanal));
CREATE TABLE IF NOT EXISTS puan(
    id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, uye INTEGER, hafta INTEGER,
    tur TEXT, miktar INTEGER, aciklama TEXT, veren INTEGER, ref TEXT, tarih INTEGER, ekip TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS puan_tek ON puan(sunucu, uye, ref);
CREATE TABLE IF NOT EXISTS etkinlik(
    id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, ad TEXT, zaman INTEGER, vk INTEGER,
    yonetici INTEGER, yardimci INTEGER, rapor_hafta INTEGER, hatirlatildi INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS katilim(etkinlik INTEGER, uye INTEGER, PRIMARY KEY(etkinlik, uye));
CREATE TABLE IF NOT EXISTS oy(etkinlik INTEGER, uye INTEGER, deger INTEGER, PRIMARY KEY(etkinlik, uye));
CREATE TABLE IF NOT EXISTS talep(
    id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, uye INTEGER, tur TEXT, miktar INTEGER,
    aciklama TEXT, hedef INTEGER, baglanti TEXT, durum TEXT DEFAULT 'bekliyor', onaylayan INTEGER,
    tarih INTEGER, ekip TEXT, atayan INTEGER);
CREATE TABLE IF NOT EXISTS ss(sunucu INTEGER, ozet TEXT, uye INTEGER, mesaj INTEGER, PRIMARY KEY(sunucu, ozet));
CREATE TABLE IF NOT EXISTS izin(
    id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, uye INTEGER, gun INTEGER, sebep TEXT,
    bas INTEGER, bit INTEGER, durum TEXT DEFAULT 'bekliyor', onaylayan INTEGER);
CREATE TABLE IF NOT EXISTS hak(sunucu INTEGER, uye INTEGER, gun INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(sunucu, uye));
CREATE TABLE IF NOT EXISTS uyari(
    id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, uye INTEGER, veren INTEGER, sebep TEXT, tarih INTEGER);
CREATE TABLE IF NOT EXISTS ek_xp(sunucu INTEGER, uye INTEGER, xp INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(sunucu, uye));
CREATE TABLE IF NOT EXISTS seviye(sunucu INTEGER, uye INTEGER, seviye INTEGER, PRIMARY KEY(sunucu, uye));
CREATE TABLE IF NOT EXISTS level_rol(sunucu INTEGER, seviye INTEGER, rol INTEGER, PRIMARY KEY(sunucu, seviye));
CREATE TABLE IF NOT EXISTS gif(id INTEGER PRIMARY KEY AUTOINCREMENT, sunucu INTEGER, tur TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS arsiv(
    sunucu INTEGER, hafta INTEGER, uye INTEGER, ekip TEXT, puan INTEGER, baraj INTEGER, durum TEXT,
    PRIMARY KEY(sunucu, hafta, uye, ekip));
""")

for tablo, sutun, tip in (("puan", "ekip", "TEXT"), ("talep", "ekip", "TEXT"), ("talep", "atayan", "INTEGER")):
    if sutun not in [r["name"] for r in baglanti.execute(f"PRAGMA table_info({tablo})")]:
        baglanti.execute(f"ALTER TABLE {tablo} ADD COLUMN {sutun} {tip}")
baglanti.commit()


def sor(sql, *p):
    return baglanti.execute(sql, p).fetchall()


def tek(sql, *p):
    return baglanti.execute(sql, p).fetchone()


def yaz(sql, *p):
    with baglanti:
        return baglanti.execute(sql, p)


def ayar(sunucu):
    satir = tek("SELECT * FROM ayar WHERE sunucu=?", sunucu)
    if satir is None:
        yaz("INSERT INTO ayar(sunucu) VALUES(?)", sunucu)
        satir = tek("SELECT * FROM ayar WHERE sunucu=?", sunucu)
    return satir


def ayarla(sunucu, alan, deger):
    ayar(sunucu)
    yaz(f"UPDATE ayar SET {alan}=? WHERE sunucu=?", deger, sunucu)


def al(sunucu, anahtar, varsayilan=None):
    r = tek("SELECT deger FROM deger WHERE sunucu=? AND anahtar=?", sunucu, anahtar)
    return r["deger"] if r else varsayilan


def koy(sunucu, anahtar, deger):
    yaz("INSERT OR REPLACE INTO deger VALUES(?,?,?)", sunucu, anahtar, str(deger))


def puan_ekle(sunucu, uye, tur, miktar, aciklama, veren, ekip=None, ref=None):
    c = yaz(
        "INSERT OR IGNORE INTO puan(sunucu,uye,hafta,tur,miktar,aciklama,veren,ref,tarih,ekip) VALUES(?,?,?,?,?,?,?,?,?,?)",
        sunucu, uye, ayar(sunucu)["hafta"], tur, miktar, aciklama, veren, ref, int(time.time()), ekip,
    )
    if not c.rowcount:
        return None
    degisen.add((sunucu, uye))
    return c.lastrowid


def puan_sil(kosul, *p):
    for r in sor(f"SELECT sunucu, uye FROM puan WHERE {kosul}", *p):
        degisen.add((r["sunucu"], r["uye"]))
    return yaz(f"DELETE FROM puan WHERE {kosul}", *p).rowcount


def toplam(sunucu, uye, hafta=None, ekip=None):
    sql, p = "SELECT SUM(miktar) t FROM puan WHERE sunucu=? AND uye=?", [sunucu, uye]
    if hafta is not None:
        sql += " AND hafta=?"
        p.append(hafta)
    if ekip:
        sql += " AND ekip=?"
        p.append(ekip)
    return tek(sql, *p)["t"] or 0


def xp(sunucu, uye):
    kazanilan = tek("SELECT SUM(miktar) t FROM puan WHERE sunucu=? AND uye=? AND miktar>0", sunucu, uye)["t"] or 0
    ek = tek("SELECT xp FROM ek_xp WHERE sunucu=? AND uye=?", sunucu, uye)
    return kazanilan * ayarlar.XP_CARPAN + (ek["xp"] if ek else 0)


def ek_xp_ver(sunucu, uye, miktar):
    yaz("INSERT INTO ek_xp VALUES(?,?,?) ON CONFLICT(sunucu,uye) DO UPDATE SET xp=xp+?", sunucu, uye, miktar, miktar)
    degisen.add((sunucu, uye))


def level_esigi(n):
    return ayarlar.LEVEL_TABAN * n + ayarlar.LEVEL_ARTIS * n * (n - 1) // 2


def level_hesapla(miktar):
    n = 0
    while miktar >= level_esigi(n + 1):
        n += 1
    return n


def hafta_basi(sunucu):
    t = al(sunucu, "hafta_basi")
    if t is None:
        t = int(time.time())
        koy(sunucu, "hafta_basi", t)
    return int(t)


def izinli_gun(sunucu, uye):
    bas = hafta_basi(sunucu)
    son = max(int(time.time()), bas + 7 * 86400)
    saniye = 0
    for r in sor("SELECT bas, bit FROM izin WHERE sunucu=? AND uye=? AND durum='onay'", sunucu, uye):
        saniye += max(0, min(r["bit"], son) - max(r["bas"], bas))
    return min(7, math.ceil(saniye / 86400))


def baraj(sunucu, uye):
    return round(ayarlar.BARAJ * (7 - izinli_gun(sunucu, uye)) / 7)


def izin_sonu(sunucu, uye):
    r = tek("SELECT MAX(bit) b FROM izin WHERE sunucu=? AND uye=? AND durum='onay'", sunucu, uye)
    return max(int(time.time()), r["b"] or 0)


def hak(sunucu, uye):
    r = tek("SELECT gun FROM hak WHERE sunucu=? AND uye=?", sunucu, uye)
    return r["gun"] if r else 0


def hak_ekle(sunucu, uye, gun):
    yaz("INSERT INTO hak VALUES(?,?,?) ON CONFLICT(sunucu,uye) DO UPDATE SET gun=gun+?", sunucu, uye, gun, gun)


def hafta_durumu(sunucu, uyeler):
    hafta = ayar(sunucu)["hafta"]
    tablo = {}
    for uye, (ekipler, lider) in uyeler.items():
        hedef = baraj(sunucu, uye)
        puanlar = {k: toplam(sunucu, uye, hafta, k) for k in ekipler}
        biri_tamam = any(p >= hedef for p in puanlar.values())
        for k, p in puanlar.items():
            if hedef == 0:
                durum = "izinli"
            elif p >= hedef:
                durum = "gecti"
            elif lider and ayarlar.LIDERLER_BARAJDAN_MUAF:
                durum = "lider"
            elif biri_tamam:
                durum = "diger"
            else:
                durum = "kaldi"
            tablo[uye, k] = (p, hedef, durum)
    return tablo


def haftayi_bitir(sunucu, uyeler):
    hafta = ayar(sunucu)["hafta"]
    tablo = hafta_durumu(sunucu, uyeler)
    for (uye, ekip), (p, hedef, durum) in tablo.items():
        yaz("INSERT OR REPLACE INTO arsiv VALUES(?,?,?,?,?,?,?)", sunucu, hafta, uye, ekip, p, hedef, durum)
    yaz("UPDATE ayar SET hafta=hafta+1 WHERE sunucu=?", sunucu)
    koy(sunucu, "hafta_basi", int(time.time()))
    return hafta, tablo


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#              TEMEL VE YETKİLER
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

MOR, YESIL, KIRMIZI, SARI, MAVI = 0x9B59B6, 0x2ECC71, 0xE74C3C, 0xF1C40F, 0x3498DB
PEMBE, GRI = 0xFF6FA5, 0x2F3136


class Uyari(commands.CheckFailure):
    pass


niyetler = discord.Intents.default()
niyetler.message_content = True
niyetler.members = True


class MainaBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=[P, P.upper()],
            intents=niyetler,
            help_command=None,
            case_insensitive=True,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False),
        )
        self.donguler = []

    async def setup_hook(self):
        for dongu in self.donguler:
            dongu.start()

    async def process_commands(self, message):
        if message.content.lower().startswith(P):
            ilk, bosluk, kalan = message.content.partition(" ")
            message.content = ilk.replace("İ", "i") + bosluk + kalan
        await super().process_commands(message)

    async def get_context(self, origin, *, cls=None):
        return await super().get_context(origin, cls=cls or SusluBaglam)


bot = MainaBot()
ROL_PING = discord.AllowedMentions(roles=True)


def laf(metin):
    if not ayarlar.KABA_MOD:
        metin = ("İ" if metin[0] == "i" else metin[0].upper()) + metin[1:]
    else:
        havuz = ayarlar.LAFLAR + (ayarlar.KUFURLER if ayarlar.KUFUR_MOD else [])
        metin = f"{random.choice(havuz)} {metin}"
        if ayarlar.KUFUR_MOD and random.random() < 0.3:
            if metin.endswith("?"):
                metin = f"{metin[:-1]} {ayarlar.KUFUR_SONU}?"
            else:
                metin = f"{metin.rstrip('.')} {ayarlar.KUFUR_SONU}."
    return f"✧ {metin} ✧"


def sade(metin):
    return metin.replace("İ", "i").lower().translate(str.maketrans("çğışöü", "cgisou"))


UST_CIZGI = "༺━━━━━━━━ ♔ ━━━━━━━━༻"
ALT_CIZGI = "╰━━━━━━━━ ✦ ━━━━━━━━╯"


class Kart(discord.Embed):
    def add_field(self, *, name, value, inline=True):
        return super().add_field(name=f"𓆰♕𓆪 {name}", value=value, inline=inline)


def kart(baslik, metin=None, renk=MOR):
    govde = f"{UST_CIZGI}\n\n{metin}\n\n{ALT_CIZGI}" if metin else UST_CIZGI
    k = Kart(title=f"✦ {baslik} ✦"[:256], description=govde[:4096], color=renk)
    k.set_footer(text="♔ Maina Etkinlik Ekibi ♔")
    return k


class SusluBaglam(commands.Context):
    async def send(self, content=None, **kwargs):
        if content and not content.startswith("http") and not any(kwargs.get(x) for x in ("embed", "embeds", "file", "view")):
            hata = content.startswith("✧")
            kwargs["embed"] = kart("✘ Olmadı" if hata else "Bilgin Olsun", content[:3900], KIRMIZI if hata else MOR)
            content = None
        return await super().send(content, **kwargs)


def ilerleme(deger, hedef):
    dolu = 10 if hedef <= 0 else max(0, min(10, deger * 10 // hedef))
    return "█" * dolu + "░" * (10 - dolu)


def tur_adi(tur):
    for liste in ayarlar.GOREVLER.values():
        if tur in liste:
            return liste[tur][0]
    return ayarlar.EK_ADLAR.get(tur, tur)


def rol_tablosu(sunucu):
    satirlar = sor("SELECT anahtar, deger FROM deger WHERE sunucu=? AND anahtar LIKE 'rol:%'", sunucu)
    return {r["anahtar"][4:]: int(r["deger"]) for r in satirlar}


def sahip(uye, *anahtarlar):
    tablo = rol_tablosu(uye.guild.id)
    roller = {r.id for r in uye.roles}
    return any(tablo.get(a) in roller for a in anahtarlar)


def ekipleri(uye):
    if uye.bot:
        return []
    return [k for k in EKIPLER if sahip(uye, f"{k}:uye", f"{k}:lider", f"{k}:yardimci")]


def liderlikleri(uye):
    return [k for k in EKIPLER if sahip(uye, f"{k}:lider", f"{k}:yardimci")]


def ust_mu(uye):
    return uye.guild_permissions.administrator or sahip(uye, "lider", "sorumlu")


def yonetir(uye, ekip):
    return ust_mu(uye) or ekip in liderlikleri(uye)


def denetler(uye):
    return ust_mu(uye) or sahip(uye, "denetmen")


def yetkili(uye):
    return denetler(uye) or bool(liderlikleri(uye))


def etkinlik_yetkisi(uye):
    return ust_mu(uye) or sahip(uye, "yardimci") or "yonetim" in liderlikleri(uye)


def ekipten(uye):
    return not uye.bot and bool(ekipleri(uye) or ust_mu(uye) or sahip(uye, "denetmen", "yardimci"))


def ekip_sec(uye, tercih):
    ekipler = ekipleri(uye)
    if tercih in ekipler:
        return tercih
    return ekipler[0] if ekipler else None


def kurulu(sunucu):
    tablo = rol_tablosu(sunucu)
    return any(f"{k}:uye" in tablo for k in EKIPLER)


def gerekli(kosul, mesaj):
    async def kontrol(ctx):
        if not kurulu(ctx.guild.id) and not ctx.author.guild_permissions.administrator:
            raise Uyari(f"daha kurulum yapılmamış, bir yönetici `{P}yardım kurulum` yazsın.")
        if not kosul(ctx.author):
            raise Uyari(mesaj)
        return True
    return commands.check(kontrol)


def ekip_gerek():
    return gerekli(ekipten, "Etkinlik Ekibinde bile değilsin, ne arıyorsun burada?")


def yetki_gerek():
    return gerekli(yetkili, "bu komut liderlere özel, sen kim oluyorsun?")


def ust_gerek():
    return gerekli(ust_mu, "bu sadece Ekip Lideri ve Sorumlunun işi, haddini bil.")


def etkinlik_gerek():
    return gerekli(etkinlik_yetkisi, "etkinlik işleri Yönetim liderine, Yardımcıya ve üst yönetime ait.")


kurucu_gerek = commands.has_permissions(manage_guild=True)


def ekip_coz(ad):
    k = sade(ad).replace("etkinlik", "").strip()
    if k in EKIPLER:
        return k
    raise Uyari("öyle bir ekip yok: yönetim, reklam, tasarım, sanat.")


def kisileri_bul(guild, metin):
    metin = re.sub(r"<@!?(\d+)>", r" \1 ", metin)
    metin = re.sub(r"<[^<>]*>|https?://\S+", " ", metin)
    idler = dict.fromkeys(int(x) for x in re.findall(r"(?<!\d)\d{17,20}(?!\d)", metin))
    bulunan = [u for i in idler if (u := guild.get_member(i))]
    yok = [i for i in idler if not guild.get_member(i)]
    return bulunan, yok


def bulunamayan_yaz(yok):
    if not yok:
        return ""
    return "\n❓ Sunucuda bulamadığım ID: " + ", ".join(f"`{i}`" for i in yok[:15]) + (" ..." if len(yok) > 15 else "")


def etiket_yaz(uyeler, sinir=2500):
    metin = " ".join(u.mention for u in uyeler)
    return metin if len(metin) <= sinir else f"{len(uyeler)} kişi"


def onay_kanali(guild, varsayilan):
    return guild.get_channel(ayar(guild.id)["onay_kanal"] or 0) or varsayilan


def rol_etiketi(guild, *anahtarlar):
    tablo = rol_tablosu(guild.id)
    return " ".join(f"<@&{tablo[a]}>" for a in anahtarlar if a in tablo) or None


async def dm(uye, metin):
    try:
        await uye.send(embed=kart("📬 Haberin Olsun", metin))
    except discord.HTTPException:
        pass


async def logla(guild, metin):
    kanal = guild.get_channel(ayar(guild.id)["log_kanal"] or 0)
    if not kanal:
        return
    try:
        kayit = kart("📜 Kayıt Defteri", metin[:3800], GRI)
        kayit.timestamp = discord.utils.utcnow()
        await kanal.send(embed=kayit)
    except discord.HTTPException as hata:
        print("log:", hata)


async def uzun_gonder(kanal, baslik, satirlar, renk=MOR, bos="Burada kimse yok, in cin top oynuyor."):
    satirlar = [s if s.startswith(("𓆰", "\n")) else f"𓆰♕𓆪 {s}" for s in satirlar]
    parca, uzunluk = [], 0
    for satir in satirlar:
        if parca and uzunluk + len(satir) > 3900:
            await kanal.send(embed=kart(baslik, "\n".join(parca), renk))
            parca, uzunluk = [], 0
        parca.append(satir)
        uzunluk += len(satir) + 1
    await kanal.send(embed=kart(baslik, "\n".join(parca) or bos, renk))


async def gif_bul(sunucu, tur):
    kendi = sor("SELECT url FROM gif WHERE sunucu=? AND tur=?", sunucu, tur)
    if kendi:
        return random.choice(kendi)["url"], None
    for adres in ayarlar.GIF_KAYNAK[tur]:
        try:
            sure = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=sure, headers={"User-Agent": "MainaBot/2.0"}) as oturum:
                async with oturum.get(adres) as cevap:
                    veri = await cevap.json(content_type=None)
            sonuc = veri["results"][0] if "results" in veri else veri
            return sonuc["url"], sonuc.get("anime_name")
        except Exception as hata:
            print("gif:", adres, hata)
    return None, None


async def gifli_gonder(hedef, sunucu, tur, embed, icerik=None):
    url, anime = await gif_bul(sunucu, tur)
    baglanti = None
    if url and re.search(r"\.(gif|png|jpe?g|webp)(\?\S*)?$", url, re.I):
        embed.set_image(url=url)
        if anime:
            embed.set_footer(text=f"♔ Anime: {anime} ♔")
    else:
        baglanti = url
    await hedef.send(icerik, embed=embed)
    if baglanti:
        await hedef.send(baglanti)


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#              KURULUM VE HATALAR
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

_kcalb = "Kcalb buradaydı"


@bot.check
async def sadece_sunucu(ctx):
    if ctx.guild is None:
        raise commands.NoPrivateMessage()
    return True


@bot.event
async def on_ready():
    print(f"{bot.user} ayakta. -Kcalb")


@bot.event
async def on_command_error(ctx, hata):
    hata = getattr(hata, "original", hata)
    if isinstance(hata, commands.CommandNotFound):
        if ctx.invoked_with and ctx.invoked_with[0].isalpha():
            await ctx.reply(laf(f"öyle bir komut yok. `{P}yardım` yaz da öğren."))
    elif isinstance(hata, Uyari):
        await ctx.reply(laf(str(hata)))
    elif isinstance(hata, commands.CommandOnCooldown):
        await ctx.reply(laf(f"makineli tüfek misin, {hata.retry_after:.0f} saniye bekle."))
    elif isinstance(hata, commands.MissingPermissions):
        await ctx.reply(laf("kurulum için Sunucuyu Yönet yetkisi lazım, sende yok."))
    elif isinstance(hata, commands.NoPrivateMessage):
        await ctx.reply(laf("DM'den puan mı kasılır, sunucuya gel."))
    elif isinstance(hata, commands.UserInputError):
        await ctx.reply(laf(f"yanlış yazdın. Doğrusu: `{P}{ctx.command.qualified_name} {ctx.command.usage or ''}`"))
    else:
        traceback.print_exception(hata)
        await ctx.reply("✧ Bu sefer suç sende değil, bot tökezledi. Konsola bak. ✧")


@bot.group(invoke_without_command=True, case_insensitive=True)
@kurucu_gerek
async def kurulum(ctx):
    if ctx.subcommand_passed:
        raise Uyari(f"öyle bir ayar yok, `{P}yardım kurulum` bak.")
    s = ctx.guild.id
    a = ayar(s)
    t = rol_tablosu(s)

    def rol(anahtar):
        return f"<@&{t[anahtar]}>" if anahtar in t else "❌"

    def kanal(x):
        return f"<#{x}>" if x else "❌"

    davet = sor("SELECT kanal FROM davet_kanali WHERE sunucu=?", s)
    satirlar = [f"**{ad}:** {rol(k)}" for k, ad in UST_ROLLER.items()]
    satirlar += [f"**{ad}:** üye {rol(f'{k}:uye')} · lider {rol(f'{k}:lider')} · yrd {rol(f'{k}:yardimci')}"
                 for k, ad in EKIPLER.items()]
    satirlar += [
        f"Davet SS: {' '.join(kanal(r['kanal']) for r in davet) or '❌'}",
        f"Rapor: {kanal(a['rapor_kanal'])} · Onay: {kanal(a['onay_kanal'])}",
        f"Log: {kanal(a['log_kanal'])} · Hatırlatma: {kanal(a['hatirlatma_kanal'])}",
    ]
    await ctx.send(embed=kart("🔧 Tamirhane", "\n".join(satirlar)))


@kurulum.command(name="üst", aliases=["ust"], usage="@Lider @Sorumlu @Denetmen @Yardımcı")
@kurucu_gerek
async def kurulum_ust(ctx, lider: discord.Role, sorumlu: discord.Role, denetmen: discord.Role, yardimci: discord.Role):
    for anahtar, rol in zip(UST_ROLLER, (lider, sorumlu, denetmen, yardimci)):
        koy(ctx.guild.id, f"rol:{anahtar}", rol.id)
    await ctx.send(embed=kart("🔧 Tepedekiler tanındı", f"Lider {lider.mention} · Sorumlu {sorumlu.mention} · "
                              f"Denetmen {denetmen.mention} · Yardımcı {yardimci.mention}", YESIL))


@kurulum.command(name="ekip", usage="yönetim|reklam|tasarım|sanat @Üye @Lider [@LiderYardımcısı]")
@kurucu_gerek
async def kurulum_ekip(ctx, ad, uye: discord.Role, lider: discord.Role, yardimci: discord.Role = None):
    k = ekip_coz(ad)
    koy(ctx.guild.id, f"rol:{k}:uye", uye.id)
    koy(ctx.guild.id, f"rol:{k}:lider", lider.id)
    if yardimci:
        koy(ctx.guild.id, f"rol:{k}:yardimci", yardimci.id)
    else:
        yaz("DELETE FROM deger WHERE sunucu=? AND anahtar=?", ctx.guild.id, f"rol:{k}:yardimci")
    await ctx.send(embed=kart(f"🔧 {EKIPLER[k]} hazır", f"Üye {uye.mention} · Lider {lider.mention}"
                              + (f" · Yardımcı {yardimci.mention}" if yardimci else ""), YESIL))


@kurulum.command(name="davet", usage="#kanal")
@kurucu_gerek
async def kurulum_davet(ctx, kanal: discord.TextChannel):
    if yaz("DELETE FROM davet_kanali WHERE sunucu=? AND kanal=?", ctx.guild.id, kanal.id).rowcount:
        metin = f"{kanal.mention} davet SS listesinden çıkarıldı."
    else:
        yaz("INSERT INTO davet_kanali VALUES(?,?)", ctx.guild.id, kanal.id)
        metin = f"{kanal.mention} davet SS kanalı oldu. Her SS +{ayarlar.PUAN_DAVET_SS} P."
    await ctx.send(embed=kart("🔧 Tamam usta", metin, YESIL))


def kanal_komutu(ad, alan, aciklama, takma=()):
    @kurulum.command(name=ad, aliases=list(takma), usage="#kanal")
    @kurucu_gerek
    async def sec(ctx, kanal: discord.TextChannel):
        ayarla(ctx.guild.id, alan, kanal.id)
        await ctx.send(embed=kart("🔧 Tamam usta", f"{aciklama} artık {kanal.mention}.", YESIL))


kanal_komutu("rapor", "rapor_kanal", "Yoklama kanalı")
kanal_komutu("onay", "onay_kanal", "Onay kanalı")
kanal_komutu("log", "log_kanal", "Log kanalı")
kanal_komutu("hatırlatma", "hatirlatma_kanal", "Hatırlatma kanalı", ("hatirlatma",))


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                TALEP VE GÖREV
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

DURUM = {
    "atandi": ("📌 Yeni görevin var", "Cevap bekleniyor", MAVI),
    "kabul": ("🛠️ Görev yolda", "Yapılıyor", MAVI),
    "vazgecti": ("🙅 Görev alınmadı", "Kabul edilmedi", GRI),
    "bekliyor": ("🙏 Puan dilenme talebi", "Lider onayı bekliyor", SARI),
    "ust_bekliyor": ("🏛️ Üst yönetime gitti", "Etkinlik Ekibi Liderliği bekliyor", SARI),
    "onay": ("✅ Dilenci doyuruldu", "Onaylandı", YESIL),
    "red": ("❌ Hadi oradan!", "Reddedildi", KIRMIZI),
}
DUGME = {
    "onay": ("Onayla", discord.ButtonStyle.success),
    "red": ("Reddet", discord.ButtonStyle.danger),
    "kabul": ("Kabul ediyorum", discord.ButtonStyle.success),
    "vazgec": ("Almayayım", discord.ButtonStyle.secondary),
    "bitti": ("Tamamladım", discord.ButtonStyle.primary),
    "puanla": ("✏️ Puanı ayarla", discord.ButtonStyle.secondary),
    "takvim": ("📅 Takvime ekle", discord.ButtonStyle.primary),
}
ASAMA = {"atandi": ("kabul", "vazgec"), "kabul": ("bitti",), "bekliyor": ("onay", "red", "puanla"), "ust_bekliyor": ("onay", "red", "puanla")}


def gorev_bul(kod):
    anahtar = sade(kod)
    for ekip, liste in GOREVLER.items():
        if anahtar in liste:
            return ekip, anahtar, liste[anahtar]
    raise Uyari(f"`{kod}` diye bir iş yok, `{P}cetvel` yaz da kodlara bak.")


def talep_getir(no):
    return tek("SELECT * FROM talep WHERE id=?", no)


def talep_ac(sunucu, uye, ekip, tur, miktar, aciklama, durum="bekliyor", atayan=None):
    return yaz("INSERT INTO talep(sunucu,uye,tur,miktar,aciklama,durum,tarih,ekip,atayan) VALUES(?,?,?,?,?,?,?,?,?)",
                  sunucu, uye, tur, miktar, aciklama, durum, int(time.time()), ekip, atayan).lastrowid


def talep_karti(t):
    baslik, durum, renk = DURUM[t["durum"]]
    e = kart(f"{baslik} #{t['id']}", None, renk)
    e.add_field(name="Kim", value=f"<@{t['uye']}>")
    e.add_field(name="İş", value=f"{tur_adi(t['tur'])} (+{t['miktar']})")
    e.add_field(name="Ekip", value=EKIPLER.get(t["ekip"], "-"))
    if t["atayan"]:
        e.add_field(name="Görevi veren", value=f"<@{t['atayan']}>")
    e.add_field(name="Açıklama", value=(t["aciklama"] or "-")[:1000], inline=False)
    e.add_field(name="Durum", value=durum, inline=False)
    return e


def dugmeler(t):
    asama = ASAMA.get(t["durum"], ())
    if t["durum"] == "onay" and t["ekip"] == "tasarim" and not t["hedef"]:
        asama = ("takvim",)
    if not asama:
        return None
    view = discord.ui.View(timeout=None)
    for islem in asama:
        view.add_item(TalepButonu(islem, t["id"]))
    return view


async def onaya_gonder(guild, kanal, t, dosya=None):
    mesaj = await kanal.send(rol_etiketi(guild, f"{t['ekip']}:lider"), embed=talep_karti(t), view=dugmeler(t),
                             file=dosya, allowed_mentions=ROL_PING)
    yaz("UPDATE talep SET baglanti=? WHERE id=?", mesaj.jump_url, t["id"])


async def ek_dosya(message, no):
    if not message.attachments:
        return None
    ek = message.attachments[0]
    return await ek.to_file(filename=f"kanit{no}.{ek.filename.rsplit('.', 1)[-1]}")


async def talebi_yolla(ctx, no):
    kanal = onay_kanali(ctx.guild, ctx.channel)
    await onaya_gonder(ctx.guild, kanal, talep_getir(no), await ek_dosya(ctx.message, no))
    if kanal.id != ctx.channel.id:
        await ctx.reply(f"Talebin (#{no}) liderine gitti, şimdi bekle bakalım.")


class TalepButonu(discord.ui.DynamicItem[discord.ui.Button],
                  template=r"talep:(?P<islem>onay|red|kabul|vazgec|bitti|puanla|takvim):(?P<no>\d+)"):
    def __init__(self, islem, no):
        self.islem, self.no = islem, no
        yazi, stil = DUGME[islem]
        super().__init__(discord.ui.Button(label=yazi, style=stil, custom_id=f"talep:{islem}:{no}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["islem"], int(match["no"]))

    async def callback(self, interaction):
        await islem_yap(interaction, self.islem, self.no)


async def islem_yap(interaction, islem, no):
    guild, kisi = interaction.guild, interaction.user

    async def sus(metin):
        await interaction.response.send_message(metin, ephemeral=True)

    t = talep_getir(no)
    if not t or t["sunucu"] != guild.id:
        return await sus("Bu talep kayıtlarda yok.")
    if islem == "takvim":
        if not (etkinlik_yetkisi(kisi) or yonetir(kisi, "tasarim")):
            return await sus(laf("takvime yazmak sana düşmez."))
        if t["durum"] != "onay" or t["hedef"]:
            return await sus("✧ Bu proje zaten takvimde. ✧")
        return await interaction.response.send_modal(TakvimFormu(no, t["aciklama"]))
    if islem in ("kabul", "vazgec", "bitti"):
        if kisi.id != t["uye"]:
            return await sus(laf("bu görev sana verilmedi, elini çek."))
        if t["durum"] != ("kabul" if islem == "bitti" else "atandi"):
            return await sus("Bu görevin o aşaması geçmiş.")
        yeni = {"kabul": "kabul", "vazgec": "vazgecti", "bitti": "bekliyor"}[islem]
    else:
        if t["durum"] not in ("bekliyor", "ust_bekliyor"):
            return await sus("Bu talep zaten sonuçlanmış.")
        if not yonetir(kisi, t["ekip"]):
            return await sus(laf("o butona basmak senin haddine değil."))
        if kisi.id == t["uye"] and not kisi.guild_permissions.administrator:
            return await sus(laf("kendi talebini kendin mi onaylayacaksın?"))
        if t["durum"] == "ust_bekliyor" and not ust_mu(kisi):
            return await sus(laf("sıra Etkinlik Ekibi Liderliğinde, sen bir dur."))
        if islem == "puanla":
            return await interaction.response.send_modal(PuanFormu(no, t["miktar"]))
        if islem == "red":
            yeni = "red"
        elif t["tur"] in ayarlar.UST_ONAY and t["durum"] == "bekliyor" and not ust_mu(kisi):
            yeni = "ust_bekliyor"
        else:
            yeni = "onay"

    yaz("UPDATE talep SET durum=?, onaylayan=? WHERE id=?", yeni, kisi.id, no)
    t = talep_getir(no)
    gun = ayarlar.EK_IZIN.get(t["tur"])
    if yeni == "onay" and t["miktar"]:
        puan_ekle(guild.id, t["uye"], t["tur"], t["miktar"], (t["aciklama"] or "-")[:200], kisi.id, t["ekip"], f"talep:{no}")
        if gun:
            hak_ekle(guild.id, t["uye"], gun)

    e = talep_karti(t)
    if yeni in ("onay", "red"):
        e.add_field(name="Karar veren", value=kisi.mention)
    if yeni == "onay" and gun:
        e.add_field(name="Bonus", value=f"+{gun} gün ek izin hakkı")
    if yeni == "red" and t["tur"] in ayarlar.UST_ONAY:
        e.add_field(name="Emek puanı", value=f"İstersen: `{P}ekle {t['ekip']} @kişi 5 emek`", inline=False)

    hedef = onay_kanali(guild, interaction.channel)
    if islem == "bitti" and hedef.id != interaction.channel.id:
        await interaction.response.edit_message(embed=e, view=None)
        await onaya_gonder(guild, hedef, t)
    else:
        await interaction.response.edit_message(embed=e, view=dugmeler(t))
    if yeni == "ust_bekliyor":
        await interaction.channel.send(rol_etiketi(guild, "lider"), allowed_mentions=ROL_PING,
                                       embed=kart("🏛️ Onayınız Bekleniyor", f"#{no} numaralı proje üst yönetimin onayında.", SARI))

    uye = guild.get_member(t["uye"])
    if uye and yeni in ("onay", "red"):
        await dm(uye, f"#{no} numaralı talebin {'onaylandı ✅' if yeni == 'onay' else 'reddedildi ❌'}")
    veren = guild.get_member(t["atayan"] or 0)
    if veren and yeni == "vazgecti":
        await dm(veren, f"#{no} numaralı görevi <@{t['uye']}> kabul etmedi.")
    await logla(guild, f"{kisi.mention} → #{no} {tur_adi(t['tur'])} (<@{t['uye']}>): {DURUM[yeni][1]}")


bot.add_dynamic_items(TalepButonu)


@bot.command(usage="<kod> <açıklama>")
@ekip_gerek()
async def talep(ctx, kod, *, aciklama=""):
    ekip, anahtar, (_, puan) = gorev_bul(kod)
    if ekip not in ekipleri(ctx.author):
        raise Uyari(f"{EKIPLER[ekip]} ekibinde değilsin ki, o işi nasıl yaptın?")
    if not aciklama and not ctx.message.attachments:
        raise Uyari("boş talep olmaz, ne yaptığını yaz ya da kanıt dosyası ekle.")
    if aciklama and tek("SELECT 1 FROM talep WHERE sunucu=? AND uye=? AND tur=? AND aciklama=? "
                           "AND (durum IN ('bekliyor','ust_bekliyor') OR (durum='onay' AND tarih>=?))",
                           ctx.guild.id, ctx.author.id, anahtar, aciklama, hafta_basi(ctx.guild.id)):
        raise Uyari("aynı iş için iki kez puan yok, farklı bir işse açıklamasını farklı yaz.")
    await talebi_yolla(ctx, talep_ac(ctx.guild.id, ctx.author.id, ekip, anahtar, puan, aciklama or "-"))


@bot.command(name="görev", aliases=["gorev"], usage="@kişi <kod> <açıklama>")
@yetki_gerek()
async def gorev_ver(ctx, uye: discord.Member, kod, *, aciklama="-"):
    ekip, anahtar, (_, puan) = gorev_bul(kod)
    if not yonetir(ctx.author, ekip):
        raise Uyari(f"{EKIPLER[ekip]} senin ekibin değil, başkasının adamına iş buyurma.")
    if ekip not in ekipleri(uye):
        raise Uyari(f"{uye.display_name} {EKIPLER[ekip]} ekibinde değil.")
    if uye == ctx.author:
        raise Uyari("kendine görev mi veriyorsun?")
    no = talep_ac(ctx.guild.id, uye.id, ekip, anahtar, puan, aciklama, "atandi", ctx.author.id)
    t = talep_getir(no)
    mesaj = await ctx.send(uye.mention, embed=talep_karti(t), view=dugmeler(t), file=await ek_dosya(ctx.message, no))
    yaz("UPDATE talep SET baglanti=? WHERE id=?", mesaj.jump_url, no)


@bot.command(usage="<görevNo> [not]")
@ekip_gerek()
async def bitti(ctx, no: int, *, notu=""):
    t = talep_getir(no)
    if not t or t["sunucu"] != ctx.guild.id or t["uye"] != ctx.author.id or t["durum"] != "kabul":
        raise Uyari(f"o numarada kabul ettiğin bir görev yok, `{P}görevlerim` bak.")
    aciklama = f"{t['aciklama']}\nTeslim notu: {notu}" if notu else t["aciklama"]
    yaz("UPDATE talep SET durum='bekliyor', aciklama=? WHERE id=?", aciklama, no)
    await talebi_yolla(ctx, no)


@bot.command(name="görevlerim", aliases=["gorevlerim"], usage="[@üye]")
@ekip_gerek()
async def gorevlerim(ctx, uye: discord.Member = None):
    uye = uye or ctx.author
    acik = sor("SELECT * FROM talep WHERE sunucu=? AND uye=? AND durum IN ('atandi','kabul','bekliyor','ust_bekliyor') "
                  "ORDER BY id DESC LIMIT 15", ctx.guild.id, uye.id)
    satirlar = [f"`#{t['id']}` {tur_adi(t['tur'])} · {DURUM[t['durum']][1]}"
                + (f" · [karta git]({t['baglanti']})" if t["baglanti"] else "") for t in acik]
    await ctx.send(embed=kart(f"📋 {uye.display_name} iş listesi", "\n".join(satirlar) or "Açık iş yok, keyif çatıyorsun."))


@bot.command()
@yetki_gerek()
async def talepler(ctx):
    bekleyen = sor("SELECT * FROM talep WHERE sunucu=? AND durum IN ('bekliyor','ust_bekliyor') ORDER BY id", ctx.guild.id)
    if not denetler(ctx.author):
        bekleyen = [t for t in bekleyen if t["ekip"] in liderlikleri(ctx.author)]
    if not bekleyen:
        return await ctx.send("Bekleyen talep yok, bugün kimse puan dilenmiyor.")
    for t in bekleyen[:10]:
        e = talep_karti(t)
        if t["baglanti"]:
            e.add_field(name="Ekleri için", value=f"[ilk karta git]({t['baglanti']})", inline=False)
        await ctx.send(embed=e, view=dugmeler(t) if yonetir(ctx.author, t["ekip"]) else None)
    if len(bekleyen) > 10:
        await ctx.send(f"{len(bekleyen) - 10} talep daha var, önce bunları bitir.")


class PuanFormu(discord.ui.Modal):
    def __init__(self, no, miktar):
        super().__init__(title="Puanı ayarla")
        self.no = no
        self.puan = discord.ui.TextInput(label="Kaç puan verilsin? (1-500)", default=str(miktar), max_length=3)
        self.add_item(self.puan)

    async def on_submit(self, interaction):
        deger = self.puan.value.strip()
        if not deger.isdecimal() or not 0 < int(deger) <= 500:
            return await interaction.response.send_message(laf("1 ile 500 arası sayı yaz."), ephemeral=True)
        t = talep_getir(self.no)
        if not t or t["durum"] not in ("bekliyor", "ust_bekliyor") or not yonetir(interaction.user, t["ekip"]):
            return await interaction.response.send_message("✧ Bu talep artık değiştirilemez. ✧", ephemeral=True)
        yaz("UPDATE talep SET miktar=? WHERE id=?", int(deger), self.no)
        await islem_yap(interaction, "onay", self.no)


class TakvimFormu(discord.ui.Modal):
    def __init__(self, no, aciklama):
        super().__init__(title="Projeyi takvime ekle")
        self.no = no
        ilk_satir = (aciklama or "Yeni etkinlik").split("\n")[0][:100]
        self.tarih = discord.ui.TextInput(label="Tarih (gg.aa)", placeholder="26.12", max_length=10)
        self.saat = discord.ui.TextInput(label="Saat", placeholder="21:00", max_length=5)
        self.ad = discord.ui.TextInput(label="Etkinlik adı", default=ilk_satir, max_length=100)
        for alan in (self.tarih, self.saat, self.ad):
            self.add_item(alan)

    async def on_submit(self, interaction):
        try:
            zaman = zaman_coz(self.tarih.value, self.saat.value)
        except (ValueError, IndexError):
            return await interaction.response.send_message(laf("tarihi 26.12, saati 21:00 gibi yaz."), ephemeral=True)
        t = talep_getir(self.no)
        if not t or t["hedef"]:
            return await interaction.response.send_message("✧ Bu proje zaten takvimde. ✧", ephemeral=True)
        no = etkinlik_olustur(interaction.guild.id, zaman, self.ad.value)
        yaz("UPDATE talep SET hedef=? WHERE id=?", no, self.no)
        k = talep_karti(talep_getir(self.no))
        k.add_field(name="Takvim", value=f"Etkinlik `#{no}` olarak eklendi ✅", inline=False)
        await interaction.response.edit_message(embed=k, view=None)
        await interaction.channel.send(embed=etkinlik_karti(etkinlik_bul(interaction.guild.id, no)))


@bot.command(usage="<ekip> <açıklama>")
@yetki_gerek()
async def destek(ctx, ekip, *, aciklama):
    hedef = ekip_coz(ekip)
    if hedef in liderlikleri(ctx.author):
        raise Uyari("kendi ekibinden destek mi istiyorsun, görev ver gitsin.")
    k = kart("🤝 Ekipler Arası Destek İsteği", aciklama[:1500], MAVI)
    k.add_field(name="İsteyen", value=ctx.author.mention)
    k.add_field(name="İstenen ekip", value=EKIPLER[hedef])
    kanal = onay_kanali(ctx.guild, ctx.channel)
    await kanal.send(rol_etiketi(ctx.guild, f"{hedef}:lider", f"{hedef}:yardimci"), embed=k, allowed_mentions=ROL_PING)
    if kanal.id != ctx.channel.id:
        await ctx.reply(f"İsteğin {EKIPLER[hedef]} liderine gitti.")


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#           PUAN, İZİN, UYARI, HAFTA
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

DURUM_ISARETI = {"gecti": "✅", "kaldi": "💤", "diger": "☑️ diğer ekipte tamam", "lider": "👑 lider", "izinli": "🏖️ izinli"}


def say(sql, *p):
    return tek(sql, *p)[0]


@bot.command(aliases=["kesem", "puan"], usage="[@üye]")
@ekip_gerek()
async def kese(ctx, uye: discord.Member = None):
    uye = uye or ctx.author
    s = ctx.guild.id
    hafta = ayar(s)["hafta"]
    hedef = baraj(s, uye.id)
    izinli = izinli_gun(s, uye.id)
    ust = f"Hafta {hafta} · Barajın **{hedef} P**" + (f" ({izinli} gün izinlisin diye düştü)" if izinli else "")
    e = kart(f"🎒 {uye.display_name} adlı garibanın puan kesesi", ust)
    for ekip in ekipleri(uye):
        p = toplam(s, uye.id, hafta, ekip)
        durum = "tamamdır ✅" if p >= hedef else f"{hedef - p} P eksik, kıpırda"
        e.add_field(name=EKIPLER[ekip], value=f"**{p}/{hedef} P** · {durum}\n`{ilerleme(p, hedef)}`", inline=False)
    dokum = sor("SELECT tur, SUM(miktar) t FROM puan WHERE sunucu=? AND uye=? AND hafta=? GROUP BY tur "
                   "HAVING SUM(miktar)!=0 ORDER BY t DESC", s, uye.id, hafta)
    e.add_field(name="Nereden geldi bu puanlar?", inline=False,
                value="\n".join(f"{tur_adi(r['tur'])}: **{r['t']:+}**" for r in dokum)[:1024] or "Hiçbir yerden, yatmışsın.")
    x = xp(s, uye.id)
    e.add_field(name="Level", value=f"{level_hesapla(x)} ({x} XP)")
    e.add_field(name="Tüm zamanlar", value=f"{toplam(s, uye.id)} P")
    e.add_field(name="Ek izin hakkı", value=f"{hak(s, uye.id)} gün")
    e.add_field(name="Bekleyen talep",
                value=str(say("SELECT COUNT(*) FROM talep WHERE sunucu=? AND uye=? AND durum IN ('bekliyor','ust_bekliyor')", s, uye.id)))
    if uye == ctx.author or yetkili(ctx.author):
        e.add_field(name="Uyarı", value=str(say("SELECT COUNT(*) FROM uyari WHERE sunucu=? AND uye=?", s, uye.id)))
    oy = tek("SELECT AVG(o.deger) ort, COUNT(*) s FROM oy o JOIN etkinlik t ON t.id=o.etkinlik "
                "WHERE t.sunucu=? AND t.yonetici=?", s, uye.id)
    if oy["s"]:
        e.add_field(name="Yönetim notun", value=f"⭐ {oy['ort']:.1f} ({oy['s']} oy)")
    await ctx.send(embed=e)


@bot.command(name="sıralama", aliases=["siralama", "top"], usage="[ekip]")
@ekip_gerek()
async def siralama(ctx, *, ekip=None):
    s = ctx.guild.id
    hafta = ayar(s)["hafta"]
    for k in ([ekip_coz(ekip)] if ekip else list(EKIPLER)):
        liste = sorted(((toplam(s, u.id, hafta, k), u) for u in ctx.guild.members if k in ekipleri(u)),
                       key=lambda x: x[0], reverse=True)
        satirlar = [f"**{i}.** {u.mention} — {p} P {'✅' if p >= baraj(s, u.id) else '💤'}"
                    for i, (p, u) in enumerate(liste, 1)]
        await uzun_gonder(ctx.channel, f"🏆 {EKIPLER[k]} · Hafta {hafta}", satirlar)


@bot.command(name="geçmiş", aliases=["gecmis"], usage="[@üye]")
@ekip_gerek()
async def gecmis(ctx, uye: discord.Member = None):
    uye = uye or ctx.author
    kayitlar = sor("SELECT * FROM puan WHERE sunucu=? AND uye=? ORDER BY id DESC LIMIT 15", ctx.guild.id, uye.id)
    satirlar = [f"`#{r['id']}` **{r['miktar']:+}** {tur_adi(r['tur'])} · {EKIPLER.get(r['ekip'], '-')} · "
                f"{(r['aciklama'] or '')[:50]} · <t:{r['tarih']}:d>" for r in kayitlar]
    await uzun_gonder(ctx.channel, f"🧾 {uye.display_name} için puan fişleri", satirlar, bos="Tek bir fiş yok, yatmaya devam.")


@bot.command()
async def cetvel(ctx):
    e = kart("📐 Puanın fiyat listesi",
             f"Her alt ekipte haftalık baraj **{BARAJ} P**. İki ekipteysen birinde tamamlaman yeter.\n"
             f"Talep açmak için: `{P}talep <kod> <açıklama>`")
    for ekip, liste in GOREVLER.items():
        e.add_field(name=EKIPLER[ekip], inline=False,
                    value="\n".join(f"`{kod}` {ad} · **{puan}**" for kod, (ad, puan) in liste.items()))
    e.add_field(name="Kendiliğinden gelenler", inline=False,
                value=f"Etkinliğe katılmak **{ayarlar.PUAN_KATILIM}** · Davet SS'i **{ayarlar.PUAN_DAVET_SS}**")
    await ctx.send(embed=e)


async def elle(ctx, girdi, yon):
    ornek = f"`{P}{ctx.command.name} [ekip] @kişi ID 10 sebep`"
    secilen = None
    ilk = girdi.split(maxsplit=1)
    if ilk and sade(ilk[0]) in EKIPLER:
        secilen, girdi = sade(ilk[0]), ilk[1] if len(ilk) > 1 else ""
    parca = re.match(r"(.*?)(?<!\S)[+-]?(\d{1,3})(?!\S)(.*)", girdi, re.S)
    if not parca or not 0 < int(parca[2]) <= 500:
        raise Uyari(f"kime, kaç puan? {ornek} (en fazla 500)")
    if secilen and not yonetir(ctx.author, secilen):
        raise Uyari(f"{EKIPLER[secilen]} senin ekibin değil.")
    kisiler, yok = kisileri_bul(ctx.guild, parca[1])
    miktar = yon * int(parca[2])
    sebep = parca[3].strip()[:200] or "sebep yazılmadı"
    kendi = liderlikleri(ctx.author)
    hedefler = []
    for u in kisiler:
        onunki = ekipleri(u)
        if secilen:
            ekip = secilen if secilen in onunki else None
        elif ust_mu(ctx.author):
            ekip = onunki[0] if onunki else None
        else:
            ekip = next((k for k in kendi if k in onunki), None)
        if ekip:
            hedefler.append((u, ekip))
    if not hedefler:
        raise Uyari(f"yetkin dahilinde kimseyi bulamadım, sıra şöyle: {ornek}" + bulunamayan_yaz(yok))
    if miktar > 0 and any(u == ctx.author for u, _ in hedefler) and not ctx.author.guild_permissions.administrator:
        raise Uyari("kendine puan mı yazıyorsun uyanık?")
    for u, ekip in hedefler:
        puan_ekle(ctx.guild.id, u.id, "manuel", miktar, sebep, ctx.author.id, ekip)
    metin = "\n".join(f"{EKIPLER[k]}: {etiket_yaz([u for u, e in hedefler if e == k])}"
                      for k in dict.fromkeys(e for _, e in hedefler))
    metin += f"\nPuan: **{miktar:+}** · Sebep: {sebep}"
    if len(kisiler) > len(hedefler):
        metin += f"\n{len(kisiler) - len(hedefler)} kişiyi atladım (ekipte değil ya da senin ekibinde değil)."
    metin += bulunamayan_yaz(yok)
    await ctx.send(embed=kart("✨ Keseye puan girdi" if miktar > 0 else "🔪 Keseden puan kırpıldı", metin,
                              YESIL if miktar > 0 else KIRMIZI))
    await logla(ctx.guild, f"{ctx.author.mention} elle işlem yaptı.\n{metin}")


@bot.command(usage="[ekip] @kişiler veya ID'ler <puan> <sebep>")
@yetki_gerek()
async def ekle(ctx, *, girdi):
    await elle(ctx, girdi, 1)


@bot.command(name="çıkar", aliases=["cikar"], usage="[ekip] @kişiler veya ID'ler <puan> <sebep>")
@yetki_gerek()
async def cikar(ctx, *, girdi):
    await elle(ctx, girdi, -1)


@bot.command(usage="<kayıtNo>")
@yetki_gerek()
async def geri(ctx, no: int):
    r = tek("SELECT * FROM puan WHERE id=? AND sunucu=?", no, ctx.guild.id)
    if not r:
        raise Uyari(f"öyle bir kayıt yok, `{P}geçmiş @üye` ile bak.")
    if r["hafta"] != ayar(ctx.guild.id)["hafta"]:
        raise Uyari("kapanmış haftaya dokunulmaz.")
    if not yonetir(ctx.author, r["ekip"]):
        raise Uyari("o kayıt senin ekibinin değil.")
    puan_sil("id=?", no)
    tur, _, etk = (r["ref"] or "").partition(":")
    if tur in ("kat", "yonetim", "yardimcilik") and not tek(
            "SELECT 1 FROM puan WHERE sunucu=? AND uye=? AND ref IN (?,?,?)",
            ctx.guild.id, r["uye"], f"kat:{etk}", f"yonetim:{etk}", f"yardimcilik:{etk}"):
        yaz("DELETE FROM katilim WHERE etkinlik=? AND uye=?", etk, r["uye"])
    metin = f"#{no} silindi: <@{r['uye']}> {tur_adi(r['tur'])} ({r['miktar']:+})"
    await ctx.send(embed=kart("⏪ Geri sardım", metin, KIRMIZI))
    await logla(ctx.guild, f"{ctx.author.mention}: {metin}")


def izin_karti(r):
    renk = {"bekliyor": SARI, "onay": YESIL, "red": KIRMIZI}[r["durum"]]
    e = kart(f"🏖️ İzin talebi #{r['id']}", None, renk)
    e.add_field(name="Kim", value=f"<@{r['uye']}>")
    e.add_field(name="Süre", value=f"{r['gun']} gün")
    e.add_field(name="Ek izin hakkı", value=f"{hak(r['sunucu'], r['uye'])} gün")
    e.add_field(name="Sebep", value=r["sebep"][:1000], inline=False)
    if r["durum"] == "onay":
        e.add_field(name="Bitiş", value=f"<t:{r['bit']}:f>")
    return e


class IzinButonu(discord.ui.DynamicItem[discord.ui.Button], template=r"izin:(?P<islem>onay|red):(?P<no>\d+)"):
    def __init__(self, islem, no):
        self.islem, self.no = islem, no
        super().__init__(discord.ui.Button(
            label="Onayla" if islem == "onay" else "Reddet",
            style=discord.ButtonStyle.success if islem == "onay" else discord.ButtonStyle.danger,
            custom_id=f"izin:{islem}:{no}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["islem"], int(match["no"]))

    async def callback(self, interaction):
        guild, kisi = interaction.guild, interaction.user
        r = tek("SELECT * FROM izin WHERE id=? AND sunucu=?", self.no, guild.id)
        if not r or r["durum"] != "bekliyor":
            return await interaction.response.send_message("Bu izin zaten sonuçlanmış.", ephemeral=True)
        uye = guild.get_member(r["uye"])
        if not (ust_mu(kisi) or (uye and set(liderlikleri(kisi)) & set(ekipleri(uye)))):
            return await interaction.response.send_message(laf("o butona basmak senin haddine değil."), ephemeral=True)
        if kisi.id == r["uye"] and not kisi.guild_permissions.administrator:
            return await interaction.response.send_message(laf("kendi iznini kendin mi veriyorsun?"), ephemeral=True)
        if self.islem == "onay":
            bas = izin_sonu(guild.id, r["uye"])
            yaz("UPDATE izin SET durum='onay', bas=?, bit=?, onaylayan=? WHERE id=?",
                   bas, bas + r["gun"] * 86400, kisi.id, self.no)
        else:
            yaz("UPDATE izin SET durum='red', onaylayan=? WHERE id=?", kisi.id, self.no)
        e = izin_karti(tek("SELECT * FROM izin WHERE id=?", self.no))
        e.add_field(name="Karar veren", value=kisi.mention)
        await interaction.response.edit_message(embed=e, view=None)
        sonuc = "onaylandı ✅" if self.islem == "onay" else "reddedildi ❌"
        if uye:
            await dm(uye, f"İzin talebin {sonuc}")
        await logla(guild, f"{kisi.mention} → <@{r['uye']}> için {r['gun']} günlük izin {sonuc}")


bot.add_dynamic_items(IzinButonu)


@bot.command(usage="<gün> <sebep>")
@ekip_gerek()
async def izin(ctx, gun: int, *, sebep):
    if not 1 <= gun <= 30:
        raise Uyari("1 ile 30 gün arası yaz, emekli mi oluyorsun?")
    if tek("SELECT 1 FROM izin WHERE sunucu=? AND uye=? AND durum='bekliyor'", ctx.guild.id, ctx.author.id):
        raise Uyari("zaten bekleyen bir iznin var, sabret.")
    no = yaz("INSERT INTO izin(sunucu,uye,gun,sebep) VALUES(?,?,?,?)",
                ctx.guild.id, ctx.author.id, gun, sebep[:500]).lastrowid
    view = discord.ui.View(timeout=None)
    view.add_item(IzinButonu("onay", no))
    view.add_item(IzinButonu("red", no))
    kanal = onay_kanali(ctx.guild, ctx.channel)
    await kanal.send(rol_etiketi(ctx.guild, *[f"{k}:lider" for k in ekipleri(ctx.author)]),
                     embed=izin_karti(tek("SELECT * FROM izin WHERE id=?", no)), view=view, allowed_mentions=ROL_PING)
    if kanal.id != ctx.channel.id:
        await ctx.reply("İzin talebin liderine gitti.")


@bot.command(name="ekizin", usage="<gün>")
@ekip_gerek()
async def ek_izin(ctx, gun: int):
    elde = hak(ctx.guild.id, ctx.author.id)
    if not 1 <= gun <= elde:
        raise Uyari(f"o kadar ek izin hakkın yok, elinde {elde} gün var.")
    bas = izin_sonu(ctx.guild.id, ctx.author.id)
    yaz("INSERT INTO izin(sunucu,uye,gun,sebep,bas,bit,durum) VALUES(?,?,?,?,?,?,'onay')",
           ctx.guild.id, ctx.author.id, gun, "Ek izin hakkı", bas, bas + gun * 86400)
    hak_ekle(ctx.guild.id, ctx.author.id, -gun)
    metin = f"{ctx.author.mention} ek izin hakkından {gun} gün kullandı. Kalan: {elde - gun} gün."
    kanal = onay_kanali(ctx.guild, ctx.channel)
    await kanal.send(rol_etiketi(ctx.guild, *[f"{k}:lider" for k in ekipleri(ctx.author)]),
                     embed=kart("🎟️ Hak ettin, tatil senin", metin, YESIL), allowed_mentions=ROL_PING)
    if kanal.id != ctx.channel.id:
        await ctx.reply("Ek iznin işlendi.")


@bot.command()
@ekip_gerek()
async def izinliler(ctx):
    kayitlar = sor("SELECT * FROM izin WHERE sunucu=? AND durum='onay' AND bit>? ORDER BY bit",
                      ctx.guild.id, int(time.time()))
    await uzun_gonder(ctx.channel, "🏖️ Şu an tatildeki şanslılar",
                      [f"<@{r['uye']}> — <t:{r['bit']}:d> tarihine kadar" for r in kayitlar],
                      bos="Kimse izinde değil, herkes iş başında.")


@bot.command(usage="<sebep>")
@ekip_gerek()
async def mazeret(ctx, *, sebep):
    hafta = ayar(ctx.guild.id)["hafta"]
    koy(ctx.guild.id, f"mazeret:{hafta}:{ctx.author.id}", sebep[:300])
    kanal = onay_kanali(ctx.guild, ctx.channel)
    await kanal.send(rol_etiketi(ctx.guild, *[f"{k}:lider" for k in ekipleri(ctx.author)]),
                     embed=kart("🥲 Mazeret defteri", f"{ctx.author.mention}: {sebep[:1000]}", SARI), allowed_mentions=ROL_PING)
    if kanal.id != ctx.channel.id:
        await ctx.reply("Mazeretin liderine iletildi.")


@bot.command(name="uyarı", aliases=["uyari"], usage="@üye <sebep>")
@yetki_gerek()
async def uyari_ver(ctx, uye: discord.Member, *, sebep):
    if uye == ctx.author:
        raise Uyari("kendine uyarı mı veriyorsun, vicdan azabı mı tuttu?")
    if not ekipleri(uye):
        raise Uyari("o kişi ekipte bile değil.")
    if not (denetler(ctx.author) or set(liderlikleri(ctx.author)) & set(ekipleri(uye))):
        raise Uyari("o senin ekibinde değil, karışma.")
    yaz("INSERT INTO uyari(sunucu,uye,veren,sebep,tarih) VALUES(?,?,?,?,?)",
           ctx.guild.id, uye.id, ctx.author.id, sebep[:500], int(time.time()))
    sayi = say("SELECT COUNT(*) FROM uyari WHERE sunucu=? AND uye=?", ctx.guild.id, uye.id)
    kademe = ayarlar.UYARI_KADEMELERI[min(sayi, len(ayarlar.UYARI_KADEMELERI)) - 1]
    metin = f"{uye.mention} → **{kademe}** ({sayi}. kayıt)\nSebep: {sebep[:500]}"
    await ctx.send(embed=kart("⚠️ Kulak çekildi", metin, KIRMIZI))
    await dm(uye, f"Etkinlik Ekibi: **{kademe}** aldın.\nSebep: {sebep[:500]}")
    await logla(ctx.guild, f"{ctx.author.mention}: {metin}")


@bot.command(name="uyarılar", aliases=["uyarilar"], usage="[@üye]")
@ekip_gerek()
async def uyarilar(ctx, uye: discord.Member = None):
    uye = uye or ctx.author
    if uye != ctx.author and not yetkili(ctx.author):
        raise Uyari("başkasının dosyasını kurcalamak sana düşmez.")
    kayitlar = sor("SELECT * FROM uyari WHERE sunucu=? AND uye=? ORDER BY id", ctx.guild.id, uye.id)
    await uzun_gonder(ctx.channel, f"📕 {uye.display_name} uyarı dosyası",
                      [f"`#{r['id']}` <t:{r['tarih']}:d> · {r['sebep'][:100]} · <@{r['veren']}>" for r in kayitlar],
                      KIRMIZI, bos="Tertemiz, helal olsun.")


@bot.command(name="uyarısil", aliases=["uyarisil"], usage="<uyarıNo>")
@ust_gerek()
async def uyari_sil(ctx, no: int):
    if not yaz("DELETE FROM uyari WHERE id=? AND sunucu=?", no, ctx.guild.id).rowcount:
        raise Uyari("o numarada uyarı yok.")
    await ctx.send(embed=kart("🧽 Silindi", f"#{no} numaralı uyarı dosyadan kaldırıldı.", YESIL))


def kural_ihlalleri(guild):
    satirlar = []
    for u in guild.members:
        ekipler = ekipleri(u)
        liderlik = [k for k in ekipler if sahip(u, f"{k}:lider")]
        if len(ekipler) > 2:
            satirlar.append(f"{u.mention} {len(ekipler)} alt ekipte (sınır 2)")
        if len(liderlik) > 1:
            satirlar.append(f"{u.mention} {len(liderlik)} ekibin lideri (sınır 1)")
    return satirlar


def acik_isler(sunucu):
    kayitlar = sor("SELECT * FROM talep WHERE sunucu=? AND durum='kabul' ORDER BY id", sunucu)
    return [f"`#{t['id']}` <@{t['uye']}> · {tur_adi(t['tur'])}" for t in kayitlar]


@bot.command()
@gerekli(denetler, "denetim Denetmen ve üst yönetimin işi, sen bir otur.")
async def denetim(ctx):
    s = ctx.guild.id
    e = kart("🔍 Denetmen gözlüğü", None, MAVI)
    e.add_field(name="Kural dışı üyelik", value="\n".join(kural_ihlalleri(ctx.guild))[:1024] or "Yok", inline=False)
    e.add_field(name="Kabul edilip bitmeyen işler", value="\n".join(acik_isler(s))[:1024] or "Yok", inline=False)
    e.add_field(name="Bekleyen talep",
                value=str(say("SELECT COUNT(*) FROM talep WHERE sunucu=? AND durum IN ('bekliyor','ust_bekliyor')", s)))
    e.add_field(name="Bekleyen izin", value=str(say("SELECT COUNT(*) FROM izin WHERE sunucu=? AND durum='bekliyor'", s)))
    e.add_field(name="Bu haftaki uyarı",
                value=str(say("SELECT COUNT(*) FROM uyari WHERE sunucu=? AND tarih>=?", s, hafta_basi(s))))
    await ctx.send(embed=e)


def uye_listesi(guild):
    liste = {}
    for u in guild.members:
        ekipler = ekipleri(u)
        if ekipler:
            liste[u.id] = (ekipler, ust_mu(u) or any(sahip(u, f"{k}:lider") for k in ekipler))
    return liste


async def sonuc_bas(kanal, sunucu, hafta, tablo):
    for ekip, ad in EKIPLER.items():
        satirlar = sorted(((p, u, h, d) for (u, k), (p, h, d) in tablo.items() if k == ekip), reverse=True)
        if satirlar:
            await uzun_gonder(kanal, f"📊 Hafta {hafta} · {ad}",
                              [f"<@{u}> — **{p}/{h}** {DURUM_ISARETI[d]}" for p, u, h, d in satirlar])
    gecen, kalan = [], []
    for u in dict.fromkeys(u for u, _ in tablo):
        durumlar = {d for (x, _), (_, _, d) in tablo.items() if x == u}
        if "gecti" in durumlar:
            gecen.append(f"<@{u}>")
        elif "kaldi" in durumlar:
            kalan.append(f"<@{u}>" + (" 📝 mazeret yazdı" if al(sunucu, f"mazeret:{hafta}:{u}") else ""))
    await uzun_gonder(kanal, f"😎 Barajı aşan aslanlar ({len(gecen)})", gecen, YESIL, bos="Kimse geçememiş, yazık.")
    await uzun_gonder(kanal, f"🪦 Mazereti sorulacaklar ({len(kalan)})", kalan, KIRMIZI,
                      bos="Kimse kalmamış, bu ne çalışkanlık.")


class HaftaOnay(discord.ui.View):
    def __init__(self, hafta):
        super().__init__(timeout=300)
        self.hafta = hafta

    async def interaction_check(self, interaction):
        if ust_mu(interaction.user):
            return True
        await interaction.response.send_message(laf("çek elini, bu buton senlik değil."), ephemeral=True)
        return False

    @discord.ui.button(label="Haftayı bitir", style=discord.ButtonStyle.danger)
    async def evet(self, interaction, buton):
        guild = interaction.guild
        if ayar(guild.id)["hafta"] != self.hafta:
            return await interaction.response.edit_message(embed=kart("Bilgin Olsun", "Bu hafta zaten bitirilmiş."), view=None)
        hafta, tablo = haftayi_bitir(guild.id, uye_listesi(guild))
        self.stop()
        await interaction.response.edit_message(view=None, embed=kart(
            "🔒 Defter kapandı", f"Hafta {hafta} bitti, hafta {hafta + 1} başladı. Herkes sıfırdan kasıyor.", YESIL))
        log = guild.get_channel(ayar(guild.id)["log_kanal"] or 0)
        if log:
            await sonuc_bas(log, guild.id, hafta, tablo)

    @discord.ui.button(label="Vazgeç", style=discord.ButtonStyle.secondary)
    async def hayir(self, interaction, buton):
        self.stop()
        await interaction.response.edit_message(embed=kart("Bilgin Olsun", "Vazgeçildi, kasmaya devam."), view=None)


@bot.command(name="haftabitir", aliases=["haftayibitir", "haftayıbitir"])
@ust_gerek()
async def haftabitir(ctx):
    s = ctx.guild.id
    hafta = ayar(s)["hafta"]
    uyeler = uye_listesi(ctx.guild)
    if not uyeler:
        raise Uyari("ekiplerde kimse yok, kimin haftasını bitiriyorsun?")
    await sonuc_bas(ctx.channel, s, hafta, hafta_durumu(s, uyeler))
    notlar = ["Yukarıdaki önizleme. Onaylarsan sonuçlar arşivlenir, puanlar sıfırlanır."]
    talep_sayisi = say("SELECT COUNT(*) FROM talep WHERE sunucu=? AND durum IN ('bekliyor','ust_bekliyor')", s)
    izin_sayisi = say("SELECT COUNT(*) FROM izin WHERE sunucu=? AND durum='bekliyor'", s)
    if talep_sayisi:
        notlar.append(f"❗ Onay bekleyen {talep_sayisi} talep var.")
    if izin_sayisi:
        notlar.append(f"❗ Onay bekleyen {izin_sayisi} izin var.")
    raporsuz = sor("SELECT id FROM etkinlik WHERE sunucu=? AND rapor_hafta IS NULL AND zaman<?", s, int(time.time()))
    if raporsuz:
        notlar.append("❗ Raporlanmamış etkinlik: " + ", ".join(f"#{r['id']}" for r in raporsuz))
    notlar += [f"❗ {satir}" for satir in kural_ihlalleri(ctx.guild)]
    acik = acik_isler(s)
    if acik:
        notlar += ["❗ Kabul edilip bitmeyen işler:"] + acik[:10]
    await ctx.send(embed=kart("⚖️ Mahşer günü geldi, emin misin?", "\n".join(notlar)[:4000], SARI), view=HaftaOnay(hafta))


@bot.command(usage="[haftaNo]")
@ekip_gerek()
async def haftalar(ctx, no: int = None):
    s = ctx.guild.id
    no = no or ayar(s)["hafta"] - 1
    satirlar = sor("SELECT * FROM arsiv WHERE sunucu=? AND hafta=?", s, no)
    if not satirlar:
        raise Uyari("o haftanın kaydı yok.")
    await sonuc_bas(ctx.channel, s, no, {(r["uye"], r["ekip"]): (r["puan"], r["baraj"], r["durum"]) for r in satirlar})


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#              ETKİNLİK VE RAPOR
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

TR = timezone(timedelta(hours=3))


def etkinlik_bul(sunucu, no):
    e = tek("SELECT * FROM etkinlik WHERE sunucu=? AND id=?", sunucu, no)
    if not e:
        raise Uyari(f"#{no} diye bir etkinlik yok, `{P}takvim` bak.")
    return e


def etkinlik_sec(sunucu, metin):
    no = re.search(r"(?<!<)#(\d+)", metin)
    if no:
        return etkinlik_bul(sunucu, int(no[1]))
    simdi = int(time.time())
    adaylar = sor("SELECT * FROM etkinlik WHERE sunucu=? AND zaman BETWEEN ? AND ?", sunucu, simdi - 86400, simdi + 900)
    acik = [e for e in adaylar if not e["rapor_hafta"]] or adaylar
    if len(acik) == 1:
        return acik[0]
    if not acik:
        raise Uyari(f"son 24 saatte takvimde etkinlik yok. Önce `{P}etkinlik ekle`, sonra `#no` ile yaz.")
    raise Uyari("hangisi bu? Numarasını da yaz: " + ", ".join(f"#{e['id']} {e['ad']}" for e in acik))


def zaman_coz(tarih, saat):
    simdi = datetime.now(TR)
    parca = [int(x) for x in re.split(r"[./-]", tarih) if x]
    gun, ay = parca[0], parca[1]
    yil = parca[2] if len(parca) > 2 else simdi.year
    if yil < 100:
        yil += 2000
    s, d = (int(x) for x in re.split(r"[:.]", saat))
    z = datetime(yil, ay, gun, s, d, tzinfo=TR)
    if len(parca) == 2 and z < simdi - timedelta(days=30):
        z = z.replace(year=yil + 1)
    return int(z.timestamp())


def etkinlik_olustur(sunucu, zaman, ad):
    ad = ad[:100]
    vk = int(bool(re.search(r"\bvk\b|vampir", ad, re.I)))
    return yaz("INSERT INTO etkinlik(sunucu,ad,zaman,vk) VALUES(?,?,?,?)", sunucu, ad, zaman, vk).lastrowid


def etkinlik_karti(e):
    k = kart("🗓️ E T K İ N L İ K  T A K V İ M D E", None, YESIL)
    k.add_field(name="Etkinlik", value=f"**{e['ad']}** {'🧛' if e['vk'] else '🎉'}", inline=False)
    k.add_field(name="Numara", value=f"`#{e['id']}`")
    k.add_field(name="Tarih", value=f"<t:{e['zaman']}:F>")
    k.add_field(name="Kalan", value=f"<t:{e['zaman']}:R>")
    k.add_field(name="Sıradaki adım", value=f"`{P}görevli {e['id']} @yönetici @yardımcı`", inline=False)
    return k


def gorevli_yaz(e):
    parca = []
    if e["yonetici"]:
        parca.append(f"🎤 <@{e['yonetici']}> (Yönetici)")
    if e["yardimci"]:
        parca.append(f"🎙️ <@{e['yardimci']}> (Yardımcı)")
    return "\n".join(parca) or "Henüz atanmadı"


def takvim_satirlari(sunucu):
    simdi = int(time.time())
    liste = sor("SELECT * FROM etkinlik WHERE sunucu=? AND (zaman>=? OR (rapor_hafta IS NULL AND zaman>=?)) "
                "ORDER BY zaman LIMIT 15", sunucu, simdi - 10800, simdi - 7 * 86400)
    satirlar = []
    for e in liste:
        if e["rapor_hafta"]:
            durum = "✅ Yoklaması alındı"
        elif e["zaman"] < simdi:
            durum = "⏳ Yoklama bekliyor"
        else:
            durum = "🕒 Yaklaşıyor"
        gorevliler = gorevli_yaz(e).replace("\n", "\n┊ ")
        satirlar.append(f"𓆰♕𓆪 **#{e['id']} · {e['ad']}** {'🧛' if e['vk'] else '🎉'}\n"
                        f"┊ 🗓️ <t:{e['zaman']}:F> (<t:{e['zaman']}:R>)\n"
                        f"┊ {gorevliler}\n"
                        f"┊ 📌 {durum}\n"
                        "╰┈┈┈┈┈┈┈┈┈┈┈┈┈┈╯")
    return satirlar


async def takvim_gonder(kanal, sunucu):
    await uzun_gonder(kanal, "📅 E T K İ N L İ K  T A K V İ M İ", takvim_satirlari(sunucu), MAVI,
                      bos="Takvim bomboş. Etkinlik Ekibi uyuyor galiba.")


@bot.command()
async def takvim(ctx):
    await takvim_gonder(ctx.channel, ctx.guild.id)


@bot.group(invoke_without_command=True, case_insensitive=True)
async def etkinlik(ctx):
    if ctx.subcommand_passed:
        raise Uyari(f"`{P}etkinlik ekle` ya da `{P}etkinlik sil` var, onu nereden uydurdun?")
    await takvim_gonder(ctx.channel, ctx.guild.id)


@etkinlik.command(name="ekle", usage="<gg.aa> <ss:dd> <ad>")
@etkinlik_gerek()
async def etkinlik_ekle(ctx, tarih, saat, *, ad):
    try:
        zaman = zaman_coz(tarih, saat)
    except (ValueError, IndexError):
        raise Uyari(f"tarihi düzgün yaz: `{P}etkinlik ekle 26.12 21:00 VK Gecesi`")
    no = etkinlik_olustur(ctx.guild.id, zaman, ad)
    await ctx.send(embed=etkinlik_karti(etkinlik_bul(ctx.guild.id, no)))


@etkinlik.command(name="sil", usage="<no>")
@etkinlik_gerek()
async def etkinlik_sil(ctx, no: int):
    e = etkinlik_bul(ctx.guild.id, no)
    if e["rapor_hafta"] and e["rapor_hafta"] != ayar(ctx.guild.id)["hafta"]:
        raise Uyari("kapanmış haftanın etkinliği silinmez.")
    for tur in ("kat", "yonetim", "yardimcilik", "yardimci"):
        puan_sil("sunucu=? AND ref=?", ctx.guild.id, f"{tur}:{no}")
    for tablo in ("katilim", "oy"):
        yaz(f"DELETE FROM {tablo} WHERE etkinlik=?", no)
    yaz("DELETE FROM etkinlik WHERE id=?", no)
    await ctx.send(embed=kart("🗑️ Hiç Yaşanmamış Say", f"**{e['ad']}** ve ondan gelen puanlar silindi.", KIRMIZI))
    await logla(ctx.guild, f"{ctx.author.mention} **{e['ad']}** etkinliğini sildi.")


def gorevli_puanla(guild, e, veren):
    for uye_id, tur in ((e["yonetici"], "yonetim"), (e["yardimci"], "yardimcilik")):
        uye = guild.get_member(uye_id) if uye_id else None
        if uye:
            yaz("INSERT OR IGNORE INTO katilim VALUES(?,?)", e["id"], uye_id)
            puan_ekle(guild.id, uye_id, tur, GOREVLER["yonetim"][tur][1], e["ad"], veren,
                      ekip_sec(uye, "yonetim"), f"{tur}:{e['id']}")


@bot.command(name="görevli", aliases=["gorevli"], usage="<etkinlikNo> @yönetici [@yardımcı]")
@etkinlik_gerek()
async def gorevli(ctx, no: int, yonetici: discord.Member, yardimci: discord.Member = None):
    e = etkinlik_bul(ctx.guild.id, no)
    hafta = ayar(ctx.guild.id)["hafta"]
    if not all(ekipleri(u) for u in (yonetici, yardimci) if u):
        raise Uyari("hiçbir alt ekipte olmayan birine görev mi veriyorsun?")
    if yonetici == yardimci:
        raise Uyari("aynı adam hem yönetici hem yardımcı olamaz.")
    if e["rapor_hafta"] and e["rapor_hafta"] != hafta:
        raise Uyari("o haftanın defteri kapandı.")
    yaz("UPDATE etkinlik SET yonetici=?, yardimci=? WHERE id=?", yonetici.id, yardimci.id if yardimci else None, no)
    if e["rapor_hafta"]:
        for tur in ("yonetim", "yardimcilik"):
            puan_sil("sunucu=? AND ref=?", ctx.guild.id, f"{tur}:{no}")
        for eski in (e["yonetici"], e["yardimci"]):
            if eski and not tek("SELECT 1 FROM puan WHERE sunucu=? AND uye=? AND ref=?", ctx.guild.id, eski, f"kat:{no}"):
                yaz("DELETE FROM katilim WHERE etkinlik=? AND uye=?", no, eski)
        gorevli_puanla(ctx.guild, etkinlik_bul(ctx.guild.id, no), ctx.author.id)
    k = kart("🎤 G Ö R E V  D A Ğ I L I M I", f"**#{no} · {e['ad']}**\n<t:{e['zaman']}:F>", YESIL)
    k.add_field(name="Yönetici", value=f"{yonetici.mention}\n+{GOREVLER['yonetim']['yonetim'][1]} P (yoklamada)")
    if yardimci:
        k.add_field(name="Yardımcı", value=f"{yardimci.mention}\n+{GOREVLER['yonetim']['yardimcilik'][1]} P (yoklamada)")
    await ctx.send(embed=k)


async def rapor_isle(kanal, veren, e, yazi, sonuc=""):
    guild = kanal.guild
    hafta = ayar(guild.id)["hafta"]
    if e["rapor_hafta"] and e["rapor_hafta"] != hafta:
        raise Uyari("o etkinliğin haftası kapandı, geçmiş olsun.")
    kisiler, yok = kisileri_bul(guild, yazi)
    gelenler = [u for u in kisiler if ekipleri(u)]
    if not gelenler:
        raise Uyari("ekipten tek kişi bile bulamadım, etiketle ya da ID yaz." + bulunamayan_yaz(yok))
    yaz("UPDATE etkinlik SET rapor_hafta=? WHERE id=?", hafta, e["id"])
    yeni = []
    for u in gelenler:
        yaz("INSERT OR IGNORE INTO katilim VALUES(?,?)", e["id"], u.id)
        if puan_ekle(guild.id, u.id, "katilim", PUAN_KATILIM, e["ad"], veren.id, ekip_sec(u, "yonetim"), f"kat:{e['id']}"):
            yeni.append(u)
    gorevli_puanla(guild, e, veren.id)

    puanlar = []
    if e["yonetici"]:
        puanlar.append(f"🎤 Yönetim **+{GOREVLER['yonetim']['yonetim'][1]} P** → <@{e['yonetici']}>")
    if e["yardimci"]:
        puanlar.append(f"🎙️ Yardımcılık **+{GOREVLER['yonetim']['yardimcilik'][1]} P** → <@{e['yardimci']}>")
    katilanlar = etiket_yaz(yeni, 800) if yeni else "yeni kimse yok, bunlar zaten yazılmış"
    puanlar.append(f"🎟️ Katılım **+{PUAN_KATILIM} P** → {katilanlar}")

    k = kart("📋 K I S A  G Ö R E V  K A Y D I", "Yoklama alındı, kaytaranlar titresin.", YESIL)
    k.add_field(name="Etkinlik adı", value=f"**{e['ad']}** (#{e['id']})", inline=False)
    k.add_field(name="Tarih", value=f"<t:{e['zaman']}:f>")
    k.add_field(name="Katılan üye", value=f"{len(gelenler)} kişi")
    k.add_field(name="Görevli üyeler", value=gorevli_yaz(e), inline=False)
    k.add_field(name="Sonuç", value=sonuc or "Belirtilmedi", inline=False)
    k.add_field(name="Verilen puanlar", value="\n".join(puanlar), inline=False)
    notlar = ""
    if not e["yonetici"]:
        notlar += f"⚠️ Yönetici atanmamış: `{P}görevli {e['id']} @kişi`\n"
    if len(kisiler) > len(gelenler):
        notlar += f"Hiçbir alt ekipte olmayan {len(kisiler) - len(gelenler)} kişiyi saymadım.\n"
    notlar = (notlar + bulunamayan_yaz(yok)).strip()
    if notlar:
        k.add_field(name="Notlar", value=notlar[:1024], inline=False)
    k.add_field(name="Oylama", value="Katılanlar etkinliği aşağıdan 1-5 arası puanlasın ⭐", inline=False)

    butonlar = discord.ui.View(timeout=None)
    for n in range(1, 6):
        butonlar.add_item(OyButonu(e["id"], n))
    butonlar.add_item(FormButonu(e["id"]))
    await kanal.send(embed=k, view=butonlar)
    await logla(guild, f"{veren.mention} **{e['ad']}** için {len(gelenler)} kişilik yoklama girdi.")


@bot.command(usage="<etkinlikNo> @kişiler veya ID'ler [| sonuç]")
@etkinlik_gerek()
async def rapor(ctx, no: int, *, kisiler=""):
    kisiler, _, sonuc = kisiler.partition("|")
    await rapor_isle(ctx.channel, ctx.author, etkinlik_bul(ctx.guild.id, no), kisiler, sonuc.strip()[:500])


@bot.listen("on_message")
async def cumleyle_rapor(message):
    if message.author.bot or not message.guild or message.content.lower().startswith(P):
        return
    if message.channel.id != ayar(message.guild.id)["rapor_kanal"]:
        return
    yazi, _, sonuc = message.content.partition("|")
    if not re.search(r"kat[ıi]ld", yazi, re.I) or not any(kisileri_bul(message.guild, yazi)):
        return
    try:
        if not etkinlik_yetkisi(message.author):
            raise Uyari("yoklama almak sana mı kaldı?")
        await rapor_isle(message.channel, message.author, etkinlik_sec(message.guild.id, yazi), yazi, sonuc.strip()[:500])
    except Uyari as hata:
        await message.reply(embed=kart("Olmadı ✘", laf(str(hata)), KIRMIZI))


class OyButonu(discord.ui.DynamicItem[discord.ui.Button], template=r"oy:(?P<no>\d+):(?P<deger>[1-5])"):
    def __init__(self, no, deger):
        self.no, self.deger = no, deger
        super().__init__(discord.ui.Button(label=f"{deger} ⭐", custom_id=f"oy:{no}:{deger}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["no"]), int(match["deger"]))

    async def callback(self, interaction):
        e = tek("SELECT * FROM etkinlik WHERE id=?", self.no)
        katilmis = tek("SELECT 1 FROM katilim WHERE etkinlik=? AND uye=?", self.no, interaction.user.id)
        if not e or not katilmis or interaction.user.id in (e["yonetici"], e["yardimci"]):
            return await interaction.response.send_message(
                laf("ya etkinlikte yoktun ya da kendi etkinliğine oy veriyorsun. Yemezler."), ephemeral=True)
        yaz("INSERT OR REPLACE INTO oy VALUES(?,?,?)", self.no, interaction.user.id, self.deger)
        await interaction.response.send_message(f"✦ Oyun kaydedildi: {self.deger} ⭐", ephemeral=True)


class RaporFormu(discord.ui.Modal):
    def __init__(self, no):
        super().__init__(title="Büyük etkinlik raporu")
        self.no = no
        uzun = discord.TextStyle.paragraph
        self.alanlar = [
            discord.ui.TextInput(label="Etkinlik süresi ve katılımcı sayısı", max_length=100),
            discord.ui.TextInput(label="Verilen ödüller", required=False, max_length=300),
            discord.ui.TextInput(label="Yaşanan sorunlar", style=uzun, required=False, max_length=900),
            discord.ui.TextInput(label="Başarılı yönler", style=uzun, required=False, max_length=900),
            discord.ui.TextInput(label="Geliştirilmesi gerekenler", style=uzun, required=False, max_length=900),
        ]
        for alan in self.alanlar:
            self.add_item(alan)

    async def on_submit(self, interaction):
        guild, kisi = interaction.guild, interaction.user
        await interaction.response.defer(ephemeral=True, thinking=True)
        e = tek("SELECT * FROM etkinlik WHERE id=?", self.no)
        if not e:
            return await interaction.followup.send("Etkinlik silinmiş.", ephemeral=True)
        sure, odul, sorun, iyi, gelisim = [alan.value or "-" for alan in self.alanlar]
        puanlar = sor("SELECT uye, SUM(miktar) t FROM puan WHERE sunucu=? AND ref IN (?,?,?) GROUP BY uye",
                      guild.id, f"kat:{self.no}", f"yonetim:{self.no}", f"yardimcilik:{self.no}")
        yoklama = tek("SELECT COUNT(*) FROM katilim WHERE etkinlik=?", self.no)[0]
        k = kart("📚 B Ü Y Ü K  E T K İ N L İ K  R A P O R U", f"**{e['ad']}** için ayrıntılı rapor.", MAVI)
        k.add_field(name="Etkinlik adı ve süresi", value=f"{e['ad']} · {sure}", inline=False)
        k.add_field(name="Tarih", value=f"<t:{e['zaman']}:f>")
        k.add_field(name="Yoklamadaki ekip üyesi", value=f"{yoklama} kişi")
        k.add_field(name="Görevli üyeler", value=gorevli_yaz(e), inline=False)
        k.add_field(name="Verilen ödüller", value=odul, inline=False)
        k.add_field(name="Yaşanan sorunlar", value=sorun, inline=False)
        k.add_field(name="Başarılı yönler", value=iyi, inline=False)
        k.add_field(name="Geliştirilmesi gereken noktalar", value=gelisim, inline=False)
        k.add_field(name="Görev puanları", inline=False,
                    value="\n".join(f"<@{r['uye']}> **+{r['t']}**" for r in puanlar)[:1000] or "-")
        k.add_field(name="Raporu yazan", value=kisi.mention, inline=False)
        kanal = guild.get_channel(ayar(guild.id)["rapor_kanal"] or 0) or interaction.channel
        await kanal.send(embed=k)
        mesaj = "✦ Rapor kaydedildi."
        if "yonetim" in ekipleri(kisi) and not tek(
                "SELECT 1 FROM talep WHERE sunucu=? AND tur='rapor' AND hedef=? AND durum!='red'", guild.id, self.no):
            puan = GOREVLER["yonetim"]["rapor"][1]
            no = talep_ac(guild.id, kisi.id, "yonetim", "rapor", puan, f"{e['ad']} raporu")
            yaz("UPDATE talep SET hedef=? WHERE id=?", self.no, no)
            await onaya_gonder(guild, onay_kanali(guild, kanal), talep_getir(no))
            mesaj += f" +{puan} puan için talep (#{no}) liderine gitti."
        await interaction.followup.send(mesaj, ephemeral=True)


class FormButonu(discord.ui.DynamicItem[discord.ui.Button], template=r"form:(?P<no>\d+)"):
    def __init__(self, no):
        self.no = no
        super().__init__(discord.ui.Button(label="📝 Ayrıntılı rapor", style=discord.ButtonStyle.primary,
                                           custom_id=f"form:{no}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["no"]))

    async def callback(self, interaction):
        if not (etkinlik_yetkisi(interaction.user) or "yonetim" in ekipleri(interaction.user)):
            return await interaction.response.send_message(laf("raporu Yönetim ekibi yazar, sen bir dur."), ephemeral=True)
        await interaction.response.send_modal(RaporFormu(self.no))


bot.add_dynamic_items(OyButonu, FormButonu)


@bot.listen("on_message")
async def davet_ss(message):
    if message.author.bot or not message.guild or not message.attachments:
        return
    if message.content.lower().startswith(P):
        return
    s = message.guild.id
    if not tek("SELECT 1 FROM davet_kanali WHERE sunucu=? AND kanal=?", s, message.channel.id):
        return
    if not ekipleri(message.author):
        return
    yeni = tekrar = 0
    for ek in message.attachments:
        if not (ek.content_type or "").startswith("image/"):
            continue
        ozet = hashlib.sha256(await ek.read()).hexdigest()
        if not yaz("INSERT OR IGNORE INTO ss VALUES(?,?,?,?)", s, ozet, message.author.id, message.id).rowcount:
            tekrar += 1
            continue
        puan_ekle(s, message.author.id, "davet_ss", PUAN_DAVET_SS, f"#{message.channel.name}", bot.user.id,
                  ekip_sec(message.author, "reklam"), f"ss:{message.id}:{ek.id}")
        yeni += 1
    if yeni:
        await message.add_reaction("✅")
        await logla(message.guild, f"{message.author.mention} {yeni} davet SS'i attı: **+{yeni * PUAN_DAVET_SS} P** "
                                   f"([mesaj]({message.jump_url}))")
    if tekrar:
        await message.reply(embed=kart("Olmadı ✘", laf(f"aynı SS'i tekrar atıp puan mı kasacaksın? {tekrar} tanesini saymadım."), KIRMIZI))


@bot.listen("on_raw_message_delete")
async def ss_silindi(olay):
    if not olay.guild_id:
        return
    hafta = ayar(olay.guild_id)["hafta"]
    silinen = puan_sil("sunucu=? AND hafta=? AND ref LIKE ?", olay.guild_id, hafta, f"ss:{olay.message_id}:%")
    if silinen:
        yaz("DELETE FROM ss WHERE sunucu=? AND mesaj=?", olay.guild_id, olay.message_id)
        guild = bot.get_guild(olay.guild_id)
        if guild:
            await logla(guild, f"Davet SS mesajı silindi, {silinen} SS'in puanı geri alındı.")


@tasks.loop(minutes=1)
async def hatirlatici():
    simdi = int(time.time())
    yaklasan = sor("SELECT * FROM etkinlik WHERE hatirlatildi=0 AND zaman>? AND zaman<=?",
                   simdi, simdi + ayarlar.HATIRLATMA_DK * 60)
    for e in yaklasan:
        guild = bot.get_guild(e["sunucu"])
        if not guild:
            continue
        kanal = guild.get_channel(ayar(guild.id)["hatirlatma_kanal"] or 0)
        if not kanal:
            continue
        etiket = " ".join(x for x in (rol_etiketi(guild, "yonetim:uye"),
                                       *[f"<@{i}>" for i in (e["yonetici"], e["yardimci"]) if i]) if x)
        k = kart("⏰ Uyanın Millet, Etkinlik Başlıyor!", f"**{e['ad']}** <t:{e['zaman']}:R>", SARI)
        k.add_field(name="Görevliler", value=gorevli_yaz(e), inline=False)
        try:
            await kanal.send(etiket or None, embed=k, allowed_mentions=ROL_PING)
        except discord.HTTPException as hata:
            print("hatırlatma:", hata)
        yaz("UPDATE etkinlik SET hatirlatildi=1 WHERE id=?", e["id"])


@hatirlatici.before_loop
async def hatirlatici_hazir():
    await bot.wait_until_ready()


bot.donguler.append(hatirlatici)


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                    LEVEL
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

def mesaj_doldur(sablon, uye, seviye, xp, roller):
    degerler = {"{uye}": uye.mention, "{isim}": uye.display_name, "{seviye}": str(seviye), "{xp}": str(xp),
                "{rol}": ", ".join(r.name for r in roller)}
    for anahtar, deger in degerler.items():
        sablon = sablon.replace(anahtar, deger)
    return sablon


def duyuru_karti(guild, uye, seviye, xp, roller):
    metin = mesaj_doldur(al(guild.id, "level_mesaj", ayarlar.LEVEL_MESAJ), uye, seviye, xp, roller)
    if roller:
        metin += "\n🎁 Yeni rolün: " + ", ".join(r.mention for r in roller)
    return kart("⬆️ Level atladı!", metin, SARI)


async def rol_degistir(guild, uye, roller, ekle):
    try:
        if ekle:
            await uye.add_roles(*roller, reason="Level ödülü")
        else:
            await uye.remove_roles(*roller, reason="Level düştü")
    except discord.HTTPException:
        await logla(guild, f"⚠️ {uye.mention} için rol veremedim. Botta Rolleri Yönet izni olmalı ve "
                           f"botun rolü ödül rollerinin üstünde durmalı.")


async def level_guncelle(guild, uye):
    x = xp(guild.id, uye.id)
    yeni = level_hesapla(x)
    satir = tek("SELECT seviye FROM seviye WHERE sunucu=? AND uye=?", guild.id, uye.id)
    eski = satir["seviye"] if satir else 0
    if yeni == eski:
        return
    yaz("DELETE FROM seviye WHERE sunucu=? AND uye=?", guild.id, uye.id)
    yaz("INSERT INTO seviye VALUES(?,?,?)", guild.id, uye.id, yeni)
    oduller = [(r["seviye"], guild.get_role(r["rol"])) for r in sor("SELECT * FROM level_rol WHERE sunucu=?", guild.id)]
    if yeni < eski:
        fazla = [rol for n, rol in oduller if n > yeni and rol and rol in uye.roles]
        if fazla:
            await rol_degistir(guild, uye, fazla, False)
        return
    verilecek = [rol for n, rol in oduller if n <= yeni and rol and rol not in uye.roles]
    if verilecek:
        await rol_degistir(guild, uye, verilecek, True)
    kanal = guild.get_channel(int(al(guild.id, "level_kanal", 0)))
    if kanal:
        await gifli_gonder(kanal, guild.id, "level", duyuru_karti(guild, uye, yeni, x, verilecek), uye.mention)


@tasks.loop(seconds=5)
async def level_dongusu():
    while degisen:
        sunucu, uye_id = degisen.pop()
        try:
            guild = bot.get_guild(sunucu)
            uye = guild.get_member(uye_id) if guild else None
            if uye:
                await level_guncelle(guild, uye)
        except Exception:
            traceback.print_exc()


@level_dongusu.before_loop
async def level_hazir():
    await bot.wait_until_ready()


bot.donguler.append(level_dongusu)


@bot.command(name="level", aliases=["lvl", "seviye"], usage="[@üye]")
async def level(ctx, uye: discord.Member = None):
    uye = uye or ctx.author
    x = xp(ctx.guild.id, uye.id)
    n = level_hesapla(x)
    alt, ust = level_esigi(n), level_esigi(n + 1)
    await ctx.send(embed=kart(
        f"⬆️ {uye.display_name} kaçıncı levelda?",
        f"**{n}. level** · {x} XP\n`{ilerleme(x - alt, ust - alt)}`\n"
        f"Sonraki level için **{ust - x} XP** lazım (yaklaşık {math.ceil((ust - x) / ayarlar.XP_CARPAN)} puan).", MAVI))


@bot.command(name="levelsıralama", aliases=["levelsiralama", "lvltop"])
async def level_siralama(ctx):
    s = ctx.guild.id
    idler = [r["uye"] for r in sor("SELECT uye FROM puan WHERE sunucu=? UNION SELECT uye FROM ek_xp WHERE sunucu=?", s, s)]
    liste = sorted(((xp(s, i), i) for i in idler if ctx.guild.get_member(i)), reverse=True)[:15]
    await uzun_gonder(ctx.channel, "🏅 En çok kasanlar",
                      [f"**{i}.** <@{u}> — {level_hesapla(x)}. level ({x} XP)" for i, (x, u) in enumerate(liste, 1)],
                      bos="Daha kimse XP kasmamış.")


@bot.group(name="levelkurulum", aliases=["lvlkurulum"], invoke_without_command=True, case_insensitive=True)
@kurucu_gerek
async def levelkurulum(ctx):
    if ctx.subcommand_passed:
        raise Uyari(f"öyle bir level ayarı yok, `{P}yardım level` bak.")
    s = ctx.guild.id
    kanal = al(s, "level_kanal")
    roller = sor("SELECT * FROM level_rol WHERE sunucu=? ORDER BY seviye", s)
    gif_sayisi = tek("SELECT COUNT(*) FROM gif WHERE sunucu=? AND tur='level'", s)[0]
    metin = "\n".join([
        f"Duyuru kanalı: {f'<#{kanal}>' if kanal else '❌'}",
        f"Mesaj: {al(s, 'level_mesaj', ayarlar.LEVEL_MESAJ)}",
        "Ödül rolleri: " + (", ".join(f"{r['seviye']}. level <@&{r['rol']}>" for r in roller) or "❌"),
        f"Gif: {f'{gif_sayisi} tane senin eklediğin' if gif_sayisi else 'hazır anime gifleri'}",
        "",
        f"`{P}levelkurulum kanal #kanal`",
        f"`{P}levelkurulum mesaj <metin>` ({{uye}} {{isim}} {{seviye}} {{xp}} {{rol}} yazabilirsin)",
        f"`{P}levelkurulum rol 5 @rol` · `{P}levelkurulum rolsil 5`",
        f"`{P}levelkurulum gif <link>` · `{P}levelkurulum gif sil`",
        f"`{P}levelkurulum test`",
    ])
    await ctx.send(embed=kart("🔧 Level tamirhanesi", metin))


@levelkurulum.command(name="kanal", usage="#kanal")
@kurucu_gerek
async def level_kanal(ctx, kanal: discord.TextChannel):
    koy(ctx.guild.id, "level_kanal", kanal.id)
    await ctx.send(embed=kart("🔧 Tamam usta", f"Level duyuruları artık {kanal.mention} kanalında.", YESIL))


@levelkurulum.command(name="mesaj", usage="<metin>")
@kurucu_gerek
async def level_mesaj(ctx, *, metin):
    koy(ctx.guild.id, "level_mesaj", metin[:1500])
    await ctx.send("Yeni mesaj kaydedildi, önizlemesi şöyle:",
                   embed=duyuru_karti(ctx.guild, ctx.author, 5, level_esigi(5), []))


@levelkurulum.command(name="rol", usage="<level> @rol")
@kurucu_gerek
async def level_rol(ctx, seviye: int, rol: discord.Role):
    if seviye < 1:
        raise Uyari("level 1'den küçük olmaz.")
    yaz("INSERT OR REPLACE INTO level_rol VALUES(?,?,?)", ctx.guild.id, seviye, rol.id)
    metin = f"{seviye}. levela gelene {rol.mention} verilecek."
    if ctx.guild.me and rol >= ctx.guild.me.top_role:
        metin += "\n⚠️ Bu rol botun rolünden yukarıda, veremem. Sunucu ayarlarından botun rolünü üste çek."
    await ctx.send(embed=kart("🎁 Ödül eklendi", metin, YESIL))


@levelkurulum.command(name="rolsil", usage="<level>")
@kurucu_gerek
async def level_rol_sil(ctx, seviye: int):
    if not yaz("DELETE FROM level_rol WHERE sunucu=? AND seviye=?", ctx.guild.id, seviye).rowcount:
        raise Uyari("o levelda ödül yok zaten.")
    await ctx.send(f"{seviye}. level ödülü kaldırıldı.")


@levelkurulum.command(name="gif", usage="<link veya sil>")
@kurucu_gerek
async def level_gif(ctx, link):
    if sade(link) == "sil":
        yaz("DELETE FROM gif WHERE sunucu=? AND tur='level'", ctx.guild.id)
        return await ctx.send("Level gifleri silindi, hazır anime giflerine döndük.")
    link = link.strip("<>")
    if not link.startswith("http"):
        raise Uyari("düzgün bir link ver.")
    yaz("INSERT INTO gif(sunucu,tur,url) VALUES(?,?,?)", ctx.guild.id, "level", link)
    await ctx.send("Level gif'i eklendi.")


@levelkurulum.command(name="test")
@kurucu_gerek
async def level_test(ctx):
    kanal = ctx.guild.get_channel(int(al(ctx.guild.id, "level_kanal", 0))) or ctx.channel
    await gifli_gonder(kanal, ctx.guild.id, "level",
                       duyuru_karti(ctx.guild, ctx.author, 5, level_esigi(5), []), ctx.author.mention)


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                   EĞLENCE
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

son_deneme = {}
GIF_TURLERI = {"op": "öp", "idam": "idam", "level": "level"}


async def eglence_xp(ctx):
    if not ekipten(ctx.author):
        return
    anahtar = (ctx.guild.id, ctx.author.id)
    if time.time() - son_deneme.get(anahtar, 0) < ayarlar.EGLENCE_XP_BEKLEME:
        return
    son_deneme[anahtar] = time.time()
    if random.random() < ayarlar.EGLENCE_XP_SANSI:
        ek_xp_ver(ctx.guild.id, ctx.author.id, ayarlar.EGLENCE_XP)
        await ctx.send(f"✨ {ctx.author.mention} eğlenirken **+{ayarlar.EGLENCE_XP} XP** kaptı.")


@bot.command(name="öp", aliases=["op"], usage="@kişi")
@commands.cooldown(1, 5, commands.BucketType.user)
async def op(ctx, uye: discord.Member):
    if uye == ctx.author:
        return await ctx.reply("Kendi kendini öpemezsin, ayna karşısında prova yapma. 🪞")
    if uye == bot.user:
        return await ctx.reply("Beni öpme, kısa devre yaparım. 🤖")
    await gifli_gonder(ctx, ctx.guild.id, "öp",
                       kart("💋 Muck!", f"{ctx.author.mention}, {uye.mention} kişisini öptü!", PEMBE))
    await eglence_xp(ctx)


@bot.command(usage="@kişi")
@commands.cooldown(1, 5, commands.BucketType.user)
async def idam(ctx, uye: discord.Member):
    if uye == ctx.author:
        return await ctx.reply("Hâkim reddetti: kendine idam fermanı yazamazsın. ⚖️")
    if uye == bot.user:
        return await ctx.reply("Beni mi idam edeceksin? Fişimi çekmeye gücün yetmez. 🔌")
    await gifli_gonder(ctx, ctx.guild.id, "idam", kart(
        "⚖️ Mahkeme kararını verdi!",
        f"{uye.mention}, {ctx.author.mention} tarafından idam edildi.\nMerak etme, isekai'de yeniden doğar. ♻️", GRI))
    await eglence_xp(ctx)


@bot.command(name="yazıtura", aliases=["yazitura", "yazı-tura", "yazi-tura", "yt"], usage="[yazı|tura]")
@commands.cooldown(1, 3, commands.BucketType.user)
async def yazitura(ctx, tahmin=None):
    sonuc = random.choice(["Yazı", "Tura"])
    metin = f"Havada döndü döndü... **{sonuc}!** 🪙"
    if tahmin and sade(tahmin) in ("yazi", "tura"):
        metin += "\nBildin, bugün şans senden yana." if sade(tahmin) == sade(sonuc) else "\nBilemedin, kısmet değilmiş."
    await ctx.send(embed=kart("🎲 Yazı mı tura mı?", metin, MOR))
    await eglence_xp(ctx)


@bot.group(invoke_without_command=True, case_insensitive=True)
@ust_gerek()
async def gif(ctx):
    kayitlar = sor("SELECT * FROM gif WHERE sunucu=? ORDER BY tur, id", ctx.guild.id)
    satirlar = [f"`#{r['id']}` {r['tur']} · {r['url']}" for r in kayitlar]
    satirlar.append(f"\nEklemek için: `{P}gif ekle öp|idam|level <link>` · silmek için: `{P}gif sil <no>`")
    await uzun_gonder(ctx.channel, "🖼️ Gif arşivi", satirlar)


@gif.command(name="ekle", usage="öp|idam|level <link>")
@ust_gerek()
async def gif_ekle(ctx, tur, link):
    tur = GIF_TURLERI.get(sade(tur))
    link = link.strip("<>")
    if not tur or not link.startswith("http"):
        raise Uyari(f"şöyle yazılır: `{P}gif ekle öp https://...`")
    yaz("INSERT INTO gif(sunucu,tur,url) VALUES(?,?,?)", ctx.guild.id, tur, link)
    await ctx.send(f"Tamamdır, `{tur}` için yeni gif eklendi. Artık hazır API yerine senin gif'lerin kullanılacak.")


@gif.command(name="sil", usage="<no>")
@ust_gerek()
async def gif_sil(ctx, no: int):
    if not yaz("DELETE FROM gif WHERE id=? AND sunucu=?", no, ctx.guild.id).rowcount:
        raise Uyari("o numarada gif yok.")
    await ctx.send(f"#{no} numaralı gif silindi.")


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                    MÜZİK
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

YTDL_AYAR = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "source_address": "0.0.0.0",
    "js_runtimes": {"deno": {}, "node": {}, "quickjs": {}, "bun": {}},
}
FFMPEG_ONCE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"


class Calar:
    def __init__(self):
        self.sira = collections.deque()
        self.calan = None
        self.kanal = None
        self.bekleme = None
        self.kilit = asyncio.Lock()


calarlar = {}


def calar_al(sunucu):
    if sunucu not in calarlar:
        calarlar[sunucu] = Calar()
    return calarlar[sunucu]


def bekleme_iptal(calar):
    if calar.bekleme:
        calar.bekleme.cancel()
        calar.bekleme = None


def sure_yaz(saniye):
    if not saniye:
        return "canlı / bilinmiyor"
    saat, kalan = divmod(int(saniye), 3600)
    dakika, sn = divmod(kalan, 60)
    return f"{saat}:{dakika:02}:{sn:02}" if saat else f"{dakika}:{sn:02}"


def parca_yap(x):
    adres = x.get("webpage_url") or x.get("url") or f"https://www.youtube.com/watch?v={x.get('id')}"
    baslik = (x.get("title") or "İsimsiz şarkı").replace("[", "(").replace("]", ")")
    return {"baslik": baslik, "adres": adres, "sure": x.get("duration"), "kanal": x.get("channel") or x.get("uploader") or "-"}


def ytdl_calistir(sorgu, duz):
    with yt_dlp.YoutubeDL(dict(YTDL_AYAR, extract_flat=duz)) as ydl:
        return ydl.extract_info(sorgu, download=False)


async def youtube(sorgu, duz=False):
    return await asyncio.to_thread(ytdl_calistir, sorgu, duz)


async def youtube_ara(sorgu, adet):
    bilgi = await youtube(f"ytsearch{adet}:{sorgu}", True)
    return [parca_yap(x) for x in bilgi.get("entries") or [] if x]


async def link_bilgisi(link):
    bilgi = await youtube(link, True)
    if bilgi.get("entries"):
        bilgi = next(x for x in bilgi["entries"] if x)
    return parca_yap(bilgi)


def sarki_ara(dugum):
    if isinstance(dugum, dict):
        if dugum.get("artists") and (dugum.get("name") or dugum.get("title")):
            return dugum
        dugum = list(dugum.values())
    if isinstance(dugum, list):
        for alt in dugum:
            bulunan = sarki_ara(alt)
            if bulunan:
                return bulunan
    return None


def sayfa_meta(sayfa, ad):
    eslesme = re.search(rf'<meta property="{ad}" content="([^"]*)"', sayfa)
    return html.unescape(eslesme[1]) if eslesme else ""


async def spotify_sorgusu(link):
    link = re.sub(r"^spotify:track:", "https://open.spotify.com/track/", link)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10),
                                     headers={"User-Agent": "Mozilla/5.0"}) as oturum:
        async with oturum.get(link) as cevap:
            adres, sayfa = str(cevap.url), await cevap.text()
        if re.search(r"/(playlist|album|artist)/", adres):
            return None
        kimlik = re.search(r"/track/([A-Za-z0-9]{22})", adres) or re.search(r"/track/([A-Za-z0-9]{22})", sayfa)
        if kimlik:
            async with oturum.get(f"https://open.spotify.com/embed/track/{kimlik[1]}") as cevap:
                gomulu = await cevap.text()
            veri = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', gomulu, re.S)
            sarki = sarki_ara(json.loads(veri[1])) if veri else None
            if sarki:
                sanatcilar = " ".join(a.get("name", "") for a in sarki["artists"] if isinstance(a, dict))
                return f"{sanatcilar} {sarki.get('name') or sarki.get('title')}".strip()
        if sayfa_meta(sayfa, "og:title"):
            sanatci = sayfa_meta(sayfa, "og:description").split(" · ")[0]
            return f"{sanatci} {sayfa_meta(sayfa, 'og:title')}".strip()
    return None


def secim_karti(sonuclar):
    satirlar = [f"𓆰♕𓆪 **{i}.** {s['baslik']} · `{sure_yaz(s['sure'])}`" for i, s in enumerate(sonuclar, 1)]
    return kart("🎼 Hangisini Açayım?", "\n".join(satirlar), PEMBE)


def calan_karti(sarki, bilgi):
    k = kart("🎶 Ş İ M D İ  Ç A L I Y O R", f"**[{sarki['baslik']}]({sarki['adres']})**", PEMBE)
    k.add_field(name="Süre", value=sure_yaz(sarki.get("sure") or bilgi.get("duration")))
    k.add_field(name="Kanal", value=sarki.get("kanal") or "-")
    k.add_field(name="İsteyen", value=sarki["isteyen"])
    if bilgi.get("thumbnail"):
        k.set_thumbnail(url=bilgi["thumbnail"])
    return k


class SarkiMenusu(discord.ui.View):
    def __init__(self, sahip_id, sonuclar):
        super().__init__(timeout=60)
        self.sahip_id, self.sonuclar = sahip_id, sonuclar
        self.liste = discord.ui.Select(placeholder="🎶 Şarkını seç", options=[
            discord.SelectOption(label=s["baslik"][:100], value=str(i), emoji="🎵",
                                 description=f"{sure_yaz(s['sure'])} · {s['kanal']}"[:100])
            for i, s in enumerate(sonuclar)])
        self.liste.callback = self.secildi
        self.add_item(self.liste)

    async def secildi(self, interaction):
        if interaction.user.id != self.sahip_id:
            return await interaction.response.send_message(laf("bu menü senin değil, kendi şarkını iste."), ephemeral=True)
        self.stop()
        secilen = self.sonuclar[int(self.liste.values[0])]
        await interaction.response.edit_message(
            embed=kart("🎧 Seçildi", f"**{secilen['baslik']}** hazırlanıyor...", PEMBE), view=None)
        await sarki_sirala(interaction.guild, interaction.user, interaction.channel, secilen)


async def sarki_sirala(guild, uye, kanal, sarki):
    if not uye.voice or not uye.voice.channel:
        return await kanal.send(embed=kart("Olmadı ✘", laf("önce bir ses kanalına gir, duvarlara mı çalacağım?"), KIRMIZI))
    calar = calar_al(guild.id)
    calar.kanal = kanal
    async with calar.kilit:
        ses = guild.voice_client
        try:
            if ses and not ses.is_connected():
                await ses.disconnect(force=True)
                ses = None
            if ses is None:
                ses = await uye.voice.channel.connect(self_deaf=True)
            elif ses.channel.id != uye.voice.channel.id:
                if ses.is_playing() or ses.is_paused():
                    return await kanal.send(embed=kart(
                        "Olmadı ✘", laf(f"şu an {ses.channel.mention} odasında çalıyorum, sıranı bekle."), KIRMIZI))
                await ses.move_to(uye.voice.channel)
        except Exception as hata:
            print("ses:", hata)
            return await kanal.send(embed=kart(
                "Olmadı ✘", "Sese giremedim. Botun Bağlan ve Konuş izni olmalı, ses kütüphaneleri de kurulu olmalı.", KIRMIZI))
        bekleme_iptal(calar)
        calar.sira.append(dict(sarki, isteyen=uye.mention))
        if ses.is_playing() or ses.is_paused():
            await kanal.send(embed=kart("📜 Sıraya Eklendi",
                                        f"**{sarki['baslik']}**\nSıradaki yeri: **{len(calar.sira)}**", PEMBE))
        else:
            await siradakini_cal(guild)


async def siradakini_cal(guild):
    calar = calar_al(guild.id)
    ses = guild.voice_client
    if not ses or not ses.is_connected() or ses.is_playing() or ses.is_paused():
        return
    dongu = asyncio.get_running_loop()
    while calar.sira:
        sarki = calar.sira.popleft()
        try:
            bilgi = await youtube(sarki["adres"])
            if bilgi.get("entries"):
                bilgi = next(x for x in bilgi["entries"] if x)
            ajan = (bilgi.get("http_headers") or {}).get("User-Agent")
            once = FFMPEG_ONCE + (f" -user_agent {shlex.quote(ajan)}" if ajan else "")
            kaynak = await discord.FFmpegOpusAudio.from_probe(bilgi["url"], before_options=once, options="-vn")
            ses.play(kaynak, after=lambda hata: asyncio.run_coroutine_threadsafe(sonraki(guild, hata), dongu))
        except Exception:
            traceback.print_exc()
            await calar.kanal.send(embed=kart("Olmadı ✘", f"**{sarki['baslik']}** açılamadı, sıradakine geçiyorum.", KIRMIZI))
            continue
        calar.calan = sarki
        await calar.kanal.send(embed=calan_karti(sarki, bilgi))
        return
    calar.calan = None
    bekleme_iptal(calar)
    calar.bekleme = asyncio.create_task(bosta_bekle(guild))


async def sonraki(guild, hata=None):
    if hata:
        print("müzik:", hata)
    async with calar_al(guild.id).kilit:
        await siradakini_cal(guild)


async def bosta_bekle(guild):
    await asyncio.sleep(ayarlar.MUZIK_BEKLEME)
    calar = calar_al(guild.id)
    ses = guild.voice_client
    if ses and ses.is_connected() and not ses.is_playing() and not ses.is_paused() and not calar.sira:
        calar.bekleme = None
        await ses.disconnect()
        if calar.kanal:
            await calar.kanal.send(embed=kart("👋 Görüşürüz", "Kimse yeni şarkı istemedi, ben kaçtım.", GRI))


def muzik_gerek():
    async def kontrol(ctx):
        ses = ctx.guild.voice_client
        if not ses or not ses.is_connected():
            raise Uyari("zaten seste değilim, neyi kontrol edeceksin?")
        if not ctx.author.voice or ctx.author.voice.channel.id != ses.channel.id:
            raise Uyari("benimle aynı ses odasında değilsin, uzaktan kumanda yok.")
        return True
    return commands.check(kontrol)


@bot.command(name="oynat", aliases=["çal", "cal", "play", "p"], usage="<şarkı adı ya da YouTube/Spotify linki>")
async def oynat(ctx, *, sorgu):
    if yt_dlp is None:
        raise Uyari("yt-dlp kurulu değil, KURULUM dosyasına bak.")
    if not ctx.author.voice:
        raise Uyari("önce bir ses kanalına gir, duvarlara mı çalacağım?")
    sorgu = sorgu.strip("<> ")
    link = sorgu.startswith(("http://", "https://", "spotify:"))
    spotify = link and "spotify" in sorgu
    if spotify and not re.search(r"track|spotify\.link", sorgu):
        raise Uyari("Spotify'dan tek şarkı linki ver, liste ve albüm açamıyorum.")
    if link and not spotify and "youtu" not in sorgu:
        raise Uyari("sadece YouTube ve Spotify linki kabul ediyorum.")
    async with ctx.typing():
        try:
            if spotify:
                aranan = await spotify_sorgusu(sorgu)
                sonuclar = await youtube_ara(aranan, 1) if aranan else []
            elif link:
                sonuclar = [await link_bilgisi(sorgu)]
            else:
                sonuclar = await youtube_ara(sorgu, 5)
        except Exception as hata:
            print("arama:", hata)
            raise Uyari("YouTube ya da Spotify'dan cevap alamadım, yt-dlp güncel mi bir bak.")
    if not sonuclar:
        raise Uyari("hiçbir şey bulamadım, adını düzgün yaz.")
    if link or len(sonuclar) == 1:
        return await sarki_sirala(ctx.guild, ctx.author, ctx.channel, sonuclar[0])
    await ctx.send(embed=secim_karti(sonuclar), view=SarkiMenusu(ctx.author.id, sonuclar))


@bot.command(name="geç", aliases=["gec", "atla", "skip"])
@muzik_gerek()
async def gec(ctx):
    ses = ctx.guild.voice_client
    if not (ses.is_playing() or ses.is_paused()):
        raise Uyari("geçilecek şarkı yok ki.")
    ses.stop()
    await ctx.send(embed=kart("⏭️ Geçildi", "Sıradakine bakıyorum...", PEMBE))


@bot.command(aliases=["pause"])
@muzik_gerek()
async def duraklat(ctx):
    ses = ctx.guild.voice_client
    if not ses.is_playing():
        raise Uyari("çalan bir şey yok.")
    ses.pause()
    await ctx.send(embed=kart("⏸️ Duraklatıldı", f"Devam etmek için `{P}devam` yaz.", PEMBE))


@bot.command(aliases=["resume"])
@muzik_gerek()
async def devam(ctx):
    ses = ctx.guild.voice_client
    if not ses.is_paused():
        raise Uyari("duraklatılmış bir şey yok.")
    ses.resume()
    await ctx.send(embed=kart("▶️ Devam", "Kaldığımız yerden.", PEMBE))


@bot.command(name="sıra", aliases=["sira", "kuyruk", "queue"])
async def sira(ctx):
    calar = calar_al(ctx.guild.id)
    satirlar = []
    if calar.calan:
        satirlar.append(f"▶️ **{calar.calan['baslik']}** · {calar.calan['isteyen']}")
    satirlar += [f"**{i}.** {s['baslik']} · `{sure_yaz(s['sure'])}` · {s['isteyen']}" for i, s in enumerate(calar.sira, 1)]
    await uzun_gonder(ctx.channel, "📜 Çalma Sırası", satirlar, PEMBE, bos="Sırada hiçbir şey yok, sessizlik hakim.")


@bot.command(name="durdur", aliases=["kapat", "ayrıl", "ayril", "stop", "leave"])
@muzik_gerek()
async def durdur(ctx):
    calar = calar_al(ctx.guild.id)
    calar.sira.clear()
    calar.calan = None
    bekleme_iptal(calar)
    await ctx.guild.voice_client.disconnect()
    await ctx.send(embed=kart("⏹️ Müzik Kapandı", "Ben kaçtım, yine çağırırsın.", GRI))


@bot.listen("on_voice_state_update")
async def sesten_atildi(uye, onceki, sonraki_durum):
    if uye.id == bot.user.id and onceki.channel and not sonraki_durum.channel:
        calar = calar_al(uye.guild.id)
        calar.sira.clear()
        calar.calan = None
        bekleme_iptal(calar)


# ╭━━━━━━━━━━━━━━━━━━━━ ♔ ━━━━━━━━━━━━━━━━━━━━╮
#                YARDIM MENÜSÜ
# ╰━━━━━━━━━━━━━━━━━ Kcalb ━━━━━━━━━━━━━━━━━━╯

BOLUMLER = {
    "basla": ("🚀 Yeni geldim, ne yapacağım?", [
        "Selam! Ben Etkinlik Ekibinin puan botuyum. Olay çok basit:",
        "",
        "Her alt ekipte haftada **80 puan** toplaman lazım. İşini yaparsın, `{p}talep` ile bana yazarsın, "
        "liderin onaylar, puan kesene düşer. İki ekipteysen birinde 80 yapman yeter.",
        "",
        "`{p}kese` nerede olduğunu, `{p}cetvel` hangi işin kaç puan ettiğini gösterir.",
        "",
        "Gerisini merak ediyorsan aşağıdaki menüden seç, ben anlatırım.",
    ]),
    "puan": ("🎒 Puan ve talep", [
        "`{p}kese [@üye]` — Bu hafta hangi ekipte kaç puanın var, barajı geçtin mi, level'ın kaç. Hepsi tek kartta.",
        "`{p}cetvel` — Hangi iş kaç puan, kodu ne. Talep açmadan önce bir göz at.",
        "`{p}talep <kod> <açıklama>` — \"Ben bunu yaptım\" deme yeri. Mesela `{p}talep metin VK reklamını yazdım`. "
        "Görselin varsa aynı mesaja ekle.",
        "`{p}geçmiş [@üye]` — Son 15 puan hareketin. \"Puanım nereye gitti?\" diyorsan buraya bak.",
        "`{p}sıralama [ekip]` — Ekip ekip kim önde, kim yatıyor.",
        "`{p}haftalar [no]` — Geçmiş haftaların sonuçları.",
    ]),
    "gorev": ("📌 Görev, izin, uyarı", [
        "Liderin sana iş verince kartta **Kabul ediyorum** ya da **Almayayım** dersin. "
        "Almamak suç değil, kabul edip yapmamak öyle.",
        "`{p}görevlerim` — Üstünde hâlâ duran işler.",
        "`{p}bitti <no> [not]` — İşi teslim et. Kanıtı mesaja ekleyebilirsin.",
        "`{p}izin <gün> <sebep>` — Birkaç gün yoksan haber ver. Onaylanırsa barajın o kadar düşer.",
        "`{p}ekizin <gün>` — Büyük proje bitirip kazandığın ek izni kullanırsın, onay beklemez.",
        "`{p}izinliler` — Şu an kim tatilde.",
        "`{p}mazeret <sebep>` — Bu hafta yetiştiremiyorsan liderine derdini anlat.",
        "`{p}uyarılar` — Aldığın hatırlatma ve uyarılar. Umarım boştur.",
    ]),
    "etkinlik": ("📅 Etkinlik ve yoklama", [
        "`{p}takvim` — Yaklaşan etkinlikler, ne zaman, kim sunuyor.",
        "`{p}etkinlik ekle <gg.aa> <ss:dd> <ad>` — Takvime etkinlik koyar.",
        "`{p}etkinlik sil <no>` — Yanlış eklediysen siler, dağıttığı puanı da geri alır.",
        "`{p}görevli <no> @yönetici [@yardımcı]` — Kim sunacak, kim yardım edecek. Puanları yoklamada kendisi verir.",
        "`{p}rapor <no> @kişiler | sonuç` — Yoklama. Etiket ya da ID yaz, istediğin kadar. `|` sonrası sonuç notu.",
        "Rapor kanalına `@kişi @kişi etkinliğe katıldı #3` yazman da yeter.",
        "Yoklama kartındaki 📝 düğmesiyle büyük etkinliklerin uzun raporunu yazarsın.",
    ]),
    "level": ("⬆️ Level sistemi", [
        "`{p}level [@üye]` — Level'ın, XP'n ve bir sonrakine ne kaldığı.",
        "`{p}levelsıralama` — En çok kasanlar.",
        "",
        "**XP nasıl gelir?** Aldığın her 1 puan 5 XP. Bir de eğlence komutu kullanınca ara sıra (%10) bonus XP düşer. "
        "Mesaj atmak ya da seste beklemek XP vermez, boşuna spam yapma.",
    ]),
    "eglence": ("🎲 Eğlence", [
        "`{p}öp @kişi` — Anime sahnesiyle öpücük yolla.",
        "`{p}idam @kişi` — Arkadaşını anime usulü idam ettir. Şaka tabii, kimseye bir şey olmuyor.",
        "`{p}yazıtura [yazı|tura]` — Karar veremiyorsan at gitsin. Tahmin yazarsan bildin mi söylerim.",
    ]),
    "lider": ("👑 Liderlere özel", [
        "`{p}görev @kişi <kod> <açıklama>` — Ekibinden birine iş ver.",
        "`{p}talepler` — Onayını bekleyenler.",
        "`{p}destek <ekip> <açıklama>` — Başka ekipten yardım iste, liderine iletirim.",
        "Onay kartındaki **Puanı ayarla** düğmesiyle işin kalitesine göre puanı değiştirirsin.",
        "Onaylanan Tasarım projesinde **Takvime ekle** düğmesi çıkar.",
        "`{p}ekle [ekip] @kişiler <puan> <sebep>` — Elle puan ver. Etiket de ID de olur.",
        "`{p}çıkar [ekip] @kişiler <puan> <sebep>` — Elle puan kırp.",
        "`{p}geri <kayıtNo>` — Yanlış verdiğin kaydı siler, XP'si de gider. Numara `{p}geçmiş` içinde.",
        "`{p}uyarı @kişi <sebep>` — Uyarı ver, kaçıncı olduğunu ben sayarım.",
        "`{p}denetim` — (Denetmen) Kural ihlali, bitmeyen iş, bekleyenler tek ekranda.",
        "`{p}haftabitir` — (Ekip Lideri/Sorumlu) Haftayı kapatır, önce önizleme gösterir.",
        "`{p}uyarısil <no>` — (Ekip Lideri/Sorumlu) Yanlış uyarıyı siler.",
        "`{p}gif` — (Ekip Lideri/Sorumlu) Öp, idam ve level için kendi gif'lerini ekle.",
    ]),
    "muzik": ("🎵 Müzik", [
        "Ses odasına gir, gerisi bende.",
        "",
        "`{p}oynat <şarkı adı ya da link>` — Ad yazarsan 5 seçenek çıkar, menüden seçersin. "
        "YouTube ve Spotify şarkı linkleri doğrudan açılır.",
        "`{p}geç` — Sıradaki şarkıya atlar.",
        "`{p}duraklat` — Ara verir. `{p}devam` kaldığı yerden sürdürür.",
        "`{p}sıra` — Çalan ve bekleyen şarkılar.",
        "`{p}durdur` — Sırayı temizler, odadan çıkar.",
        "",
        "Şarkı bitince 5 dakika beklerim, yeni şarkı gelmezse giderim.",
    ]),
    "kurulum": ("🔧 Kurulum (Sunucuyu Yönet yetkisi)", [
        "`{p}kurulum` — Şu anki ayarlar.",
        "`{p}kurulum üst @Lider @Sorumlu @Denetmen @Yardımcı`",
        "`{p}kurulum ekip reklam @Üye @Lider [@LiderYardımcısı]` — Dört ekip için ayrı ayrı yaz.",
        "`{p}kurulum davet|rapor|onay|log|hatırlatma #kanal`",
        "`{p}levelkurulum` — Level kanalı, duyuru metni, gif ve ödül rolleri.",
    ]),
}


def yardim_karti(anahtar):
    baslik, satirlar = BOLUMLER[anahtar]
    satirlar = [f"𓆰♕𓆪 {s}" if s.startswith("`{p}") else s for s in satirlar]
    return kart(baslik, "\n".join(satirlar).replace("{p}", P), MOR)


class YardimMenu(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)

    @discord.ui.select(placeholder="Neyi merak ediyorsun?",
                       options=[discord.SelectOption(label=b[0], value=k) for k, b in BOLUMLER.items()])
    async def sec(self, interaction, secim):
        await interaction.response.edit_message(embed=yardim_karti(secim.values[0]))


@bot.command(name="yardım", aliases=["yardim", "help", "komutlar"], usage="[bölüm]")
async def yardim(ctx, *, bolum=None):
    if not bolum:
        return await ctx.send(embed=yardim_karti("basla"), view=YardimMenu())
    k = sade(bolum)
    k = {"baslangic": "basla", "gorevler": "gorev", "liderler": "lider"}.get(k, k)
    if k not in BOLUMLER:
        raise Uyari("öyle bir bölüm yok: başla, puan, görev, etkinlik, level, eğlence, müzik, lider, kurulum.")
    await ctx.send(embed=yardim_karti(k))


if __name__ == "__main__":
    token = ayarlar.token_oku()
    if not token:
        raise SystemExit("ayarlar.py içindeki TOKEN satırına tokeni yapıştırmamışsın amına kodumun salağı.")
    bot.run(token)
