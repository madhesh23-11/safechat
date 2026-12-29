"""
Authentication Module

Research Notes:
- JWT (JSON Web Tokens) used for stateless authentication
- Lightweight alternative to session-based auth
- Token contains user ID, expiry time
- Suitable for real-time WebSocket authentication
"""

import jwt
from datetime import datetime, timedelta
from functools import wraps
from flask import request, jsonify, current_app
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def generate_token(user_id: int, username: str) -> str:
    """
    Generate JWT token for authenticated user

    Args:
        user_id: Database user ID
        username: Username for display

    Returns:
        JWT token string
    """
    payload = {
        'user_id': user_id,
        'username': username,
        'exp': datetime.utcnow() + timedelta(hours=24),  # 24 hour expiry
        'iat': datetime.utcnow()
    }

    token = jwt.encode(
        payload,
        current_app.config['SECRET_KEY'],
        algorithm='HS256'
    )

    logger.info(f"🔐 Token generated for user: {username}")
    return token


def decode_token(token: str) -> dict:
    """
    Decode and validate JWT token

    Args:
        token: JWT token string

    Returns:
        Decoded payload dict or None if invalid
    """
    try:
        payload = jwt.decode(
            token,
            current_app.config['SECRET_KEY'],
            algorithms=['HS256']
        )
        return payload
    except jwt.ExpiredSignatureError:
        logger.warning("⚠️ Token expired")
        return None
    except jwt.InvalidTokenError as e:
        logger.warning(f"⚠️ Invalid token: {e}")
        return None


def token_required(f):
    """
    Decorator for routes requiring authentication

    Usage:
        @app.route('/protected')
        @token_required
        def protected_route(current_user):
            ...
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None

        # Get token from header
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                token = auth_header.split(" ")[1]  # "Bearer <token>"
            except IndexError:
                return jsonify({'error': 'Invalid token format'}), 401

        # Get token from query param (for WebSocket)
        if not token:
            token = request.args.get('token')

        if not token:
            return jsonify({'error': 'Token is missing'}), 401

        # Decode token
        payload = decode_token(token)
        if not payload:
            return jsonify({'error': 'Token is invalid or expired'}), 401

        # Import here to avoid circular imports
        from database import User
        current_user = User.query.get(payload['user_id'])

        if not current_user:
            return jsonify({'error': 'User not found'}), 401

        return f(current_user, *args, **kwargs)

    return decorated


def get_user_from_token(token: str):
    """
    Get user object from token (for WebSocket handlers)

    Args:
        token: JWT token string

    Returns:
        User object or None
    """
    payload = decode_token(token)
    if not payload:
        return None

    from database import User
    return User.query.get(payload['user_id'])
