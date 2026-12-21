import os, sqlite3, csv, io, zipfile, logging
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
DB = os.getenv("DATABASE_PATH", "zyro_dial.db")
logging.basicConfig(level=logging.INFO)

def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS users(
        user_id INTEGER PRIMARY KEY, username TEXT, joined_at TEXT,
        subscription TEXT DEFAULT 'غير مفعل')""")
    con.execute("""CREATE TABLE IF NOT EXISTS tasks(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, title TEXT,
        status TEXT, notes TEXT, created_at TEXT)""")
    con.commit()
    return con

def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 مهامي", callback_data="tasks"),
         InlineKeyboardButton("➕ مهمة جديدة", callback_data="newtask")],
        [InlineKeyboardButton("📁 ملفاتي", callback_data="files"),
         InlineKeyboardButton("👤 حسابي", callback_data="account")],
        [InlineKeyboardButton("🎧 الدعم الفني", callback_data="support")]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    con = db()
    con.execute("INSERT OR IGNORE INTO users(user_id,username,joined_at) VALUES(?,?,?)",
                (u.id, u.username or "", datetime.now(timezone.utc).isoformat()))
    con.commit(); con.close()
    await update.message.reply_text(
        "أهلاً بك في ZYRO DIAL 🚀\n"
        "نسخة تأسيسية لإدارة المهام والملفات.\n"
        "تنفيذ حجوزات اتصالات غير مفعّل في هذه النسخة.",
        reply_markup=menu())

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("/start - القائمة الرئيسية\n/help - المساعدة\n/cancel - إلغاء العملية الحالية")

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("تم إلغاء العملية الحالية.", reply_markup=menu())

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    if q.data == "newtask":
        context.user_data["awaiting_task"] = True
        await q.message.reply_text("اكتب عنوان المهمة أو وصفها. لا ترسل كلمات مرور أو أرقام هوية أو بيانات حساسة.")
    elif q.data == "tasks":
        con = db()
        rows = con.execute("SELECT id,title,status,created_at FROM tasks WHERE user_id=? ORDER BY id DESC LIMIT 20",(uid,)).fetchall()
        con.close()
        if not rows:
            await q.message.reply_text("لا توجد مهام حتى الآن.")
        else:
            msg = "\n".join([f"#{r[0]} — {r[1]} — {r[2]}" for r in rows])
            await q.message.reply_text("مهامك:\n"+msg)
    elif q.data == "account":
        con=db()
        row=con.execute("SELECT subscription,joined_at FROM users WHERE user_id=?",(uid,)).fetchone()
        con.close()
        await q.message.reply_text(f"رقم حسابك: {uid}\nالاشتراك: {row[0] if row else 'غير معروف'}")
    elif q.data == "files":
        await q.message.reply_text("لا توجد ملفات صادرة بعد. يمكن للمشرف تصدير سجل المهام من /export.")
    elif q.data == "support":
        await q.message.reply_text("للدعم الفني، اكتب رسالتك هنا وسيتم توجيهك للمشرف عند تفعيل إعداد الدعم.")
    else:
        await q.message.reply_text("اختيار غير معروف.")

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("awaiting_task"):
        title = update.message.text.strip()[:200]
        con=db()
        cur=con.execute("INSERT INTO tasks(user_id,title,status,notes,created_at) VALUES(?,?,?,?,?)",
            (update.effective_user.id,title,"قيد المراجعة","",datetime.now(timezone.utc).isoformat()))
        task_id=cur.lastrowid
        con.commit(); con.close()
        context.user_data.pop("awaiting_task",None)
        await update.message.reply_text(f"تم إنشاء المهمة رقم #{task_id} وحالتها: قيد المراجعة.",reply_markup=menu())
    else:
        await update.message.reply_text("استخدم أزرار القائمة أو /help.",reply_markup=menu())

async def export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("هذا الأمر للمشرف فقط.")
        return
    con=db()
    rows=con.execute("SELECT id,user_id,title,status,created_at FROM tasks ORDER BY id").fetchall()
    con.close()
    output=io.StringIO()
    writer=csv.writer(output)
    writer.writerow(["task_id","user_id","title","status","created_at"])
    writer.writerows(rows)
    csv_bytes=output.getvalue().encode("utf-8-sig")
    mem=io.BytesIO()
    with zipfile.ZipFile(mem,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("tasks.csv",csv_bytes)
        z.writestr("README.txt","ZYRO DIAL task export. Contains task metadata only.")
    mem.seek(0)
    await update.message.reply_document(mem,filename="zyro_dial_export.zip",caption="تصدير سجل المهام")

def main():
    db().close()
    app=Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("help",help_cmd))
    app.add_handler(CommandHandler("cancel",cancel))
    app.add_handler(CommandHandler("export",export))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,text_handler))
    app.run_polling()

if __name__ == "__main__":
    main()
