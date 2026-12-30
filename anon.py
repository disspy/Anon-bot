"""Анонимный чат в Telegram с подпиской за Stars. Только Python 3.9+, без библиотек."""
import json
import os
import sqlite3
import time
import urllib.request

# токен, ID и контакт бот спросит при первом запуске и запомнит в config.json
TG_TOKEN = os.getenv("TG_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID") or 0)
SUPPORT = os.getenv("SUPPORT", "")
PRICE = 100                                 # цена подписки в Stars
DAYS = 30
MEDIA_PAID = False                          # True: слать фото и видео можно только с подпиской
FLOOD = 8                                    # не больше стольких сообщений за 5 секунд
BAN_AFTER = 3                               # жалоб от разных людей до бана

db = sqlite3.connect("anon.db")
db.execute("""CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, adult INTEGER DEFAULT 0, gender TEXT, want TEXT,
    searching REAL, partner INTEGER, last INTEGER, vip_until REAL DEFAULT 0, banned INTEGER DEFAULT 0)""")
db.execute("CREATE TABLE IF NOT EXISTS reports(who INTEGER, target INTEGER, UNIQUE(who, target))")
db.execute("CREATE TABLE IF NOT EXISTS payments(id INTEGER, charge TEXT UNIQUE, at REAL)")
try:  # добавляем настройку в базу, созданную старой версией
    db.execute("ALTER TABLE users ADD COLUMN media INTEGER DEFAULT 0")
except sqlite3.OperationalError:
    pass
db.row_factory = sqlite3.Row
for column in ("media INTEGER DEFAULT 0", "age INTEGER", "interests TEXT DEFAULT ''", "ready INTEGER DEFAULT 0",
               "want_age INTEGER", "search_msg INTEGER", "asked INTEGER"):
    try:  # добавляем новые поля в базу от старой версии
        db.execute("ALTER TABLE users ADD COLUMN " + column)
    except sqlite3.OperationalError:
        pass

# текст по центру пустого чата, до нажатия Start (не длиннее 512 знаков)
ABOUT = ("🔥 ВСЁ БЕЗ ОБЕЩАНИЙ 🔥\n\n"
         "Здесь не спрашивают имя. Не листают твои фотки. Не помнят, кем ты был вчера.\n\n"
         "Один тап, и тебе отвечает незнакомец. Может, на пять минут. А может, до четырёх утра 🌙\n\n"
         "💬 разговоры по душам\n😏 флирт\n🎯 люди с твоими интересами\n\n"
         "Кто-то уже может ждать именно тебя.\nЖми START 👇\n\n18+")
WELCOME = ("🎭 Добро пожаловать!\n\nЗдесь ты никто и кто угодно. Пиши что думаешь, "
           "а не понравилось, жми «Дальше».\n\nПравила простые: уважай собеседника и не называй личные данные. /terms")
AGES = ["18–21", "22–25", "26–30", "31–40", "40+"]
INTERESTS = ["💬 Общение", "🎮 Игры", "🎵 Музыка", "🎬 Кино", "⚽ Спорт", "🌸 Аниме", "✈️ Путешествия", "😂 Мемы", "🔥 Флирт"]
FLIRT = str(len(INTERESTS) - 1)

FIND, NEXT, STOP = "🔎 Найти собеседника", "⏭ Дальше", "⛔ Стоп"
PROFILE, FILTERS, VIP = "👤 Профиль", "🎯 Фильтры ⭐", "⭐ Премиум"
BACK, REPORT, MEDIA = "🔙 Вернуть ⭐", "🚩 Жалоба", "📷 Фото и видео"
MENU = {"keyboard": [[FIND], [NEXT, STOP], [PROFILE, FILTERS], [VIP, BACK], [MEDIA, REPORT]], "resize_keyboard": True}
VIP_TEXT = ("⭐ ПРЕМИУМ\n\n👫 выбираешь пол собеседника\n🎂 выбираешь его возраст\n🔥 флирт-чат\n"
            "🚀 ты первый в очереди\n🕵️ видишь пол и возраст собеседника\n🔙 можно позвать прошлого собеседника")


def tg(method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{TG_TOKEN}/{method}",
                                 json.dumps(params).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=70) as resp:
        return json.load(resp)["result"]


def send(chat_id, text, markup=MENU):
    try:
        return tg("sendMessage", chat_id=chat_id, text=text, reply_markup=markup)
    except Exception as e:
        print("Не отправилось:", type(e).__name__)


def buttons(rows):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def remove(chat_id, message_id):
    if message_id:
        try:
            tg("deleteMessage", chat_id=chat_id, message_id=message_id)
        except Exception:
            pass


def user(uid):
    db.execute("INSERT OR IGNORE INTO users(id) VALUES(?)", (uid,))
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def update(uid, **fields):
    db.execute(f"UPDATE users SET {','.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), uid))
    db.commit()


def is_vip(u):
    return u["vip_until"] > time.time()


def picked(u):
    """Выбранные интересы. Флирт действует только с подпиской."""
    chosen = set(filter(None, (u["interests"] or "").split(",")))
    return chosen if is_vip(u) else chosen - {FLIRT}


def stop(uid):
    u = user(uid)
    partner = u["partner"]
    remove(uid, u["search_msg"])
    update(uid, partner=None, searching=None, search_msg=None)
    if partner:
        update(partner, partner=None, last=uid)
        update(uid, last=partner)
        send(partner, "Собеседник вышел из чата. Жми «Найти собеседника».")
    return bool(partner)


def fits(a, b):
    """Подходит ли b под фильтры a."""
    if is_vip(a):
        if a["want"] and a["want"] != b["gender"]:
            return False
        if a["want_age"] is not None and a["want_age"] != b["age"]:
            return False
        return True
    return abs(a["age"] - b["age"]) <= 1  # без подписки: примерно твой возраст


def connect(a, b):
    for me, other in ((a, b), (b, a)):
        remove(me["id"], me["search_msg"])
        update(me["id"], partner=other["id"], searching=None, search_msg=None, asked=None)
        text = "✅ Собеседник найден!:"
        common = [INTERESTS[int(i)] for i in sorted(picked(me) & picked(other))]
        if common:
            text += "\nОбщее: " + ", ".join(common)
        if is_vip(me):
            text += f"\n{'Парень' if other['gender'] == 'm' else 'Девушка'}, {AGES[other['age']]}"
        send(me["id"], text)


def find(uid):
    stop(uid)
    me = user(uid)
    flirt = FLIRT in picked(me)
    best, best_score = None, None
    for other in db.execute("SELECT * FROM users WHERE searching IS NOT NULL AND banned=0 AND ready=1 AND id!=?",
                            (uid,)).fetchall():
        # во флирт-чат попадают только те, кто сам его выбрал
        if flirt != (FLIRT in picked(other)) or not (fits(me, other) and fits(other, me)):
            continue
        if db.execute("SELECT 1 FROM reports WHERE (who=? AND target=?) OR (who=? AND target=?)",
                      (uid, other["id"], other["id"], uid)).fetchone():
            continue
        # сначала премиум, потом общие интересы, не прошлый собеседник, кто дольше ждёт
        score = (is_vip(other), len(picked(me) & picked(other)), other["id"] != me["last"], -other["searching"])
        if best_score is None or score > best_score:
            best, best_score = other, score
    if best:
        return connect(me, best)
    note = send(uid, "⏳ Поиск собеседника…")
    update(uid, searching=time.time(), search_msg=(note or {}).get("message_id"))


def ask_gender(uid):
    send(uid, "Кто ты?", buttons([[("👨 Парень", "g:m"), ("👩 Девушка", "g:f")]]))


def ask_age(uid, prefix="a"):
    rows = [[(age, f"{prefix}:{i}") for i, age in enumerate(AGES)][:3],
            [(age, f"{prefix}:{i}") for i, age in enumerate(AGES)][3:]]
    if prefix == "wa":
        rows.append([("Любой", "wa:x")])
    send(uid, "Сколько тебе лет?" if prefix == "a" else "Какой возраст искать?", buttons(rows))


def interest_buttons(u):
    chosen = picked(u)
    items = [(("✅ " if str(i) in chosen else "") + name + (" ⭐" if str(i) == FLIRT else ""), f"i:{i}")
             for i, name in enumerate(INTERESTS)]
    return buttons([items[i:i + 2] for i in range(0, len(items), 2)] + [[("Готово ➡️", "i:ok")]])


def invoice(uid):
    send(uid, VIP_TEXT)
    tg("sendInvoice", chat_id=uid, title="Премиум", payload="vip", currency="XTR",
       description=f"Все функции Премиума на {DAYS} дней. Условия: /terms",
       prices=[{"label": "Премиум", "amount": PRICE}])


def report(uid, reason):
    u = user(uid)
    target = u["partner"] or u["last"]
    if not target:
        return send(uid, "Жаловаться пока не на кого.")
    user(target)
    db.execute("INSERT OR IGNORE INTO reports VALUES(?,?)", (uid, target))
    count = db.execute("SELECT COUNT(*) FROM reports WHERE target=?", (target,)).fetchone()[0]
    stop(uid)
    # жалоба на возраст отключает человека сразу, до проверки владельцем
    if reason == "minor" or count >= BAN_AFTER:
        stop(target)
        update(target, banned=1)
    if OWNER_ID:
        send(OWNER_ID, f"Жалоба на {target}: {reason}, всего {count}. Разбан: /unban {target}")
    send(uid, "Жалоба принята, чат закрыт.")


def callback(q):
    uid, data = q["from"]["id"], q.get("data", "")
    message_id = q.get("message", {}).get("message_id")
    u = user(uid)
    db.commit()

    def answer(text=""):
        try:
            tg("answerCallbackQuery", callback_query_id=q["id"], text=text, show_alert=bool(text))
        except Exception:
            pass

    if u["banned"]:
        return answer("Доступ закрыт.")
    kind, _, value = data.partition(":")
    if kind == "adult":
        answer()
        remove(uid, message_id)
        if value == "no":
            update(uid, banned=1)
            return send(uid, "Чат только для взрослых. Доступ закрыт.", {"remove_keyboard": True})
        update(uid, adult=1)
        send(uid, WELCOME, {"remove_keyboard": True})
        return ask_gender(uid)
    if not u["adult"]:
        return answer("Нажми /start")
    if kind == "g" and value in ("m", "f"):
        answer()
        remove(uid, message_id)
        update(uid, gender=value)
        return ask_age(uid) if u["age"] is None or not u["ready"] else send(uid, "Сохранил.")
    if kind == "a":
        answer()
        remove(uid, message_id)
        update(uid, age=int(value))
        return send(uid, "Что тебе интересно? Отметь и жми «Готово».", interest_buttons(user(uid)))
    if kind == "i":
        if value == "ok":
            if not u["gender"] or u["age"] is None:
                return answer("Сначала нажми /start")
            answer()
            remove(uid, message_id)
            update(uid, ready=1)
            return send(uid, "Всё готово! Жми «Найти собеседника» 👇")
        chosen = set(filter(None, (u["interests"] or "").split(",")))
        if value == FLIRT and not is_vip(u):
            answer("Флирт-чат доступен с Премиумом ⭐")
            return invoice(uid)
        chosen ^= {value}
        update(uid, interests=",".join(sorted(chosen)))
        answer()
        return tg("editMessageReplyMarkup", chat_id=uid, message_id=message_id,
                  reply_markup=interest_buttons(user(uid)))
    if kind == "r":
        answer()
        remove(uid, message_id)
        return report(uid, value)
    if kind in ("wg", "wa"):
        if not is_vip(u):
            return answer("Нужен Премиум ⭐")
        answer("Сохранил. Применится при следующем поиске.")
        remove(uid, message_id)
        if kind == "wg":
            update(uid, want=None if value == "x" else value)
            return ask_age(uid, "wa")
        return update(uid, want_age=None if value == "x" else int(value))
    if kind == "back":
        answer()
        remove(uid, message_id)
        other = user(int(value))
        if other["asked"] != uid:
            return send(uid, "Приглашение уже не действует.")
        if other["partner"] or u["partner"] or other["banned"]:
            return send(uid, "Сейчас соединить не получится.")
        stop(uid)
        stop(other["id"])
        return connect(user(uid), user(other["id"]))
    answer()


recent = {}


def flooding(uid):
    now = time.time()
    recent[uid] = [t for t in recent.get(uid, []) if now - t < 5] + [now]
    return len(recent[uid]) > FLOOD


def handle(msg):
    uid = msg["chat"]["id"]
    if msg["chat"]["type"] != "private":
        return
    u = user(uid)
    db.commit()
    text = msg.get("text", "")

    if "successful_payment" in msg:
        charge = msg["successful_payment"]["telegram_payment_charge_id"]
        added = db.execute("INSERT OR IGNORE INTO payments VALUES(?,?,?)", (uid, charge, time.time()))
        if not added.rowcount:
            return
        update(uid, vip_until=max(u["vip_until"], time.time()) + DAYS * 86400)
        return send(uid, f"Премиум включён на {DAYS} дней ⭐ Настрой поиск в «Фильтрах».")
    if text == "/id":
        return send(uid, f"Твой ID: {uid}")
    if text == "/paysupport":
        return send(uid, f"Вопросы по оплате и возвраты: {SUPPORT}")
    if text == "/terms":
        return send(uid, "Чат только для 18+. Запрещены оскорбления, спам, интим без согласия и любой контент "
                         f"с несовершеннолетними. За нарушения бан. Премиум действует {DAYS} дней; "
                         "он не гарантирует, что подходящий собеседник найдётся сразу.")
    if OWNER_ID and uid == OWNER_ID and text.split(" ")[0] in ("/stats", "/unban", "/refund"):
        return admin(uid, text)
    if u["banned"]:
        return send(uid, f"Доступ закрыт. Вопросы: {SUPPORT}", {"remove_keyboard": True})
    if not u["adult"]:
        return send(uid, "🔞 Тебе есть 18 лет?",
                    buttons([[("✅ Мне есть 18", "adult:yes")], [("Мне нет 18", "adult:no")]]))
    if not u["ready"] or text == "/edit":
        stop(uid)
        update(uid, ready=0)
        return ask_gender(uid)

    if text == "/start":
        return send(uid, "Жми «Найти собеседника» 👇")
    if text in (FIND, NEXT, "/next"):
        return find(uid)
    if text in (STOP, "/stop"):
        stop(uid)
        return send(uid, "Остановлено.")
    if text in (PROFILE, "/me"):
        left = int((u["vip_until"] - time.time()) // 86400) + 1
        vip = f"Премиум ещё {left} дн" if is_vip(u) else "без Премиума"
        names = ", ".join(INTERESTS[int(i)] for i in sorted(picked(u))) or "не выбраны"
        return send(uid, f"{'Парень' if u['gender'] == 'm' else 'Девушка'}, {AGES[u['age']]}\n"
                         f"Интересы: {names}\n{vip}\nИзменить анкету: /edit")
    if text == VIP:
        return invoice(uid)
    if text == FILTERS:
        if not is_vip(u):
            return invoice(uid)
        return send(uid, "Кого искать?", buttons([[("👨 Парня", "wg:m"), ("👩 Девушку", "wg:f")], [("Всех", "wg:x")]]))
    if text == BACK:
        if not is_vip(u):
            return invoice(uid)
        if u["partner"] or not u["last"]:
            return send(uid, "Позвать можно только прошлого собеседника, когда ты не в чате.")
        if u["asked"] == u["last"]:
            return send(uid, "Приглашение уже отправлено.")
        other = user(u["last"])
        if other["banned"] or db.execute("SELECT 1 FROM reports WHERE (who=? AND target=?) OR (who=? AND target=?)",
                                         (uid, other["id"], other["id"], uid)).fetchone():
            return send(uid, "Этого собеседника позвать нельзя.")
        update(uid, asked=other["id"])
        send(other["id"], "Прошлый собеседник хочет вернуться 👀", buttons([[("Принять", f"back:{uid}")]]))
        return send(uid, "Приглашение отправлено. Ждём согласия.")
    if text == REPORT:
        if not (u["partner"] or u["last"]):
            return send(uid, "Жаловаться пока не на кого.")
        return send(uid, "Что случилось?", buttons([[("Спам", "r:spam"), ("Оскорбления", "r:abuse")],
                                                    [("Интим без согласия", "r:nsfw")],
                                                    [("Собеседнику нет 18", "r:minor")]]))
    if text == MEDIA:
        on = 0 if u["media"] else 1
        update(uid, media=on)
        return send(uid, "Теперь тебе могут присылать фото и видео." if on else "Фото и видео тебе больше не придут.")

    if flooding(uid):
        return send(uid, "Слишком часто. Подожди пару секунд.")
    partner = u["partner"]
    if not partner:
        return send(uid, "Сначала найди собеседника.")
    is_media = any(k in msg for k in ("photo", "video", "video_note"))
    if is_media:
        if MEDIA_PAID and u["vip_until"] <= time.time():
            return send(uid, "Отправка фото и видео доступна с подпиской ⭐")
        if not user(partner)["media"]:
            send(partner, "Собеседник хочет прислать фото или видео. Чтобы получать их, нажми «Фото и видео».")
            return send(uid, "Собеседник не включил приём фото и видео.")
    elif "text" not in msg and "sticker" not in msg:
        return send(uid, "Можно отправлять текст, стикеры, фото и видео.")
    try:
        tg("copyMessage", chat_id=partner, from_chat_id=uid, message_id=msg["message_id"],
           protect_content=is_media)
    except Exception:
        stop(uid)
        send(uid, "Не доставлено, собеседник недоступен.")


def setup():
    global TG_TOKEN, OWNER_ID, SUPPORT
    try:
        with open("config.json", encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    TG_TOKEN = TG_TOKEN or saved.get("token") or input("Токен от @BotFather: ").strip()
    SUPPORT = SUPPORT or saved.get("support") or input("Твой ник для вопросов по оплате (@ник): ").strip()
    OWNER_ID = OWNER_ID or saved.get("owner", 0)
    tg("getMe")  # неверный токен не сохраняем
    with open("config.json", "w", encoding="utf-8") as f:
        json.dump({"token": TG_TOKEN, "support": SUPPORT, "owner": OWNER_ID}, f)


def admin(uid, text):
    """Команды владельца: /stats, /unban ID, /refund ID."""
    cmd, _, arg = text.partition(" ")
    if cmd == "/stats":
        total, vip, banned = db.execute("SELECT COUNT(*), COALESCE(SUM(vip_until > ?), 0), COALESCE(SUM(banned), 0) "
                                        "FROM users", (time.time(),)).fetchone()
        sales = db.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
        return send(uid, f"Людей: {total}\nС подпиской: {vip}\nОплат: {sales}\nВ бане: {banned}")
    if not arg.isdigit():
        return send(uid, f"Напиши так: {cmd} 123456789")
    target = int(arg)
    user(target)
    if cmd == "/unban":
        db.execute("DELETE FROM reports WHERE target=?", (target,))
        update(target, banned=0)
        return send(uid, "Разбанен.")
    pay = db.execute("SELECT charge FROM payments WHERE id=? ORDER BY at DESC", (target,)).fetchone()
    if not pay:
        return send(uid, "Оплат от него нет.")
    try:
        tg("refundStarPayment", user_id=target, telegram_payment_charge_id=pay["charge"])
    except Exception:
        return send(uid, "Вернуть не получилось. Возможно, уже возвращено.")
    update(target, vip_until=max(0, user(target)["vip_until"] - DAYS * 86400), want=None)
    send(target, "Оплату вернули, дни подписки сняты.")
    send(uid, "Возврат сделан.")


def main():
    setup()
    try:
        tg("setMyDescription", description=ABOUT)
    except Exception as e:
        print("Описание не установилось:", type(e).__name__)
    print("Чат запущен")
    offset = 0
    while True:
        try:
            updates = tg("getUpdates", offset=offset, timeout=50,
                         allowed_updates=["message", "callback_query", "pre_checkout_query"])
        except Exception as e:
            print("Нет связи:", type(e).__name__)
            time.sleep(5)
            continue
        for up in updates:
            offset = up["update_id"] + 1
            try:
                if "pre_checkout_query" in up:
                    q = up["pre_checkout_query"]
                    if user(q["from"]["id"])["banned"]:
                        tg("answerPreCheckoutQuery", pre_checkout_query_id=q["id"], ok=False,
                           error_message="Оплата недоступна: аккаунт заблокирован.")
                    else:
                        tg("answerPreCheckoutQuery", pre_checkout_query_id=q["id"], ok=True)
                elif "callback_query" in up:
                    callback(up["callback_query"])
                elif "message" in up:
                    handle(up["message"])
            except Exception as e:
                print("Ошибка:", type(e).__name__, e)


if __name__ == "__main__":
    main()
