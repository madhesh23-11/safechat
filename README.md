# 🛡️ Context-Aware Real-Time Cyberbullying Detection System

A WhatsApp-like real-time chat application with AI-powered cyberbullying detection for English and Tanglish conversations.

## 📚 Research Overview

### Core Objective
Build a real-time chat system that:
1. **Detects offensive messages BEFORE delivery**
2. **Supports English and Tanglish** (Tamil written in English script)
3. **Uses relationship-aware moderation** (Friend vs Stranger)
4. **Applies intelligent Block or Nudge logic**
5. **Works in real-time** using WebSocket technology

### Why This Approach?

#### 🤖 AI Model: RoBERTa
- **Model**: `cardiffnlp/twitter-roberta-base-offensive`
- **Why chosen**:
  - State-of-the-art performance on social media text
  - Handles informal language, slang, and abbreviations
  - Pre-trained on Twitter data (similar to chat messages)
  - Lightweight enough to run on CPU
  - No external API dependency

#### 👥 Relationship-Aware Moderation
- **Problem**: Traditional systems treat all messages equally
- **Solution**: Context matters - friends may use playful banter
- **Implementation**:
  - **Strangers**: Strict policy → Block offensive content
  - **Friends**: Lenient policy → Nudge with confirmation option

#### ⚡ Real-Time Interception
- **Why**: Prevent harm before it occurs
- **How**: WebSocket-based message interception before delivery
- **Benefit**: Recipient never sees harmful content

#### 🗄️ SQLite Database
- **Why chosen**:
  - Zero-configuration setup
  - Portable (single file)
  - Perfect for prototypes and academic projects
  - No external database server needed

---

## 🏗️ Architecture

┌─────────────────────────────────────────────────────────────────┐
│ CLIENT (Browser) │
│ ┌─────────────┐ ┌─────────────┐ ┌─────────────────────────┐ │
│ │ Login Page │ │ Chat UI │ │ Admin Dashboard │ │
│ └─────────────┘ └─────────────┘ └─────────────────────────┘ │
└─────────────────────────┬───────────────────────────────────────┘
│ WebSocket + HTTP
▼
┌─────────────────────────────────────────────────────────────────┐
│ SERVER (Flask + SocketIO) │
│ ┌─────────────┐ ┌─────────────┐ ┌─────────────────────────┐ │
│ │ Auth (JWT) │ │ Chat Logic │ │ Admin API │ │
│ └─────────────┘ └──────┬──────┘ └─────────────────────────┘ │
│ │ │
│ ▼ │
│ ┌───────────────────────────────────────────────────────────┐ │
│ │ Decision Engine │ │
│ │ ┌─────────────────┐ ┌─────────────────────────────────┐ │ │
│ │ │ AI Classifier │ │ Relationship Check (DB Query) │ │ │
│ │ │ (RoBERTa) │ │ Friend? → Nudge │ │ │
│ │ │ │ │ Stranger? → Block │ │ │
│ │ └─────────────────┘ └─────────────────────────────────┘ │ │
│ └───────────────────────────────────────────────────────────┘ │
│ │ │
│ ▼ │
│ ┌───────────────────────────────────────────────────────────┐ │
│ │ SQLite Database │ │
│ │ users │ friendships │ messages │ flagged_messages │ │
│ └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘


---

## 🚀 Quick Start

### Prerequisites

1. **Python 3.11+** - [Download](https://www.python.org/downloads/)
2. **Tesseract OCR** (for image text extraction):
   - **Windows**: [Download installer](https://github.com/UB-Mannheim/tesseract/wiki)
   - **macOS**: `brew install tesseract`
   - **Linux**: `sudo apt-get install tesseract-ocr`

### Installation

```bash
# 1. Clone or create project folder
mkdir cyberbullying-detection
cd cyberbullying-detection

# 2. Create virtual environment
python -m venv venv

# 3. Activate virtual environment
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Run the application
python app.py
