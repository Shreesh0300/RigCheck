import os
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

# Load environment variables from .env
load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = os.getenv("MONGODB_DB_NAME", "rigcheck_db")

client = None
db = None
_activity_collection = None
_ai_history_collection = None
_feedback_events_collection = None
_feedback_profiles_collection = None

def get_database():
    """Returns the async MongoDB database instance."""
    global client, db
    if db is None:
        if not MONGODB_URI or MONGODB_URI == "your_connection_string_here":
            raise RuntimeError("MONGODB_URI is not configured in .env")
        client = AsyncIOMotorClient(MONGODB_URI)
        db = client[DB_NAME]
    return db


async def get_activity_collection():
    """Use the collection only after MongoDB confirms its uniqueness constraint."""
    global _activity_collection
    if _activity_collection is None:
        collection = get_database()["user_game_activity"]
        await collection.create_index([("user_id", 1), ("appid", 1)], unique=True)
        _activity_collection = collection
    return _activity_collection


async def get_ai_history_collection():
    """Returns the user_ai_history collection with compound index on user_id and timestamp."""
    global _ai_history_collection
    if _ai_history_collection is None:
        database = get_database()
        if isinstance(database, dict):
            if "user_ai_history" not in database:
                return None
            collection = database["user_ai_history"]
        else:
            collection = database["user_ai_history"]
        await collection.create_index([("user_id", 1), ("timestamp", -1)])
        _ai_history_collection = collection
    return _ai_history_collection


async def get_feedback_events_collection():
    """Returns the user_feedback_events collection with indexes for deduplication and recent lookup."""
    global _feedback_events_collection
    if _feedback_events_collection is None:
        database = get_database()
        if isinstance(database, dict):
            if "user_feedback_events" not in database:
                return None
            collection = database["user_feedback_events"]
        else:
            collection = database["user_feedback_events"]
        await collection.create_index([("user_id", 1), ("appid", 1), ("event_type", 1)])
        await collection.create_index([("user_id", 1), ("timestamp", -1)])
        _feedback_events_collection = collection
    return _feedback_events_collection


async def get_feedback_profiles_collection():
    """Returns the user_feedback_profiles collection with a unique index per user_id."""
    global _feedback_profiles_collection
    if _feedback_profiles_collection is None:
        database = get_database()
        if isinstance(database, dict):
            if "user_feedback_profiles" not in database:
                return None
            collection = database["user_feedback_profiles"]
        else:
            collection = database["user_feedback_profiles"]
        await collection.create_index("user_id", unique=True)
        _feedback_profiles_collection = collection
    return _feedback_profiles_collection

async def init_db():
    """Initialize authentication and activity indexes."""
    warnings = []
    try:
        database = get_database()
        users_col = database["users"]
        # Use partialFilterExpression so documents with null/absent values are NEVER indexed or conflicted
        for field in ("email", "google_id", "steam_id"):
            try:
                await users_col.create_index(
                    field,
                    unique=True,
                    partialFilterExpression={field: {"$type": "string"}}
                )
            except Exception as e:
                warnings.append(f"users.{field}: {type(e).__name__}")

        sessions_col = database["sessions"]
        try:
            await sessions_col.create_index("token", unique=True)
        except Exception as e:
            warnings.append(f"sessions.token: {type(e).__name__}")

        for label, init_fn in (
            ("activity", get_activity_collection),
            ("ai_history", get_ai_history_collection),
            ("feedback_events", get_feedback_events_collection),
            ("feedback_profiles", get_feedback_profiles_collection),
        ):
            try:
                await init_fn()
            except Exception as e:
                warnings.append(f"{label}: {type(e).__name__}")

        if warnings:
            print(f"[MongoDB] Warning: Index initialization incomplete ({', '.join(warnings)}).")
        else:
            print("[MongoDB] Authentication and activity indexes initialized.")
    except Exception as e:
        print(f"[MongoDB] Warning: Failed to initialize indexes ({type(e).__name__}).")

async def close_db():
    """Closes the MongoDB connection."""
    global client, db, _activity_collection, _ai_history_collection, _feedback_events_collection, _feedback_profiles_collection
    if client:
        client.close()
        client = None
        db = None
        _activity_collection = None
        _ai_history_collection = None
        _feedback_events_collection = None
        _feedback_profiles_collection = None
