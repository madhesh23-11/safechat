"""
Database Models and Configuration

Research Notes:
- SQLite chosen for simplicity, portability, and zero-configuration setup
- Suitable for academic prototypes and local development
- Supports concurrent reads, single writer (adequate for demo)
- SQLAlchemy ORM provides clean Python interface to SQL operations

Enhanced Features:
- User registration with secure password hashing
- Friend request system (send, accept, reject)
- Dynamic relationship management
- Stranger/Friend status tracking
"""

from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(db.Model):
    """
    User model for authentication and profile management
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    bio = db.Column(db.Text, nullable=True, default='')
    avatar_color = db.Column(db.String(20), default='#128C7E')  # Random color for avatar
    is_online = db.Column(db.Boolean, default=False)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    sent_messages = db.relationship('Message', foreign_keys='Message.sender_id', backref='sender', lazy='dynamic')
    received_messages = db.relationship('Message', foreign_keys='Message.receiver_id', backref='receiver', lazy='dynamic')

    # Friend requests sent and received
    sent_requests = db.relationship('FriendRequest', foreign_keys='FriendRequest.sender_id', backref='sender', lazy='dynamic')
    received_requests = db.relationship('FriendRequest', foreign_keys='FriendRequest.receiver_id', backref='receiver', lazy='dynamic')

    def set_password(self, password):
        """Hash and store password securely"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verify password against stored hash"""
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        """Convert user to dictionary for API responses"""
        return {
            'id': self.id,
            'username': self.username,
            'display_name': self.display_name,
            'bio': self.bio,
            'avatar_color': self.avatar_color,
            'is_online': self.is_online,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'created_at': self.created_at.isoformat()
        }

    def __repr__(self):
        return f'<User {self.username}>'


class FriendRequest(db.Model):
    """
    Friend Request model for managing relationship requests

    Status Flow:
    - pending: Request sent, awaiting response
    - accepted: Request accepted, friendship created
    - rejected: Request declined, remain strangers
    - cancelled: Request withdrawn by sender
    """
    __tablename__ = 'friend_requests'

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    status = db.Column(db.String(20), default='pending', index=True)  # pending, accepted, rejected, cancelled
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Composite unique constraint (one request per pair)
    __table_args__ = (
        db.UniqueConstraint('sender_id', 'receiver_id', name='_sender_receiver_uc'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sender_id': self.sender_id,
            'receiver_id': self.receiver_id,
            'sender_name': self.sender.display_name if self.sender else None,
            'receiver_name': self.receiver.display_name if self.receiver else None,
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }

    def __repr__(self):
        return f'<FriendRequest {self.sender_id} -> {self.receiver_id}: {self.status}>'


class Friendship(db.Model):
    """
    Friendship model for relationship-aware moderation

    Research Notes:
    - Bidirectional friendship (A->B means B->A)
    - Created only when friend request is ACCEPTED
    - Used to determine moderation policy (Block vs Nudge)
    - Core component of context-aware detection system
    """
    __tablename__ = 'friendships'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    friend_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Composite unique constraint
    __table_args__ = (db.UniqueConstraint('user_id', 'friend_id', name='_user_friend_uc'),)

    def __repr__(self):
        return f'<Friendship {self.user_id} <-> {self.friend_id}>'


class Message(db.Model):
    """
    Message model for chat history

    Stores all messages including:
    - Delivered messages
    - Blocked messages (delivered=False)
    - Nudged messages (is_offensive=True, delivered depends on user confirmation)
    """
    __tablename__ = 'messages'

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    content_type = db.Column(db.String(20), default='text')  # 'text' or 'image'
    image_path = db.Column(db.String(255), nullable=True)

    # Moderation fields
    is_offensive = db.Column(db.Boolean, default=False, index=True)
    moderation_action = db.Column(db.String(20), nullable=True)  # 'blocked', 'nudged', 'safe'
    delivered = db.Column(db.Boolean, default=True)

    # Language mode
    language_mode = db.Column(db.String(20), default='english')  # 'english' or 'tanglish'

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self, current_user_id=None):
        """Convert message to dictionary for API responses"""
        # For images, show '[Image]' instead of OCR text
        display_content = '[Image]' if self.content_type == 'image' else self.content

        # Ensure image_path has full URL path
        full_image_path = f'/uploads/{self.image_path}' if self.image_path else None

        return {
            'id': self.id,
            'sender_id': self.sender_id,
            'receiver_id': self.receiver_id,
            'content': display_content,
            'content_type': self.content_type,
            'image_path': full_image_path,
            'timestamp': self.created_at.isoformat(),
            'is_mine': self.sender_id == current_user_id if current_user_id else False
        }

    def __repr__(self):
        return f'<Message {self.id} from {self.sender_id} to {self.receiver_id}>'


class FlaggedMessage(db.Model):
    """
    Flagged messages for admin review and analytics

    Research Notes:
    - Separate table for easy querying and reporting
    - Contains additional metadata for analysis
    - Used in admin dashboard for statistics
    """
    __tablename__ = 'flagged_messages'

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('messages.id'), nullable=False)
    reason = db.Column(db.String(100), nullable=False)  # 'offensive_content'
    action_taken = db.Column(db.String(20), nullable=False)  # 'blocked' or 'nudged'
    flagged_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    # Relationship
    message = db.relationship('Message', backref='flags')

    def __repr__(self):
        return f'<FlaggedMessage {self.id} - {self.action_taken}>'


# ==================== HELPER FUNCTIONS ====================

def init_db(app):
    """
    Initialize database with app context
    Creates all tables and adds sample data for demo
    """
    db.init_app(app)

    with app.app_context():
        # Create all tables
        db.create_all()

        # Check if sample data already exists
        if User.query.count() == 0:
            print("📊 Initializing database with sample data...")
            create_sample_data()
        else:
            print("✅ Database already initialized")


def create_sample_data():
    """
    Create sample users and friendships for immediate demo

    Sample Setup:
    - Alice (User A)
    - Bob (User B - Friend of Alice)
    - Charlie (User C - Stranger to Alice)
    - David, Emma, Frank - Additional users for testing
    """
    import random

    colors = ['#128C7E', '#075E54', '#25D366', '#34B7F1', '#9C27B0', '#E91E63', '#FF5722', '#607D8B']

    try:
        # Create users
        alice = User(
            username='alice',
            display_name='Alice Johnson',
            bio='Software developer | Coffee lover ☕',
            avatar_color=random.choice(colors)
        )
        alice.set_password('password123')

        bob = User(
            username='bob',
            display_name='Bob Smith',
            bio='Tech enthusiast 🚀',
            avatar_color=random.choice(colors)
        )
        bob.set_password('password123')

        charlie = User(
            username='charlie',
            display_name='Charlie Brown',
            bio='Music & Art 🎨',
            avatar_color=random.choice(colors)
        )
        charlie.set_password('password123')

        david = User(
            username='david',
            display_name='David Lee',
            bio='Gamer | Streamer 🎮',
            avatar_color=random.choice(colors)
        )
        david.set_password('password123')

        emma = User(
            username='emma',
            display_name='Emma Wilson',
            bio='Travel blogger ✈️',
            avatar_color=random.choice(colors)
        )
        emma.set_password('password123')

        db.session.add_all([alice, bob, charlie, david, emma])
        db.session.commit()

        # Create friendships (Alice <-> Bob are friends)
        friendship1 = Friendship(user_id=alice.id, friend_id=bob.id)
        friendship2 = Friendship(user_id=bob.id, friend_id=alice.id)

        # Bob <-> David are also friends
        friendship3 = Friendship(user_id=bob.id, friend_id=david.id)
        friendship4 = Friendship(user_id=david.id, friend_id=bob.id)

        db.session.add_all([friendship1, friendship2, friendship3, friendship4])

        # Create a pending friend request (Emma -> Alice)
        pending_request = FriendRequest(
            sender_id=emma.id,
            receiver_id=alice.id,
            status='pending'
        )
        db.session.add(pending_request)

        db.session.commit()

        print("✅ Sample data created:")
        print("   - Users: alice, bob, charlie, david, emma (all password: password123)")
        print("   - alice ↔ bob: Friends")
        print("   - bob ↔ david: Friends")
        print("   - emma → alice: Pending friend request")
        print("   - charlie: Stranger to everyone")

    except Exception as e:
        db.session.rollback()
        print(f"❌ Error creating sample data: {e}")


def is_friend(user_id, other_user_id):
    """
    Check if two users are friends

    Research Notes:
    - Core function for relationship-aware moderation
    - Determines whether to apply Block or Nudge policy
    - O(1) lookup with indexed foreign keys
    """
    friendship = Friendship.query.filter_by(
        user_id=user_id,
        friend_id=other_user_id
    ).first()

    return friendship is not None


def get_relationship_status(user_id, other_user_id):
    """
    Get detailed relationship status between two users

    Returns:
        - 'friend': Already friends
        - 'request_sent': Current user sent a pending request
        - 'request_received': Current user received a pending request
        - 'stranger': No relationship
    """
    # Check if friends
    if is_friend(user_id, other_user_id):
        return 'friend'

    # Check for pending requests
    sent_request = FriendRequest.query.filter_by(
        sender_id=user_id,
        receiver_id=other_user_id,
        status='pending'
    ).first()

    if sent_request:
        return 'request_sent'

    received_request = FriendRequest.query.filter_by(
        sender_id=other_user_id,
        receiver_id=user_id,
        status='pending'
    ).first()

    if received_request:
        return 'request_received'

    return 'stranger'


def get_user_contacts(user_id):
    """
    Get all users except the current user with relationship status

    Returns:
        List of contacts with:
        - User info
        - Relationship status (friend/request_sent/request_received/stranger)
        - Friend request ID (if applicable)
    """
    current_user = User.query.get(user_id)
    all_users = User.query.filter(User.id != user_id).all()

    contacts = []
    for user in all_users:
        relationship = get_relationship_status(user_id, user.id)

        # Get friend request ID if applicable
        request_id = None
        if relationship == 'request_sent':
            req = FriendRequest.query.filter_by(
                sender_id=user_id,
                receiver_id=user.id,
                status='pending'
            ).first()
            request_id = req.id if req else None
        elif relationship == 'request_received':
            req = FriendRequest.query.filter_by(
                sender_id=user.id,
                receiver_id=user_id,
                status='pending'
            ).first()
            request_id = req.id if req else None

        contacts.append({
            'id': user.id,
            'username': user.username,
            'display_name': user.display_name,
            'bio': user.bio,
            'avatar_color': user.avatar_color,
            'is_online': user.is_online,
            'relationship': relationship,
            'is_friend': relationship == 'friend',
            'request_id': request_id
        })

    return contacts


def get_pending_requests(user_id):
    """
    Get all pending friend requests for a user

    Returns:
        Dict with:
        - received: List of pending requests received
        - sent: List of pending requests sent
    """
    received = FriendRequest.query.filter_by(
        receiver_id=user_id,
        status='pending'
    ).all()

    sent = FriendRequest.query.filter_by(
        sender_id=user_id,
        status='pending'
    ).all()

    return {
        'received': [req.to_dict() for req in received],
        'sent': [req.to_dict() for req in sent],
        'received_count': len(received),
        'sent_count': len(sent)
    }


def send_friend_request(sender_id, receiver_id):
    """
    Send a friend request from sender to receiver

    Returns:
        - (True, request) if successful
        - (False, error_message) if failed
    """
    # Check if already friends
    if is_friend(sender_id, receiver_id):
        return (False, "Already friends")

    # Check for existing pending request
    existing = FriendRequest.query.filter(
        db.or_(
            db.and_(
                FriendRequest.sender_id == sender_id,
                FriendRequest.receiver_id == receiver_id,
                FriendRequest.status == 'pending'
            ),
            db.and_(
                FriendRequest.sender_id == receiver_id,
                FriendRequest.receiver_id == sender_id,
                FriendRequest.status == 'pending'
            )
        )
    ).first()

    if existing:
        if existing.sender_id == sender_id:
            return (False, "Request already sent")
        else:
            return (False, "You have a pending request from this user")

    # Create new request
    try:
        request = FriendRequest(
            sender_id=sender_id,
            receiver_id=receiver_id,
            status='pending'
        )
        db.session.add(request)
        db.session.commit()
        return (True, request)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))


def accept_friend_request(request_id, user_id):
    """
    Accept a friend request

    Args:
        request_id: ID of the friend request
        user_id: ID of the user accepting (must be receiver)

    Returns:
        - (True, friendship) if successful
        - (False, error_message) if failed
    """
    request = FriendRequest.query.get(request_id)

    if not request:
        return (False, "Request not found")

    if request.receiver_id != user_id:
        return (False, "You cannot accept this request")

    if request.status != 'pending':
        return (False, f"Request already {request.status}")

    try:
        # Update request status
        request.status = 'accepted'

        # Create bidirectional friendship
        friendship1 = Friendship(user_id=request.sender_id, friend_id=request.receiver_id)
        friendship2 = Friendship(user_id=request.receiver_id, friend_id=request.sender_id)

        db.session.add_all([friendship1, friendship2])
        db.session.commit()

        return (True, friendship1)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))


def reject_friend_request(request_id, user_id):
    """
    Reject a friend request

    Args:
        request_id: ID of the friend request
        user_id: ID of the user rejecting (must be receiver)

    Returns:
        - (True, None) if successful
        - (False, error_message) if failed
    """
    request = FriendRequest.query.get(request_id)

    if not request:
        return (False, "Request not found")

    if request.receiver_id != user_id:
        return (False, "You cannot reject this request")

    if request.status != 'pending':
        return (False, f"Request already {request.status}")

    try:
        request.status = 'rejected'
        db.session.commit()
        return (True, None)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))


def cancel_friend_request(request_id, user_id):
    """
    Cancel a friend request (by sender)

    Args:
        request_id: ID of the friend request
        user_id: ID of the user cancelling (must be sender)

    Returns:
        - (True, None) if successful
        - (False, error_message) if failed
    """
    request = FriendRequest.query.get(request_id)

    if not request:
        return (False, "Request not found")

    if request.sender_id != user_id:
        return (False, "You cannot cancel this request")

    if request.status != 'pending':
        return (False, f"Request already {request.status}")

    try:
        request.status = 'cancelled'
        db.session.commit()
        return (True, None)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))


def remove_friend(user_id, friend_id):
    """
    Remove a friend (unfriend)

    Args:
        user_id: Current user ID
        friend_id: Friend to remove

    Returns:
        - (True, None) if successful
        - (False, error_message) if failed
    """
    if not is_friend(user_id, friend_id):
        return (False, "Not friends")

    try:
        # Remove both friendship entries
        Friendship.query.filter_by(user_id=user_id, friend_id=friend_id).delete()
        Friendship.query.filter_by(user_id=friend_id, friend_id=user_id).delete()
        db.session.commit()
        return (True, None)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))


def get_conversation(user1_id, user2_id, limit=50):
    """
    Retrieve conversation between two users
    Only returns delivered messages
    """
    messages = Message.query.filter(
        db.or_(
            db.and_(Message.sender_id == user1_id, Message.receiver_id == user2_id),
            db.and_(Message.sender_id == user2_id, Message.receiver_id == user1_id)
        ),
        Message.delivered == True
    ).order_by(Message.created_at.asc()).limit(limit).all()

    return messages


def check_username_exists(username):
    """
    Check if username already exists
    """
    return User.query.filter_by(username=username.lower()).first() is not None


def create_user(username, display_name, password):
    """
    Create a new user

    Returns:
        - (True, user) if successful
        - (False, error_message) if failed
    """
    import random
    colors = ['#128C7E', '#075E54', '#25D366', '#34B7F1', '#9C27B0', '#E91E63', '#FF5722', '#607D8B']

    username = username.lower().strip()

    if check_username_exists(username):
        return (False, "Username already exists")

    if len(username) < 3:
        return (False, "Username must be at least 3 characters")

    if len(password) < 6:
        return (False, "Password must be at least 6 characters")

    try:
        user = User(
            username=username,
            display_name=display_name.strip(),
            avatar_color=random.choice(colors)
        )
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        return (True, user)
    except Exception as e:
        db.session.rollback()
        return (False, str(e))
