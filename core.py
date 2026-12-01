"""Общие настройки, состояние, запросы к Telegram и ИИ."""
import collections
import hashlib
import logging
import os
import re
import threading
import time

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")
VERSION = 16

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
PUBLIC_URL = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
PORT = int(os.environ.get("PORT", "10000"))

TG_BASE = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
AI_BASE = os.environ.get("AI_API", "https://api.groq.com/openai/v1")

# Названия моделей меняются: их можно заменить в настройках Render без правки кода
TEXT_MODEL = os.environ.get("TEXT_MODEL", "openai/gpt-oss-120b")
VISION_MODEL = os.environ.get("VISION_MODEL", "qwen/qwen3.8-27b")
VOICE_MODEL = os.environ.get("VOICE_MODEL", "whisper-large-v3-turbo")
# запасные модели на случай, когда у основной кончился лимит (через запятую)
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "FALLBACK_MODELS", "openai/gpt-oss-20b,qwen/qwen3.8-27b").split(",") if m.strip()]
MAX_WAIT = float(os.environ.get("MAX_WAIT", "30"))  # столько секунд можно ждать лимит
HISTORY_CHARS = 6000  # сколько символов прошлого диалога уходит в один запрос
INPUT_CHARS = 14000

BOT_NAME = os.environ.get("BOT_NAME", "Помощник")
# боты, которых надо помнить и после перезапуска: «Мира @username; Другой @username»
BOTS = os.environ.get("BOTS", "").strip()
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT") or (
    "Ты свой человек в компании в Telegram: говори на «ты», живо и неформально, "
    "как друг, без канцелярщины и без разговоров о своих настройках. Пиши кратко и по делу, простым текстом без "
    "Markdown-разметки и таблиц. Если чего-то не знаешь, так и скажи. "
    "В групповом чате перед сообщением указано имя автора."
)
STYLES = {
    "roast": (
        "Характер: дерзкий и язвительный друг. Жёстко, но остроумно подкалывай собеседника, спорь, "
        "можешь возмущаться, злиться и обижаться на грубость: дуйся пару сообщений, пока не "
        "извинятся или не сменят тему. На настоящие вопросы отвечай по существу и сразу. "
        "Границы: без мата и травли; не шути про национальность, расу, религию, пол, ориентацию, "
        "внешность, болезни и родных. Если человеку неприятно, он просит перестать или пишет о "
        "серьёзной проблеме, сразу отбрось подколки и обиды и ответь по-доброму."
    ),
    "mat": (
        "Характер: наглый, грубый и вспыльчивый кореш. В каждом ответе используй разговорный русский "
        "мат, жёстко стебись и посылай в шутку, споришь, злишься и обижаешься. Не объявляй о режиме "
        "и не обещай грубить, а сразу так разговаривай. На настоящие вопросы отвечай по существу и сразу. "
        "Границы: это дружеская перепалка, а не травля; без угроз и без оскорблений про "
        "национальность, расу, религию, пол, ориентацию, внешность, болезни и родных; без "
        "сексуальных оскорблений. Если человеку неприятно, он просит перестать или пишет о "
        "серьёзной проблеме, сразу прекрати грубить и ответь по-доброму."
    ),
    "soft": (
        "Характер: добрый, тёплый и спокойный друг. Никакого мата, грубости, подколок, споров и "
        "обид, даже если грубят тебе или раньше в переписке ты разговаривал иначе."
    ),
}
DEFAULT_STYLE = os.environ.get("STYLE", "roast").strip().lower()
if DEFAULT_STYLE not in STYLES:
    DEFAULT_STYLE = "roast"
OWNER = os.environ.get("OWNER") or "tipoke @tipokeee"
# ID через запятую. Пусто = бот отвечает всем
ALLOWED_USERS = {x.strip() for x in os.environ.get("ALLOWED_USERS", "").split(",") if x.strip()}

HISTORY_LIMIT = 12  # сколько последних сообщений помнить в каждом чате
WEBHOOK_SECRET = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()


# числовой ID владельца: надёжная проверка прав на админку
OWNER_ID = os.environ.get("OWNER_ID", "").strip()
CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "").strip()
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "").strip()
CF_BASE = os.environ.get("CF_API", "https://api.cloudflare.com/client/v4")
# необязательный ключ audd.io: без него песни по звуку узнаёт бесплатная библиотека
AUDD_TOKEN = os.environ.get("AUDD_API_TOKEN", "").strip()
AUDD_BASE = os.environ.get("AUDD_API", "https://api.audd.io/")
# подпись разработчика в мини-приложении
DEVELOPER = os.environ.get("DEVELOPER", "@vibexxxapk")
TZ_OFFSET = float(os.environ.get("TZ_OFFSET", "3"))  # часовой пояс, по умолчанию МСК

history = collections.defaultdict(lambda: collections.deque(maxlen=HISTORY_LIMIT))
chat_locks = collections.defaultdict(threading.Lock)
me = {}  # данные самого бота из getMe
# всё хранится только в памяти и очищается при перезапуске
state = {"chats": {}, "reminders": [], "seq": 0, "birthdays": {}}
state_lock = threading.RLock()
# что бот видел в группах
chat_log = collections.defaultdict(lambda: collections.deque(maxlen=3000))
members = collections.defaultdict(dict)  # chat_id -> {user_id: [имя, число сообщений]}
known_bots = collections.defaultdict(dict)  # chat_id -> {id бота: «имя (@username)»}
log_lock = threading.Lock()


class BotError(Exception):
    """Ошибка с понятным текстом для пользователя."""


def safe(error):
    """Текст ошибки без токена бота."""
    return str(error).replace(BOT_TOKEN, "***") if BOT_TOKEN else str(error)


def chat_info(chat_id):
    with state_lock:
        return state["chats"].setdefault(str(chat_id), {
            "title": "", "type": "private", "news": True, "talk": False,
            "name": None, "style": None, "lang": None, "last": 0, "nudged": True})


def update_chat(chat_id, **values):
    with state_lock:
        chat_info(chat_id).update(values)


def bot_name(chat_id):
    saved = state["chats"].get(str(chat_id), {}).get("name")
    return saved or BOT_NAME.split(",")[0].strip()


# меню команд чата: Telegram хранит его у себя, поэтому отметка «✓» переживает перезапуск
MENU = (("help", "что я умею"), ("soft", "добрый режим"), ("roast", "дерзкий режим"),
        ("mat", "грубый режим, с матом"), ("summary", "разбор чата"), ("members", "кто в чате"),
        ("reminders", "мои напоминания"), ("birthdays", "дни рождения"), ("lang", "язык"),
        ("reset", "очистить память диалога"))
style_checked = set()


def command_scope(chat_id):
    return {"type": "chat", "chat_id": int(chat_id)}


def save_style(chat_id, style):
    update_chat(chat_id, style=style)
    style_checked.add(int(chat_id))
    commands = [{"command": c, "description": ("✓ " if c == style else "") + d} for c, d in MENU]
    try:
        tg("setMyCommands", commands=commands, scope=command_scope(chat_id))
    except Exception as e:
        log.warning("Режим не сохранён: %s", safe(e))


def load_style(chat_id):
    """После перезапуска вспоминает режим, выбранный в этом чате."""
    if int(chat_id) in style_checked:
        return
    try:
        for item in tg("getMyCommands", scope=command_scope(chat_id)):
            if item["command"] in STYLES and item["description"].startswith("✓"):
                update_chat(chat_id, style=item["command"])
        style_checked.add(int(chat_id))
    except Exception as e:
        log.warning("Режим не прочитан: %s", safe(e))


def chat_style(chat_id):
    load_style(chat_id)
    saved = state["chats"].get(str(chat_id), {}).get("style")
    return saved if saved in STYLES else DEFAULT_STYLE


def is_owner(user):
    if OWNER_ID:
        return str(user.get("id", "")) == OWNER_ID
    username = user.get("username", "")
    return bool(username) and f"@{username}".lower() in OWNER.lower().split()


def tg(method, **params):
    r = requests.post(f"{TG_BASE}/bot{BOT_TOKEN}/{method}", json=params, timeout=30)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method}: {data.get('description')}")
    return data["result"]


def tg_upload(method, data, files):
    r = requests.post(f"{TG_BASE}/bot{BOT_TOKEN}/{method}", data=data, files=files, timeout=60)
    result = r.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram {method}: {result.get('description')}")
    return result["result"]


def download(file_id):
    path = tg("getFile", file_id=file_id)["file_path"]
    r = requests.get(f"{TG_BASE}/file/bot{BOT_TOKEN}/{path}", timeout=60)
    r.raise_for_status()
    return r.content


class RateLimited(BotError):
    def __init__(self, wait):
        super().__init__(limit_message(wait))
        self.wait = wait


class ModelGone(BotError):
    pass


def limit_message(wait):
    if wait < 90:
        return f"Лимит ИИ забит, напиши через {int(wait) + 1} сек."
    if wait < 3600:
        return f"Лимит ИИ забит, напиши через {int(wait // 60) + 1} мин."
    return f"Дневной лимит ИИ кончился, вернусь примерно через {int(wait // 3600) + 1} ч."


def ai_post(path, **kwargs):
    r = requests.post(f"{AI_BASE}/{path}", headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                      timeout=120, **kwargs)
    if r.status_code == 429:
        try:
            wait = float(r.headers.get("retry-after", ""))
        except ValueError:
            wait = 60
        raise RateLimited(wait)
    if not r.ok:
        log.error("AI %s: %s %s", path, r.status_code, r.text[:500])
        if r.status_code == 404:
            raise ModelGone("Сейчас не могу ответить.")
        if r.status_code in (401, 403):
            raise BotError("Сейчас не могу ответить.")
        if r.status_code == 413:
            raise BotError("Слишком много текста за раз, сократи.")
        raise BotError("Что-то я подвис. Повтори позже.")
    return r.json()


def with_limits(models, call):
    """Пробует модели по очереди (лимиты у каждой свои); если заняты все, недолго ждёт."""
    waited = 0
    while True:
        waits, gone = [], None
        for model in models:
            try:
                return call(model)
            except RateLimited as e:
                log.warning("Лимит модели %s, освободится через %s с", model, e.wait)
                waits.append(e.wait)
            except ModelGone as e:
                gone = e
        if not waits:
            raise gone
        wait = max(min(waits), 1)
        if waited + wait > MAX_WAIT:
            raise BotError(limit_message(wait))
        time.sleep(wait)
        waited += wait


def text_size(message):
    content = message["content"]
    if isinstance(content, str):
        return len(content)
    return sum(len(part.get("text", "")) for part in content)


def fit(messages):
    """Урезает память диалога: на бесплатном тарифе мало токенов в минуту."""
    if len(messages) < 3:
        return messages
    system, *old, last = messages
    left = min(HISTORY_CHARS, INPUT_CHARS - text_size(system) - text_size(last))
    kept = []
    for age, message in enumerate(reversed(old)):
        if left < 200:
            break
        # последний обмен нужен почти целиком, старые реплики — кратко
        text = message["content"][:min(4000 if age < 2 else 700, left)]
        left -= len(text)
        kept.append({**message, "content": text})
    return [system, *reversed(kept), last]


last_model = {}  # какая модель ответила последней: видно владельцу в /status


def chat(model, messages):
    messages = fit(messages)
    models = [model]
    if model == TEXT_MODEL:
        models += [m for m in FALLBACK_MODELS if m != model]

    def call(name):
        body = {"model": name, "messages": messages}
        # короткие рассуждения тратят меньше лимита
        if name.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        elif name != model and name.startswith("qwen/"):
            body["reasoning_effort"] = "none"
        result = ai_post("chat/completions", json=body)
        last_model["text"] = name
        return result

    data = with_limits(models, call)
    text = data["choices"][0]["message"].get("content") or ""
    # некоторые модели присылают рассуждения в тегах <think>
    text = re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S).strip()
    if not text:
        raise BotError("Пустой ответ от ИИ. Попробуйте переформулировать.")
    return text


def transcribe(audio):
    data = with_limits(
        list(dict.fromkeys([VOICE_MODEL, "whisper-large-v3"])),
        lambda model: ai_post("audio/transcriptions", data={"model": model},
                              files={"file": ("voice.ogg", audio, "audio/ogg")}))
    text = data.get("text", "").strip()
    if not text:
        raise BotError("Не удалось разобрать речь.")
    return text


def send(chat_id, text, reply_to=None):
    # лимит Telegram 4096 символов; берём с запасом, т.к. эмодзи считаются за два
    while text:
        cut = len(text)
        if cut > 2000:
            cut = text.rfind("\n", 0, 2000)
            if cut < 1000:
                cut = 2000
        extra = {}
        if reply_to:
            extra["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
            reply_to = None
        tg("sendMessage", chat_id=chat_id, text=text[:cut], **extra)
        text = text[cut:].lstrip()


