from dotenv import load_dotenv
import os

load_dotenv()

# --- Agent Configuration ---
AGENT_NAME = "Tabris"
LANGUAGE_NAMES = {"es": "Spanish", "en": "English"}

# --- Role → Provider mapping ---
AGENT_ROLES = {
    "general": {
        "description": "general questions, conversation, explanations, anything not code",
        "temperature": 0.7,
        "providers": [
            {"provider": "deepseek",   "model": "deepseek-chat"},
            {"provider": "openrouter", "model": "openai/gpt-oss-120b"},
            {"provider": "openrouter", "model": "z-ai/glm-5.2"},
        ],
    },
    "code": {
        "description": "programming, debugging, scripts, technical code, functions",
        "temperature": 0.2,
        "providers": [
            {"provider": "openrouter", "model": "z-ai/glm-5.2"},
            {"provider": "deepseek",   "model": "deepseek-chat"},
            {"provider": "openrouter", "model": "openai/gpt-oss-120b"},
        ],
    },
    "memory": {
        "description": "background memory distillation, not user-facing",
        "internal": True,   # the system calls this role directly; a user message is never routed to it
        "temperature": 0.0,
        "providers": [
            {"provider": "deepseek",   "model": "deepseek-chat"},
            {"provider": "openrouter", "model": "openai/gpt-oss-120b"},
            {"provider": "openrouter", "model": "z-ai/glm-5.2"},
        ],
    },
    "vision": {
        "description": "a turn carrying an image the model has to look at",
        "internal": True,   # chosen in code when an image is in view; the router only ever sees text
        "temperature": 0.7,
        "timeout": 40,      # a real call with images took 26 seconds against the global ceiling of 15
        "providers": [
            {"provider": "openrouter", "model": "openai/gpt-5-nano"},
            {"provider": "openrouter", "model": "z-ai/glm-5.3-flash"},          # item 35m
            {"provider": "openrouter", "model": "bytedance-seed/seed-1.6-flash"},  # item 35m
        ],
    },
    "router": {
        "description": "classifies user intent into one of the available roles",
        "temperature": 0.0,
        "providers": [
            {"provider": "groq",     "model": "openai/gpt-oss-20b"},
            {"provider": "gemini",   "model": "gemini-3.5-flash-lite"},
            {"provider": "deepseek", "model": "deepseek-chat"},
        ],
    },
}

# --- Memory Configuration ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PERSONA_PATH = os.path.join(BASE_DIR, "prompts", "persona.md")
DATA_DIR = os.getenv("TABRIS_DATA_DIR", os.path.join(BASE_DIR, "data"))
DB_PATH = os.path.join(DATA_DIR, f"{AGENT_NAME.lower()}.db")
CLIENT_ID_PATH = os.path.join(DATA_DIR, f"{AGENT_NAME.lower()}_client_id")
EXPORTS_DIR = os.path.join(DATA_DIR, "exports")
MEMORY_TRIGGER_EXCHANGES = 15
MEMORY_TRIGGER_SECONDS = 1200
MEMORY_MAX_NEW_FACTS = 5
MEMORY_MAX_RETIRE_IDS = 15  # retiring is reversible and bounded to facts already shown to the model; adding is the injection-relevant half
INSTRUCTIONS_WARN_AT = 20   # active instructions per user past which every save writes a warning line (item 35q, D11)

# --- Database Configuration ---
DB_BUSY_TIMEOUT_MS = 5000   # ms a connection waits for a locked DB before failing (0 = fail instantly)
BACKUPS_KEPT = 7            # how many dated copies the backup script keeps before deleting the oldest
PROBE_URL = os.getenv("TABRIS_PROBE_URL", "https://discord.com/api/v10/gateway")  # needs no credentials, and measures the dependency Tabris actually has; overridable so a failure can be forced without editing config
PROBE_TIMEOUT = 10          # seconds the connectivity probe waits before calling the outside unreachable

# --- Account Linking Configuration ---
LINK_CODE_TTL_SECONDS = 300   # how long a channel-linking code stays valid before expiring (5 min)
ACCOUNT_GRACE_DAYS = 14       # days between deactivating an account and deleting its data for good
MESSAGE_RETENTION_DAYS = 30   # days a message is kept before the daily run erases it for good

# --- Conversation Configuration ---
MAX_HISTORY = 30    # number of recent exchanges (user+assistant) sent to the model
HISTORY_MAX_CHARS = 40000   # combined size of that whole window, not of one message: whichever bound runs out first wins, so one bulky turn cannot crowd out the rest of the call
HISTORY_MESSAGE_MAX_CHARS = 10000   # one older message's share of that window when sent to the model; the latest reply is sent whole and what is stored is never cut (35u)
PROVIDER_TIMEOUT = 15   # seconds to wait for a provider before giving up and trying the next fallback
MAX_TOOL_ROUNDS = 10       # safety net: give up if a turn keeps asking for tools instead of answering
MAX_TURN_SEARCHES = 4      # web searches a turn runs before the tools are withdrawn and the model answers with what it has (DEF-22)
MAX_LINK_CORRECTIONS = 2   # times an answer goes back to the model to justify or replace an address, before the net downstream cuts it
MESSAGE_MAX_CHARS = 4000   # reject incoming user messages longer than this (channel-agnostic guard)
MESSAGE_RATE_MAX = 10       # token-bucket capacity: max messages a user can burst
MESSAGE_RATE_SECONDS = 60   # window the bucket refills over (MAX tokens per this many seconds)

# --- Channel Limits ---
DISCORD_MESSAGE_LIMIT = 2000   # hard limit Discord enforces per outgoing message; longer replies are split

# --- Image Configuration ---
IMAGE_MAX_COUNT = 3   # the floor of the vision roster, so a fallback can serve whatever the primary accepted
IMAGE_MAX_BYTES = 5 * 1024 * 1024   # one provider caps a whole request at 20 MB and base64 inflates by a third
IMAGE_DOWNLOAD_MAX_BYTES = 10 * 1024 * 1024   # announced 10 MB free-account limit (unverified); MiB avoids rounding at the limit
IMAGE_MAX_SIDE = 2048   # vision models downscale to about this, so a longer side only costs bytes
IMAGE_JPEG_QUALITY = 85   # fixed quality for reduced images

# --- Search Configuration ---
SEARCH_PROVIDERS = ["tavily", "duckduckgo"]   # ordered; search() tries each in turn, falls through on failure
WEB_FETCH_MAX_REDIRECTS = 5   # hops web_fetch will follow; every one is re-checked, so the cap only bounds the walk
SEARCH_TEXT_MAX_CHARS = 4000   # page text kept per result; measured: the answer sat within the first 1072 of five TRM pages
SEARCH_TEXT_RESULTS = 3   # results per search that carry page text; the rest arrive as the snippets they always were
SEARCH_TEXT_BUDGET = 16000   # page text one turn may carry in total; spent, later searches fall back to snippets

# --- Transcription Configuration ---
TRANSCRIBE_PROVIDERS = ["groq"]   # ordered; transcribe() tries each in turn, falls through on failure
TRANSCRIBE_MODEL = "whisper-large-v3-turbo"
AUDIO_MAX_SECONDS = 240   # reject a voice message longer than this before downloading or transcribing it
AUDIO_SILENCE_MIN_SECONDS = 2   # a recording shorter than this carries too little signal to judge its density
AUDIO_MIN_CHARS_PER_SECOND = 3   # from here up, a transcript thinner than this is a stock phrase written over silence

# --- API Keys ---
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")

# --- Logging Configuration ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
