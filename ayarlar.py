# ━━━━━━━ Kcalb ━━━━━━━
import os

KLASOR = os.path.dirname(os.path.abspath(__file__))

TOKEN = "MTU4NjI4NzU2Nzg0NDkzNzg1Mg.GysXG0.Ye7JumA8hzpi-Ram7Yp1zQHZiejfwodbo9b9E4"

PREFIX = "m."
BARAJ = 80
LIDERLER_BARAJDAN_MUAF = True
HATIRLATMA_DK = 30
MUZIK_BEKLEME = 300

KABA_MOD = True
KUFUR_MOD = True

EKIPLER = {
    "yonetim": "Etkinlik Yönetim",
    "reklam": "Etkinlik Reklam",
    "tasarim": "Etkinlik Tasarım",
    "sanat": "Etkinlik Sanat",
}

UST_ROLLER = {
    "lider": "Etkinlik Ekibi Lideri",
    "sorumlu": "Sorumlu",
    "denetmen": "Denetmen",
    "yardimci": "Yardımcı",
}

GOREVLER = {
    "yonetim": {
        "takip": ("Katılımcı takibi", 10),
        "yardimcilik": ("Yardımcı yöneticilik", 15),
        "yonetim": ("Etkinlik yönetimi", 30),
        "rapor": ("Ayrıntılı etkinlik raporu", 15),
    },
    "reklam": {
        "hatirlatma": ("Özgün hatırlatma duyurusu", 5),
        "metin": ("Reklam metni hazırlama", 15),
        "gorsel": ("Reklam görseli hazırlama", 20),
        "plan": ("Haftalık reklam planı", 30),
        "isbirligi": ("İş birliği tanıtım çalışması", 40),
    },
    "tasarim": {
        "fikir": ("Etkinlik fikri", 10),
        "kurallifikir": ("Kuralları hazırlanmış etkinlik fikri", 20),
        "tamplan": ("Tam etkinlik planı", 35),
        "buyukproje": ("Büyük etkinlik projesi", 50),
        "seri": ("Kapsamlı etkinlik serisi", 80),
    },
    "sanat": {
        "kucuksanat": ("Küçük sanat çalışması", 10),
        "siir": ("Şiir etkinliği görevi", 20),
        "resim": ("Resim etkinliği görevi", 30),
        "muzik": ("Müzik etkinliği görevi", 30),
        "buyuksanat": ("Büyük sanat etkinliği çalışması", 50),
    },
}

UST_ONAY = {"fikir", "kurallifikir", "tamplan", "buyukproje", "seri", "isbirligi"}
EK_IZIN = {"tamplan": 1, "buyukproje": 2, "buyuksanat": 2, "seri": 3}

PUAN_KATILIM = 5
PUAN_DAVET_SS = 3

UYARI_KADEMELERI = ["Hatırlatma", "Birinci uyarı", "İkinci uyarı", "Üyelik değerlendirmesi"]

XP_CARPAN = 5
EGLENCE_XP = 5
EGLENCE_XP_SANSI = 0.10
EGLENCE_XP_BEKLEME = 60
LEVEL_TABAN = 100
LEVEL_ARTIS = 50
LEVEL_MESAJ = "{uye} level atladı! Artık **{seviye}. level**. Kasmaya devam. 💪"

GIF_KAYNAK = {
    "öp": ["https://nekos.best/api/v2/kiss", "https://api.waifu.pics/sfw/kiss"],
    "idam": ["https://api.waifu.pics/sfw/kill", "https://nekos.best/api/v2/shoot"],
    "level": ["https://nekos.best/api/v2/dance", "https://nekos.best/api/v2/happy"],
}

EK_ADLAR = {
    "katilim": "Etkinliğe katılım",
    "davet_ss": "Davet SS'i",
    "manuel": "Elle işlem",
    "yardimci": "Yardımcı yöneticilik",
    "ceza": "Ceza",
}

LAFLAR = [
    "Hay gerizekalı,",
    "Kodumun salağı,",
    "Ah benim odun kardeşim,",
    "Klavyeye kafayla mı bastın,",
    "Beyin bedava diye hiç kullanmıyorsun herhalde,",
    "Okuma yazman var mı senin,",
    "Yok artık dahi çocuk,",
    "Salak mısın nesin,",
]
KUFURLER = ["Siktir,", "Ya mal,", "Kafanı sikim,"]
KUFUR_SONU = "amk"


def token_oku():
    token = (os.getenv("DISCORD_TOKEN") or TOKEN).strip()
    return "" if token.startswith("TOKENI") else token
