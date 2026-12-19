#!/usr/bin/env python3
"""
Seed initial roles into the database, and optionally make a user an admin.

    python db-init/seed_roles.py
    python db-init/seed_roles.py --admin <username>

Safe to run more than once. Run it after `flask db upgrade`.
"""

import argparse
import logging
import os
import sys

# allow running as a script from the project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db
from app.models import Role, User

# Configure logging for standalone script
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

ROLES = [
    {'name': 'admin', 'description': 'Full system access'},
    {'name': 'inventory', 'description': 'Can manage inventory items and listings'}
]

def seed_roles():
    for role_data in ROLES:
        if Role.query.filter_by(name=role_data['name']).first():
            logger.info(f"Role already exists: {role_data['name']}")
        else:
            db.session.add(Role(**role_data))
            logger.info(f"Created role: {role_data['name']}")
    db.session.commit()

def make_admin(username):
    user = User.query.filter_by(username=username).first()
    if not user:
        logger.error(f"User '{username}' not found. Register the account first.")
        return False

    if user.is_admin():
        logger.info(f"User '{username}' already has 'admin' role")
    else:
        user.roles.append(Role.query.filter_by(name='admin').first())
        db.session.commit()
        logger.info(f"Assigned 'admin' role to user '{username}'")
    return True

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Seed roles for inventorial')
    parser.add_argument('--admin', metavar='USERNAME', help='existing user to make an admin')
    args = parser.parse_args()

    with create_app().app_context():
        seed_roles()
        if args.admin and not make_admin(args.admin):
            sys.exit(1)
