import json, os, random, copy, tempfile
from datetime import datetime
from docx import Document
from PIL import Image
import io

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ConversationHandler, ContextTypes
)
from dotenv import load_dotenv

# ════════════════════════════════════════════════════════════════
#  ENV
# ════════════════════════════════════════════════════════════════
load_dotenv()
TOKEN    = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")
if not TOKEN or not ADMIN_ID:
    print("❌ .env topilmadi yoki TOKEN/ADMIN_ID yo'q!")
    exit(1)
ADMIN_ID = int(ADMIN_ID)

# ════════════════════════════════════════════════════════════════
#  DATABASE
# ════════════════════════════════════════════════════════════════
DB = "database"
os.makedirs(DB, exist_ok=True)

F_USERS  = os.path.join(DB, "users.json")
F_ADMINS = os.path.join(DB, "admins.json")
F_MUROJ  = os.path.join(DB, "murojatlar.json")
F_STAT   = os.path.join(DB, "statistika.json")

FANLAR    = ["ona_tili", "matematika", "tarix"]
FANLAR_UZ = {"ona_tili": "Ona tili", "matematika": "Matematika", "tarix": "Tarix"}
FAN_EMOJI = {"ona_tili": "📖", "matematika": "📐", "tarix": "📜"}

FAN_ID_RANGE = {
    "ona_tili":   (1,    999),
    "tarix":      (1000, 1999),
    "matematika": (2000, 2999),
}

BLOK_MAP = {"OT": "ona_tili", "MT": "matematika", "TX": "tarix"}

for _p in [F_USERS, F_ADMINS, F_MUROJ, F_STAT]:
    if not os.path.exists(_p):
        with open(_p, "w", encoding="utf-8") as fp:
            json.dump([], fp)

for _f in FANLAR:
    _p = os.path.join(DB, f"{_f}.json")
    if not os.path.exists(_p):
        with open(_p, "w", encoding="utf-8") as fp:
            json.dump([], fp)

# ════════════════════════════════════════════════════════════════
#  CONVERSATION STATES
# ════════════════════════════════════════════════════════════════
FISH, YOSH, JOY, TALIM, TEL                          = range(5)
RASM_SAVOL, RASM_RASM, RASM_VARIANTLAR, RASM_TOGRI   = range(10, 14)
EDIT_FISH, EDIT_YOSH, EDIT_JOY, EDIT_TALIM, EDIT_TEL = range(20, 25)
EDIT_Q_TEXT, EDIT_Q_VARS, EDIT_Q_TOGRI               = range(30, 33)

# ════════════════════════════════════════════════════════════════
#  JSON HELPERS
# ════════════════════════════════════════════════════════════════
def jload(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return []
                return json.loads(content)
        except (json.JSONDecodeError, Exception):
            return []
    return []

def jsave(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_q(fan):    return jload(os.path.join(DB, f"{fan}.json"))
def save_q(fan, q): jsave(os.path.join(DB, f"{fan}.json"), q)

def get_next_id(fan):
    start, end = FAN_ID_RANGE[fan]
    existing = {q.get("id") for q in load_q(fan)}
    for i in range(start, end + 1):
        if i not in existing:
            return i
    return None

def is_admin(uid):
    return uid == ADMIN_ID or str(uid) in [str(a.get("user_id")) for a in jload(F_ADMINS)]

# ════════════════════════════════════════════════════════════════
#  DUPLICATE TEKSHIRISH
# ════════════════════════════════════════════════════════════════
def is_duplicate(fan, savol_matni):
    """Bazada bir xil savol matni bor-yo'qligini tekshirish"""
    savol_clean = savol_matni.strip().lower()
    for q in load_q(fan):
        if q.get("savol","").strip().lower() == savol_clean:
            return True, q.get("id")
    return False, None

# ════════════════════════════════════════════════════════════════
#  SHUFFLE
# ════════════════════════════════════════════════════════════════
def shuffle_q(q):
    q = copy.deepcopy(q)
    v = q.get("variantlar", {})
    togri_matn = v.get(q.get("togri"), "")
    matnlar = list(v.values())
    random.shuffle(matnlar)
    yangi, yangi_togri = {}, "A"
    for i, m in enumerate(matnlar):
        k = ["A","B","C","D"][i]
        yangi[k] = m
        if m == togri_matn:
            yangi_togri = k
    q["variantlar"] = yangi
    q["togri"]      = yangi_togri
    return q

# ════════════════════════════════════════════════════════════════
#  STATISTIKA
# ════════════════════════════════════════════════════════════════
def get_stat(uid):
    for s in jload(F_STAT):
        if str(s.get("user_id")) == str(uid):
            return s
    return {"user_id": uid, "jami": 0, "togri": 0, "notogri": 0,
            "fanlar": {f: {"jami": 0, "togri": 0} for f in FANLAR}}

def save_stat(uid, stat):
    stats = jload(F_STAT)
    for i, s in enumerate(stats):
        if str(s.get("user_id")) == str(uid):
            stats[i] = stat; break
    else:
        stats.append(stat)
    jsave(F_STAT, stats)

def update_stat(uid, questions, answers):
    stat = get_stat(uid)
    for i, q in enumerate(questions):
        if i >= len(answers): break
        f = q.get("fan", "")
        if f not in stat["fanlar"]:
            stat["fanlar"][f] = {"jami": 0, "togri": 0}
        stat["jami"] += 1
        stat["fanlar"][f]["jami"] += 1
        if answers[i] == q.get("togri"):
            stat["togri"] += 1
            stat["fanlar"][f]["togri"] += 1
        else:
            stat["notogri"] += 1
    save_stat(uid, stat)

def pct(a, b): return round(a / b * 100, 1) if b else 0

def progress_bar(p, width=8):
    filled = round(p / 100 * width)
    return "▓" * filled + "░" * (width - filled)

# ════════════════════════════════════════════════════════════════
#  WORD FAYL — rasm/formula aniqlash va ajratish
# ════════════════════════════════════════════════════════════════
def para_has_image(para):
    xml = para._element.xml
    return any(tag in xml for tag in ["<pic:pic", "<a:graphicData", "<v:imagedata", "<wp:inline", "<wp:anchor"])

def para_has_formula(para):
    return "<m:oMath" in para._element.xml

def para_is_special(para):
    return para_has_image(para) or para_has_formula(para)

def extract_images_from_para(para, doc):
    """Paragrafdan rasmlarni bytes sifatida ajratib olish"""
    images = []
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            try:
                img_data = rel.target_part.blob
                images.append(img_data)
            except:
                pass
    return images

def extract_images_from_docx(docx_path):
    """Barcha rasmlarni indeks bilan olish"""
    doc = Document(docx_path)
    images = {}
    idx = 0
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            try:
                images[idx] = rel.target_part.blob
                idx += 1
            except:
                pass
    return images

def process_word_file(docx_path, fan):
    """
    Word faylni o'qib, savollarni ikki guruhga ajratadi:
    - ok_list:  {"savol", "variantlar", "togri", "rasm_bytes" (ixtiyoriy)}
    - bad_list: {"bnum", "savol", "sabab"}
    """
    doc       = Document(docx_path)
    ok_list   = []
    bad_list  = []

    # Hujjat ichidagi barcha rasmlarni oldin yig'ib olamiz
    all_images = []
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            try:
                all_images.append(rel.target_part.blob)
            except:
                pass

    full_paragraphs = doc.paragraphs
    full_text_lines = []
    para_flags      = []   # har bir qator uchun (is_special, rasm_bytes_list)

    for para in full_paragraphs:
        text    = para.text.strip()
        special = para_is_special(para)
        # Rasmni aniqlaymiz
        rasm_bytes = None
        if para_has_image(para):
            # Inline rasm uchun blIp rId orqali olish
            xml = para._element.xml
            # rId larni topamiz
            import re
            r_ids = re.findall(r'r:embed="(rId\d+)"', xml)
            for rid in r_ids:
                if rid in doc.part.rels:
                    rel = doc.part.rels[rid]
                    if "image" in rel.reltype:
                        try:
                            rasm_bytes = rel.target_part.blob
                        except:
                            pass
        full_text_lines.append(text)
        para_flags.append((special, rasm_bytes))

    # "#" belgisi bo'yicha savol bloklarini ajratish
    # Savollar "#" bilan boshlanadi
    full_text = "\n".join(full_text_lines)
    blocks = full_text.split("#")

    # Para indeksini topish uchun yordamchi
    # Har bir blok uchun qaysi para da rasm/formula borligini tekshiramiz
    # Soddaroq yondashuv: blokni parse qilib, alohida tekshiramiz

    image_counter = [0]  # global rasm hisoblagichi

    for bnum, block in enumerate(blocks[1:], 1):
        lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
        if not lines:
            continue

        savol = lines[0]
        vars  = {}
        togri = ""
        errors = []
        has_special_content = False
        special_reason = []
        savol_rasm = None

        # Savolda rasm borligini tekshirish (hujjat bo'ylab)
        # Savol matni qaysi paragrafda ekanini topamiz
        for pi, (para_text, (is_sp, r_bytes)) in enumerate(zip(full_text_lines, para_flags)):
            if savol and savol[:20] in para_text:
                if is_sp:
                    has_special_content = True
                    if para_has_image(full_paragraphs[pi]):
                        special_reason.append("rasm/diagram mavjud")
                        if r_bytes:
                            savol_rasm = r_bytes
                    if para_has_formula(full_paragraphs[pi]):
                        special_reason.append("matematik formula mavjud")

        # Variantlarni parse qilish
        for lnum, line in enumerate(lines[1:], 2):
            if line.startswith("+") and len(line) > 2 and line[1] in "ABCD" and line[2] in ") ":
                togri = line[1]
                vars[togri] = line[3:].strip() if line[2] == ")" else line[2:].strip()
            elif len(line) > 1 and line[0] in "ABCD" and line[1] in ") ":
                vars[line[0]] = line[2:].strip()

        # Validatsiya
        if not savol:
            bad_list.append({"bnum": bnum, "savol": "(savol matni yo'q)", "sabab": "savol matni yo'q"})
            continue
        if len(vars) != 4:
            bad_list.append({"bnum": bnum, "savol": savol, "sabab": f"variantlar to'liq emas ({len(vars)}/4)"})
            continue
        if not togri:
            bad_list.append({"bnum": bnum, "savol": savol, "sabab": "to'g'ri javob belgilanmagan (+A/B/C/D)"})
            continue

        # Rasm bor lekin savol to'g'ri — rasmli savol sifatida saqlash
        if has_special_content and savol_rasm:
            ok_list.append({
                "savol":      savol,
                "variantlar": vars,
                "togri":      togri,
                "rasm_bytes": savol_rasm,
            })
        elif has_special_content and not savol_rasm:
            # Rasm ajratib bo'lmadi — muammoli
            bad_list.append({
                "bnum":  bnum,
                "savol": savol,
                "sabab": " | ".join(special_reason) if special_reason else "maxsus element mavjud",
            })
        else:
            ok_list.append({
                "savol":      savol,
                "variantlar": vars,
                "togri":      togri,
                "rasm_bytes": None,
            })

    return ok_list, bad_list

# ════════════════════════════════════════════════════════════════
#  UI HELPERS
# ════════════════════════════════════════════════════════════════
def btn(text, cb): return InlineKeyboardButton(text, callback_data=cb)
def back(cb):      return InlineKeyboardButton("◀️ Orqaga", callback_data=cb)

async def sendmsg(query, text, kb):
    try: await query.message.delete()
    except: pass
    await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))

# ════════════════════════════════════════════════════════════════
#  MAIN MENU
# ════════════════════════════════════════════════════════════════
async def main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q:
        await q.answer()
        msg = q.message
    else:
        msg = update.message

    uid  = update.effective_user.id
    name = update.effective_user.first_name or "Foydalanuvchi"

    if not any(str(u.get("user_id")) == str(uid) for u in jload(F_USERS)):
        await msg.reply_text("⚠️ Iltimos, avval ro'yxatdan o'ting!\n/start bosing")
        return

    kb = []
    if is_admin(uid):
        kb.append([btn("🔐 Admin panel", "admin_panel")])
    kb += [
        [btn("📚 Fanlar bo'yicha test", "user_fanlar"),
         btn("📦 Blokli test",          "user_blok")],
        [btn("👤 Kabinet",              "user_kabinet"),
         btn("📨 Muammo yuborish",      "user_muammo")],
        [btn("🏆 Reyting",              "reytting")],
    ]
    text = (f"👋 Salom, {name}!\n\n"
            f"🎓 DTM Test Tizimi\n"
            f"━━━━━━━━━━━━━━\n"
            f"Bo'limni tanlang:")
    if q:
        await sendmsg(q, text, kb)
    else:
        await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))

# ════════════════════════════════════════════════════════════════
#  RO'YXATDAN O'TISH
# ════════════════════════════════════════════════════════════════
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if any(str(u.get("user_id")) == str(uid) for u in jload(F_USERS)):
        await update.message.reply_text("✅ Siz allaqachon ro'yxatdansiz!")
        await main_menu(update, context)
        return ConversationHandler.END
    await update.message.reply_text(
        "🎓 DTM Test Tizimiga xush kelibsiz!\n\n"
        "📝 Ro'yxatdan o'tish\n"
        "━━━━━━━━━━━━━━\n\n"
        "👤 To'liq ism-sharifingizni (FISH) kiriting:")
    return FISH

async def get_fish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["fish"] = update.message.text
    await update.message.reply_text("🎂 Yoshingizni kiriting:")
    return YOSH

async def get_yosh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["yosh"] = update.message.text
    await update.message.reply_text("📍 Yashash joyingizni kiriting (viloyat/shahar):")
    return JOY

async def get_joy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["joy"] = update.message.text
    kb = [
        [btn("🏫 Maktab",  "reg_maktab")],
        [btn("🏛 Litsey",  "reg_litsey")],
        [btn("🎓 Kollej",  "reg_kollej")],
    ]
    await update.message.reply_text("🎓 Ta'lim muassasangizni tanlang:",
                                     reply_markup=InlineKeyboardMarkup(kb))
    return TALIM

async def get_talim(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    talim_map = {"reg_maktab": "🏫 Maktab", "reg_litsey": "🏛 Litsey", "reg_kollej": "🎓 Kollej"}
    context.user_data["talim"] = talim_map.get(q.data, q.data)
    await q.message.reply_text("📞 Telefon raqamingizni kiriting:\n(+998 XX XXX XX XX):")
    return TEL

async def get_tel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["tel"] = update.message.text
    users = jload(F_USERS)
    users.append({
        "user_id":       update.effective_user.id,
        "username":      update.effective_user.username,
        "fish":          context.user_data["fish"],
        "yosh":          context.user_data["yosh"],
        "joy":           context.user_data["joy"],
        "talim":         context.user_data["talim"],
        "tel":           context.user_data["tel"],
        "registered_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    jsave(F_USERS, users)
    await update.message.reply_text(
        "✅ Ro'yxatdan o'tish muvaffaqiyatli yakunlandi!\n\n"
        "Endi testlarni boshlashingiz mumkin 🚀")
    await main_menu(update, context)
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Bekor qilindi.")
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  KABINET
# ════════════════════════════════════════════════════════════════
async def user_kabinet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid  = update.effective_user.id
    user = next((u for u in jload(F_USERS) if str(u.get("user_id")) == str(uid)), None)
    if not user:
        await q.edit_message_text("❌ Foydalanuvchi topilmadi.")
        return
    stat = get_stat(uid)
    f_   = pct(stat["togri"], stat["jami"])
    pb   = progress_bar(f_)

    lines = [
        "👤 KABINET",
        "━━━━━━━━━━━━━━",
        f"📋 FISH    : {user.get('fish')}",
        f"🎂 Yosh    : {user.get('yosh')}",
        f"📍 Joy     : {user.get('joy')}",
        f"🎓 Ta'lim  : {user.get('talim')}",
        f"📞 Tel     : {user.get('tel')}",
        "",
        "📊 STATISTIKA",
        "━━━━━━━━━━━━━━",
        f"📝 Jami    : {stat['jami']} ta savol",
        f"✅ To'g'ri : {stat['togri']}",
        f"❌ Noto'g'ri: {stat['notogri']}",
        f"📈 {pb} {f_}%",
        "",
        "📚 FANLAR BO'YICHA",
        "━━━━━━━━━━━━━━",
    ]
    for f, fn in FANLAR_UZ.items():
        fd  = stat["fanlar"].get(f, {"jami": 0, "togri": 0})
        ff  = pct(fd["togri"], fd["jami"])
        pb2 = progress_bar(ff, 6)
        lines.append(f"{FAN_EMOJI[f]} {fn}: {fd['togri']}/{fd['jami']} {pb2} {ff}%")

    kb = [
        [btn("✏️ Ma'lumotlarni tahrirlash", "kabinet_edit")],
        [back("back_main")],
    ]
    await sendmsg(q, "\n".join(lines), kb)

async def kabinet_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.message.reply_text("✏️ Tahrirlash\n\nYangi FISH kiriting:")
    return EDIT_FISH

async def edit_fish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["edit_fish"] = update.message.text
    await update.message.reply_text("🎂 Yangi yosh:")
    return EDIT_YOSH

async def edit_yosh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["edit_yosh"] = update.message.text
    await update.message.reply_text("📍 Yangi yashash joy:")
    return EDIT_JOY

async def edit_joy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["edit_joy"] = update.message.text
    kb = [
        [btn("🏫 Maktab", "editu_maktab")],
        [btn("🏛 Litsey",  "editu_litsey")],
        [btn("🎓 Kollej",  "editu_kollej")],
    ]
    await update.message.reply_text("🎓 Ta'lim muassasasi:", reply_markup=InlineKeyboardMarkup(kb))
    return EDIT_TALIM

async def edit_talim(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    talim_map = {"editu_maktab": "🏫 Maktab", "editu_litsey": "🏛 Litsey", "editu_kollej": "🎓 Kollej"}
    context.user_data["edit_talim"] = talim_map.get(q.data, q.data)
    await q.message.reply_text("📞 Yangi telefon:")
    return EDIT_TEL

async def edit_tel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid   = update.effective_user.id
    users = jload(F_USERS)
    for u in users:
        if str(u.get("user_id")) == str(uid):
            u["fish"]  = context.user_data["edit_fish"]
            u["yosh"]  = context.user_data["edit_yosh"]
            u["joy"]   = context.user_data["edit_joy"]
            u["talim"] = context.user_data["edit_talim"]
            u["tel"]   = update.message.text
            break
    jsave(F_USERS, users)
    await update.message.reply_text("✅ Ma'lumotlar yangilandi!")
    await main_menu(update, context)
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  ADMIN PANEL
# ════════════════════════════════════════════════════════════════
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not is_admin(update.effective_user.id):
        await q.edit_message_text("❌ Ruxsat yo'q!")
        return
    # Qisqacha statistika
    users = jload(F_USERS)
    total_q = sum(len(load_q(f)) for f in FANLAR)
    kb = [
        [btn("👥 Adminlar",         "admin_adminlar"),
         btn("➕ Admin qo'shish",   "admin_add_admin")],
        [btn("❌ Admin o'chirish",  "admin_del_admin"),
         btn("📋 Abiturentlar",     "admin_abiturentlar")],
        [btn("📊 Statistika",       "admin_statistika"),
         btn("📨 Murojatlar",       "admin_murojatlar")],
        [btn("📚 Fanlar va savollar","admin_fanlar")],
        [btn("🏆 Reyting",           "reytting")],
        [back("back_main")],
    ]
    text = (f"🔐 ADMIN PANEL\n"
            f"━━━━━━━━━━━━━━\n"
            f"👥 Foydalanuvchilar: {len(users)}\n"
            f"📝 Jami savollar   : {total_q}\n"
            f"━━━━━━━━━━━━━━\n"
            f"Bo'limni tanlang:")
    await sendmsg(q, text, kb)

async def admin_statistika(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    users = jload(F_USERS)
    stats = jload(F_STAT)
    j_s   = sum(s.get("jami",  0) for s in stats)
    j_t   = sum(s.get("togri", 0) for s in stats)
    f_    = pct(j_t, j_s)
    pb    = progress_bar(f_)

    lines = [
        "📊 UMUMIY STATISTIKA",
        "━━━━━━━━━━━━━━",
        f"👥 Jami foydalanuvchilar  : {len(users)}",
        f"✅ Faol foydalanuvchilar  : {len([s for s in stats if s.get('jami',0)>0])}",
        f"📝 Jami ishlangan savollar: {j_s}",
        f"✅ To'g'ri javoblar       : {j_t}",
        f"📈 {pb} {f_}%",
        "",
        "📚 FANLAR BO'YICHA",
        "━━━━━━━━━━━━━━",
    ]
    for f, fn in FANLAR_UZ.items():
        t   = sum(s.get("fanlar",{}).get(f,{}).get("togri",0) for s in stats)
        j   = sum(s.get("fanlar",{}).get(f,{}).get("jami", 0) for s in stats)
        ff  = pct(t, j)
        pb2 = progress_bar(ff, 6)
        cnt = len(load_q(f))
        lines.append(f"{FAN_EMOJI[f]} {fn}: {t}/{j} {pb2} {ff}%  (Bazada: {cnt} savol)")
    await sendmsg(q, "\n".join(lines), [[back("admin_panel")]])

async def admin_adminlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    admins = jload(F_ADMINS)
    if admins:
        text = "👥 ADMINLAR RO'YXATI\n━━━━━━━━━━━━━━\n\n"
        text += "\n".join(f"  👤 {a.get('nicename','?')}  (ID: {a.get('user_id')})" for a in admins)
    else:
        text = "👥 Adminlar ro'yxati bo'sh."
    await sendmsg(q, text, [[back("admin_panel")]])

async def admin_add_admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.message.reply_text("➕ Yangi adminning Telegram ID sini kiriting:")
    return "ADD_ADMIN"

async def admin_add_admin_get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        context.user_data["new_admin_id"] = int(update.message.text)
        await update.message.reply_text("👤 Admin uchun ism kiriting:")
        return "ADD_ADMIN_NAME"
    except:
        await update.message.reply_text("❌ Noto'g'ri ID! Qaytadan:")
        return "ADD_ADMIN"

async def admin_add_admin_get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid    = context.user_data["new_admin_id"]
    admins = jload(F_ADMINS)
    admins.append({"user_id": uid, "nicename": update.message.text})
    jsave(F_ADMINS, admins)
    await update.message.reply_text(f"✅ Admin qo'shildi!\n👤 {update.message.text} (ID: {uid})")
    return ConversationHandler.END

async def admin_del_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q      = update.callback_query
    await q.answer()
    admins = jload(F_ADMINS)
    if not admins:
        await q.edit_message_text("❌ Admin yo'q.")
        return
    kb = [[btn(f"🗑 {a.get('nicename')} (ID:{a.get('user_id')})",
               f"del_admin_{a.get('user_id')}")]  for a in admins]
    kb.append([back("admin_panel")])
    await sendmsg(q, "❌ O'chirish uchun adminni tanlang:", kb)

async def admin_del_admin_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query
    await q.answer()
    uid = int(q.data.split("_")[2])
    admins = [a for a in jload(F_ADMINS) if a.get("user_id") != uid]
    jsave(F_ADMINS, admins)
    await q.edit_message_text(f"✅ Admin o'chirildi (ID: {uid})")
    await admin_panel(update, context)

async def admin_abiturentlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    users = jload(F_USERS)
    if not users:
        await sendmsg(q, "📋 Abiturentlar yo'q.", [[back("admin_panel")]])
        return
    # Sahifalash
    context.user_data["abit_index"] = 0
    context.user_data["abit_list"]  = users
    await show_abit(q, context, 0)

async def show_abit(query, context, index):
    users = context.user_data["abit_list"]
    PAGE  = 5
    start = index * PAGE
    end   = min(start + PAGE, len(users))
    total_pages = (len(users) - 1) // PAGE + 1

    lines = [
        f"📋 ABITURENTLAR  ({index+1}/{total_pages} sahifa)",
        "━━━━━━━━━━━━━━",
    ]
    for u in users[start:end]:
        stat = get_stat(u.get("user_id"))
        f_   = pct(stat["togri"], stat["jami"])
        lines += [
            f"👤 {u.get('fish')}",
            f"   ID: {u.get('user_id')} | 📞 {u.get('tel')}",
            f"   📍 {u.get('joy')} | {u.get('talim')}",
            f"   📊 {stat['togri']}/{stat['jami']} ({f_}%)",
            "",
        ]
    nav = []
    if index > 0:
        nav.append(btn("⬅️ Oldingi", f"abit_prev_{index}"))
    if end < len(users):
        nav.append(btn("Keyingi ➡️", f"abit_next_{index}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([back("admin_panel")])
    try: await query.message.delete()
    except: pass
    await query.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["abit_index"] = index

async def abit_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = int(q.data.split("_")[2]) + 1
    await show_abit(q, context, idx)

async def abit_prev(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = max(0, int(q.data.split("_")[2]) - 1)
    await show_abit(q, context, idx)

async def admin_murojatlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    muroj = jload(F_MUROJ)
    if not muroj:
        await sendmsg(q, "📨 Murojatlar yo'q.", [[back("admin_panel")]])
        return
    context.user_data["muroj_index"] = 0
    context.user_data["muroj_list"]  = muroj
    await show_muroj(q, context, 0)

async def show_muroj(query, context, index):
    muroj = context.user_data["muroj_list"]
    PAGE  = 3
    start = index * PAGE
    end   = min(start + PAGE, len(muroj))
    total_pages = (len(muroj) - 1) // PAGE + 1

    lines = [f"📨 MUROJATLAR  ({index+1}/{total_pages} sahifa)", "━━━━━━━━━━━━━━"]
    for m in muroj[start:end]:
        lines += [f"👤 ID: {m.get('user_id')}", f"   {m.get('matn','')[:150]}", f"   📅 {m.get('vaqt')}", ""]
    nav = []
    if index > 0:        nav.append(btn("⬅️ Oldingi", f"muroj_prev_{index}"))
    if end < len(muroj): nav.append(btn("Keyingi ➡️", f"muroj_next_{index}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([back("admin_panel")])
    try: await query.message.delete()
    except: pass
    await query.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["muroj_index"] = index

async def muroj_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = int(q.data.split("_")[2]) + 1
    await show_muroj(q, context, idx)

async def muroj_prev(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = max(0, int(q.data.split("_")[2]) - 1)
    await show_muroj(q, context, idx)

# ════════════════════════════════════════════════════════════════
#  ADMIN — FANLAR
# ════════════════════════════════════════════════════════════════
async def admin_fanlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [
        [btn(f"{FAN_EMOJI['ona_tili']} Ona tili   ({len(load_q('ona_tili'))} savol)",   "admin_fan_ona_tili")],
        [btn(f"{FAN_EMOJI['matematika']} Matematika ({len(load_q('matematika'))} savol)", "admin_fan_matematika")],
        [btn(f"{FAN_EMOJI['tarix']} Tarix      ({len(load_q('tarix'))} savol)",      "admin_fan_tarix")],
        [back("admin_panel")],
    ]
    await sendmsg(q, "📚 FAN TANLANG:", kb)

async def admin_fan_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query
    await q.answer()
    fan = q.data.replace("admin_fan_", "")
    context.user_data["current_fan"] = fan
    cnt   = len(load_q(fan))
    start, end = FAN_ID_RANGE[fan]
    kb = [
        [btn("👁 Ko'rish",            f"fan_view_{fan}"),
         btn("✏️ Tahrirlash",         f"fan_edit_{fan}")],
        [btn("📄 Word fayl qo'shish", f"fan_add_word_{fan}")],
        [btn("🖼 Rasmli savol qo'shish", f"fan_add_photo_{fan}")],
        [btn("🗑 Savol o'chirish",    f"fan_del_{fan}")],
        [back("admin_fanlar")],
    ]
    text = (f"{FAN_EMOJI[fan]} {FANLAR_UZ[fan].upper()}\n"
            f"━━━━━━━━━━━━━━\n"
            f"📝 Jami savollar: {cnt}\n"
            f"🔢 ID oraliq: {start}–{end}\n"
            f"━━━━━━━━━━━━━━\n"
            f"Bo'limni tanlang:")
    await sendmsg(q, text, kb)

# ════════════════════════════════════════════════════════════════
#  SAVOLNI KO'RISH (sahifalash, oldingi/keyingi)
# ════════════════════════════════════════════════════════════════
async def fan_view_questions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query
    await q.answer()
    fan = q.data.replace("fan_view_", "")
    qs  = load_q(fan)
    if not qs:
        await q.edit_message_text(f"❌ {FANLAR_UZ[fan]} fanida savol yo'q.")
        return
    context.user_data.update(view_fan=fan, view_index=0, view_questions=qs)
    await show_admin_q(q, context, 0)

async def show_admin_q(query, context, index):
    qs  = context.user_data["view_questions"]
    fan = context.user_data["view_fan"]
    if index >= len(qs):
        index = len(qs) - 1
    q   = qs[index]
    v   = q.get("variantlar", {})

    lines = [
        f"{FAN_EMOJI[fan]} Savol {index+1}/{len(qs)}  (ID: {q.get('id')})",
        "━━━━━━━━━━━━━━",
        "",
        str(q.get("savol", "")),
        "",
        "━━━━━━━━━━━━━━",
    ]
    for k in ["A","B","C","D"]:
        if k in v:
            mark = "✅" if k == q.get("togri") else "  "
            lines.append(f"{mark} {k}) {v[k]}")

    nav = []
    if index > 0:
        nav.append(btn("⬅️ Oldingi", f"view_prev_{fan}"))
    if index + 1 < len(qs):
        nav.append(btn("Keyingi ➡️", f"view_next_{fan}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([back(f"admin_fan_{fan}")])

    try: await query.message.delete()
    except: pass

    rasm_id  = q.get("rasm")
    b64_data = q.get("rasm_bytes_b64")
    caption  = "\n".join(lines)[:1024]
    sent_rasm = False
    if rasm_id:
        try:
            await query.message.reply_photo(photo=rasm_id, caption=caption, reply_markup=InlineKeyboardMarkup(kb))
            sent_rasm = True
        except: pass
    if not sent_rasm and b64_data:
        try:
            import io as _io, base64 as _b64
            img_buf = _io.BytesIO(_b64.b64decode(b64_data))
            img_buf.name = "image.png"
            await query.message.reply_photo(photo=img_buf, caption=caption, reply_markup=InlineKeyboardMarkup(kb))
            sent_rasm = True
        except: pass
    if not sent_rasm:
        await query.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["view_index"] = index

async def view_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await show_admin_q(q, context, context.user_data.get("view_index", 0) + 1)

async def view_prev(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await show_admin_q(q, context, max(0, context.user_data.get("view_index", 0) - 1))

# ════════════════════════════════════════════════════════════════
#  WORD FAYL QO'SHISH
# ════════════════════════════════════════════════════════════════
async def fan_add_word(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query; await q.answer()
    fan = q.data.replace("fan_add_word_", "")
    context.user_data["add_fan"] = fan
    await q.message.reply_text(
        f"📄 {FANLAR_UZ[fan]} faniga Word fayl (.docx) yuboring.\n\n"
        "FORMAT:\n"
        "#Savol matni\n"
        "A) variant\n"
        "B) variant\n"
        "C) variant\n"
        "+D) to'g'ri variant\n\n"
        "(+ belgisi to'g'ri javob oldiga qo'yiladi)\n\n"
        "Rasmli savollar ham avtomatik aniqlanadi va saqlanadi.")
    return "WAIT_FILE"

async def process_word_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fan = context.user_data.get("add_fan")
    if not fan:
        await update.message.reply_text("❌ Xatolik. Qaytadan urining.")
        return ConversationHandler.END

    await update.message.reply_text("⏳ Fayl tahlil qilinmoqda...")

    file_path = f"temp_{update.effective_user.id}.docx"
    try:
        tg_file = await update.message.document.get_file()
        await tg_file.download_to_drive(file_path)
    except Exception as e:
        await update.message.reply_text(f"❌ Fayl yuklab bo'lmadi: {e}")
        return ConversationHandler.END

    try:
        ok_list, bad_list = process_word_file(file_path, fan)
    except Exception as e:
        await update.message.reply_text(f"❌ Fayl o'qishda xatolik: {e}")
        if os.path.exists(file_path): os.remove(file_path)
        return ConversationHandler.END

    if os.path.exists(file_path): os.remove(file_path)

    # Yaxshi savollarni saqlash
    questions = load_q(fan)
    saved = 0
    dup_count = 0
    for item in ok_list:
        new_id = get_next_id(fan)
        if new_id is None:
            await update.message.reply_text(f"⚠️ {FANLAR_UZ[fan]} ID limiti tugadi!")
            break
        q_obj = {
            "id":         new_id,
            "savol":      item["savol"],
            "variantlar": item["variantlar"],
            "togri":      item["togri"],
        }
        # Rasm bytes → Telegram'ga yuborib file_id olamiz va saqlaymiz
        if item.get("rasm_bytes"):
            try:
                import io as _io
                img_buf = _io.BytesIO(item["rasm_bytes"])
                img_buf.name = "image.png"
                sent_photo = await update.message.reply_photo(
                    photo=img_buf,
                    caption=f"Savol ID: {new_id} rasmi (bazaga saqlandi)")
                q_obj["rasm"] = sent_photo.photo[-1].file_id
            except Exception:
                pass  # rasm yuborib bolmasa rasmsiz saqlaymiz
        # Takrorlanishni tekshirish
        dup, dup_id = is_duplicate(fan, item["savol"])
        if dup:
            dup_count += 1
            continue
        questions.append(q_obj)
        save_q(fan, questions)
        saved += 1

    # Natija xabar
    msg = f"✅ {saved} ta yangi savol saqlandi!\n{FAN_EMOJI[fan]} {FANLAR_UZ[fan]}\n"
    if dup_count:
        msg += f"⚠️ {dup_count} ta savol o'tkazib yuborildi (bazada allaqachon bor)\n"
    if bad_list:
        msg += f"\n⚠️ {len(bad_list)} ta muammoli savol topildi."
        await update.message.reply_text(msg)
        # Muammoli savollarni sahifalab ko'rsatish
        context.user_data["bad_list"]   = bad_list
        context.user_data["bad_index"]  = 0
        context.user_data["bad_fan"]    = fan
        await show_bad_questions(update.message, context, 0)
    else:
        kb = [
            [InlineKeyboardButton(f"📋 {FANLAR_UZ[fan]} savollarini ko'rish", callback_data=f"fan_view_{fan}")],
            [InlineKeyboardButton("📚 Fanlar", callback_data="admin_fanlar"),
             InlineKeyboardButton("🏠 Bosh menyu", callback_data="back_main")],
        ]
        await update.message.reply_text(
            msg + "\n\nBarcha savollar muvaffaqiyatli saqlandi! 🎉",
            reply_markup=InlineKeyboardMarkup(kb))

    return ConversationHandler.END

async def show_bad_questions(message, context, index):
    bad_list = context.user_data["bad_list"]
    fan      = context.user_data.get("bad_fan", "")
    total    = len(bad_list)
    if index >= total: index = total - 1

    item = bad_list[index]
    lines = [
        f"⚠️ MUAMMOLI SAVOLLAR  ({index+1}/{total})",
        "━━━━━━━━━━━━━━",
        f"📌 Fayl ichidagi {item['bnum']}-savol:",
        "",
        str(item["savol"]),
        "",
        f"🔴 Sabab: {item['sabab']}",
        "━━━━━━━━━━━━━━",
        "Bu savol bazaga saqlanmadi.",
        "Rasmli savol bo'lsa — qo'lda qo'shishingiz mumkin.",
    ]
    nav = []
    if index > 0:
        nav.append(btn("⬅️ Oldingi", f"bad_prev_{index}"))
    if index + 1 < total:
        nav.append(btn("Keyingi ➡️", f"bad_next_{index}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([btn(f"🖼 Rasmli qo'shish — {FANLAR_UZ.get(fan,'')}", f"fan_add_photo_{fan}")])
    kb.append([btn("✅ Tushunarli, yopish", f"admin_fan_{fan}")])

    await message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["bad_index"] = index

async def bad_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = int(q.data.split("_")[2]) + 1
    bad_list = context.user_data.get("bad_list", [])
    idx = min(idx, len(bad_list) - 1)
    item = bad_list[idx]
    fan  = context.user_data.get("bad_fan", "")
    total = len(bad_list)
    lines = [
        f"⚠️ MUAMMOLI SAVOLLAR  ({idx+1}/{total})",
        "━━━━━━━━━━━━━━",
        f"📌 Fayl ichidagi {item['bnum']}-savol:",
        "",
        str(item["savol"]),
        "",
        f"🔴 Sabab: {item['sabab']}",
        "━━━━━━━━━━━━━━",
        "Bu savol bazaga saqlanmadi.",
    ]
    nav = []
    if idx > 0:
        nav.append(btn("⬅️ Oldingi", f"bad_prev_{idx}"))
    if idx + 1 < total:
        nav.append(btn("Keyingi ➡️", f"bad_next_{idx}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([btn(f"🖼 Rasmli qo'shish", f"fan_add_photo_{fan}")])
    kb.append([btn("✅ Yopish", f"admin_fan_{fan}")])
    try: await q.message.delete()
    except: pass
    await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["bad_index"] = idx

async def bad_prev(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = max(0, int(q.data.split("_")[2]) - 1)
    bad_list = context.user_data.get("bad_list", [])
    item  = bad_list[idx]
    fan   = context.user_data.get("bad_fan", "")
    total = len(bad_list)
    lines = [
        f"⚠️ MUAMMOLI SAVOLLAR  ({idx+1}/{total})",
        "━━━━━━━━━━━━━━",
        f"📌 Fayl ichidagi {item['bnum']}-savol:",
        "",
        str(item["savol"]),
        "",
        f"🔴 Sabab: {item['sabab']}",
        "━━━━━━━━━━━━━━",
        "Bu savol bazaga saqlanmadi.",
    ]
    nav = []
    if idx > 0:
        nav.append(btn("⬅️ Oldingi", f"bad_prev_{idx}"))
    if idx + 1 < total:
        nav.append(btn("Keyingi ➡️", f"bad_next_{idx}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([btn(f"🖼 Rasmli qo'shish", f"fan_add_photo_{fan}")])
    kb.append([btn("✅ Yopish", f"admin_fan_{fan}")])
    try: await q.message.delete()
    except: pass
    await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["bad_index"] = idx

# ════════════════════════════════════════════════════════════════
#  RASMLI SAVOL QO'SHISH
# ════════════════════════════════════════════════════════════════
async def fan_add_photo_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query; await q.answer()
    fan = q.data.replace("fan_add_photo_", "")
    context.user_data["photo_fan"] = fan
    await q.message.reply_text(
        f"🖼 Rasmli savol qo'shish — {FANLAR_UZ[fan]}\n\n"
        "1-qadam: Savol matnini yozing:\n"
        "(Rasm asosiy bo'lsa: 'Rasmga qarang' deb yozing)")
    return RASM_SAVOL

async def get_photo_savol(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["photo_savol"] = update.message.text
    await update.message.reply_text(
        "2-qadam: Rasm yuboring:\n(Rasm yo'q bo'lsa 'yoq' deb yozing)")
    return RASM_RASM

async def get_photo_rasm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.photo:
        context.user_data["photo_rasm"] = update.message.photo[-1].file_id
    elif update.message.text and update.message.text.lower() in ["yoq","yo'q"]:
        context.user_data["photo_rasm"] = None
    else:
        await update.message.reply_text("❌ Rasm yuboring yoki 'yoq' deb yozing.")
        return RASM_RASM
    await update.message.reply_text(
        "3-qadam: Variantlarni yozing:\n\n"
        "A) variant\nB) variant\nC) variant\nD) variant")
    return RASM_VARIANTLAR

async def get_photo_variantlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    vars, errors = {}, []
    for i, line in enumerate(update.message.text.strip().split("\n"), 1):
        line = line.strip()
        if len(line) > 1 and line[0] in "ABCD" and line[1] in ") ":
            vars[line[0]] = line[2:].strip()
        elif line:
            errors.append(f"  {i}-qator: '{line[:25]}' — noto'g'ri format")
    if errors or len(vars) != 4:
        msg = ""
        if errors: msg += "❌ Xatolar:\n" + "\n".join(errors) + "\n\n"
        if len(vars) != 4: msg += f"⚠️ {len(vars)}/4 variant. Qaytadan yozing:"
        await update.message.reply_text(msg)
        return RASM_VARIANTLAR
    context.user_data["photo_variantlar"] = vars
    await update.message.reply_text("4-qadam: To'g'ri javobni kiriting (A, B, C yoki D):")
    return RASM_TOGRI

async def get_photo_togri(update: Update, context: ContextTypes.DEFAULT_TYPE):
    togri = update.message.text.strip().upper()
    if togri not in ["A","B","C","D"]:
        await update.message.reply_text("❌ Faqat A, B, C yoki D:")
        return RASM_TOGRI
    fan   = context.user_data["photo_fan"]
    q_id  = get_next_id(fan)
    if q_id is None:
        await update.message.reply_text(f"❌ {FANLAR_UZ[fan]} ID limiti tugagan!")
        return ConversationHandler.END
    q_obj = {
        "id": q_id,
        "savol": context.user_data["photo_savol"],
        "variantlar": context.user_data["photo_variantlar"],
        "togri": togri,
    }
    if context.user_data.get("photo_rasm"):
        q_obj["rasm"] = context.user_data["photo_rasm"]
    qs = load_q(fan)
    # Takrorlanishni tekshirish
    dup, dup_id = is_duplicate(fan, q_obj["savol"])
    if dup:
        kb_dup = [
            [InlineKeyboardButton(f"📋 Ko'rish (ID: {dup_id})", callback_data=f"fan_view_{fan}")],
            [InlineKeyboardButton("📚 Fanlar", callback_data="admin_fanlar"),
             InlineKeyboardButton("🏠 Bosh menyu", callback_data="back_main")],
        ]
        await update.message.reply_text(
            f"⚠️ Bu savol bazada allaqachon mavjud!\nID: {dup_id}",
            reply_markup=InlineKeyboardMarkup(kb_dup))
        return ConversationHandler.END
    qs.append(q_obj)
    save_q(fan, qs)
    kb = [
        [InlineKeyboardButton(f"📋 {FANLAR_UZ[fan]} savollarini ko'rish", callback_data=f"fan_view_{fan}")],
        [InlineKeyboardButton("🖼 Yana savol qo'shish", callback_data=f"fan_add_photo_{fan}")],
        [InlineKeyboardButton("📚 Fanlar", callback_data="admin_fanlar"),
         InlineKeyboardButton("🏠 Bosh menyu", callback_data="back_main")],
    ]
    await update.message.reply_text(
        f"✅ Savol qo'shildi!\n"
        f"{FAN_EMOJI[fan]} {FANLAR_UZ[fan]}\n"
        f"🔢 ID: {q_id}",
        reply_markup=InlineKeyboardMarkup(kb))
    for k in ["photo_fan","photo_savol","photo_rasm","photo_variantlar"]:
        context.user_data.pop(k, None)
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  SAVOL TAHRIRLASH
# ════════════════════════════════════════════════════════════════
async def fan_edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query; await q.answer()
    fan = q.data.replace("fan_edit_", "")
    qs  = load_q(fan)
    if not qs:
        await q.edit_message_text(f"❌ {FANLAR_UZ[fan]} fanida savol yo'q.")
        return
    context.user_data["edit_fan"] = fan
    lines = [f"✏️ {FANLAR_UZ[fan]} — TAHRIRLASH", "━━━━━━━━━━━━━━",
             "Tahrirlash uchun savol ID sini kiriting:", ""]
    for item in qs[:30]:
        lines.append(f"🔢 ID {item.get('id'):>5} | {str(item.get('savol',''))[:50]}")
    if len(qs) > 30:
        lines.append(f"  ...va yana {len(qs)-30} ta savol")
    try: await q.message.delete()
    except: pass
    await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup([]))
    return "WAIT_EDIT_ID"

async def edit_get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fan = context.user_data.get("edit_fan")
    try:
        q_id = int(update.message.text)
        q    = next((x for x in load_q(fan) if x.get("id") == q_id), None)
        if not q:
            await update.message.reply_text(f"❌ ID {q_id} topilmadi. Qaytadan:")
            return "WAIT_EDIT_ID"
        context.user_data["editing_id"] = q_id
        v = q.get("variantlar", {})
        lines = [
            f"✏️ Savol ID: {q_id}", "━━━━━━━━━━━━━━",
            str(q.get("savol","")), "",
            f"A) {v.get('A','')}", f"B) {v.get('B','')}", f"C) {v.get('C','')}", f"D) {v.get('D','')}",
            "", f"✅ To'g'ri: {q.get('togri')}", "━━━━━━━━━━━━━━",
            "Yangi savol matnini yozing:",
        ]
        kb_cancel = [[InlineKeyboardButton("❌ Bekor qilish", callback_data=f"admin_fan_{fan}")]]
        await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_cancel))
        return EDIT_Q_TEXT
    except:
        await update.message.reply_text("❌ Noto'g'ri ID! Qaytadan:")
        return "WAIT_EDIT_ID"

async def edit_q_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_q_text"] = update.message.text
    fan = context.user_data.get("edit_fan","")
    kb_cancel = [[InlineKeyboardButton("❌ Bekor qilish", callback_data=f"admin_fan_{fan}")]]
    await update.message.reply_text(
        "Yangi variantlarni yozing:\n\nA) variant\nB) variant\nC) variant\nD) variant",
        reply_markup=InlineKeyboardMarkup(kb_cancel))
    return EDIT_Q_VARS

async def edit_q_vars(update: Update, context: ContextTypes.DEFAULT_TYPE):
    vars, errors = {}, []
    for i, line in enumerate(update.message.text.strip().split("\n"), 1):
        line = line.strip()
        if len(line) > 1 and line[0] in "ABCD" and line[1] in ") ":
            vars[line[0]] = line[2:].strip()
        elif line:
            errors.append(f"  {i}-qator: '{line[:25]}' noto'g'ri")
    if errors or len(vars) != 4:
        msg = ""
        if errors: msg += "❌ Xatolar:\n" + "\n".join(errors) + "\n\n"
        if len(vars) != 4: msg += f"⚠️ {len(vars)}/4 variant. Qaytadan:"
        await update.message.reply_text(msg)
        return EDIT_Q_VARS
    context.user_data["new_q_vars"] = vars
    fan = context.user_data.get("edit_fan","")
    kb_cancel = [[InlineKeyboardButton("❌ Bekor qilish", callback_data=f"admin_fan_{fan}")]]
    await update.message.reply_text(
        "To'g'ri javobni kiriting (A, B, C yoki D):",
        reply_markup=InlineKeyboardMarkup(kb_cancel))
    return EDIT_Q_TOGRI

async def edit_q_togri(update: Update, context: ContextTypes.DEFAULT_TYPE):
    togri = update.message.text.strip().upper()
    if togri not in ["A","B","C","D"]:
        await update.message.reply_text("❌ Faqat A, B, C yoki D:")
        return EDIT_Q_TOGRI
    fan  = context.user_data["edit_fan"]
    q_id = context.user_data["editing_id"]
    qs   = load_q(fan)
    for q in qs:
        if q.get("id") == q_id:
            q["savol"]      = context.user_data["new_q_text"]
            q["variantlar"] = context.user_data["new_q_vars"]
            q["togri"]      = togri
            break
    save_q(fan, qs)
    kb = [
        [InlineKeyboardButton(f"📋 {FANLAR_UZ[fan]} savollarini ko'rish", callback_data=f"fan_view_{fan}")],
        [InlineKeyboardButton("📚 Fanlar", callback_data="admin_fanlar"),
         InlineKeyboardButton("🏠 Bosh menyu", callback_data="back_main")],
    ]
    await update.message.reply_text(
        f"✅ Savol ID {q_id} tahrirlandi!",
        reply_markup=InlineKeyboardMarkup(kb))
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  SAVOL O'CHIRISH
# ════════════════════════════════════════════════════════════════
async def fan_del_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query; await q.answer()
    fan = q.data.replace("fan_del_", "")
    qs  = load_q(fan)
    if not qs:
        await q.edit_message_text(f"❌ {FANLAR_UZ[fan]} fanida savol yo'q.")
        return
    context.user_data["del_fan"] = fan
    lines = [f"🗑 {FANLAR_UZ[fan]} — O'CHIRISH", "━━━━━━━━━━━━━━",
             "O'chirmoqchi bo'lgan savol ID sini kiriting:", ""]
    for item in qs[:30]:
        lines.append(f"🔢 ID {item.get('id'):>5} | {str(item.get('savol',''))[:50]}")
    if len(qs) > 30:
        lines.append(f"  ...va yana {len(qs)-30} ta savol")
    try: await q.message.delete()
    except: pass
    await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup([]))
    return "WAIT_DEL_ID"

async def del_by_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fan = context.user_data.get("del_fan")
    try:
        q_id  = int(update.message.text)
        qs    = load_q(fan)
        new_q = [q for q in qs if q.get("id") != q_id]
        if len(new_q) == len(qs):
            fan2 = context.user_data.get("del_fan","")
            kb2 = [[InlineKeyboardButton("◀️ Orqaga", callback_data=f"admin_fan_{fan2}")]]
            await update.message.reply_text(f"❌ ID {q_id} topilmadi.", reply_markup=InlineKeyboardMarkup(kb2))
        else:
            save_q(fan, new_q)
            kb = [
                [InlineKeyboardButton(f"📋 {FANLAR_UZ[fan]} savollarini ko'rish", callback_data=f"fan_view_{fan}")],
                [InlineKeyboardButton("📚 Fanlar", callback_data="admin_fanlar"),
                 InlineKeyboardButton("🏠 Bosh menyu", callback_data="back_main")],
            ]
            await update.message.reply_text(
                f"✅ Savol ID {q_id} o'chirildi!",
                reply_markup=InlineKeyboardMarkup(kb))
    except:
        fan3 = context.user_data.get("del_fan","")
        kb3 = [[InlineKeyboardButton("◀️ Orqaga", callback_data=f"admin_fan_{fan3}")]]
        await update.message.reply_text("❌ Noto'g'ri ID!", reply_markup=InlineKeyboardMarkup(kb3))
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  USER — FAN TEST
# ════════════════════════════════════════════════════════════════
async def user_fanlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    kb = [
        [btn(f"{FAN_EMOJI['ona_tili']} Ona tili",   "user_test_ona_tili")],
        [btn(f"{FAN_EMOJI['matematika']} Matematika","user_test_matematika")],
        [btn(f"{FAN_EMOJI['tarix']} Tarix",          "user_test_tarix")],
        [back("back_main")],
    ]
    await sendmsg(q, "📚 FAN TANLANG:\n━━━━━━━━━━━━━━", kb)

async def user_start_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query; await q.answer()
    fan = q.data.replace("user_test_", "")
    qs  = load_q(fan)
    if len(qs) < 10:
        await sendmsg(q,
            f"❌ {FANLAR_UZ[fan]} fanida yetarli savol yo'q.\n(Kamida 10 ta kerak, hozir {len(qs)} ta)",
            [[back("user_fanlar")]])
        return
    selected = [shuffle_q(item) for item in random.sample(qs, 10)]
    for item in selected: item["fan"] = fan
    context.user_data.update(
        test_questions=selected, test_index=0, test_answers=[],
        test_type="fan", test_fan=fan)
    await send_test_q(update, context)

# ════════════════════════════════════════════════════════════════
#  USER — BLOKLI TEST
# ════════════════════════════════════════════════════════════════
async def user_blok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    kb = [
        [btn(f"{FAN_EMOJI['ona_tili']} Ona tili  +  {FAN_EMOJI['matematika']} Matematika",
             "blok_OT_MT")],
        [btn(f"{FAN_EMOJI['ona_tili']} Ona tili  +  {FAN_EMOJI['tarix']} Tarix",
             "blok_OT_TX")],
        [btn(f"{FAN_EMOJI['matematika']} Matematika  +  {FAN_EMOJI['tarix']} Tarix",
             "blok_MT_TX")],
        [btn(f"📦 Barcha 3 fan (30 savol)",
             "blok_OT_MT_TX")],
        [back("back_main")],
    ]
    await sendmsg(q,
        "📦 BLOKLI TEST\n━━━━━━━━━━━━━━\n"
        "Fan kombinatsiyasini tanlang:\n(Har bir fandan 10 ta savol)", kb)

async def user_blok_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q      = update.callback_query; await q.answer()
    kodlar = q.data.replace("blok_", "").split("_")
    fanlar = [BLOK_MAP[k] for k in kodlar if k in BLOK_MAP]

    blok_q, missing = [], []
    for fan in fanlar:
        qs = load_q(fan)
        if len(qs) >= 10:
            sel = [shuffle_q(item) for item in random.sample(qs, 10)]
            for item in sel: item["fan"] = fan
            blok_q.extend(sel)
        else:
            missing.append(f"{FAN_EMOJI[fan]} {FANLAR_UZ[fan]} (faqat {len(qs)} ta)")

    if missing:
        await sendmsg(q,
            "❌ Yetarli savol yo'q:\n" + "\n".join(f"  {m}" for m in missing),
            [[back("user_blok")]])
        return

    random.shuffle(blok_q)
    context.user_data.update(
        test_questions=blok_q, test_index=0, test_answers=[],
        test_type="blok", test_fan="", blok_fanlar=fanlar)
    await send_test_q(update, context)

# ════════════════════════════════════════════════════════════════
#  TEST SAVOL YUBORISH
# ════════════════════════════════════════════════════════════════
async def send_test_q(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q_cb  = update.callback_query
    index = context.user_data["test_index"]
    qs    = context.user_data["test_questions"]
    total = len(qs)
    ttype = context.user_data.get("test_type","fan")
    q     = qs[index]
    fan   = q.get("fan","")

    # Progress
    done = index
    pb   = progress_bar(pct(done, total), 10)

    if ttype == "blok":
        header = f"📦 Blokli test  |  {FAN_EMOJI.get(fan,'')} {FANLAR_UZ.get(fan,'')}"
    else:
        header = f"{FAN_EMOJI.get(fan,'')} {FANLAR_UZ.get(fan,'')} testi"

    lines = [
        header,
        f"━━━━━━━━━━━━━━",
        f"Savol: {index+1}/{total}  {pb}",
        "",
        str(q.get("savol","")),
        "",
    ]
    text = "\n".join(lines)

    kb = []
    for k in ["A","B","C","D"]:
        if k in q.get("variantlar",{}):
            kb.append([btn(f"{k})  {q['variantlar'][k][:50]}", f"ta_{k}")])
    kb.append([btn("🏁 Testni yakunlash", "test_finish_early"),
               btn("🏠 Bosh menyu",       "back_main")])

    try: await q_cb.message.delete()
    except: pass

    rasm_id = q.get("rasm") or q.get("rasm_bytes_b64")
    if rasm_id and not rasm_id.startswith("/9j") and len(rasm_id) < 200:
        # Telegram file_id
        try:
            await q_cb.message.reply_photo(
                photo=rasm_id, caption=text[:1024],
                reply_markup=InlineKeyboardMarkup(kb))
            return
        except: pass
    elif q.get("rasm_bytes_b64"):
        # Base64 bytes (eski format)
        try:
            import io as _io, base64 as _b64
            img_buf = _io.BytesIO(_b64.b64decode(q["rasm_bytes_b64"]))
            img_buf.name = "image.png"
            await q_cb.message.reply_photo(
                photo=img_buf, caption=text[:1024],
                reply_markup=InlineKeyboardMarkup(kb))
            return
        except: pass
    await q_cb.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))

async def test_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    context.user_data["test_answers"].append(q.data.replace("ta_",""))
    context.user_data["test_index"] += 1
    if context.user_data["test_index"] < len(context.user_data["test_questions"]):
        await send_test_q(update, context)
    else:
        ttype = context.user_data.get("test_type","fan")
        if ttype == "blok":
            await show_blok_result(update, context)
        else:
            await show_test_result(update, context)

async def test_finish_early(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    answered = len(context.user_data.get("test_answers",[]))
    total    = len(context.user_data.get("test_questions",[]))
    kb = [
        [btn("✅ Ha, yakunla",  "test_confirm_finish"),
         btn("▶️ Davom etish", "test_continue")],
    ]
    await q.message.reply_text(
        f"⚠️ Testni yakunlamoqchimisiz?\n\n"
        f"Javob berildi: {answered}/{total}\n"
        f"(Faqat javob berilgan savollar hisobga olinadi)",
        reply_markup=InlineKeyboardMarkup(kb))

async def test_confirm_finish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    ttype = context.user_data.get("test_type","fan")
    if ttype == "blok":
        await show_blok_result(update, context)
    else:
        await show_test_result(update, context)

async def test_continue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await send_test_q(update, context)

# ════════════════════════════════════════════════════════════════
#  TEST NATIJASI — sahifalab, to'liq tahlil
# ════════════════════════════════════════════════════════════════
def build_result_pages(qs, answers, fan_label=""):
    """Har bir savol uchun to'liq tahlil sahifasi"""
    pages = []
    answered = len(answers)

    # 1-sahifa: Umumiy natija
    togri = sum(1 for i,q in enumerate(qs[:answered]) if answers[i]==q.get("togri"))
    foiz  = pct(togri, answered)
    pb    = progress_bar(foiz)

    if foiz >= 80:   baho = "🏆 A'lo!"
    elif foiz >= 60: baho = "👍 Yaxshi"
    elif foiz >= 40: baho = "📚 O'rta"
    else:            baho = "💪 Ko'proq mashq qiling"

    summary = [
        "📊 TEST NATIJASI",
        "━━━━━━━━━━━━━━",
        fan_label,
        "",
        f"📝 Javob berildi : {answered}/{len(qs)}",
        f"✅ To'g'ri       : {togri}",
        f"❌ Noto'g'ri     : {answered-togri}",
        f"📈 {pb} {foiz}%",
        f"🎯 Baho          : {baho}",
        "━━━━━━━━━━━━━━",
        f"Quyida har bir savol tahlili",
        f"(1/{answered+1} sahifa)"
    ]
    pages.append("\n".join(summary))

    # Har bir savol uchun alohida sahifa
    for i, q in enumerate(qs[:answered]):
        u     = answers[i]
        c     = q.get("togri")
        mark  = "✅ TO'G'RI" if u == c else "❌ NOTO'G'RI"
        v     = q.get("variantlar",{})
        fan_e = FAN_EMOJI.get(q.get("fan",""),"")

        lines = [
            f"{mark}  |  Savol {i+1}/{answered}  {fan_e}",
            "━━━━━━━━━━━━━━",
            "",
            str(q.get("savol","")),
            "",
            "━━━━━━━━━━━━━━",
        ]
        for k in ["A","B","C","D"]:
            if k in v:
                if k == c and k == u:
                    mark_k = "✅"
                elif k == c:
                    mark_k = "💚"  # to'g'ri lekin tanlanmagan
                elif k == u:
                    mark_k = "❌"  # noto'g'ri tanlangan
                else:
                    mark_k = "  "
                lines.append(f"{mark_k} {k}) {v[k]}")
        lines += ["", f"Siz tanladingiz : {u}",
                  f"To'g'ri javob   : {c}",
                  f"({i+2}/{answered+1} sahifa)"]
        pages.append("\n".join(lines))

    return pages, togri, foiz

async def show_test_result(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q       = update.callback_query
    uid     = update.effective_user.id
    qs      = context.user_data["test_questions"]
    answers = context.user_data["test_answers"]
    fan     = context.user_data.get("test_fan","")

    fan_label = f"{FAN_EMOJI.get(fan,'')} {FANLAR_UZ.get(fan,'')}" if fan else ""
    pages, togri, foiz = build_result_pages(qs, answers, fan_label)

    context.user_data["result_pages"]  = pages
    context.user_data["result_index"]  = 0

    update_stat(uid, qs[:len(answers)], answers)
    await show_result_page(q, context, 0)

async def show_blok_result(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q         = update.callback_query
    uid       = update.effective_user.id
    qs        = context.user_data["test_questions"]
    answers   = context.user_data["test_answers"]
    tanlangan = context.user_data.get("blok_fanlar", FANLAR)

    answered = len(answers)
    togri    = 0
    f_stat   = {f: {"togri":0,"jami":0,"xato":[]} for f in FANLAR}

    for i, q_item in enumerate(qs[:answered]):
        f = q_item.get("fan","")
        if f not in f_stat: continue
        f_stat[f]["jami"] += 1
        if answers[i] == q_item.get("togri"):
            togri += 1; f_stat[f]["togri"] += 1
        else:
            f_stat[f]["xato"].append(q_item.get("savol","")[:40])

    foiz = pct(togri, answered)
    pb   = progress_bar(foiz)
    if foiz >= 80:   baho = "🏆 A'lo!"
    elif foiz >= 60: baho = "👍 Yaxshi"
    elif foiz >= 40: baho = "📚 O'rta"
    else:            baho = "💪 Ko'proq mashq qiling"

    # Qo'shimcha: fan bo'yicha birinchi sahifa
    lines = [
        "📦 BLOKLI TEST NATIJASI",
        "━━━━━━━━━━━━━━",
        f"📝 Javob: {answered}/{len(qs)}",
        f"✅ To'g'ri  : {togri}",
        f"❌ Noto'g'ri: {answered-togri}",
        f"📈 {pb} {foiz}%",
        f"🎯 {baho}",
        "",
        "📚 FANLAR BO'YICHA",
        "━━━━━━━━━━━━━━",
    ]
    for f in tanlangan:
        fn  = FANLAR_UZ.get(f,"")
        fe  = FAN_EMOJI.get(f,"")
        fs  = f_stat[f]
        ff  = pct(fs["togri"],fs["jami"])
        pb2 = progress_bar(ff, 6)
        lines.append(f"{fe} {fn}: {fs['togri']}/{fs['jami']} {pb2} {ff}%")

    # Blokda ham to'liq sahifalash
    pages = ["\n".join(lines)]
    _, _, _ = build_result_pages(qs, answers, "📦 Blokli test")
    more_pages, _, _ = build_result_pages(qs, answers, "📦 Blokli test")
    # Birinchi sahifa (umumiy) + qolgan batafsil sahifalar
    pages = ["\n".join(lines)] + more_pages[1:]

    context.user_data["result_pages"] = pages
    context.user_data["result_index"] = 0

    update_stat(uid, qs[:answered], answers)
    await show_result_page(update.callback_query, context, 0)

async def show_result_page(query, context, index):
    pages = context.user_data["result_pages"]
    total = len(pages)
    if index >= total: index = total - 1
    if index < 0:      index = 0

    text = pages[index]
    nav  = []
    if index > 0:
        nav.append(btn("⬅️ Oldingi", f"res_prev_{index}"))
    if index + 1 < total:
        nav.append(btn("Keyingi ➡️", f"res_next_{index}"))
    kb = []
    if nav: kb.append(nav)
    kb.append([btn("🏠 Bosh menyu", "back_main")])

    try: await query.message.delete()
    except: pass
    await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["result_index"] = index

async def res_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = int(q.data.split("_")[2]) + 1
    await show_result_page(q, context, idx)

async def res_prev(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    idx = max(0, int(q.data.split("_")[2]) - 1)
    await show_result_page(q, context, idx)

# ════════════════════════════════════════════════════════════════
#  MUAMMO YUBORISH
# ════════════════════════════════════════════════════════════════

# ════════════════════════════════════════════════════════════════
#  REYTING
# ════════════════════════════════════════════════════════════════
async def show_reytting(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    # Tur tanlash menyusi
    kb = [
        [btn("🏆 Eng ko'p savol ishlagan (TOP 10)",  "reyt_jami")],
        [btn("✅ Eng ko'p to'g'ri javob (TOP 10)",   "reyt_togri")],
        [btn("📈 Eng yuqori foiz (TOP 10)",           "reyt_foiz")],
        [back("back_main")],
    ]
    await sendmsg(q, "🏆 REYTING\n━━━━━━━━━━━━━━\nReyting turini tanlang:", kb)

async def show_reytting_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q    = update.callback_query
    await q.answer()
    mode = q.data.replace("reyt_", "")

    stats = jload(F_STAT)
    users = jload(F_USERS)

    # User ismini olish
    def get_name(uid):
        u = next((x for x in users if str(x.get("user_id")) == str(uid)), None)
        return u.get("fish", f"ID:{uid}") if u else f"ID:{uid}"

    # Saralash
    if mode == "jami":
        title   = "🏆 ENG KO'P SAVOL ISHLAGAN"
        sorted_ = sorted(stats, key=lambda x: x.get("jami", 0), reverse=True)
        def val(s): return f"{s.get('jami', 0)} ta savol"
    elif mode == "togri":
        title   = "✅ ENG KO'P TO'G'RI JAVOB"
        sorted_ = sorted(stats, key=lambda x: x.get("togri", 0), reverse=True)
        def val(s): return f"{s.get('togri', 0)} ta to'g'ri"
    else:  # foiz
        title   = "📈 ENG YUQORI FOIZ"
        sorted_ = sorted(stats,
                         key=lambda x: pct(x.get("togri",0), x.get("jami",0)) if x.get("jami",0) >= 10 else 0,
                         reverse=True)
        def val(s):
            f_ = pct(s.get("togri",0), s.get("jami",0))
            return f"{f_}%  ({s.get('jami',0)} savol)"

    # Faqat kamida 1 ta savol ishlagan userlar
    sorted_ = [s for s in sorted_ if s.get("jami", 0) > 0][:10]

    medals = ["🥇","🥈","🥉","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]

    lines = [f"{title}", "━━━━━━━━━━━━━━", ""]

    if not sorted_:
        lines.append("Hali hech kim test ishlamagan.")
    else:
        for i, s in enumerate(sorted_):
            name  = get_name(s.get("user_id"))
            pb    = progress_bar(pct(s.get("togri",0), s.get("jami",0)), 6)
            lines.append(f"{medals[i]} {name}")
            lines.append(f"   {val(s)}  {pb}")
            lines.append("")

    kb = [
        [btn("🏆 Ko'p savol", "reyt_jami"),
         btn("✅ Ko'p to'g'ri", "reyt_togri"),
         btn("📈 Foiz", "reyt_foiz")],
        [back("reytting")],
    ]
    await sendmsg(q, "\n".join(lines), kb)

async def user_muammo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.message.reply_text(
        "📨 Muammoingizni yozib yuboring:\n(Bekor qilish: /cancel)",
        reply_markup=InlineKeyboardMarkup([[back("back_main")]]))
    return "WAIT_MUAMMO"

async def save_muammo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    muroj = jload(F_MUROJ)
    muroj.append({
        "user_id": update.effective_user.id,
        "matn":    update.message.text,
        "vaqt":    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    jsave(F_MUROJ, muroj)
    await update.message.reply_text("✅ Muammoingiz adminga yuborildi!")
    return ConversationHandler.END

# ════════════════════════════════════════════════════════════════
#  CALLBACK DISPATCHER
# ════════════════════════════════════════════════════════════════
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = update.callback_query.data

    STATIC = {
        "back_main":           main_menu,
        "admin_panel":         admin_panel,
        "admin_adminlar":      admin_adminlar,
        "admin_add_admin":     admin_add_admin_start,
        "admin_del_admin":     admin_del_admin,
        "admin_abiturentlar":  admin_abiturentlar,
        "admin_fanlar":        admin_fanlar,
        "admin_murojatlar":    admin_murojatlar,
        "admin_statistika":    admin_statistika,
        "user_fanlar":         user_fanlar,
        "user_blok":           user_blok,
        "user_kabinet":        user_kabinet,
        "kabinet_edit":        kabinet_edit,
        "test_finish_early":   test_finish_early,
        "test_confirm_finish": test_confirm_finish,
        "test_continue":       test_continue,
        "user_muammo":         user_muammo,
        "reytting":            show_reytting,
    }
    if data in STATIC:
        return await STATIC[data](update, context)

    if data.startswith("reyt_"):         return await show_reytting_list(update, context)
    if data.startswith("blok_"):          return await user_blok_start(update, context)
    if data.startswith("del_admin_"):     return await admin_del_admin_confirm(update, context)
    if data.startswith("admin_fan_"):     return await admin_fan_menu(update, context)
    if data.startswith("fan_view_"):      return await fan_view_questions(update, context)
    if data.startswith("view_next_"):     return await view_next(update, context)
    if data.startswith("view_prev_"):     return await view_prev(update, context)
    if data.startswith("fan_add_word_"):  return await fan_add_word(update, context)
    if data.startswith("fan_add_photo_"): return await fan_add_photo_start(update, context)
    if data.startswith("fan_edit_"):      return await fan_edit_start(update, context)
    if data.startswith("fan_del_"):       return await fan_del_start(update, context)
    if data.startswith("user_test_"):     return await user_start_test(update, context)
    if data.startswith("ta_"):            return await test_answer(update, context)
    if data.startswith("res_next_"):      return await res_next(update, context)
    if data.startswith("res_prev_"):      return await res_prev(update, context)
    if data.startswith("abit_next_"):     return await abit_next(update, context)
    if data.startswith("abit_prev_"):     return await abit_prev(update, context)
    if data.startswith("muroj_next_"):    return await muroj_next(update, context)
    if data.startswith("muroj_prev_"):    return await muroj_prev(update, context)
    if data.startswith("bad_next_"):      return await bad_next(update, context)
    if data.startswith("bad_prev_"):      return await bad_prev(update, context)

# ════════════════════════════════════════════════════════════════
#  MAIN
# ════════════════════════════════════════════════════════════════
async def post_init(app: Application):
    print("=" * 40)
    print("  DTM Test Bot ishga tushdi!")
    print(f"  Super Admin ID: {ADMIN_ID}")
    for f in FANLAR:
        print(f"  {FANLAR_UZ[f]}: {len(load_q(f))} savol  (ID: {FAN_ID_RANGE[f][0]}-{FAN_ID_RANGE[f][1]})")
    print("=" * 40)

def main():
    app = Application.builder().token(TOKEN).post_init(post_init).build()

    reg_conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            FISH:  [MessageHandler(filters.TEXT & ~filters.COMMAND, get_fish)],
            YOSH:  [MessageHandler(filters.TEXT & ~filters.COMMAND, get_yosh)],
            JOY:   [MessageHandler(filters.TEXT & ~filters.COMMAND, get_joy)],
            TALIM: [CallbackQueryHandler(get_talim, pattern="^reg_")],
            TEL:   [MessageHandler(filters.TEXT & ~filters.COMMAND, get_tel)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    kabinet_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(kabinet_edit, pattern="^kabinet_edit$")],
        states={
            EDIT_FISH:  [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_fish)],
            EDIT_YOSH:  [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_yosh)],
            EDIT_JOY:   [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_joy)],
            EDIT_TALIM: [CallbackQueryHandler(edit_talim, pattern="^editu_")],
            EDIT_TEL:   [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_tel)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    add_admin_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_add_admin_start, pattern="^admin_add_admin$")],
        states={
            "ADD_ADMIN":      [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_admin_get_id)],
            "ADD_ADMIN_NAME": [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_admin_get_name)],
        },
        fallbacks=[],
    )
    word_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fan_add_word, pattern="^fan_add_word_")],
        states={"WAIT_FILE": [MessageHandler(filters.Document.ALL, process_word_handler)]},
        fallbacks=[],
    )
    photo_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fan_add_photo_start, pattern="^fan_add_photo_")],
        states={
            RASM_SAVOL:      [MessageHandler(filters.TEXT & ~filters.COMMAND, get_photo_savol)],
            RASM_RASM:       [MessageHandler(filters.PHOTO | filters.TEXT,    get_photo_rasm)],
            RASM_VARIANTLAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_photo_variantlar)],
            RASM_TOGRI:      [MessageHandler(filters.TEXT & ~filters.COMMAND, get_photo_togri)],
        },
        fallbacks=[],
    )
    edit_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fan_edit_start, pattern="^fan_edit_")],
        states={
            "WAIT_EDIT_ID": [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_get_id)],
            EDIT_Q_TEXT:    [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_q_text)],
            EDIT_Q_VARS:    [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_q_vars)],
            EDIT_Q_TOGRI:   [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_q_togri)],
        },
        fallbacks=[],
    )
    del_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fan_del_start, pattern="^fan_del_")],
        states={"WAIT_DEL_ID": [MessageHandler(filters.TEXT & ~filters.COMMAND, del_by_id)]},
        fallbacks=[],
    )
    muammo_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(user_muammo, pattern="^user_muammo$")],
        states={"WAIT_MUAMMO": [MessageHandler(filters.TEXT & ~filters.COMMAND, save_muammo)]},
        fallbacks=[],
    )

    for h in [reg_conv, kabinet_conv, add_admin_conv, word_conv, photo_conv,
              edit_conv, del_conv, muammo_conv]:
        app.add_handler(h)

    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(CommandHandler("start", start))

    print("Bot polling boshlandi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()