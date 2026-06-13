import os
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
import google.generativeai as genai
from dotenv import load_dotenv
import database as db_module

load_dotenv()

# Setup Google Gemini API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
else:
    print("Warning: GEMINI_API_KEY is not configured in environment variables.")

# Initialize SQLite database
db_module.init_db()

app = FastAPI(
    title="AskFirst AI Engine",
    description="FastAPI service with multiple threads and cross-thread LLM Universal Memory"
)

# --- Pydantic Schemas ---

class ThreadCreate(BaseModel):
    title: str

class ThreadResponse(BaseModel):
    id: int
    title: str
    created_at: float

    class Config:
        from_attributes = True

class MessageCreate(BaseModel):
    content: str

class MessageResponse(BaseModel):
    id: int
    thread_id: int
    role: str
    content: str
    timestamp: float

    class Config:
        from_attributes = True


# --- Universal Memory Context Helper ---

def build_universal_memory(db: Session, current_thread_id: int) -> str:
    """
    Scans SQLAlchemy database for all other discussion threads (ID != current_thread_id)
    and summarizes their interaction history. This gives the Gemini model true cross-thread
    Universal Memory.
    """
    other_threads = db.query(db_module.ChatThread).filter(db_module.ChatThread.id != current_thread_id).all()
    
    if not other_threads:
        return "No past threads recorded. This is the user's first active thread session."

    memory_blocks = []
    memory_blocks.append("--- UNIVERSAL MEMORY TIMELINE ---")
    memory_blocks.append("Below is the factual cross-thread history of your previous discussions with this user:")
    
    for th in other_threads:
        messages = db.query(db_module.ChatMessage).filter(db_module.ChatMessage.thread_id == th.id).order_by(db_module.ChatMessage.timestamp.asc()).all()
        if messages:
            memory_blocks.append(f"\n- Thread Channel: \"{th.title}\" (Thread ID: {th.id})")
            for msg in messages:
                speaker = "User" if msg.role == "user" else "AI"
                memory_blocks.append(f"  * {speaker}: {msg.content.strip()}")
    
    memory_blocks.append("\n--------------------------------")
    memory_blocks.append("CRITICAL: Integrate the above background context seamlessly. If the user refers to facts, definitions, name details, or code snippets from previous chats, use the timeline database above to answer accurately and naturally. Ensure you state that you remember it from their previous channel threads.")
    
    return "\n".join(memory_blocks)


# --- API Routes ---

@app.post("/threads", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
def create_thread(data: ThreadCreate, db: Session = Depends(db_module.get_db)):
    new_thread = db_module.ChatThread(title=data.title)
    db.add(new_thread)
    db.commit()
    db.refresh(new_thread)
    return new_thread

@app.get("/threads", response_model=list[ThreadResponse])
def list_threads(db: Session = Depends(db_module.get_db)):
    return db.query(db_module.ChatThread).order_by(db_module.ChatThread.created_at.desc()).all()

@app.get("/threads/{thread_id}/messages", response_model=list[MessageResponse])
def get_thread_messages(thread_id: int, db: Session = Depends(db_module.get_db)):
    thread = db.query(db_module.ChatThread).filter(db_module.ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return db.query(db_module.ChatMessage).filter(db_module.ChatMessage.thread_id == thread_id).order_by(db_module.ChatMessage.timestamp.asc()).all()

@app.post("/threads/{thread_id}/messages", response_model=MessageResponse)
def send_message(thread_id: int, data: MessageCreate, db: Session = Depends(db_module.get_db)):
    thread = db.query(db_module.ChatThread).filter(db_module.ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    # 1. Save user's message
    user_msg = db_module.ChatMessage(thread_id=thread_id, role="user", content=data.content)
    db.add(user_msg)
    db.commit()

    # 2. Extract current thread chat history for model context
    chats = db.query(db_module.ChatMessage).filter(db_module.ChatMessage.thread_id == thread_id).order_by(db_module.ChatMessage.timestamp.asc()).all()
    formatted_history = []
    
    # We map the SQLAlchemy schema objects strictly into the Google API compatible format
    for chat in chats:
        role_label = "user" if chat.role == "user" else "model"
        formatted_history.append({"role": role_label, "parts": [chat.content]})

    # 3. Compile Universal Memory from other threads
    universal_memory = build_universal_memory(db, thread_id)
    
    # 4. Initialize Gemini model with System Memory instructions
    system_instruction = (
        "You are AskFirst, a modern AI Chat Companion featuring continuous "
        "cross-thread Universal Memory. You remember facts, questions, and insights "
        "even when the user switches or starts new chats.\n\n"
        f"{universal_memory}"
    )

    try:
        model = genai.GenerativeModel(
            model_name="gemini-3.5-flash",
            system_instruction=system_instruction
        )
        
        # 5. Execute Gemini content generation
        # We pass the full history (including the latest user query)
        response = model.generate_content(formatted_history)
        reply = response.text if response.text else "No response generated."
        
    except Exception as e:
        reply = f"Error communicating with Gemini LLM: {str(e)}"

    # 6. Save and commit Model's response message
    model_msg = db_module.ChatMessage(thread_id=thread_id, role="model", content=reply)
    db.add(model_msg)
    db.commit()
    db.refresh(model_msg)

    return model_msg

@app.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_thread(thread_id: int, db: Session = Depends(db_module.get_db)):
    thread = db.query(db_module.ChatThread).filter(db_module.ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    db.delete(thread)
    db.commit()
    return None
