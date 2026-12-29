"""
Main Flask Application

Context-Aware Real-Time Cyberbullying Detection System

Research Notes:
- Flask-SocketIO enables real-time bidirectional communication
- Why real-time interception:
  * Messages analyzed BEFORE delivery
  * Immediate feedback to sender
  * Prevents harmful content propagation
  * Better UX than post-delivery moderation

Architecture:
- Single Flask server handles HTTP + WebSocket
- Model loaded once at startup (efficiency)
- SQLite for persistent storage
- Event-driven message handling

Enhanced Features:
- User registration
- Friend request system
- Dynamic relationship management
"""

import os
import base64
import logging
from datetime import datetime
from io import BytesIO
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_cors import CORS
from dotenv import load_dotenv
from PIL import Image

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============== PATH CONFIGURATION ==============
BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / 'instance'
UPLOAD_DIR = BASE_DIR / 'uploads'

INSTANCE_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

DATABASE_PATH = INSTANCE_DIR / 'database.db'

logger.info(f"📁 Base directory: {BASE_DIR}")
logger.info(f"📁 Instance directory: {INSTANCE_DIR}")
logger.info(f"📁 Database path: {DATABASE_PATH}")

# ============== FLASK APP CONFIGURATION ==============
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-change-me')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{DATABASE_PATH}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = str(UPLOAD_DIR)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max

logger.info(f"🗄️ Database URI: {app.config['SQLALCHEMY_DATABASE_URI']}")

# Initialize extensions
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# Import after app creation to avoid circular imports
from database import (
    db, init_db, User, Message, FlaggedMessage, Friendship, FriendRequest,
    get_user_contacts, get_conversation, is_friend, get_relationship_status,
    get_pending_requests, send_friend_request, accept_friend_request,
    reject_friend_request, cancel_friend_request, remove_friend,
    check_username_exists, create_user
)
from auth import generate_token, decode_token, token_required, get_user_from_token
from model_loader import load_model
from decision_engine import init_decision_engine, get_decision_engine, ModerationAction, ModerationResult

# Connected users tracking
connected_users = {}  # {user_id: sid}


# ============== STARTUP ==============

def initialize_app():
    """Initialize all components at startup"""
    logger.info("🚀 Starting application initialization...")

    # Initialize database
    init_db(app)

    # Load AI model
    logger.info("🤖 Loading AI model (this may take a minute)...")
    load_model(os.getenv('MODEL_NAME', 'cardiffnlp/twitter-roberta-base-offensive'))

    # Initialize decision engine
    init_decision_engine()

    logger.info("✅ Application initialized successfully!")


# ============== HTTP ROUTES ==============

@app.route('/')
def index():
    """Redirect to login page"""
    return render_template('login.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    """Handle user registration"""
    if request.method == 'GET':
        return render_template('signup.html')

    # POST - handle registration
    data = request.get_json()
    username = data.get('username', '').strip()
    display_name = data.get('display_name', '').strip()
    password = data.get('password', '')
    confirm_password = data.get('confirm_password', '')

    # Validation
    if not username or not display_name or not password:
        return jsonify({'error': 'All fields are required'}), 400

    if password != confirm_password:
        return jsonify({'error': 'Passwords do not match'}), 400

    if len(username) < 3:
        return jsonify({'error': 'Username must be at least 3 characters'}), 400

    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400

    # Create user
    success, result = create_user(username, display_name, password)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"✅ New user registered: {username}")

    return jsonify({
        'message': 'Registration successful',
        'username': result.username
    })


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Handle login page and authentication"""
    if request.method == 'GET':
        return render_template('login.html')

    # POST - handle login
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    password = data.get('password', '')
    language_mode = data.get('language_mode', 'english')

    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400

    # Find user
    user = User.query.filter_by(username=username).first()

    if not user or not user.check_password(password):
        return jsonify({'error': 'Invalid credentials'}), 401

    # Update online status
    user.is_online = True
    user.last_seen = datetime.utcnow()
    db.session.commit()

    # Generate token
    token = generate_token(user.id, user.username)

    logger.info(f"✅ User logged in: {username}")

    return jsonify({
        'token': token,
        'user_id': user.id,
        'username': user.username,
        'display_name': user.display_name,
        'language_mode': language_mode
    })


@app.route('/chat')
def chat():
    """Render chat page"""
    return render_template('chat.html')


@app.route('/admin')
def admin():
    """Render admin dashboard"""
    return render_template('admin.html')


# ============== USER & CONTACTS API ==============

@app.route('/api/contacts')
@token_required
def get_contacts(current_user):
    """Get list of contacts with relationship status"""
    contacts = get_user_contacts(current_user.id)
    pending = get_pending_requests(current_user.id)

    return jsonify({
        'contacts': contacts,
        'pending_requests': pending
    })


@app.route('/api/user/<int:user_id>')
@token_required
def get_user_info(current_user, user_id):
    """Get user profile information"""
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    relationship = get_relationship_status(current_user.id, user_id)

    return jsonify({
        'user': user.to_dict(),
        'relationship': relationship
    })


@app.route('/api/messages/<int:contact_id>')
@token_required
def get_messages(current_user, contact_id):
    """Get conversation with specific contact"""
    messages = get_conversation(current_user.id, contact_id)

    return jsonify({
        'messages': [msg.to_dict(current_user.id) for msg in messages]
    })


# ============== FRIEND REQUEST API ==============

@app.route('/api/friend-request/send', methods=['POST'])
@token_required
def send_request(current_user):
    """Send a friend request"""
    data = request.get_json()
    receiver_id = data.get('receiver_id')

    if not receiver_id:
        return jsonify({'error': 'Receiver ID required'}), 400

    if receiver_id == current_user.id:
        return jsonify({'error': 'Cannot send request to yourself'}), 400

    success, result = send_friend_request(current_user.id, receiver_id)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"📤 Friend request sent: {current_user.username} -> User {receiver_id}")

    # Notify receiver via WebSocket if online
    if receiver_id in connected_users:
        socketio.emit('friend_request_received', {
            'request': result.to_dict(),
            'from_user': current_user.to_dict()
        }, room=f'user_{receiver_id}')

    return jsonify({
        'message': 'Friend request sent',
        'request': result.to_dict()
    })


@app.route('/api/friend-request/accept', methods=['POST'])
@token_required
def accept_request(current_user):
    """Accept a friend request"""
    data = request.get_json()
    request_id = data.get('request_id')

    if not request_id:
        return jsonify({'error': 'Request ID required'}), 400

    # Get request first to notify sender
    friend_request = FriendRequest.query.get(request_id)
    if not friend_request:
        return jsonify({'error': 'Request not found'}), 404

    sender_id = friend_request.sender_id

    success, result = accept_friend_request(request_id, current_user.id)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"✅ Friend request accepted: User {sender_id} <-> {current_user.username}")

    # Notify sender via WebSocket if online
    if sender_id in connected_users:
        socketio.emit('friend_request_accepted', {
            'by_user': current_user.to_dict()
        }, room=f'user_{sender_id}')

    return jsonify({
        'message': 'Friend request accepted',
        'friend_id': sender_id
    })


@app.route('/api/friend-request/reject', methods=['POST'])
@token_required
def reject_request(current_user):
    """Reject a friend request"""
    data = request.get_json()
    request_id = data.get('request_id')

    if not request_id:
        return jsonify({'error': 'Request ID required'}), 400

    success, result = reject_friend_request(request_id, current_user.id)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"❌ Friend request rejected by {current_user.username}")

    return jsonify({'message': 'Friend request rejected'})


@app.route('/api/friend-request/cancel', methods=['POST'])
@token_required
def cancel_request(current_user):
    """Cancel a sent friend request"""
    data = request.get_json()
    request_id = data.get('request_id')

    if not request_id:
        return jsonify({'error': 'Request ID required'}), 400

    success, result = cancel_friend_request(request_id, current_user.id)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"🚫 Friend request cancelled by {current_user.username}")

    return jsonify({'message': 'Friend request cancelled'})


@app.route('/api/friend/remove', methods=['POST'])
@token_required
def unfriend(current_user):
    """Remove a friend"""
    data = request.get_json()
    friend_id = data.get('friend_id')

    if not friend_id:
        return jsonify({'error': 'Friend ID required'}), 400

    success, result = remove_friend(current_user.id, friend_id)

    if not success:
        return jsonify({'error': result}), 400

    logger.info(f"👋 Unfriended: {current_user.username} removed User {friend_id}")

    # Notify the other user if online
    if friend_id in connected_users:
        socketio.emit('friend_removed', {
            'by_user_id': current_user.id
        }, room=f'user_{friend_id}')

    return jsonify({'message': 'Friend removed'})


# ============== ADMIN API ==============

@app.route('/api/stats')
def get_stats():
    """Get statistics for admin dashboard"""
    total_messages = Message.query.count()
    offensive_messages = Message.query.filter_by(is_offensive=True).count()
    blocked_messages = Message.query.filter_by(moderation_action='blocked').count()
    nudged_messages = Message.query.filter_by(moderation_action='nudged').count()
    safe_messages = Message.query.filter_by(moderation_action='safe').count()
    delivered_messages = Message.query.filter_by(delivered=True).count()

    total_users = User.query.count()
    total_friendships = Friendship.query.count() // 2  # Divide by 2 since bidirectional
    pending_requests = FriendRequest.query.filter_by(status='pending').count()

    # Get recent flagged messages
    recent_flagged = FlaggedMessage.query.order_by(
        FlaggedMessage.flagged_at.desc()
    ).limit(10).all()

    return jsonify({
        'total_messages': total_messages,
        'offensive_messages': offensive_messages,
        'blocked_messages': blocked_messages,
        'nudged_messages': nudged_messages,
        'safe_messages': safe_messages,
        'delivered_messages': delivered_messages,
        'total_users': total_users,
        'total_friendships': total_friendships,
        'pending_requests': pending_requests,
        'recent_flagged': [{
            'id': f.id,
            'message_content': f.message.content[:100] if f.message else 'N/A',
            'action': f.action_taken,
            'time': f.flagged_at.isoformat()
        } for f in recent_flagged]
    })


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """Serve uploaded files"""
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ============== WEBSOCKET HANDLERS ==============

@socketio.on('connect')
def handle_connect():
    """Handle client connection"""
    logger.info(f"🔌 Client connected: {request.sid}")


@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection"""
    user_id = None
    for uid, sid in connected_users.items():
        if sid == request.sid:
            user_id = uid
            break

    if user_id:
        del connected_users[user_id]
        # Update user offline status
        user = User.query.get(user_id)
        if user:
            user.is_online = False
            user.last_seen = datetime.utcnow()
            db.session.commit()
        logger.info(f"🔌 User {user_id} disconnected")
    else:
        logger.info(f"🔌 Client disconnected: {request.sid}")


@socketio.on('authenticate')
def handle_authenticate(data):
    """Authenticate WebSocket connection"""
    token = data.get('token')
    if not token:
        emit('auth_error', {'error': 'Token required'})
        return

    user = get_user_from_token(token)
    if not user:
        emit('auth_error', {'error': 'Invalid token'})
        return

    # Store connection
    connected_users[user.id] = request.sid

    # Update online status
    user.is_online = True
    user.last_seen = datetime.utcnow()
    db.session.commit()

    # Join user's personal room
    join_room(f'user_{user.id}')

    # Get pending requests count
    pending = get_pending_requests(user.id)

    logger.info(f"✅ User authenticated: {user.username} (ID: {user.id})")
    emit('authenticated', {
        'user_id': user.id,
        'username': user.username,
        'display_name': user.display_name,
        'pending_requests': pending
    })


@socketio.on('send_message')
def handle_send_message(data):
    """Handle incoming message - core moderation logic"""
    logger.info(f"📨 Received message: {data}")

    # Authenticate
    token = data.get('token')
    user = get_user_from_token(token)
    if not user:
        emit('error', {'error': 'Authentication required'})
        return

    receiver_id = data.get('receiver_id')
    content = data.get('content', '').strip()
    language_mode = data.get('language_mode', 'english')

    if not content:
        emit('error', {'error': 'Message content required'})
        return

    if not receiver_id:
        emit('error', {'error': 'Receiver required'})
        return

    # Get decision engine and analyze message
    engine = get_decision_engine()
    result = engine.analyze_message(
        text=content,
        sender_id=user.id,
        receiver_id=receiver_id,
        language_mode=language_mode
    )

    logger.info(f"🎯 Moderation result: {result.action.value}")

    # Handle based on action
    if result.action == ModerationAction.SAFE:
        # Message is safe - deliver immediately
        message = engine.record_message(
            sender_id=user.id,
            receiver_id=receiver_id,
            content=content,
            moderation_result=result,
            language_mode=language_mode,
            delivered=True
        )

        # Confirm to sender
        emit('message_sent', {
            'message_id': message.id,
            'content': content,
            'receiver_id': receiver_id,
            'timestamp': message.created_at.isoformat(),
            'status': 'delivered'
        })

        # Deliver to receiver if online
        if receiver_id in connected_users:
            socketio.emit('new_message', {
                'message_id': message.id,
                'sender_id': user.id,
                'sender_name': user.display_name,
                'content': content,
                'timestamp': message.created_at.isoformat()
            }, room=f'user_{receiver_id}')

    elif result.action == ModerationAction.NUDGE:
        # Offensive + Friend - ask for confirmation
        message = engine.record_message(
            sender_id=user.id,
            receiver_id=receiver_id,
            content=content,
            moderation_result=result,
            language_mode=language_mode,
            delivered=False
        )

        emit('nudge_warning', {
            'message_id': message.id,
            'content': content,
            'receiver_id': receiver_id,
            'warning': result.reason,
            'confidence': result.confidence
        })

    elif result.action == ModerationAction.BLOCK:
        # Offensive + Stranger - block message
        message = engine.record_message(
            sender_id=user.id,
            receiver_id=receiver_id,
            content=content,
            moderation_result=result,
            language_mode=language_mode,
            delivered=False
        )

        emit('message_blocked', {
            'message_id': message.id,
            'reason': result.reason,
            'confidence': result.confidence
        })


@socketio.on('confirm_nudge')
def handle_confirm_nudge(data):
    """Handle user confirming to send nudged message"""
    token = data.get('token')
    user = get_user_from_token(token)
    if not user:
        emit('error', {'error': 'Authentication required'})
        return

    message_id = data.get('message_id')
    action = data.get('action')

    message = db.session.get(Message, message_id)
    if not message or message.sender_id != user.id:
        emit('error', {'error': 'Message not found'})
        return

    if action == 'send':
        # User confirms sending
        message.delivered = True
        db.session.commit()

        logger.info(f"✅ Nudged message {message_id} confirmed by user")

        # Confirm to sender
        emit('message_sent', {
            'message_id': message.id,
            'content': message.content,
            'receiver_id': message.receiver_id,
            'timestamp': message.created_at.isoformat(),
            'status': 'delivered'
        })

        # Deliver to receiver
        if message.receiver_id in connected_users:
            socketio.emit('new_message', {
                'message_id': message.id,
                'sender_id': user.id,
                'sender_name': user.display_name,
                'content': message.content,
                'timestamp': message.created_at.isoformat()
            }, room=f'user_{message.receiver_id}')

    else:  # cancel
        logger.info(f"❌ Nudged message {message_id} cancelled by user")
        emit('message_cancelled', {'message_id': message_id})


@socketio.on('send_image')
def handle_send_image(data):
    """Handle image message with OCR"""
    logger.info("📷 Received image message")

    token = data.get('token')
    user = get_user_from_token(token)
    if not user:
        emit('error', {'error': 'Authentication required'})
        return

    receiver_id = data.get('receiver_id')
    image_data = data.get('image_data')
    language_mode = data.get('language_mode', 'english')

    if not image_data or not receiver_id:
        emit('error', {'error': 'Image and receiver required'})
        return

    try:
        # Decode base64 image
        if ',' in image_data:
            image_data = image_data.split(',')[1]

        image_bytes = base64.b64decode(image_data)
        image = Image.open(BytesIO(image_bytes))

        # Extract text using OCR
        extracted_text = extract_text_from_image(image)
        logger.info(f"📝 OCR extracted: {extracted_text[:100] if extracted_text else 'No text'}")

        # Analyze extracted text
        engine = get_decision_engine()

        if extracted_text and extracted_text.strip():
            result = engine.analyze_message(
                text=extracted_text,
                sender_id=user.id,
                receiver_id=receiver_id,
                language_mode=language_mode
            )
        else:
            # No text in image - treat as safe
            result = ModerationResult(
                action=ModerationAction.SAFE,
                is_offensive=False,
                confidence=1.0,
                reason="No text detected in image"
            )

        # Save image
        filename = f"{user.id}_{receiver_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.png"

        if result.action == ModerationAction.BLOCK:
            # Blur the image before saving
            from PIL import ImageFilter
            blurred = image.filter(ImageFilter.GaussianBlur(radius=20))
            blurred.save(os.path.join(app.config['UPLOAD_FOLDER'], f"blurred_{filename}"))
            filename = f"blurred_{filename}"
        else:
            image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

        # Record and handle based on action
        if result.action == ModerationAction.SAFE:
            message = engine.record_message(
                sender_id=user.id,
                receiver_id=receiver_id,
                content=extracted_text or '[Image]',
                moderation_result=result,
                language_mode=language_mode,
                content_type='image',
                image_path=filename,
                delivered=True
            )

            emit('message_sent', {
                'message_id': message.id,
                'content': '[Image]',
                'image_path': f'/uploads/{filename}',
                'receiver_id': receiver_id,
                'timestamp': message.created_at.isoformat(),
                'status': 'delivered'
            })

            if receiver_id in connected_users:
                socketio.emit('new_message', {
                    'message_id': message.id,
                    'sender_id': user.id,
                    'sender_name': user.display_name,
                    'content': '[Image]',
                    'image_path': f'/uploads/{filename}',
                    'timestamp': message.created_at.isoformat()
                }, room=f'user_{receiver_id}')

        elif result.action == ModerationAction.NUDGE:
            message = engine.record_message(
                sender_id=user.id,
                receiver_id=receiver_id,
                content=extracted_text or '[Image]',
                moderation_result=result,
                language_mode=language_mode,
                content_type='image',
                image_path=filename,
                delivered=False
            )

            emit('nudge_warning', {
                'message_id': message.id,
                'content': f'[Image with text: {extracted_text[:50]}...]' if extracted_text else '[Image]',
                'receiver_id': receiver_id,
                'warning': result.reason,
                'confidence': result.confidence,
                'is_image': True
            })

        elif result.action == ModerationAction.BLOCK:
            message = engine.record_message(
                sender_id=user.id,
                receiver_id=receiver_id,
                content=extracted_text or '[Image]',
                moderation_result=result,
                language_mode=language_mode,
                content_type='image',
                image_path=filename,
                delivered=False
            )

            emit('message_blocked', {
                'message_id': message.id,
                'reason': 'Image blocked: ' + result.reason,
                'confidence': result.confidence
            })

    except Exception as e:
        logger.error(f"❌ Error processing image: {e}")
        emit('error', {'error': f'Error processing image: {str(e)}'})


def extract_text_from_image(image):
    """Extract text from image using OCR (pytesseract)"""
    try:
        import pytesseract

        if image.mode != 'RGB':
            image = image.convert('RGB')

        text = pytesseract.image_to_string(image)
        return text.strip()

    except Exception as e:
        logger.warning(f"⚠️ OCR failed: {e}")
        return ""


# ============== MAIN ==============

if __name__ == '__main__':
    initialize_app()

    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', 5001))

    logger.info(f"🌐 Starting server on http://{host}:{port}")
    logger.info("📝 Sample users: alice, bob, charlie, david, emma (password: password123)")
    logger.info("👥 alice ↔ bob: Friends | bob ↔ david: Friends")
    logger.info("📨 emma → alice: Pending friend request")

    socketio.run(app, host=host, port=port, debug=True)
