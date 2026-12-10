import os

# Keep tests off the real Supabase project in .env: load_dotenv() never overrides a set variable.
for _name in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "CHAT_DB_URL", "DEMO_PASSWORD", "AUTH_SECRET", "GENBI_FALLBACKS", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
    os.environ[_name] = ""
